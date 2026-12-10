# Roadmap

The project is being extracted from a working local experiment in small phases. Each phase should be independently reviewable and keep the README accurate about what is available. These milestones describe scope, not delivery dates.

## Phase 1 — Project foundation

- [x] Explain the problem, goals, intended architecture and current repository status.
- [x] Establish contribution, conduct, security reporting and licensing documents.
- [x] Add issue and pull request templates and repository formatting defaults.
- [x] Define the phases before importing runtime code.

## Phase 2 — Local helper lifecycle

- [x] Introduce the helper and worker bootstrap adapter without importing generated lab state.
- [x] Define the authenticated API, ownership records, retry behavior and deletion contract.
- [x] Document the trusted local execution boundary and bootstrap limitations.
- [x] Bring over meaningful unit tests using a fake Lima executable.
- [x] Add automated checks for the code introduced in this phase.

Exit criterion met by the offline suite: helper behavior can be exercised without starting real VMs or requiring Platform. See the [local helper guide](docs/local-helper.md) for coverage and limits.

## Phase 3 — Platform integration

- [x] Add the OpenTofu node module and NodeProvider manifest source.
- [x] Add preparation, helper startup, health checks, deployment and status commands.
- [x] Make paths, Platform access, worker sizing and capacity settings configurable.
- [x] Generate private credentials and state outside tracked source files.
- [x] Add a tenant template and an installation guide with explicit prerequisites.
- [x] Add an integration test covering API authentication, create/read, recovery and destroy.

Exit criterion met by a manual smoke test on 2026-11-01: a fresh preparation provisioned one real Ready worker, then Platform deletion removed its VM and ownership record. See the [validation record](docs/installation.md#validation-record). Automated live acceptance remains a later milestone.

## Phase 4 — Reproducible autoscaling example

- [x] Add a workload whose requests demonstrate worker scale-up.
- [x] Document a tenant scaling within its pool limits and the shared Mac capacity budget.
- [x] Record readiness, worker removal and actual Lima VM deletion.
- [x] Explain the three capacity controls: tenant pool, NodeProvider and helper.
- [x] Document download delays, bootstrap failures and occupied-worker consolidation constraints.
- [x] Document teardown before Platform removal and recovery from interrupted runs.

Exit criterion met by live validation: the current [tenant autoscaling example](examples/autoscaling/README.md) demonstrates one to two Ready workers, automatic consolidation back to one and managed VM cleanup. The [validation record](docs/autoscaling-validation.md) documents the observed environment, results and earlier shared-capacity validation.

## Phase 5 — Platform screenshots and project showcase

The current gallery covers **tenant A on 2026-11-07**, including intermediate provisioning states, VM inventory, cleanup and a provider-removal recording. The [tenant autoscaling example](examples/autoscaling/README.md) follows the same tenant through setup, scale-up, scale-down and teardown.

- [x] Replace the screenshot callouts with reviewed images, descriptions and recording links across the README, installation guide and autoscaling walkthrough.
- [x] Show the Lima provider Available with zero and one claimed worker, including its node type.
- [x] Capture tenant A creation, Running state, graph, Ready workers, nginx Deployments and Pod placement.
- [x] Capture tenant A scale-up from one Ready replica and worker to two, including Pending and joining states.
- [x] Capture the template catalog and explain worker sizing, tenant limits and shared provider capacity.
- [x] Show two-worker VM inventory after scale-up and one-worker inventory after scale-down.
- [x] Capture tenant termination, its absence from the Default project and an empty Lima inventory.
- [x] Add the original provider-removal recording, an MP4 playback copy, a linked preview and an extracted final frame.
- [x] Catalog the supplied assets, record dates and versions, add captions and review the captures for credentials or registration data.
- [ ] Capture current template configuration with the canonical type selector visible.
- [ ] Add dedicated Platform NodeClaim and helper-status captures correlating claims, ownership records and VMs.
- [ ] Add a consistent tenant scale-down sequence with matched before/after worker and VM identities.

Exit criterion: readers can visually follow provider setup, tenant provisioning, worker readiness, workload placement, automatic VM removal and teardown. The gallery is integrated; the remaining detailed configuration and lifecycle views above complete the showcase.

## Phase 6 — Linux host support

Linux is supported on Ubuntu 24.04 x86_64 with Lima/QEMU/KVM, alongside the macOS Apple Silicon/VZ profile. Other Linux distributions, architectures and unlisted version combinations require separate validation.

**Supported Linux profile:** Ubuntu 24.04.5 x86_64, kernel `6.8.0-151-generic`, Lima 2.3.0, QEMU 11.1.3 with KVM, K3s `v1.37.2+k3s1` and vCluster Platform 5.0.0. Linux helper startup after host reboot and helper/worker persistence across all-sessions logout with systemd lingering are verified. Managed Lima worker VMs do not automatically start after host reboot; this remains a separate documented limitation. Other Linux version combinations remain unvalidated. See the [Linux autoscaling validation record](docs/autoscaling-validation.md#linux-ubuntuqemu-end-to-end-acceptance), [Linux persistence record](docs/autoscaling-validation.md#linux-systemd-persistence-across-logoutreboot--partially-validated), and [MacBook validation records](docs/autoscaling-validation.md#macbook-vz-regression-after-cross-platform-changes).

- [x] Define an initial reference environment: an explicitly versioned Ubuntu LTS host on x86_64. Record kernel, Lima and QEMU versions; add other distributions or Linux ARM64 only after separate validation.
- [x] Detect the host OS and CPU architecture, then select or configure an appropriate VM driver and guest architecture. Preserve the existing macOS VZ workflow.
- [x] Support Linux QEMU workers with documented KVM prerequisites, executable discovery and permissions. Fail clearly when required virtualization capabilities are unavailable.
- [x] Select matching guest images and align bootstrap inputs with NodeProvider architecture properties instead of hardcoding `aarch64` and `kubernetes.io/arch: arm64`.
- [x] Add Linux helper lifecycle commands backed by a systemd user service, with a documented foreground mode. Retain launchd support on macOS and preserve active Lima VMs and private state across helper restarts. A live worker stayed Running and its tenant node stayed Ready through a systemd helper restart after setting `KillMode=process`.
- [x] Make Platform-to-helper connectivity work with Linux container networking without assuming Docker Desktop's `host.docker.internal`. Endpoint auto-discovery from the Kubernetes node `InternalIP` is implemented with `--api-url` as an override; authenticated TLS passed from the actual Platform Pod, and a real tenant worker registered and joined successfully.
- [x] Validate Lima VM-to-VM networking and tenant worker VPN connectivity with multiple workers on Linux. Two tenant Pods on separate Lima workers communicated successfully over HTTP.
- [x] Preserve the same tenant-pool, NodeProvider and helper capacity controls, ownership checks, retries and managed deletion contract across Linux tenants. Two tenants shared a two-worker ceiling; tenant-scoped deletion released a slot for a third tenant. macOS multi-tenant behavior is now validated for tenant-scoped deletion and capacity reuse; see the [MacBook multi-tenant validation record](docs/autoscaling-validation.md#macbook-multi-tenant-shared-capacity-regression).
- [x] Add host-profile and service-manager regression tests, configure an Ubuntu/macOS offline CI job, and add an opt-in Linux QEMU/KVM worker acceptance script. The real worker script passed on the Ubuntu reference VM.
- [x] Run the offline regression suite on macOS CI. GitHub Actions run 24 passed the `macos-latest` job for commit `ee022f6`.
- [x] Re-run fresh MacBook VZ/ARM64 prepare, authenticated Platform check, provider deployment, Ready tenant worker, one-to-two nginx scale-up, automatic empty-worker consolidation after scaling back to one and Platform-managed tenant teardown after shared-code changes. The focused run removed the retired worker's Node, claim, ownership record and VM while the remaining workload stayed Ready; tenant teardown removed the final worker. See the [MacBook validation record](docs/autoscaling-validation.md#macbook-vz-regression-after-cross-platform-changes).
- [x] Validate macOS tenant-scoped deletion at the two-worker shared limit: two tenants reached Ready, deleting one preserved the other, a third tenant reused the freed slot and all tenants/workers were cleaned up through Platform. See the [MacBook multi-tenant validation record](docs/autoscaling-validation.md#macbook-multi-tenant-shared-capacity-regression).
- [x] Verify a third Mac tenant cannot exceed the two-worker shared cap while two tenants are Ready, then confirm it can use a slot after one tenant is deleted through Platform. The third tenant stayed without a Ready worker and no third claim/VM appeared; after tenant deletion it received a Ready worker. See the [full-capacity acceptance record](docs/autoscaling-validation.md#macbook-multi-tenant-shared-capacity-regression).
- [x] Verify systemd user-service behavior after all sessions log out with lingering enabled. The isolated test helper and its Ready worker stayed available after reconnect without manual starts. Host-reboot worker VM auto-start remains a separate limitation and is not implied by this check. See the [Linux persistence record](docs/autoscaling-validation.md#linux-systemd-persistence-across-logoutreboot--partially-validated).
- [x] Repeat the tenant autoscaling example on the reference Linux host: fresh setup, Ready workers, nginx placement, dynamic scale-up, empty-worker scale-down and actual VM deletion during teardown. See the [Linux autoscaling validation record](docs/autoscaling-validation.md#linux-ubuntuqemu-end-to-end-acceptance).
- [x] Include Linux service definitions, configuration, examples and tests in this repository. Document Linux prerequisites, installation, troubleshooting and cleanup without requiring files or custom resources from another project.
- [x] Publish the tested compatibility matrix for the supported macOS and Ubuntu Linux profiles; list unvalidated combinations and the separate Linux worker VM auto-start limitation. See the [compatibility matrix](docs/compatibility.md).

Exit criterion: developers can install the provider on the documented macOS and Ubuntu Linux profiles, reproduce the tenant autoscaling example and confirm managed VM cleanup. The compatibility record states exact tested profiles, unvalidated combinations and operational limitations.

## Phase 7 — Experimental release

- [ ] Simplify installation without hiding prerequisites or operational limits. The initial distribution target is verified, versioned macOS Apple Silicon and Ubuntu Linux x86_64 archives plus a no-root user installer; a self-contained binary is optional only if it materially simplifies this flow.
  - [x] Define and test archive contents, platform labels, version metadata and SHA-256 checksums. Exclude Git history, development tests, caches and all private/generated state. The local candidate builder and tests are described in [docs/release-packaging.md](docs/release-packaging.md); publication remains gated on release notes, CI, signed provenance and approval safeguards.
  - [x] Provide a checksum-verifying installer that extracts into a versioned per-user directory and installs a stable command/launcher; do not require cloning the repository or root privileges. Unit tests cover checksum validation, safe extraction, launcher operation and state preservation; live upgrade/rollback is recorded for both supported profiles below.
  - [x] Support a stable private state directory independent of replaceable release files via `VCLUSTER_LIMA_STATE_DIR` or `--state-dir`. Existing source-checkout behavior continues to default to `.local/`. See the [installation guide](docs/installation.md#private-state-directory-and-future-archive-installs).
  - [x] Keep helper configuration, credentials, certificates, logs and ownership records outside versioned install directories with restrictive permissions. The stable launcher preserves the state path/installation identity, and `upgrade` retargets the launchd/systemd service to the selected release. Offline service tests and live upgrade/rollback validation on both reference profiles are recorded below.
  - [x] Add prerequisite preflight and installation instructions that clearly state Platform and cluster access, Lima and virtualization requirements, tested OS profiles, security hardening, Linux worker VM reboot limitation and managed teardown steps. `check-prerequisites` covers local tool/host/cluster checks; authenticated Platform access and live networking remain explicit later steps.
  - [x] Test local no-root archive installation, stable launcher, version switch, rollback and external state/ownership preservation using a temporary Ubuntu-host harness with no repository checkout at runtime. See [release packaging validation](docs/release-packaging.md).
  - [x] Validate live upgrade and rollback on both supported profiles with a managed worker Ready, confirming service migration, unchanged credentials/ownership and worker continuity. Ubuntu QEMU/KVM passed on 2026-12-08 and macOS Apple Silicon/VZ passed on 2026-12-10. Publish tagged assets only after the remaining release gates pass. See [release packaging validation](docs/release-packaging.md).
    - [x] Ubuntu 24.04 x86_64/QEMU/KVM: install two checksum-verified candidates without root, prepare an isolated provider and disposable tenant, confirm its worker is Ready, upgrade and roll back through the installed command, verify the helper service and authenticated Platform check, compare credential/ownership fingerprints, confirm the same VM and tenant node remain Ready, then delete the test tenant/provider through Platform. Recorded in [release packaging validation](docs/release-packaging.md).
    - [x] macOS Apple Silicon/VZ: repeated the isolated install and disposable-tenant procedure on macOS 15.8.3 with Lima 2.1.0, VZ, K3s `v1.33.6+k3s1` and Platform 5.0.0. Upgraded from checksum-verified rc.12 to rc.14, then rolled back to rc.12. At both stages launchd was loaded once and pointed at the selected version; authenticated helper/Platform connectivity passed; the same Available claim, Ready tenant node, ownership record and Running VM remained; API-token and ownership fingerprints were unchanged. Removed the test tenant/provider through Platform and verified cleanup without touching unrelated resources. The initial attempt exposed an overlong custom `LIMA_HOME`; preparation now rejects that macOS path. See [release packaging validation](docs/release-packaging.md).

Optional follow-up: consider a Homebrew tap after the archive install path is validated. A self-contained binary is not a release blocker unless it demonstrably reduces setup burden without obscuring prerequisites.
- [x] Publish a tested compatibility matrix and remaining limitations. See the [compatibility matrix](docs/compatibility.md).
- [x] Improve provisioning progress and actionable failure diagnostics without changing the synchronous Platform/OpenTofu API contract. Offline tests and live macOS VZ acceptance passed; see the [provisioning progress validation record](docs/autoscaling-validation.md#provisioning-progress-and-recoverable-failure-validation).
  - [x] Persist safe helper-side lifecycle phases and failure codes, keep them out of HTTP responses, and show phase, elapsed time, Lima state and next action in `setup.sh status --watch`. Offline regression tests cover phase transitions, legacy records, retry behavior and secret redaction.
  - [x] Document phase interpretation, failure follow-up and the distinction between helper bootstrap completion, Platform NodeClaim state and tenant Node readiness.
  - [x] Observe a disposable supported-profile worker provisioning live; confirm the reported phases line up with the VM, NodeClaim and tenant Node readiness, and verify one recoverable failure produces useful guidance without leaking guest data. macOS Apple Silicon/VZ validation is recorded in [autoscaling validation](docs/autoscaling-validation.md#provisioning-progress-and-recoverable-failure-validation).
- [x] Verify interrupted bootstrap, missing/stopped-VM recovery, helper restarts and ownership preservation. Offline regressions and the real Linux QEMU/KVM recovery acceptance are mapped in the [validation record](docs/autoscaling-validation.md#phase-7-recovery-acceptance-mapping). This does not claim automatic background reconciliation or worker recovery after host reboot.
- [x] Review the helper's authentication and handling of registration credentials. The scoped pre-release review records the data flow, controls, deployment boundaries and rotation limitations in [docs/security-review.md](docs/security-review.md); it is not a penetration test or third-party audit.
- [ ] Establish release notes, versioning and a tagged experimental `v0.1.0` release.
  - [x] Add `CHANGELOG.md` and a tag-triggered release workflow. The `vX.Y.Z` tag is the canonical version; the workflow reuses lint, test and security checks, validates the tag/source and four-asset bundle, creates signed provenance, and publishes only through the approval-protected `release` Environment. Local tests and build/asset smoke checks pass; no tag or release has been created.
  - [ ] Complete and record the documentation-only read-through of installation prerequisites, network/security guidance, experimental support scope and cleanup instructions in [release packaging](docs/release-packaging.md). Developer comprehension/usability testing has not been performed; firewall, Kubernetes Secret/RBAC and Platform/OpenTofu state protections remain administrator-owned and unverified by this project.
  - [ ] Configure the GitHub `v*` tag ruleset and pre-create the `release` Environment with required reviewers, self-review prevention, a `v*` deployment policy and bypass restricted where available. After verifying the settings, set repository Actions variable `RELEASE_ENVIRONMENT_READY=true`; after recording the read-through, set `RELEASE_DOCUMENTATION_REVIEWED=true`. These variables are manual acknowledgements, not automated verification of GitHub settings.
  - [ ] After the preceding gates are ready and the reviewed release commit is on the default branch, create and push `v0.1.0`. Wait for all workflow gates, approve the protected publish job, then verify the two platform archives, installer and `SHA256SUMS`; validate checksums and signed provenance for all four assets before checking this release goal complete.
- [ ] Publish a short demo and portfolio page linking to installation and source.

Exit criterion: a tagged release has reproducible installation and cleanup instructions, release checks and an explicit experimental support scope.

## Later candidates

Multiple worker shapes per provider, resource-aware host budgeting, multiple hosts and alternative Lima management backends can be discussed after the first workflow is reproducible. They are not part of the initial release commitment.

Optional follow-up: add configurable Linux managed-worker auto-start or reconciliation after host reboot. The current supported profile starts the helper with systemd lingering but does not automatically start worker VMs; see the [documented limitation](docs/installation.md#linux-worker-vm-startup-after-host-reboot).

A phase may need multiple commits or pull requests. Keep unrelated changes separate rather than treating the suggested commit titles as a requirement to bundle everything.
