#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Install a local platform archive candidate without root privileges.

This verifies the archive SHA-256 entry before extracting a constrained archive
into an immutable per-version user directory, then atomically switches a stable
user launcher. It does not configure Platform, host prerequisites or the helper
service; run the installed command's lifecycle and upgrade steps explicitly.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shlex
import shutil
import sys
import tarfile
import tempfile

APP = "vcluster-lima-nodeprovider"
MARKER = "# Managed by vcluster-lima-nodeprovider installer"
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_FILES = 256
VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?\Z")


def supported_platform(system=None, machine=None, os_release=None):
    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    if system == "Darwin" and machine in {"arm64", "aarch64"}:
        return "macos-arm64"
    if system == "Linux" and machine in {"x86_64", "amd64"}:
        release = Path(os_release or "/etc/os-release")
        data = {}
        if release.is_file():
            for line in release.read_text().splitlines():
                key, separator, value = line.partition("=")
                if separator:
                    data[key] = value.strip().strip('"')
        if data.get("ID") == "ubuntu" and data.get("VERSION_ID") == "24.04":
            return "ubuntu-24.04-x86_64"
    raise ValueError("Supported installer targets are macOS Apple Silicon and Ubuntu 24.04 x86_64")


def user_paths(system=None, home=None, environ=None):
    system = system or platform.system()
    home = Path(home or Path.home()).expanduser().resolve()
    environ = os.environ if environ is None else environ
    if system == "Darwin":
        app_root = home / "Library" / "Application Support" / APP
        install_root = app_root / "install"
        state_dir = app_root / "state"
        bin_root = home / ".local" / "bin"
    else:
        data_root = Path(environ.get("XDG_DATA_HOME", home / ".local" / "share")).expanduser()
        state_root = Path(environ.get("XDG_STATE_HOME", home / ".local" / "state")).expanduser()
        install_root = data_root / APP
        state_dir = state_root / APP
        bin_root = home / ".local" / "bin"
    install_root = install_root.resolve()
    state_dir = state_dir.resolve()
    bin_dir = bin_root.resolve()
    return install_root, state_dir, bin_dir


def parse_checksums(path):
    result = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?([^/\\]+)", line)
        if not match:
            raise ValueError(f"Invalid SHA-256 manifest line {number}")
        digest, filename = match.groups()
        if filename in result:
            raise ValueError("Duplicate checksum entry for " + filename)
        result[filename] = digest.lower()
    return result


def verify_archive(archive_path, checksums_path):
    archive_path = archive_path.expanduser().resolve()
    checksums_path = checksums_path.expanduser().resolve()
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("Archive exceeds the installer size limit")
    expected = parse_checksums(checksums_path).get(archive_path.name)
    if expected is None:
        raise ValueError("Checksum manifest has no entry for " + archive_path.name)
    actual = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError("Archive SHA-256 does not match the checksum manifest")
    return archive_path


def validate_members(archive, expected_root):
    members = archive.getmembers()
    if not members or len(members) > MAX_FILES:
        raise ValueError("Archive has an empty or excessive file list")
    seen = set()
    total_size = 0
    for member in members:
        name = PurePosixPath(member.name)
        if name.is_absolute() or any(part in {"", ".", ".."} for part in name.parts):
            raise ValueError("Archive contains an unsafe path")
        if not name.parts or name.parts[0] != expected_root:
            raise ValueError("Archive contains files outside its expected version directory")
        normalized = name.as_posix()
        if normalized in seen:
            raise ValueError("Archive contains a duplicate path")
        seen.add(normalized)
        if member.isdir():
            continue
        if not member.isfile():
            raise ValueError("Archive contains a non-regular file")
        total_size += member.size
        if member.size < 0 or member.size > MAX_ARCHIVE_BYTES or total_size > MAX_ARCHIVE_BYTES:
            raise ValueError("Archive expands beyond the installer size limit")
    return members


def read_metadata(archive, expected_root):
    name = expected_root + "/BUNDLE-METADATA.json"
    try:
        metadata = json.load(archive.extractfile(name))
    except (KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("Archive has no valid bundle metadata") from None
    version = metadata.get("version")
    target = metadata.get("platform")
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Archive metadata contains an invalid version")
    if not isinstance(target, str) or metadata.get("installer_ready") is not True:
        raise ValueError("Archive is not marked as installable")
    expected_name = f"{APP}-v{version}-{target}.tar.gz"
    if Path(archive.name).name != expected_name:
        raise ValueError("Archive filename does not match its version/target metadata")
    return metadata


def extract_safely(archive_path, destination, expected_root):
    with tarfile.open(archive_path, "r:gz") as archive:
        members = validate_members(archive, expected_root)
        metadata = read_metadata(archive, expected_root)
        for member in members:
            relative = PurePosixPath(member.name).relative_to(expected_root)
            if not relative.parts:
                continue
            target = destination.joinpath(*relative.parts)
            if member.isdir():
                target.mkdir(mode=0o755, parents=True, exist_ok=True)
                continue
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise ValueError("Archive file could not be read: " + member.name)
            mode = 0o755 if member.mode & 0o111 else 0o644
            with target.open("xb") as output:
                shutil.copyfileobj(source, output)
            target.chmod(mode)
    return metadata


def launcher_text(install_root, state_dir):
    current_setup = shlex.quote(str(install_root / "current" / "setup.sh"))
    default_state = shlex.quote(str(state_dir))
    return (
        "#!/bin/sh\n"
        + MARKER + "\n"
        + "set -eu\n"
        + "VCLUSTER_LIMA_STATE_DIR_DEFAULT=" + default_state + "\n"
        + 'VCLUSTER_LIMA_STATE_DIR="${VCLUSTER_LIMA_STATE_DIR:-$VCLUSTER_LIMA_STATE_DIR_DEFAULT}"\n'
        + "export VCLUSTER_LIMA_STATE_DIR\n"
        + "VCLUSTER_LIMA_INSTALL_ROOT=" + shlex.quote(str(install_root)) + "\n"
        + "export VCLUSTER_LIMA_INSTALL_ROOT\n"
        + "if [ ! -x " + current_setup + " ]; then\n"
        + '  printf "%s\\n" "No active installation; install a verified release archive first." >&2\n'
        + "  exit 1\n"
        + "fi\n"
        + "exec " + current_setup + ' "$@"\n'
    )


def write_launcher(path, install_root, state_dir):
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    content = launcher_text(install_root, state_dir)
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or MARKER not in path.read_text(errors="replace"):
            raise ValueError("Refusing to overwrite an existing unowned launcher: " + str(path))
    descriptor, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as stream:
            stream.write(content)
        os.chmod(temporary, 0o755)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def switch_current(install_root, target):
    versions = install_root / "versions"
    if versions.is_symlink():
        raise ValueError("Refusing to use a symlink versions directory")
    if target.is_symlink() or target.parent.resolve() != versions.resolve():
        raise ValueError("Target version must be a non-symlink immediate child of this install's versions directory")
    current = install_root / "current"
    if current.is_symlink():
        raw_target = Path(os.readlink(current))
        resolved_target = (current.parent / raw_target).resolve() if not raw_target.is_absolute() else raw_target.resolve()
        if resolved_target.parent != versions.resolve() or resolved_target.is_symlink():
            raise ValueError("Current symlink must point to an immediate version directory")
    if current.exists() and not current.is_symlink():
        raise ValueError("Refusing to replace non-symlink current path: " + str(current))
    temporary = install_root / (".current-" + str(os.getpid()))
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(target, target_is_directory=True)
    os.replace(temporary, current)


def same_bundle(left, right):
    if any(path.is_symlink() for path in left.rglob("*")) or any(path.is_symlink() for path in right.rglob("*")):
        return False

    def bundle_files(root):
        return {
            path.relative_to(root)
            for path in root.rglob("*")
            if path.is_file() and not ("__pycache__" in path.parts and path.suffix == ".pyc")
        }

    left_files = bundle_files(left)
    right_files = bundle_files(right)
    if left_files != right_files:
        return False
    for relative in left_files:
        left_path, right_path = left / relative, right / relative
        if left_path.is_symlink() or right_path.is_symlink():
            return False
        if left_path.read_bytes() != right_path.read_bytes():
            return False
        if bool(left_path.stat().st_mode & 0o111) != bool(right_path.stat().st_mode & 0o111):
            return False
    return True


def validate_launcher(path, install_root, state_dir):
    """Refuse to retarget an existing launcher owned by another install/config."""
    if not (path.exists() or path.is_symlink()):
        return
    if path.is_symlink() or not path.is_file():
        raise ValueError("Refusing to overwrite an existing unowned launcher: " + str(path))
    current = path.read_text(errors="replace")
    if MARKER not in current:
        raise ValueError("Refusing to overwrite an existing unowned launcher: " + str(path))
    if current != launcher_text(install_root, state_dir):
        raise ValueError("Existing launcher targets a different install prefix or state directory; refusing to overwrite it")


def install(archive_path, checksums_path, platform_id=None, prefix=None, bin_dir=None,
            state_dir=None, home=None, system=None, machine=None, os_release=None):
    if sys.version_info < (3, 11):
        raise ValueError("Python 3.11 or newer is required to install and run this provider")
    detected = supported_platform(system, machine, os_release)
    platform_id = platform_id or detected
    if platform_id != detected:
        raise ValueError(f"Archive target {platform_id} does not match this host ({detected})")
    archive_path = verify_archive(archive_path, checksums_path)
    with tarfile.open(archive_path, "r:gz") as archive:
        top = archive.getmembers()[0].name.split("/", 1)[0]
        expected_prefix = APP + "-v"
        if not top.startswith(expected_prefix) or not top.endswith("-" + platform_id):
            raise ValueError("Archive root does not match the detected platform")
        validate_members(archive, top)
        metadata = read_metadata(archive, top)
        expected_root = f"{APP}-v{metadata['version']}-{platform_id}"
        if top != expected_root:
            raise ValueError("Archive root does not match version/target metadata")
        version = metadata["version"]

    default_install_root, default_state_dir, default_bin_dir = user_paths(system, home)
    install_root = Path(prefix).expanduser().resolve() if prefix else default_install_root
    bin_dir = Path(bin_dir).expanduser().resolve() if bin_dir else default_bin_dir
    state_dir = Path(state_dir).expanduser().resolve() if state_dir else default_state_dir
    versions = install_root / "versions"
    if state_dir == install_root or install_root in state_dir.parents:
        raise ValueError("Private state must remain outside the replaceable install directory")
    if versions.is_symlink():
        raise ValueError("Refusing to use a symlink versions directory: " + str(versions))
    launcher = bin_dir / APP
    validate_launcher(launcher, install_root, state_dir)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    state_dir.chmod(0o700)
    install_root.mkdir(mode=0o755, parents=True, exist_ok=True)
    versions.mkdir(mode=0o755, parents=True, exist_ok=True)
    destination = versions / ("v" + version + "-" + platform_id)
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=versions))
    try:
        extract_safely(archive_path, staging, top)
        staged_bundle = staging
        if not (staged_bundle / "setup.sh").is_file():
            raise ValueError("Archive lacks the setup entry point")
        if not (staged_bundle / "helper" / "manage.py").is_file():
            raise ValueError("Archive lacks the helper runtime")
        if destination.exists():
            if not destination.is_dir() or not same_bundle(staged_bundle, destination):
                raise ValueError("Installed version exists but does not match the verified archive; refusing to overwrite it")
            shutil.rmtree(staging)
            switch_current(install_root, destination)
            write_launcher(launcher, install_root, state_dir)
            return {"version": version, "platform": platform_id, "install_root": install_root,
                    "state_dir": state_dir, "launcher": launcher, "current": install_root / "current"}
        os.replace(staged_bundle, destination)
        switch_current(install_root, destination)
        write_launcher(launcher, install_root, state_dir)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    shutil.rmtree(staging, ignore_errors=True)
    return {"version": version, "platform": platform_id, "install_root": install_root,
            "state_dir": state_dir, "launcher": launcher, "current": install_root / "current"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="path to the downloaded platform archive")
    parser.add_argument("--checksums", required=True, type=Path, help="path to SHA256SUMS downloaded with the archive")
    parser.add_argument("--prefix", type=Path, help="user install root (default: platform user data directory)")
    parser.add_argument("--bin-dir", type=Path, help="stable launcher directory (default: ~/.local/bin)")
    parser.add_argument("--state-dir", type=Path, help="private state directory (default: platform user state directory)")
    args = parser.parse_args(argv)
    try:
        result = install(args.archive, args.checksums, prefix=args.prefix, bin_dir=args.bin_dir,
                         state_dir=args.state_dir)
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))
    print("Installed version:", result["version"], "for", result["platform"])
    print("Versioned files:", result["current"].resolve())
    print("Persistent private state:", result["state_dir"])
    print("Command launcher:", result["launcher"])
    print("Add the launcher directory to PATH if the command is not found.")
    print("Verify prerequisites and limitations in docs/installation.md before running prepare.")


if __name__ == "__main__":
    main()
