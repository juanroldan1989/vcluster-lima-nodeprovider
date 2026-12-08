# Release packaging work in progress

The release goal is a low-friction install from a verified archive, not a requirement to clone the repository or install a self-contained binary. Developers must still provide a supported host, Python, Lima, host virtualization, a connected Kubernetes cluster and vCluster Platform access. The installer must keep those prerequisites and operational limits visible.

## Archive candidate builder

`scripts/build_release_archives.py` currently builds deterministic, platform-labelled **Python source archive candidates** for macOS Apple Silicon and Ubuntu 24.04 x86_64, plus the standalone `install-release.py` user installer. The checksum manifest covers both archives and the installer. Archives use an explicit runtime allowlist and carry version/target metadata. Tests verify archive contents, checksum values, reproducibility and rejection of missing runtime inputs.

Build local candidates from the repository root with an explicit prerelease version and an output directory outside the working tree:

```bash
python3 scripts/build_release_archives.py \
  --version 0.1.0-rc.1 \
  --output-dir /tmp/vcluster-lima-nodeprovider-archives
cd /tmp/vcluster-lima-nodeprovider-archives
sha256sum --check SHA256SUMS
```

The Ubuntu candidate was extracted into a clean temporary directory and `setup.sh --help` ran without consulting the repository checkout on 2026-12-08. The no-root installer, stable launcher, preflight and explicit upgrade command are implemented and covered by offline tests; live acceptance is tracked below.

## Install and upgrade candidate flow

After downloading an archive, the matching `SHA256SUMS` and the installer from a trusted release page, verify all listed files before executing the installer:

```bash
sha256sum --check SHA256SUMS
python3 install-release.py \
  --archive vcluster-lima-nodeprovider-v0.1.0-rc.1-ubuntu-24.04-x86_64.tar.gz \
  --checksums SHA256SUMS \
  --state-dir "$HOME/.local/state/vcluster-lima-nodeprovider"
export PATH="$HOME/.local/bin:$PATH"
vcluster-lima-nodeprovider --help
```

On macOS, use `shasum -a 256 -c SHA256SUMS`. The installer verifies the archive hash again, enforces the supported host target, rejects unsafe archive paths and installs without root. A checksum downloaded from the same compromised channel does not authenticate the publisher; signed release provenance is still a release gate.

The stable launcher keeps runtime versions under the user's data directory and private state under the platform's state/application-support directory. For an update, install the new version with the same installer and then run `vcluster-lima-nodeprovider upgrade`. This regenerates the service definition to point at the selected version, restarts only the helper process and checks Platform connectivity; it intentionally preserves credentials, certificates and ownership records. Keep previous versions for rollback. To roll back, re-activate a previously installed archive with its checksum manifest, then run `vcluster-lima-nodeprovider upgrade` again. The installer refuses to overwrite an existing version unless its files match the verified archive exactly.

Before preparing, the stable command supports `vcluster-lima-nodeprovider check-prerequisites`. This is a read-only local/cluster preflight; it does not prove Platform administrator permissions or Platform-to-helper reachability. Continue through `prepare` and authenticated `check`; `deploy` exercises Platform resource permissions. Review the host network, Kubernetes Secret and Platform state hardening requirements.

**Local smoke validation (2026-12-08):** built two candidate versions, checked the SHA-256 manifest, installed the Ubuntu archive without root into a temporary prefix, ran the stable launcher outside the repository checkout, switched to the newer version, reactivated the earlier verified archive and confirmed a sentinel ownership-state file survived. Offline tests also cover installer path validation, tampered checksums, archive traversal, immutable files, launcher ownership and service-unit selection. This is not a Platform deployment or a live-worker service restart test.

**Ubuntu live upgrade/rollback validation (2026-12-08): passed on Ubuntu 24.04.5 x86_64, Lima 2.3.0, QEMU 11.1.3/KVM and Platform 5.0.0.** Installed two locally built, checksum-verified candidate archives without root into an isolated versioned prefix; prepared a separate state directory; deployed a uniquely named test NodeProvider/template and created disposable tenant `archive-upgrade-smoke`. Its NodeClaim `archive-upgrade-smoke-p8wxn` was Available; helper ownership mapped it to `vclima-98903ccbbe916365a9d191ae`; the VM was Running; the tenant node and all system Pods were Ready. Ran the installed `upgrade` command to switch the service from rc.8 to rc.9, then reactivated rc.8 and ran `upgrade` again. After each switch, the systemd user unit was active, authenticated Platform TLS check passed, the same claim/record/VM remained, and the tenant node and system Pods stayed Ready. SHA-256 hashes of the private API token and ownership record were identical before and after both switches. The disposable tenant and provider were removed through Platform afterward; the pre-existing unrelated VM and provider were left untouched.

The full upgrade flow is implemented but has **not yet passed live upgrade/rollback acceptance on both supported profiles**. macOS Apple Silicon/VZ live service migration remains open. Do not treat archive candidates as published releases until that profile also confirms service behavior with a live worker, state/credential/ownership preservation and rollback.

These are local release candidates and **not published assets or a signed production distribution**. They contain source rather than a compiled executable. Checksums provide integrity only when the checksum file itself is obtained through a trusted channel. Live service upgrade/rollback has only been validated on Ubuntu; the macOS live gate remains open. Do not remove an installed version while the selected service definition references it.

## Stable private state

The setup manager now accepts `VCLUSTER_LIMA_STATE_DIR` as the default private configuration/state directory; an explicit global `--state-dir` option takes precedence. If neither is supplied, the existing checkout workflow keeps using `<checkout>/.local`. Archive install testing should set one stable external path before `prepare` and preserve it across every command and release version. The state path determines installation ownership identity, so moving it while workers exist can orphan managed resources.

## Remaining release gates

- Build and publish only from a reviewed version tag; verify archive hashes before extraction.
- Add signed provenance or another trusted-channel guarantee for published checksum manifests.
- Complete live upgrade/rollback/teardown acceptance on macOS Apple Silicon/VZ and verify the installed LaunchAgent migration with a Ready worker.
- Test security-hardening guidance and prerequisite messaging with developers on both supported profiles before publishing tagged assets.
- Publish supported profiles, Platform/Kubernetes access requirements, network/security prerequisites, the Linux host-reboot worker limitation and managed cleanup procedure with the release.
