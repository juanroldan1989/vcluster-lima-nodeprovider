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

The Ubuntu candidate was extracted into a clean temporary directory and `setup.sh --help` ran without consulting the repository checkout on 2026-12-08. The no-root installer, stable launcher, preflight and explicit upgrade command are implemented and covered by offline tests. Live install/upgrade/rollback acceptance passed on the two documented reference profiles below; it does not establish compatibility beyond those profiles.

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

On macOS, use `shasum -a 256 -c SHA256SUMS`. The installer verifies the archive hash again, enforces the supported host target, rejects unsafe archive paths and installs without root. A checksum downloaded from the same compromised channel does not authenticate the publisher. For published assets, verify signed provenance for each downloaded file as described below.

The stable launcher keeps runtime versions under the user's data directory and private state under the platform's state/application-support directory. For an update, install the new version with the same installer and then run `vcluster-lima-nodeprovider upgrade`. This regenerates the service definition to point at the selected version, restarts only the helper process and checks Platform connectivity; it intentionally preserves credentials, certificates and ownership records. Keep previous versions for rollback. To roll back, re-activate a previously installed archive with its checksum manifest, then run `vcluster-lima-nodeprovider upgrade` again. The installer refuses to overwrite a modified installed version; it ignores only runtime-generated `.pyc` files under `__pycache__` when checking whether an existing version matches its verified archive.

Before preparing, the stable command supports `vcluster-lima-nodeprovider check-prerequisites`. This is a read-only local/cluster preflight; it does not prove Platform administrator permissions or Platform-to-helper reachability. Continue through `prepare` and authenticated `check`; `deploy` exercises Platform resource permissions. Review the host network, Kubernetes Secret and Platform state hardening requirements.

**Local smoke validation (2026-12-08):** built two candidate versions, checked the SHA-256 manifest, installed the Ubuntu archive without root into a temporary prefix, ran the stable launcher outside the repository checkout, switched to the newer version, reactivated the earlier verified archive and confirmed a sentinel ownership-state file survived. Offline tests also cover installer path validation, tampered checksums, archive traversal, immutable files, launcher ownership and service-unit selection. This is not a Platform deployment or a live-worker service restart test.

**Ubuntu live upgrade/rollback validation (2026-12-08): passed on Ubuntu 24.04.5 x86_64, Lima 2.3.0, QEMU 11.1.3/KVM and Platform 5.0.0.** Installed two locally built, checksum-verified candidate archives without root into an isolated versioned prefix; prepared a separate state directory; deployed a uniquely named test NodeProvider/template and created disposable tenant `archive-upgrade-smoke`. Its NodeClaim `archive-upgrade-smoke-p8wxn` was Available; helper ownership mapped it to `vclima-98903ccbbe916365a9d191ae`; the VM was Running; the tenant node and all system Pods were Ready. Ran the installed `upgrade` command to switch the service from rc.8 to rc.9, then reactivated rc.8 and ran `upgrade` again. After each switch, the systemd user unit was active, authenticated Platform TLS check passed, the same claim/record/VM remained, and the tenant node and system Pods stayed Ready. SHA-256 hashes of the private API token and ownership record were identical before and after both switches. The disposable tenant and provider were removed through Platform afterward; the pre-existing unrelated VM and provider were left untouched.

**Initial macOS attempt (2026-12-09): failed before a Ready worker baseline.** Environment: macOS 15.8.3 on arm64, Lima 2.1.0, Python 3.14.5, vCluster CLI 0.37.4, host K3s `v1.33.6+k3s1` and Platform 5.0.0. The isolated test configured `LIMA_HOME` as `/tmp/vcluster-lima-nodeprovider-macos-acceptance/lima`. With a provider-generated VM name and Lima's PID-suffixed `ssh.sock`, the socket path was 110 bytes, exceeding Lima's Darwin `UNIX_PATH_MAX` of 104. Consequently `limactl start` exited 1, the helper retained an incomplete ownership record, no VM appeared and the tenant had no Ready node. The failed POST was therefore a path-length/configuration problem, not an API, TLS or Platform credential failure. Cleanup removed the disposable tenant and all resources created for that attempt. Preparation now rejects an overlong custom macOS `--lima-home` before writing configuration. Using the short `/tmp/lm1210` inventory produced a 76-byte worst-case socket path.

**macOS Apple Silicon/VZ live upgrade/rollback validation (2026-12-10): passed.** Repeated the test with checksum-verified candidates `0.1.0-rc.12` and `0.1.0-rc.14`, an isolated install prefix, private state, short Lima home, helper port, LaunchAgent label, provider and tenant template. Environment: macOS 15.8.3 arm64, Lima 2.1.0/VZ, Python 3.14.5, Platform 5.0.0, CLI 0.37.4, host K3s `v1.33.6+k3s1` and tenant chart 0.37.4. Disposable tenant `macupg-20261210` reached Ready with Available NodeClaim `macupg-20261210-mvhvg`; its helper ownership record mapped to Running VM `vclima-053de0318fc5893217c72c4c`, and tenant node `lima-vclima-053de0318fc5893217c72c4c` was Ready. Authenticated Platform-to-helper checks passed before and after each switch. Upgraded through the installed command from rc.12 to rc.14; launchd pointed at rc.14 and exactly one matching LaunchAgent was loaded. Rolled back to rc.12 and repeated the checks. The same claim, node, ownership record and VM remained Available/Ready/Running throughout. The helper-token SHA-256 stayed `0edec7af72392e9c7aa881aab40ee674903b888e09d7f005241f0b1d20e04ea6`; ownership-record SHA-256 stayed `e19ef8eead2cb6f64e00c8b37b02f0df261e167ab6db09be6903b0dfcc4a183a`. The rollback initially exposed that runtime-generated `__pycache__/*.pyc` files made an unchanged installed archive appear modified. `same_bundle` now ignores only those known bytecode-cache files; the checksum-verified rc.15 installer reactivated rc.12, while a regression test confirms all non-cache modifications are still rejected. Deleted the tenant and provider through Platform, then verified the claim, ownership record, VM, LaunchAgent, private state, provider, template and credential Secret were gone. Existing unrelated providers and VMs were left untouched.

Live upgrade/rollback has passed on both documented reference profiles. This does not make the local candidates published or signed releases; retain the publication gates below.

The acceptance candidates described above were local builds, not the published release assets; the release workflow rebuilds from the reviewed tag and attests the four published files. The archives contain source rather than a compiled executable. Checksums provide integrity only when the checksum file itself is obtained through a trusted channel. The tested host/component combinations are reference profiles, not a guarantee for other versions. Do not remove an installed version while the selected service definition references it.

## Planned v0.1.0 release assets and review

The experimental `v0.1.0` GitHub Release is planned to contain exactly four assets: the macOS Apple Silicon source archive, the Ubuntu 24.04 x86_64 source archive, `install-release.py`, and `SHA256SUMS`. The manifest covers both archives and the installer; signed GitHub artifact provenance must cover all four assets, including the manifest. The tagged workflow will rebuild from the tag, verify the expected inventory and checksums, and publish only after approval in the preconfigured `release` Environment.

After publication, verify each downloaded asset's provenance independently with GitHub CLI, for example `gh attestation verify ./install-release.py --repo juanroldan1989/vcluster-lima-nodeprovider`. Repeat for both archives and `SHA256SUMS`, and check each reported digest against the downloaded file. Hash verification alone is not publisher authentication.

Before tagging, perform a documentation-only read-through of the installation prerequisites, network/security guidance, experimental support scope and cleanup instructions. Record its date and scope here before setting the `RELEASE_DOCUMENTATION_REVIEWED=true` repository Actions variable. This review is not developer comprehension/usability testing. Firewall allowlisting, Kubernetes Secret encryption and RBAC, and Platform/OpenTofu state protections remain administrator-owned and are not configured or verified by this project. The Linux worker VM host-reboot limitation must remain explicit in release notes.

### Required GitHub repository safeguards

Before pushing any `v*` tag:

1. Merge the reviewed release workflow, reusable CI changes and finalized `CHANGELOG.md` into the repository's default branch. The tag must point to that reviewed history; do not make follow-up release-note changes after tagging.
2. Configure a tag ruleset that restricts creation, update and deletion of `v*` tags to the maintainer/release process.
3. Pre-create the `release` GitHub Environment. Require reviewer approval, enable prevention of self-review, restrict deployments to `v*` tags, and disable administrator bypass where available.
4. Keep the repository Actions workflow-token default read-only. After manually confirming the tag ruleset and Environment protections, set the repository Actions variable `RELEASE_ENVIRONMENT_READY=true`.
5. Record the documentation read-through above, then set `RELEASE_DOCUMENTATION_REVIEWED=true`.

The release workflow fails closed if either readiness variable is missing or not `true`. These variables are operator attestations, not automatic evidence that GitHub settings are protected; verify the settings in the repository UI. Merely naming `environment: release` in workflow YAML creates no approval protection if the Environment has not been configured.

## Stable private state

The setup manager now accepts `VCLUSTER_LIMA_STATE_DIR` as the default private configuration/state directory; an explicit global `--state-dir` option takes precedence. If neither is supplied, the existing checkout workflow keeps using `<checkout>/.local`. Archive install testing should set one stable external path before `prepare` and preserve it across every command and release version. The state path determines installation ownership identity, so moving it while workers exist can orphan managed resources.

## Remaining release gates

- Build and publish only from a reviewed version tag; verify archive hashes before extraction.
- Generate and verify signed provenance for each published asset; a checksum manifest alone does not authenticate the publisher.
- Preserve the macOS and Ubuntu live upgrade/rollback evidence when updating the installer; rerun both profiles if service migration, private-state handling or Lima invocation changes.
- Complete and record the documentation-only prerequisite/security read-through before tagging. Developer comprehension/usability testing has not been performed and is not implied.
- Publish supported profiles, Platform/Kubernetes access requirements, network/security prerequisites, the Linux host-reboot worker limitation and managed cleanup procedure with the release.
