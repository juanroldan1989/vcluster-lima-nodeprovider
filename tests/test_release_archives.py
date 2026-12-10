# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from scripts import build_release_archives


class ReleaseArchiveTests(unittest.TestCase):
    def test_builds_platform_archives_with_checksums_and_only_runtime_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            archives = build_release_archives.build("0.1.0-rc.1", output)

            self.assertEqual(len(archives), 2)
            checksums = (output / "SHA256SUMS").read_text().splitlines()
            self.assertEqual(len(checksums), 3)  # two archives and the installer
            for archive_path in archives:
                filename = archive_path.name
                checksum = next(line for line in checksums if line.endswith("  " + filename))
                expected = hashlib.sha256(archive_path.read_bytes()).hexdigest()
                self.assertEqual(checksum.split("  ", 1)[0], expected)
                with tarfile.open(archive_path, "r:gz") as archive:
                    names = archive.getnames()
                    self.assertTrue(any(name.endswith("/setup.sh") for name in names))
                    self.assertTrue(any(name.endswith("/helper/manage.py") for name in names))
                    self.assertTrue(any(name.endswith("/platform/tenant-template.yaml.tmpl") for name in names))
                    self.assertTrue(any(name.endswith("/terraform/node/main.tf.tmpl") for name in names))
                    self.assertFalse(any("/.git/" in name or "/.local/" in name or "/tests/" in name for name in names))
                    info = next(name for name in names if name.endswith("/BUNDLE-METADATA.json"))
                    metadata = json.load(archive.extractfile(info))
                    self.assertEqual(metadata["version"], "0.1.0-rc.1")
                    self.assertTrue(metadata["installer_ready"])
                    self.assertEqual(
                        metadata["upgrade_rollback_validation"],
                        "passed-on-documented-reference-profile",
                    )
                    self.assertEqual(metadata["profile"], build_release_archives.PLATFORMS[metadata["platform"]])
            self.assertTrue((output / "install-release.py").is_file())

    def test_archive_is_reproducible_for_same_source_and_version(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            archive_a = build_release_archives.build("0.1.0", Path(first))[0]
            archive_b = build_release_archives.build("0.1.0", Path(second))[0]
            self.assertEqual(archive_a.read_bytes(), archive_b.read_bytes())

    def test_rejects_non_semantic_version(self):
        with tempfile.TemporaryDirectory() as temporary, self.assertRaisesRegex(ValueError, "semantic version"):
            build_release_archives.build("latest", Path(temporary))

    def test_refuses_missing_runtime_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(ValueError, "Required release files are missing"):
                build_release_archives.files_for_bundle(root)


if __name__ == "__main__":
    unittest.main()
