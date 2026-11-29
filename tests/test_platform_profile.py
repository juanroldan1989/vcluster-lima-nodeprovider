# SPDX-License-Identifier: Apache-2.0
"""Validate the intentionally small host/backend support matrix."""
from pathlib import Path
import tempfile
import unittest

from helper.platform_profile import profile_for_id, resolve_profile


class PlatformProfileTests(unittest.TestCase):
    def test_macos_apple_silicon_selects_vz_and_arm64(self):
        profile = resolve_profile(system="darwin", machine="arm64")
        self.assertEqual(profile["id"], "macos-arm64-vz")
        self.assertEqual(profile["vm_type"], "vz")
        self.assertEqual(profile["lima_arch"], "aarch64")
        self.assertEqual(profile["kubernetes_arch"], "arm64")

    def test_linux_x86_64_selects_qemu_and_amd64(self):
        with tempfile.TemporaryDirectory() as directory:
            device = Path(directory) / "kvm"
            device.touch()
            profile = resolve_profile(
                system="linux", machine="x86_64", kvm_device=device,
                access=lambda path, mode: path == device,
                which=lambda executable: "/usr/bin/qemu-system-x86_64" if executable == "qemu-system-x86_64" else None,
            )
        self.assertEqual(profile["id"], "linux-x86_64-qemu")
        self.assertEqual(profile["vm_type"], "qemu")
        self.assertEqual(profile["lima_arch"], "x86_64")
        self.assertEqual(profile["kubernetes_arch"], "amd64")

    def test_linux_requires_qemu_and_accessible_kvm(self):
        with tempfile.TemporaryDirectory() as directory:
            device = Path(directory) / "kvm"
            device.touch()
            cases = (
                (lambda path, mode: True, lambda executable: None, "qemu-system-x86_64"),
                (lambda path, mode: False, lambda executable: "/usr/bin/qemu", "read and write access"),
            )
            for access, which, message in cases:
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                    resolve_profile(system="linux", machine="x86_64", kvm_device=device, access=access, which=which)

    def test_linux_requires_kvm_device(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "/dev/kvm is missing"):
                resolve_profile(
                    system="linux", machine="x86_64", kvm_device=Path(directory) / "missing",
                    which=lambda executable: "/usr/bin/qemu",
                )

    def test_unsupported_host_combinations_fail_early(self):
        cases = (("darwin", "x86_64", "Apple Silicon"),
                 ("linux", "aarch64", "x86_64"),
                 ("win32", "amd64", "Unsupported host OS"))
        for system, machine, message in cases:
            with self.subTest(system=system, machine=machine), self.assertRaisesRegex(ValueError, message):
                resolve_profile(system=system, machine=machine)

    def test_unknown_saved_profile_is_rejected_and_legacy_defaults_to_macos(self):
        self.assertEqual(profile_for_id(None)["id"], "macos-arm64-vz")
        with self.assertRaisesRegex(ValueError, "Unsupported saved host profile"):
            profile_for_id("linux-aarch64-qemu")
