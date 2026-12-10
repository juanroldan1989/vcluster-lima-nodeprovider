#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build deterministic platform-labelled source archive candidates.

The archives contain Python source and runtime templates, not a compiled
self-contained binary. The install/upgrade/rollback path has passed live
validation on each documented reference profile; this is not a compatibility
guarantee for other host or component versions. Keep private state outside the
extracted tree with VCLUSTER_LIMA_STATE_DIR.
"""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = {
    "macos-arm64": "macOS Apple Silicon with Lima VZ",
    "ubuntu-24.04-x86_64": "Ubuntu 24.04 x86_64 with Lima QEMU/KVM",
}
FIXED_FILES = (
    Path("setup.sh"),
    Path("LICENSE"),
    Path("terraform/node/main.tf.tmpl"),
)


def files_for_bundle(root=ROOT):
    """Return the explicit runtime file set; never sweep the working tree."""
    paths = set(FIXED_FILES)
    paths.update(path.relative_to(root) for path in (root / "helper").glob("*.py"))
    paths.update(path.relative_to(root) for path in (root / "platform").glob("*.tmpl"))
    missing = [str(path) for path in paths if not (root / path).is_file()]
    if missing:
        raise ValueError("Required release files are missing: " + ", ".join(sorted(missing)))
    for path in paths:
        if (root / path).is_symlink():
            raise ValueError("Release inputs must not be symlinks: " + str(path))
        if path.parts[0] in {".git", ".local", ".venv", "tests"}:
            raise ValueError("Refusing private or development file in archive: " + str(path))
    return sorted(paths, key=lambda path: path.as_posix())


def metadata(version, platform):
    return {
        "version": version,
        "platform": platform,
        "profile": PLATFORMS[platform],
        "distribution": "python-source-archive-candidate",
        "self_contained_binary": False,
        "installer_ready": True,
        "upgrade_rollback_validation": "passed-on-documented-reference-profile",
    }


def info_text(details):
    return (
        "# Release archive candidate\n\n"
        f"Version: `{details['version']}`\n"
        f"Target profile: {details['profile']}\n\n"
        "This is a platform-labelled Python source bundle with a checksum-verifying "
        "user installer. It is not a self-contained executable. Its install, upgrade "
        "and rollback path passed live validation on this documented reference profile "
        "only; that evidence is not a compatibility guarantee for other versions. It "
        "does not install Python, Lima, OpenSSL, Kubernetes or vCluster Platform. Review the "
        "prerequisites and supported profile in the online [installation guide] "
        "(https://github.com/juanroldan1989/vcluster-lima-nodeprovider/blob/main/docs/installation.md) "
        "before use.\n\n"
        "Before preparing an installation, set `VCLUSTER_LIMA_STATE_DIR` to a stable, "
        "private directory outside this extracted release tree. Do not remove or move "
        "that directory while managed workers exist. Service migration is provided by the "
        "explicit `upgrade` command. Keep previously installed versions for rollback.\n"
    )


def add_bytes(archive, name, data, mode=0o644):
    item = tarfile.TarInfo(name)
    item.size = len(data)
    item.mode = mode
    item.mtime = 0
    item.uid = item.gid = 0
    item.uname = item.gname = ""
    archive.addfile(item, io.BytesIO(data))


def write_archive(root, destination, version, platform):
    details = metadata(version, platform)
    bundle_name = f"vcluster-lima-nodeprovider-v{version}-{platform}"
    with destination.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                add_bytes(archive, bundle_name + "/BUNDLE-METADATA.json",
                          (json.dumps(details, indent=2, sort_keys=True) + "\n").encode())
                add_bytes(archive, bundle_name + "/BUNDLE-INFO.md", info_text(details).encode())
                for path in files_for_bundle(root):
                    source = root / path
                    mode = 0o755 if stat.S_IMODE(source.stat().st_mode) & 0o111 else 0o644
                    add_bytes(archive, (Path(bundle_name) / path).as_posix(), source.read_bytes(), mode)


def build(version, output_dir, root=ROOT):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version):
        raise ValueError("Version must be an explicit semantic version such as 0.1.0-rc.1")
    output_dir.mkdir(parents=True, exist_ok=True)
    installer_source = root / "scripts" / "install_release.py"
    if not installer_source.is_file():
        raise ValueError("Release installer is missing: scripts/install_release.py")
    installer_path = output_dir / "install-release.py"
    shutil.copyfile(installer_source, installer_path)
    installer_path.chmod(0o755)
    checksums = []
    for platform in PLATFORMS:
        filename = f"vcluster-lima-nodeprovider-v{version}-{platform}.tar.gz"
        destination = output_dir / filename
        write_archive(root, destination, version, platform)
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        checksums.append(f"{digest}  {filename}")
    installer_digest = hashlib.sha256(installer_path.read_bytes()).hexdigest()
    checksums.append(f"{installer_digest}  {installer_path.name}")
    (output_dir / "SHA256SUMS").write_text("\n".join(checksums) + "\n")
    return [output_dir / line.split("  ", 1)[1] for line in checksums if not line.endswith("  " + installer_path.name)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="candidate semantic version, e.g. 0.1.0-rc.1")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args(argv)
    try:
        paths = build(args.version, args.output_dir.expanduser().resolve())
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))
    for path in paths:
        print("Built source archive candidate:", path)
    print("Built user installer:", args.output_dir.expanduser().resolve() / "install-release.py")
    print("Wrote SHA-256 checksums:", args.output_dir.expanduser().resolve() / "SHA256SUMS")
    print("These candidates are not a finalized installer or approved release.")


if __name__ == "__main__":
    main()
