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

Make the same NodeProvider lifecycle available to developers using Linux hosts. Lima already supports [Linux installation](https://lima-vm.io/docs/installation/) and uses [QEMU as its default Linux driver](https://lima-vm.io/docs/config/vmtype/qemu/). The existing macOS workflow uses VZ, ARM64 workers and launchd service management; cross-platform implementation is in progress.

**Implementation update (2026-11-29):** the reference environment is Ubuntu 24.04.5 x86_64, kernel `6.8.0-151-generic`, Lima 2.3.0, QEMU 11.1.3, K3s `v1.37.2+k3s1` and vCluster Platform 5.0.0. (The first Lima smoke test used kernel `6.8.0-136-generic`.) The helper supports macOS Apple Silicon/VZ/ARM64 and Linux x86_64/QEMU/amd64 profiles, including Linux KVM preflight, architecture-aware manifests, and an ownership-safe systemd user service. Linux preparation auto-discovers the unique routable IPv4 Kubernetes node `InternalIP`; `--api-url` remains an override and dual-stack selection is tested. A full prepare without `--api-url` generated the correct endpoint and TLS SAN. The actual Platform Pod passed authenticated `./setup.sh check`, and the Linux NodeProvider deployed Available. Live tenant `linux-smoke` validation created a Ready x86_64 worker, scaled nginx from one to two workers, confirmed HTTP connectivity between Pods on different workers, scaled down and observed Karpenter delete the empty worker's Platform claim, ownership record and Lima VM. Restarting the systemd helper with `KillMode=process` preserved the remaining live VM, ownership, Available claim and Ready tenant node. Deleting the tenant through Platform removed the final claim, ownership record and VM. A separate cross-tenant check placed one Ready worker in each of two tenants at the shared limit, deleted one tenant/VM without disturbing the other, then reused the freed slot in a third tenant; all test tenants and VMs were removed. Full evidence is in the [Linux autoscaling validation record](docs/autoscaling-validation.md#linux-ubuntuqemu-end-to-end-acceptance). The offline regression suite also passed on `macos-latest` in GitHub Actions run 24 for commit `ee022f6`. Fresh MacBook regression on 2026-11-29 (Platform 5.0.0, Lima 2.1.0, Apple Silicon/VZ) passed prepare/start/check/deploy, ARM64 worker readiness and two-worker nginx scale-up. The first run did not observe consolidation before tenant deletion; a focused follow-up confirmed Karpenter marked the empty worker `Consolidatable=True`, emitted `DisruptionTerminating` with reason `Empty`, and removed its Node, Platform claim, ownership record and Lima VM while the remaining nginx replica stayed Ready. Platform-managed tenant teardown removed the final worker. A separate MacBook multi-tenant regression reached the two-worker shared limit, deleted one tenant without disturbing the other, reused the freed slot in a third tenant and cleaned up all tenants/workers through Platform. Linux service persistence across logout/reboot and other compatibility combinations remain unvalidated; Phase 6 is still experimental. See the [MacBook validation record](docs/autoscaling-validation.md#macbook-vz-regression-after-cross-platform-changes) and [multi-tenant validation](docs/autoscaling-validation.md#macbook-multi-tenant-shared-capacity-regression).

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
- [ ] Validate Linux systemd user-service persistence across logout/reboot before publishing the compatibility matrix.
- [x] Repeat the tenant autoscaling example on the reference Linux host: fresh setup, Ready workers, nginx placement, dynamic scale-up, empty-worker scale-down and actual VM deletion during teardown. See the [Linux autoscaling validation record](docs/autoscaling-validation.md#linux-ubuntuqemu-end-to-end-acceptance).
- [x] Include Linux service definitions, configuration, examples and tests in this repository. Document Linux prerequisites, installation, troubleshooting and cleanup without requiring files or custom resources from another project.
- [ ] Publish the tested compatibility matrix and explicitly label the Linux profile experimental until macOS regressions, Linux service persistence after logout/reboot and other compatibility combinations are validated.

Exit criterion: a developer on the documented Linux reference host can install this repository's provider, reproduce the tenant autoscaling example and confirm managed VM cleanup. Linux helper restarts preserve ownership, macOS regression checks pass and the compatibility record distinguishes real VM validation from offline tests. Linux support remains planned until these checks pass.

## Phase 7 — Experimental release

- [ ] Publish a tested compatibility matrix and remaining limitations.
- [ ] Improve provisioning progress and actionable failure diagnostics.
- [ ] Verify interrupted bootstrap, missing-VM recovery, helper restarts and ownership preservation.
- [ ] Review the helper's authentication and handling of registration credentials.
- [ ] Establish release notes, versioning and a tagged experimental `v0.1.0` release.
- [ ] Publish a short demo and portfolio page linking to installation and source.

Exit criterion: a tagged release has reproducible installation and cleanup instructions, release checks and an explicit experimental support scope.

## Later candidates

Multiple worker shapes per provider, resource-aware host budgeting, multiple hosts and alternative Lima management backends can be discussed after the first workflow is reproducible. They are not part of the initial release commitment.

A phase may need multiple commits or pull requests. Keep unrelated changes separate rather than treating the suggested commit titles as a requirement to bundle everything.
