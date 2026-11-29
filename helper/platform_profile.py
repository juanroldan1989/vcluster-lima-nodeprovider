# SPDX-License-Identifier: Apache-2.0
"""Resolve the supported host and Lima guest profile for this installation."""
import os
from pathlib import Path
import platform
import shutil
import sys


LEGACY_PROFILE_ID = "macos-arm64-vz"

_PROFILES = {
    "macos-arm64-vz": {
        "id": "macos-arm64-vz",
        "host_os": "macos",
        "host_arch": "arm64",
        "vm_type": "vz",
        "lima_arch": "aarch64",
        "guest_image": "ubuntu-22.04",
        "kubernetes_arch": "arm64",
        "platform_label": "macOS Apple Silicon",
        "node_display_name": "Lima ARM64",
    },
    "linux-x86_64-qemu": {
        "id": "linux-x86_64-qemu",
        "host_os": "linux",
        "host_arch": "x86_64",
        "vm_type": "qemu",
        "lima_arch": "x86_64",
        "guest_image": "ubuntu-22.04",
        "kubernetes_arch": "amd64",
        "platform_label": "Linux x86_64",
        "node_display_name": "Lima x86_64",
    },
}


def profile_for_id(profile_id):
    """Return a copy of a known serialized profile, defaulting legacy configs to macOS."""
    profile_id = profile_id or LEGACY_PROFILE_ID
    try:
        return dict(_PROFILES[profile_id])
    except KeyError:
        raise ValueError("Unsupported saved host profile: " + str(profile_id)) from None


def resolve_profile(system=None, machine=None, kvm_device="/dev/kvm", access=None, which=None):
    """Resolve and preflight a supported host profile without changing the machine."""
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    access = access or os.access
    which = which or shutil.which

    if system == "darwin":
        if machine not in {"arm64", "aarch64"}:
            raise ValueError("The supported macOS profile requires an Apple Silicon (arm64) host")
        return profile_for_id("macos-arm64-vz")

    if system.startswith("linux"):
        if machine not in {"x86_64", "amd64"}:
            raise ValueError("The supported Linux profile currently requires an x86_64 host")
        if not which("qemu-system-x86_64"):
            raise ValueError("Linux QEMU support requires qemu-system-x86_64 available in PATH")
        device = Path(kvm_device)
        if not device.exists():
            raise ValueError("Linux QEMU workers require KVM; /dev/kvm is missing")
        if not access(device, os.R_OK | os.W_OK):
            raise ValueError("Linux QEMU workers require read and write access to /dev/kvm; check KVM group membership")
        return profile_for_id("linux-x86_64-qemu")

    raise ValueError("Unsupported host OS: " + str(system) + "; supported hosts are macOS Apple Silicon and Linux x86_64")
