#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Opt-in real Linux/QEMU/KVM worker lifecycle and recovery acceptance check.

This test creates and deletes one real Lima VM. It interrupts an in-guest
bootstrap, retries it, stops and resumes the same VM, and deletes/recreates the
VM while retaining its ownership record. It does not contact vCluster Platform.
State and the Lima inventory are kept under ignored .local/ so an interrupted
run can be inspected and recovered safely.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from helper import server  # noqa: E402
from helper.platform_profile import resolve_profile  # noqa: E402


def start_interrupted_create(manager, request):
    code = (
        "import json, sys\n"
        "from helper import server\n"
        "config = json.loads(sys.argv[1])\n"
        "server.Lima(config).create(json.load(sys.stdin))\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, json.dumps(manager.config)],
        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True,
    )
    process.stdin.write(json.dumps(request))
    process.stdin.close()
    process.stdin = None
    return process


def wait_for_bootstrap_pid(manager, process, vm_name, marker, timeout=1200):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            process.communicate()
            raise RuntimeError("helper operation exited before the guest bootstrap interruption point")
        try:
            value = manager.command(["shell", vm_name, "--", "sudo", "cat", marker], timeout=30).decode().strip()
            if value.isdecimal():
                return value
        except server.APIError:
            pass
        time.sleep(2)
    raise TimeoutError("guest bootstrap did not reach its interruption marker within the acceptance timeout")


def stop_interrupted_create(process, manager, vm_name, marker):
    if process.poll() is None:
        try:
            pid = manager.command(["shell", vm_name, "--", "sudo", "cat", marker], timeout=30).decode().strip()
            if pid.isdecimal():
                manager.command(["shell", vm_name, "--", "sudo", "kill", "-TERM", pid], timeout=30)
        except server.APIError:
            pass
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    try:
        process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()


def require_running(manager, vm_name, context):
    status = manager.status(vm_name)
    if status != "Running":
        raise RuntimeError(context + ": expected VM Running, got " + repr(status))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-real-vm", action="store_true",
                        help="required confirmation: this command creates and deletes a real VM")
    parser.add_argument("--cpus", type=int, default=1)
    parser.add_argument("--memory-gib", type=int, default=2)
    parser.add_argument("--disk-gib", type=int, default=30)
    args = parser.parse_args()
    if not args.confirm_real_vm:
        parser.error("pass --confirm-real-vm to acknowledge real QEMU/KVM VM creation")

    profile = resolve_profile()
    if profile["id"] != "linux-x86_64-qemu":
        parser.error("this acceptance script is only for the Linux x86_64/QEMU/KVM profile")
    if any(type(value) is not int or value < 1 for value in (args.cpus, args.memory_gib, args.disk_gib)):
        parser.error("CPU, memory and disk values must be positive integers")
    limactl = shutil.which("limactl")
    if not limactl:
        parser.error("limactl is not available in PATH")

    root = ROOT / ".local" / "acceptance" / profile["id"]
    state = root / "nodes"
    # Keep Lima's Unix sockets short: a deeply nested LIMA_HOME plus the
    # 24-character VM identity can exceed Linux's AF_UNIX path limit.
    lima_home = Path.home() / ".lima-vcluster-lima-acceptance"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(root, 0o700)
    if state.exists() and any(state.glob("*.json")):
        parser.error("previous acceptance ownership records exist; inspect/reconcile .local/acceptance before retrying")
    lima_home.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(lima_home, 0o700)

    manager = server.Lima({
        "state_dir": str(state),
        "limactl": str(Path(limactl).resolve()),
        "lima_home": str(lima_home),
        "max_nodes": 1,
        "worker_size": {"cpus": args.cpus, "memory_gib": args.memory_gib, "disk_gib": args.disk_gib},
        "platform_hosts": [],
        "platform_profile": profile["id"],
    })
    existing = manager.command(["list", "--format", "{{.Name}}"])
    if existing.decode().splitlines():
        parser.error(
            "the acceptance Lima home already contains instances; inspect " + str(lima_home) +
            " and reconcile them before retrying"
        )
    identity = secrets.token_hex(12)
    vm_name = "vclima-" + identity
    marker = "/tmp/vcluster-lima-acceptance-" + identity + ".pid"
    request = {
        "id": identity,
        "vm_name": vm_name,
        "claim": "linux-acceptance-" + identity[:8],
        "tenant": "linux-acceptance",
        "project": "p-linux-acceptance",
        "cpus": args.cpus,
        "memory_gib": args.memory_gib,
        "disk_gib": args.disk_gib,
        "ready": True,
        "user_data": base64.b64encode(
            ("#!/bin/sh\nprintf '%s\\n' \"$$\" > " + marker + "\nexec sleep 86400\n").encode()
        ).decode(),
    }

    def interrupt(signum, _frame):
        raise KeyboardInterrupt("received signal " + str(signum))

    old_sigint = signal.signal(signal.SIGINT, interrupt)
    old_sigterm = signal.signal(signal.SIGTERM, interrupt)
    failure = None
    interrupted_process = None
    try:
        # Exercise a genuine guest-side interruption: wait until the bootstrap
        # script is running in the VM, terminate that exact guest process, and
        # then retry the same claim/VM identity through the durable record.
        interrupted_process = start_interrupted_create(manager, request)
        bootstrap_pid = wait_for_bootstrap_pid(manager, interrupted_process, vm_name, marker)
        manager.command(["shell", vm_name, "--", "sudo", "kill", "-TERM", bootstrap_pid], timeout=30)
        interrupted_stdout, interrupted_stderr = interrupted_process.communicate(timeout=180)
        interrupted_returncode = interrupted_process.returncode
        interrupted_process = None
        if interrupted_returncode == 0 or interrupted_stdout or not interrupted_stderr:
            raise RuntimeError("interrupted bootstrap did not return the expected private helper failure")
        record = manager.load(identity)
        if record["ready"] or record["vm_name"] != vm_name:
            raise RuntimeError("interrupted bootstrap did not preserve an incomplete ownership record")
        require_running(manager, vm_name, "after interrupted bootstrap")
        print("PASS: interrupted a running guest bootstrap; incomplete ownership and VM identity were preserved")

        request["user_data"] = base64.b64encode(b"#!/bin/sh\ntrue\n").decode()
        node = manager.create(request)
        if node["vm_name"] != vm_name or not node["ready"]:
            raise RuntimeError("retry did not complete bootstrap using the same managed VM")
        architecture = manager.command(["shell", vm_name, "--", "uname", "-m"]).decode().strip()
        if architecture != profile["lima_arch"]:
            raise RuntimeError("guest architecture mismatch: expected " + profile["lima_arch"] + ", got " + architecture)
        if not node["ready"]:
            raise RuntimeError("helper did not mark guest bootstrap complete")

        # A stopped-but-present VM used to be mistaken for a healthy worker.
        # Read must surface drift and a retry must resume the same owned VM.
        manager.command(["stop", vm_name], timeout=300)
        require_status = manager.status(vm_name)
        if require_status != "Stopped":
            raise RuntimeError("Lima did not report the acceptance VM stopped")
        if manager.read(identity)["ready"]:
            raise RuntimeError("helper reported a stopped managed VM as ready")
        resumed = manager.create(request)
        if not resumed["ready"] or resumed["vm_name"] != vm_name:
            raise RuntimeError("stopped VM retry did not preserve its identity and complete bootstrap")
        require_running(manager, vm_name, "after stopped-VM recovery")
        print("PASS: detected and resumed the same stopped QEMU/KVM guest; architecture=" + architecture)

        # Simulate a missing instance while retaining its durable helper record.
        manager.command(["delete", "--force", vm_name], timeout=300)
        if manager.read(identity)["ready"]:
            raise RuntimeError("helper reported a missing managed VM as ready")
        recreated = manager.create(request)
        if not recreated["ready"] or recreated["vm_name"] != vm_name:
            raise RuntimeError("missing-VM retry did not recreate the same managed identity")
        require_running(manager, vm_name, "after missing-VM recovery")
        print("PASS: recreated the missing QEMU/KVM guest from its retained ownership record")

        manager.delete(identity)
        if manager.path(identity).exists() or manager.exists(vm_name):
            raise RuntimeError("managed VM or ownership record remains after delete")
        print("PASS: deleted real guest and ownership record")
        print("Lima cache retained at", lima_home, "for subsequent acceptance runs")
    except KeyboardInterrupt as error:
        failure = error
        raise
    except Exception as error:
        failure = error
        raise
    finally:
        signal.signal(signal.SIGINT, old_sigint)
        signal.signal(signal.SIGTERM, old_sigterm)
        if interrupted_process is not None:
            stop_interrupted_create(interrupted_process, manager, vm_name, marker)
        record = manager.path(identity)
        if record.exists():
            try:
                manager.delete(identity)
                print("Cleanup: removed acceptance VM and ownership record")
            except Exception:
                print("Cleanup incomplete: inspect .local/acceptance/linux-x86_64-qemu and retry after resolving the Lima error",
                      file=sys.stderr)
                if failure is None:
                    raise


if __name__ == "__main__":
    main()
