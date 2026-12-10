# SPDX-License-Identifier: Apache-2.0
import hashlib
import io
from pathlib import Path
import shlex
import tarfile
import tempfile
import unittest

from scripts import build_release_archives, install_release


class ReleaseInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "release"
        self.archives = build_release_archives.build("0.1.0-rc.2", self.output)
        self.archive = next(path for path in self.archives if "ubuntu-24.04-x86_64" in path.name)
        self.checksums = self.output / "SHA256SUMS"
        self.home = self.root / "home"
        self.install_root = self.root / "prefix"
        self.bin_dir = self.root / "bin"
        self.state_dir = self.root / "private state"
        self.os_release = self.root / "os-release"
        self.os_release.write_text('ID=ubuntu\nVERSION_ID="24.04"\n')

    def install(self, archive=None, checksums=None, **overrides):
        options = {
            "archive_path": archive or self.archive,
            "checksums_path": checksums or self.checksums,
            "prefix": self.install_root,
            "bin_dir": self.bin_dir,
            "state_dir": self.state_dir,
            "home": self.home,
            "system": "Linux",
            "machine": "x86_64",
            "os_release": self.os_release,
        }
        options.update(overrides)
        return install_release.install(**options)

    def test_installs_versioned_files_launcher_and_private_external_state(self):
        result = self.install()
        versioned = result["current"].resolve()
        self.assertEqual(versioned.parent, (self.install_root / "versions").resolve())
        self.assertTrue((versioned / "setup.sh").is_file())
        self.assertTrue(result["current"].is_symlink())
        self.assertTrue(result["launcher"].is_file())
        self.assertIn(install_release.MARKER, result["launcher"].read_text())
        self.assertFalse(result["state_dir"].is_relative_to(self.install_root))
        self.assertEqual(result["state_dir"].stat().st_mode & 0o777, 0o700)
        self.assertEqual(result["launcher"].stat().st_mode & 0o777, 0o755)

    def test_launcher_runs_extracted_setup_without_checkout(self):
        result = self.install()
        import subprocess
        completed = subprocess.run([str(result["launcher"]), "--help"], capture_output=True, text=True, check=True)
        self.assertIn("prepare", completed.stdout)
        launcher_text = result["launcher"].read_text()
        self.assertIn(
            "VCLUSTER_LIMA_STATE_DIR_DEFAULT=" + shlex.quote(str(result["state_dir"])),
            launcher_text,
        )
        self.assertIn("private state", launcher_text)
        self.assertIn('${VCLUSTER_LIMA_STATE_DIR:-$VCLUSTER_LIMA_STATE_DIR_DEFAULT}', launcher_text)

    def test_launcher_preserves_default_and_user_override_for_spaced_state_path(self):
        result = self.install()
        import subprocess
        launcher_text = result["launcher"].read_text()
        prefix = launcher_text.split("VCLUSTER_LIMA_INSTALL_ROOT=", 1)[0]
        probe = self.root / "probe-state.sh"
        probe.write_text(prefix + 'printf "%s\\n" "$VCLUSTER_LIMA_STATE_DIR"\n')
        default = subprocess.run(["sh", str(probe)], capture_output=True, text=True, check=True)
        self.assertEqual(default.stdout.strip(), str(result["state_dir"]))
        override_path = self.root / "operator override"
        environment = dict(__import__("os").environ, VCLUSTER_LIMA_STATE_DIR=str(override_path))
        override = subprocess.run(["sh", str(probe)], env=environment, capture_output=True, text=True, check=True)
        self.assertEqual(override.stdout.strip(), str(override_path))

    def test_checksum_mismatch_prevents_install(self):
        bad_manifest = self.root / "bad-sums"
        bad_manifest.write_text("0" * 64 + "  " + self.archive.name + "\n")
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.install(checksums=bad_manifest)
        self.assertFalse(self.install_root.exists())

    def test_rejects_wrong_host_profile_and_non_ubuntu_linux(self):
        with self.assertRaisesRegex(ValueError, "does not match this host"):
            self.install(platform_id="macos-arm64")
        other_release = self.root / "other-os-release"
        other_release.write_text('ID=debian\nVERSION_ID="12"\n')
        with self.assertRaisesRegex(ValueError, "Supported installer targets"):
            self.install(os_release=other_release)

    def test_refuses_unowned_existing_launcher(self):
        self.bin_dir.mkdir()
        launcher = self.bin_dir / install_release.APP
        launcher.write_text("user-owned command\n")
        with self.assertRaisesRegex(ValueError, "unowned launcher"):
            self.install()
        self.assertEqual(launcher.read_text(), "user-owned command\n")

    def test_refuses_launcher_retargeting_state_or_prefix_without_switching_current(self):
        first = self.install()
        current_target = first["current"].resolve()
        with self.assertRaisesRegex(ValueError, "different install prefix or state"):
            self.install(state_dir=self.root / "other state")
        self.assertEqual(first["current"].resolve(), current_target)
        with self.assertRaisesRegex(ValueError, "different install prefix or state"):
            self.install(prefix=self.root / "other-prefix")
        self.assertEqual(first["current"].resolve(), current_target)

    def test_rejects_symlinked_versions_directory(self):
        self.install_root.mkdir(parents=True)
        outside = self.root / "outside-versions"
        outside.mkdir()
        (self.install_root / "versions").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink versions directory"):
            self.install()

    def test_rejects_current_symlink_outside_versions_directory(self):
        self.install_root.mkdir(parents=True)
        versions = self.install_root / "versions"
        versions.mkdir()
        outside = self.root / "versions" / "v0.1.0-rc.2-ubuntu-24.04-x86_64"
        outside.mkdir(parents=True)
        (self.install_root / "current").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Current symlink must point"):
            self.install()

    def test_rejects_tar_path_traversal_before_install(self):
        bad_archive = self.output / "vcluster-lima-nodeprovider-v0.1.0-rc.2-ubuntu-24.04-x86_64.tar.gz"
        with tarfile.open(bad_archive, "w:gz") as archive:
            data = b"bad"
            member = tarfile.TarInfo("vcluster-lima-nodeprovider-v0.1.0-rc.2-ubuntu-24.04-x86_64/../escape")
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        bad_manifest = self.root / "traversal-sums"
        bad_manifest.write_text(hashlib.sha256(bad_archive.read_bytes()).hexdigest() + "  " + bad_archive.name + "\n")
        with self.assertRaisesRegex(ValueError, "unsafe path"):
            self.install(archive=bad_archive, checksums=bad_manifest)
        self.assertFalse((self.root / "escape").exists())

    def test_reinstalling_verified_existing_version_reactivates_without_overwriting(self):
        first = self.install()
        original_setup = (first["current"].resolve() / "setup.sh").read_bytes()
        bytecode = first["current"].resolve() / "helper" / "__pycache__" / "manage.cpython-314.pyc"
        bytecode.parent.mkdir()
        bytecode.write_bytes(b"runtime-generated bytecode")
        reactivated = self.install()
        self.assertEqual(reactivated["current"].resolve(), first["current"].resolve())
        self.assertEqual((reactivated["current"].resolve() / "setup.sh").read_bytes(), original_setup)
        self.assertEqual(bytecode.read_bytes(), b"runtime-generated bytecode")

    def test_existing_version_still_rejects_non_cache_modifications(self):
        first = self.install()
        modified_setup = first["current"].resolve() / "setup.sh"
        modified_setup.write_text(modified_setup.read_text() + "\n# unexpected modification\n")
        with self.assertRaisesRegex(ValueError, "does not match the verified archive"):
            self.install()

    def test_upgrade_and_rollback_keep_state_directory_and_ownership_files(self):
        first = self.install()
        ownership = first["state_dir"] / "nodes" / ("a" * 24 + ".json")
        ownership.parent.mkdir(parents=True, exist_ok=True)
        ownership.write_text('{"vm_name":"vclima-test"}\n')

        second_output = self.root / "release-rc3"
        second_archives = build_release_archives.build("0.1.0-rc.3", second_output)
        second_archive = next(path for path in second_archives if "ubuntu-24.04-x86_64" in path.name)
        second = self.install(archive=second_archive, checksums=second_output / "SHA256SUMS")
        self.assertEqual(second["current"].resolve().name, "v0.1.0-rc.3-ubuntu-24.04-x86_64")
        self.assertEqual(second["state_dir"], first["state_dir"])
        self.assertEqual(ownership.read_text(), '{"vm_name":"vclima-test"}\n')

        rolled_back = self.install()
        self.assertEqual(rolled_back["current"].resolve().name, "v0.1.0-rc.2-ubuntu-24.04-x86_64")
        self.assertEqual(rolled_back["state_dir"], first["state_dir"])
        self.assertEqual(ownership.read_text(), '{"vm_name":"vclima-test"}\n')

    def test_default_paths_keep_state_separate_on_supported_profiles(self):
        home = self.root / "home-paths"
        mac_install, mac_state, _ = install_release.user_paths("Darwin", home, {})
        linux_install, linux_state, _ = install_release.user_paths(
            "Linux", home, {"XDG_DATA_HOME": str(self.root / "xdg-data"),
                            "XDG_STATE_HOME": str(self.root / "xdg-state")})
        self.assertNotEqual(mac_install, mac_state)
        self.assertNotEqual(linux_install, linux_state)


if __name__ == "__main__":
    unittest.main()
