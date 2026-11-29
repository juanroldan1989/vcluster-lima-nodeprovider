#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Opt-in real Linux/QEMU/KVM worker lifecycle acceptance check.

This test creates and deletes one real Lima VM. It does not contact vCluster
Platform. State and the Lima inventory are kept under ignored .local/ so an
interrupted run can be inspected and recovered safely.
"""
import argparse
import base64
import os
from pathlib import Path
import secrets
import shutil
import signal
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from helper import server  # noqa: E402
from helper.platform_profile import resolve_profile  # noqa: E402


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
    request = {
        "id": identity,
        "vm_name": "vclima-" + identity,
        "claim": "linux-acceptance-" + identity[:8],
        "tenant": "linux-acceptance",
        "project": "p-linux-acceptance",
        "cpus": args.cpus,
        "memory_gib": args.memory_gib,
        "disk_gib": args.disk_gib,
        "ready": True,
        "user_data": base64.b64encode(b"#!/bin/sh\ntrue\n").decode(),
    }

    def interrupt(signum, _frame):
        raise KeyboardInterrupt("received signal " + str(signum))

    old_sigint = signal.signal(signal.SIGINT, interrupt)
    old_sigterm = signal.signal(signal.SIGTERM, interrupt)
    failure = None
    try:
        node = manager.create(request)
        architecture = manager.command(["shell", node["vm_name"], "--", "uname", "-m"]).decode().strip()
        if architecture != profile["lima_arch"]:
            raise RuntimeError("guest architecture mismatch: expected " + profile["lima_arch"] + ", got " + architecture)
        if not node["ready"]:
            raise RuntimeError("helper did not mark guest bootstrap complete")
        print("PASS: created QEMU/KVM guest", node["vm_name"], "architecture=" + architecture)
        manager.delete(identity)
        if manager.path(identity).exists() or manager.exists(node["vm_name"]):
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
