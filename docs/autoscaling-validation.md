# Autoscaling validation record

This record accompanies the [tenant autoscaling example](../examples/autoscaling/README.md). It documents workload-driven scale-up and occupied-worker consolidation for `lima-demo-a`, along with later macOS and Linux acceptance runs. See the [compatibility matrix](compatibility.md) for the tested profiles and support boundaries; this record retains detailed observations and validation scope.

## Occupied-worker consolidation

**Test date:** 2026-11-07. **Result: passed.**

| Component | Tested configuration |
| --- | --- |
| Host | macOS ARM64, Lima 2.1.0 |
| vCluster Platform | 4.12.4 |
| Tenant chart / Kubernetes | 0.37.4 / v1.36.5 |
| Tenant / project | `lima-demo-a` / `default` |
| Provider / pool | `lima-local` / `lima-workers-dynamic` |
| Worker profile | 1 CPU / 2Gi RAM / 30Gi disk |
| Shared / tenant caps | Four / two workers |
| Canonical type | `lima-local.lima-local-1cpu-2gi` |

The test used newly provisioned workers with matching provider-qualified type labels.

### Test sequence

1. Confirmed one Ready nginx replica and one fresh Ready worker.
2. Scaled the Deployment to two replicas. A second fresh Lima VM joined and both workers had matching canonical type labels.
3. Used temporary [Pod deletion-cost annotations](https://kubernetes.io/docs/concepts/workloads/controllers/replicaset/#pod-deletion-cost) to control placement during scale-down: reducing to one replica removed nginx from the original worker and kept nginx on the newer worker. The original worker still hosted CoreDNS, konnectivity-agent and local-path-provisioner, so both workers contained non-DaemonSet Pods.
4. Observed Karpenter evict nginx from the newer worker and reschedule it on the retained worker. It then removed the retired Node, Platform NodeClaim, ownership record and actual Lima VM automatically.
5. Verified nginx and the system Deployments were Ready. Removed the temporary deletion-cost annotation if it remained on a surviving test Pod.

| Stage | Observed at | Ready nginx replicas | Ready workers | Platform claims | Ownership records | Managed VMs |
| --- | --- | --- | --- | --- | --- | --- |
| Baseline | 0.9s | 1 | 1 | 1 | 1 | 1 |
| Scaled up | 121.0s | 2 | 2 | 2 | 2 | 2 |
| Occupied-worker scale-down | 185.1s | 1 | 1 | 1 | 1 | 1 |

Times are relative to the start of this test and were sampled roughly every eight seconds. They do not establish a removal deadline.

| Worker VM | Platform claim | Result |
| --- | --- | --- |
| `vclima-7f27993df686f53eda15f796` | `lima-demo-a-9d445` | Retained; nginx was rescheduled here. |
| `vclima-db19125756e6ca3e1d5c52d3` | `lima-demo-a-wh2xc` | Removed automatically; exact VM name absent from Lima inventory. |

**Validation scope:** One tenant in the observed environment. The desired replica count went from one to two to one; no zero-replica fallback, manual Node/NodeClaim deletion or manual VM deletion was used during this test. This extends the earlier empty-worker evidence without claiming that every scheduling or disruption constraint permits consolidation. The final state contained one Ready worker and one Ready nginx replica.

### Inventory after scale-down

![Lima inventory with one Running VM after scale-down](images/screenshots/limactl-list-shows-one-vm-running-for-tenant-a-after-scale-down.png)

*After scale-down, one Lima worker VM remains Running with 1 CPU, 2GiB RAM and a 30GiB virtual disk.*

The retained VM matches the test results above.

## MacBook VZ regression after cross-platform changes

**Test date:** 2026-11-29. **Result: passed for fresh setup, worker creation/readiness, scale-up, automatic scale-down consolidation and Platform-managed tenant cleanup.** The first run did not observe consolidation before tenant teardown; a focused follow-up left the scaled-down tenant running and confirmed Karpenter removed the empty worker.

| Component | Tested configuration |
| --- | --- |
| Host / Lima | macOS Apple Silicon ARM64 / Lima 2.1.0 with VZ |
| Host Kubernetes | k3d with K3s `v1.33.6+k3s1`; three Ready nodes |
| vCluster Platform / CLI | Platform 5.0.0 / CLI 0.37.4 |
| Tenant chart / Kubernetes | 0.37.4 / v1.36.5 |
| Tenants / project / connected cluster | `lima-mac-smoke`, then `lima-mac-consolidation` / `default` / `loft-cluster` |
| Worker profile | Ubuntu 22.04.5 ARM64, 1 CPU / 2Gi RAM / 30Gi disk |
| Shared / tenant caps | Two / two workers |
| Helper endpoint | Docker Desktop host endpoint on port 18444; port 18443 was occupied by an unrelated local process |

### Initial regression and focused follow-up

1. Confirmed the Apple Silicon host and existing Lima VZ support. The newly installed hosted Platform endpoint loaded in the browser, the host cluster was Ready and Platform reported the connected `loft-cluster`.
2. Prepared a fresh provider with two shared slots and a two-worker tenant pool. Started the helper, passed authenticated TLS connectivity from the actual Platform deployment and deployed the NodeProvider and template. The provider was Available with no claims.
3. Created `lima-mac-smoke` through Platform. Its first ARM64 worker reached Kubernetes `Ready`; the one-replica nginx Deployment became Ready on that worker.
4. Scaled nginx to two replicas. A second ARM64 VZ VM joined, both workers reached `Ready` and the two Ready Pods ran on distinct workers. Platform reported two Available NodeClaims and the helper recorded both bootstraps complete.
5. In this initial run, scaled nginx back to one Ready replica. Both workers were still present at the time of inspection, so the tenant was deleted through Platform without claiming scale-down success. Platform removed both claims, both ownership records and both VMs.
6. Created a fresh tenant, `lima-mac-consolidation`, and repeated the one-to-two scale-up. Both nginx replicas became Ready on separate workers. Scaled back to one; the surviving replica remained Ready on `vclima-506c3cadf2a44474ed66d294`. The other worker, `vclima-ee847437bd2834154049341d`, had only DaemonSet Pods. Its Karpenter NodeClaim became `Consolidatable=True`; Karpenter then emitted `DisruptionTerminating` with reason `Empty` and initiated deletion. No Node, NodeClaim or VM was manually deleted.
7. Confirmed the empty worker's tenant Node, Karpenter NodeClaim `lima-workers-dynamic-lqjc9`, Platform NodeClaim `lima-mac-consolidation-dcts6`, helper ownership record and exact Lima VM were removed while nginx stayed Ready on the retained worker. Deleted the focused tenant through Platform; its remaining claim, record and VM were also removed. The provider stayed Available with zero claims and a two-worker capacity setting.

| Focused follow-up stage | Ready nginx replicas | Ready workers | Platform claims | Ownership records | Managed VMs |
| --- | --- | --- | --- | --- | --- |
| Baseline | 1 | 1 | 1 | 1 | 1 |
| Scaled up | 2 | 2 | 2 | 2 | 2 |
| Automatic empty-worker consolidation | 1 | 1 | 1 | 1 | 1 |
| Tenant deleted through Platform | — | 0 | 0 | 0 | 0 |

| Focused worker VM | Platform claim | Karpenter NodeClaim | Result |
| --- | --- | --- | --- |
| `vclima-506c3cadf2a44474ed66d294` | `lima-mac-consolidation-6vqrn` | Retained | nginx remained Ready here. |
| `vclima-ee847437bd2834154049341d` | `lima-mac-consolidation-dcts6` | `lima-workers-dynamic-lqjc9` | Removed automatically after Karpenter marked the empty worker consolidatable. |

**Scope and remaining checks:** This confirms the post-change macOS VZ create/bootstrap/readiness path, two-worker scale-up, automatic empty-worker consolidation after scale-down, authenticated Platform connectivity and managed deletion of tenant claims and VMs. macOS multi-tenant behavior is separately validated below. The supported Linux profile is Ubuntu 24.04 x86_64 with Lima/QEMU/KVM; all-session logout and other Linux combinations remain unvalidated. Worker VM auto-start after a host reboot is a separate documented limitation.

### MacBook multi-tenant shared-capacity regression

**Test date:** 2026-11-29. **Result: passed for the configured two-worker shared limit, tenant-scoped deletion and capacity reuse.**

Created `lima-mac-multi-a` and `lima-mac-multi-b` through Platform. Each received one Ready ARM64 VZ worker, filling the shared provider and helper cap of two. Deleted tenant A through Platform: its tenant, Platform NodeClaim, helper ownership record and exact VM disappeared, while tenant B and its worker stayed Ready with their claim, record and VM intact. Created `lima-mac-multi-c`; it received a Ready worker in the freed slot while tenant B remained Ready, returning the shared inventory to exactly two. Deleted tenants B and C through Platform and confirmed no test tenants, claims, ownership records or Lima VMs remained. The provider stayed Available.

This verifies macOS tenant isolation for managed deletion and reuse of shared capacity. It does not test that an additional tenant is denied while both slots are occupied, nor larger concurrent workloads or multi-tenant autoscaling/consolidation interactions.

**Follow-up acceptance still needed:** with tenants A and B each holding one Ready worker at the shared cap of two, create tenant C. Verify the shared inventory never exceeds two and C does not receive a Ready worker while both slots are occupied. Record the Platform claim/tenant conditions and non-secret events that explain the capacity rejection or pending request. Delete A through Platform; verify B stays Ready and C can then receive a Ready worker in the released slot. Finally delete B and C through Platform and confirm no claims, ownership records or VMs remain. Do not manually delete a claim or VM during this check.

**Test date:** 2026-11-29. **Result: passed for the configured two-worker cap.** Tenants `lima-mac-cap-a` and `lima-mac-cap-b` each reached one Ready worker, producing exactly two Available Platform claims, two helper ownership records and two Running VZ VMs. Created `lima-mac-cap-c` while both slots were occupied. It received no tenant worker, no third Platform claim and no third helper VM; its system Pods stayed Pending. Karpenter reported `NoCompatibleInstanceTypes` while the pool's two workers consumed the supported type capacity. Deleted tenant A through Platform; its claim and VM disappeared, tenant B remained Ready, and tenant C then received a Pending claim followed by a Ready ARM64 worker. The inventory returned to exactly two. Deleted tenants B and C through Platform; the provider remained Available with no claims, ownership records, tenants or Lima instances.

This verifies the configured two-slot ceiling, observable scale-out blocking at capacity and capacity reuse after managed deletion. It is not a test of arbitrary request patterns, multiple worker shapes or larger shared limits.

## Linux Ubuntu/QEMU end-to-end acceptance

**Test date:** 2026-11-29. **Result: passed for the supported Ubuntu 24.04 x86_64/QEMU/KVM profile and tested single-tenant lifecycle.** Other Linux distributions, architectures and unlisted version combinations are outside this result.

| Component | Tested configuration |
| --- | --- |
| Ubuntu host | Ubuntu 24.04.5 x86_64, kernel `6.8.0-151-generic`, 4 vCPU, 12 GiB RAM, 100 GiB virtual disk (99 GiB root filesystem) |
| Lima / QEMU | Lima 2.3.0 / QEMU 11.1.3, QEMU with KVM acceleration |
| Host Kubernetes / Platform | K3s `v1.37.2+k3s1`, vCluster Platform 5.0.0 Free tier, Helm 3.22.1 |
| vCluster CLI / tenant chart | CLI 0.38.0 / chart 0.37.4, tenant Kubernetes v1.36.5 |
| Worker guest | Ubuntu 22.04.5 x86_64, kernel `5.15.0-198-generic`, containerd 2.2.3 |
| Context / project / cluster | `default` / `default` / `loft-cluster` |
| Provider / type / tenant | `lima-local` / `lima-local-1cpu-2gi` / `linux-smoke` |
| Tenant/provider/helper limits | Two / two / two workers |

Linux `prepare` used the current kubectl context and discovered the unique IPv4 node `InternalIP` (`192.168.178.121`) without `--api-url`. The generated certificate covered that address. The actual Platform Pod passed `./setup.sh check` for authenticated HTTPS to the helper. The NodeProvider deployed as Available before the tenant was created.

### Test sequence and outcome

1. Created tenant `linux-smoke` through Platform. Its first system Pods remained Pending until Auto Nodes created Platform NodeClaim `linux-smoke-x659d` and the helper created VM `vclima-a79cd9fa394600804e23cace`. The worker joined and reached Kubernetes Ready; tenant system Pods became Ready.
2. Applied the one-replica `lima-scale-test` nginx workload (600m CPU request). It became Ready on the first worker.
3. Scaled the Deployment to two replicas. A second worker, VM `vclima-84712258a4369df1067543df`, was created; both replicas became Ready on different nodes. An HTTP request from the first Pod to the second Pod's IP returned the nginx welcome page, validating cross-worker Pod networking over the tenant network.
4. Scaled back to one replica. Karpenter marked the now-empty second worker for consolidation. Platform deleted its NodeClaim, the helper removed its ownership record, and Lima deleted the exact second VM. The first worker and nginx replica remained Ready.
5. Restarted the systemd helper while the remaining worker was live. After setting the generated unit to `KillMode=process`, the QEMU VM stayed Running, its Platform NodeClaim stayed Available, the helper retained its ownership record, and the tenant node remained Ready.
6. Deleted `linux-smoke` through the Platform CLI. Platform removed the final NodeClaim; the helper removed the final ownership record and Lima VM. `limactl list` reported no remaining instances, while the provider and helper stayed available.

**Scope and remaining checks:** This section validates a fresh local Linux Platform deployment, one/two-worker scale-up, cross-worker networking, empty-worker scale-down, helper restart recovery and tenant teardown. Cross-tenant shared-capacity behavior is covered in the following section. The all-session logout check is documented below; other Ubuntu/K3s/Lima/QEMU combinations remain unvalidated. Worker VM auto-start after a host reboot is documented separately. The temporary tenant and both worker VMs were fully removed after this test.

## Linux cross-tenant shared-capacity check

**Test date:** 2026-11-29. **Result: passed for the configured two-worker shared limit.**

The provider and helper both had a shared cap of two; each tenant pool also allowed two workers. Created `linux-shared-a` and `linux-shared-b` in the Default project. Each received one Ready worker, producing exactly two Available Platform NodeClaims, two helper ownership records and two Running QEMU VMs. Deleted `linux-shared-a` through Platform: its claim, record and exact VM disappeared while `linux-shared-b` remained Ready and owned its worker. Created `linux-shared-c` afterward; it used the released capacity slot and also received a Ready worker, again bringing the shared inventory to exactly two. Deleted both remaining tenants through Platform and confirmed no claims, ownership records or Lima instances remained.

This verifies the shared-capacity and cleanup/reuse contract across separate tenants on the tested Linux profile. It does not exercise a third concurrent tenant being denied while both slots are occupied. The reboot check below verified helper auto-start; this setup had no per-worker Lima autostart or recovery policy, so the worker remained stopped. Other compatibility combinations remain open.

## Linux systemd persistence across logout/reboot — partially validated

The generated systemd unit is a **user** service. Starting at boot or after the last logout depends on systemd lingering for that account. A Linux host is required; macOS LaunchAgent checks are not a substitute. The helper-only restart test documented above is separate from both logout and host-reboot acceptance.

**Reboot result (2026-11-29, Ubuntu reference host): helper persistence passed; the strict no-intervention worker-continuity criterion was not met.** With `Linger=yes` and the user unit enabled, the host booted at 19:46:14 UTC and systemd started the helper at 19:46:19 without an interactive `./setup.sh start`. Before manually starting Lima or otherwise repairing the worker, `./setup.sh check` passed local health plus authenticated Platform-to-helper TLS. `./setup.sh status` showed the existing ownership record and NodeClaim; the tenant NodeClaim still reported Available. However, `limactl list` reported the same worker VM Stopped. The tenant node's lease stopped renewing (last observed 19:45:48 UTC) and its Ready condition transitioned to Unknown at 19:48:00 UTC. The ownership record remained present. No post-reboot worker recovery was attempted, and the tenant/record were retained for follow-up.

**All-sessions logout result (2026-12-08, Ubuntu reference host): helper persistence and worker continuity passed.** After the test account's sessions were logged out and the user reconnected, with no intervening `./setup.sh start` or manual Lima start, `Linger=yes` remained set and the isolated test systemd user unit was enabled and active. `./setup.sh check` passed local health and authenticated Platform-to-helper TLS. The test tenant's Platform NodeClaim `linux-logout-check-20261208-tsxs9` remained Available, helper ownership still mapped it to `vclima-1c2416fe383b08258db266db` with bootstrap complete, and that same Lima VM remained Running. The tenant node was Ready and all five tenant system Pods were Ready. The host's pre-existing stopped VM `vclima-584eb22be608ff19070d61ba` was unrelated to this test tenant and remained stopped. This confirms service-manager and worker continuity across logout on this Ubuntu reference host; it does not change the separate host-reboot worker auto-start limitation above.

**Interpretation and known limitation:** this was a reboot of the Ubuntu Lima host, not a reboot of the worker guest. The host reboot stopped the QEMU process; retaining the Lima instance and disk does not itself restart that process. Lima 2.3.0 provides `limactl autostart enable`; its CLI offers `login` and `boot` conditions, with `boot` documented as macOS-only. This provider does not register worker VMs with Lima autostart. Whether Linux `login` autostart combined with systemd lingering starts workers early enough remains untested. At the time of this reboot test, the helper did not distinguish a stopped-but-existing VM from a running one. The helper now detects non-Running instances on API reads and marks them not ready; recovery still requires a managed Platform retry and there is no independent background repair loop or host-boot auto-start policy. Therefore this observation is not evidence that an ordinary worker-guest reboot cannot recover. It exposes the unimplemented host-reboot policy if automatic worker recovery is a project requirement. An Available NodeClaim alone is not proof that its VM is running or its tenant node is Ready.

**Planned improvement:** choose and document Linux worker recovery semantics (resume the same VM or let Platform replace it); evaluate Lima's Linux autostart option against a provider-managed systemd/reconciliation approach; detect stopped-but-existing VMs; then test helper, VM, claim and tenant-node recovery through an actual host reboot with lingering enabled. Do not enable autostart implicitly until this policy and its resource/ownership behavior are validated.

The all-sessions logout check is complete for the tested Ubuntu reference host. Host-reboot worker continuity remains a separate limitation and is not implied by the logout result.

## Phase 7 recovery acceptance mapping

**Test date:** 2026-12-08. The opt-in `tests/acceptance_linux_lima.py --confirm-real-vm` run passed on the Ubuntu 24.04.5 x86_64 reference host with Lima 2.3.0, QEMU 11.1.3 and KVM. It used the script's isolated Lima home, created and deleted its real VM, and did not contact Platform or alter the pre-existing stopped VM.

| Recovery requirement | Existing or new evidence | Acceptance result |
| --- | --- | --- |
| Interrupted bootstrap and ownership preservation | `tests/acceptance_linux_lima.py` terminated the guest bootstrap process while it was running; the host helper operation failed, while the same incomplete ownership record and Running VM remained. `tests/test_commands.py` also covers failed bootstrap followed by helper restart and retry. | Passed; retry completed bootstrap on the same VM identity. |
| Missing-VM recovery | The real acceptance run deleted the test VM directly through isolated `limactl` while retaining the ownership record, then issued the managed retry. `tests/test_commands.py` covers the missing-VM read/update repair path. | Passed; helper recreated the same VM identity and completed bootstrap. |
| Stopped-VM recovery | The real acceptance run stopped the managed VM, confirmed a read exposed it as not ready, then retried. `tests/test_commands.py` verifies status detection and same-identity resume. | Passed; the same VM returned to Running and bootstrap completed. |
| Helper restart and ownership preservation | Live systemd helper restart with an active Linux worker is recorded in [Linux end-to-end acceptance](#linux-ubuntuqemu-end-to-end-acceptance); failed-bootstrap retry across a newly constructed helper is covered in `tests/test_commands.py`. | Passed; VM remained Running and the claim/record association was preserved. |

The live recovery script tests VM/helper lifecycle without Platform. Kubernetes Node readiness after these recovery operations is not claimed by this acceptance; the separate Platform logout and autoscaling records cover tenant Node readiness and managed claim behavior. The recovery checkbox is considered complete for these bounded criteria, not as evidence of automatic background reconciliation or worker VM recovery after host reboot.

Run this only on the documented Ubuntu reference host, during a maintenance window, with a way to regain host access after reboot. Keep Platform and its connected Kubernetes cluster reachable independently of the Linux host. Use a disposable tenant with one Ready worker and retain the same prepared `.local/` state throughout the test.

### Before logout

1. Confirm `loginctl show-user "$(id -un)" -p Linger` reports `Linger=yes`. If lingering is disabled, configure it through the host administrator's approved process before testing; do not silently change host login policy.
2. Read the generated unit name without printing the rest of private configuration: `unit=$(jq -r '.systemd_unit' .local/config.json)`.
3. Confirm `systemctl --user is-enabled "$unit"` and `systemctl --user is-active "$unit"` both succeed, then run `./setup.sh check` and `./setup.sh status`.
4. Record non-secret baselines: tenant Node is Ready; its Platform NodeClaim is Available; the helper ownership record maps that claim to a VM; and `limactl list` reports the VM Running. Do not capture private records, credential-bearing logs or kubeconfigs in shared evidence.

### Logout check

Log out of **all** sessions for the test account, then reconnect. Before running `./setup.sh start` or manually starting Lima, check the user unit is still enabled and active, run `./setup.sh check`, and compare tenant Node readiness, Platform claim, ownership record and Lima VM status with the baseline. This verifies unattended user-manager persistence rather than an interactive service start.

### Reboot check

Arrange an approved host reboot and regain access. Do not run `./setup.sh start`, `limactl start`, or otherwise repair the worker before collecting the first post-boot observations. Check lingering, unit enabled/active state, `./setup.sh check`, `./setup.sh status`, tenant Node readiness, claim, ownership record and Lima VM inventory.

Record helper auto-start and worker/tenant continuity as separate results. **Helper persistence passes** only if the enabled user unit starts without an interactive `start` and authenticated health/connectivity succeeds. **Worker continuity passes** only if the same managed VM is Running, its claim/ownership remain consistent and the tenant Node returns Ready without manual VM intervention. If the helper is active but the VM is Stopped or the Node remains NotReady, report that the strict continuity criterion was not met; this may indicate that no VM autostart/recovery policy is configured, rather than a failure of the worker guest's own reboot behavior. Do not claim end-to-end host-reboot persistence. Preserve state and use the normal Platform-managed recovery/teardown path afterward.

## Screenshot references

The [illustrated walkthrough](../examples/autoscaling/README.md) follows lima-demo-a through creation, provisioning, scale-up, scale-down and teardown. Its [capture metadata](../examples/autoscaling/README.md#screenshot-capture-metadata) lists the tested versions and worker configuration.

## Evidence and scope

The test checks application Ready replica counts, tenant Node readiness, Platform NodeClaims, helper ownership records and actual Lima VM inventory. Credential files, OpenTofu state, join payloads and guest logs are excluded from this public record.

The helper serializes provisioning operations. Timing from one run does not establish a provisioning guarantee. See [scale-down troubleshooting](troubleshooting.md#if-an-occupied-worker-remains) for type-label checks and disruption constraints.

## Provisioning progress and recoverable failure validation

**Test date:** 2026-12-10. **Result: passed for the macOS Apple Silicon/VZ reference profile.** Environment: macOS 15.8.3 arm64, Lima 2.1.0/VZ, host K3s `v1.33.6+k3s1`, vCluster Platform 5.0.0, CLI 0.37.4 and tenant chart 0.37.4. Used an isolated provider/template, one-worker capacity, short Lima home and disposable tenant `progress-20261210`; the helper was configured with a test-only Lima wrapper that failed exactly the first guest bootstrap invocation with exit code 42, then delegated all later calls to Lima. The injected message was synthetic and contained no credentials.

Watched `./setup.sh status --watch --interval 5` while Platform synchronously provisioned the first worker. The CLI showed `starting or resuming VM` with the VM transitioning to Running, `updating guest packages` while `apt-get` was active, `installing guest dependencies`, then `running guest bootstrap`. During these helper phases the Platform NodeClaim remained Pending and the tenant had no Ready Node. This confirmed that helper work was visible separately from Platform and Kubernetes state.

The first bootstrap attempt failed as intended. The helper ownership record showed a failed bootstrap phase and `guest_bootstrap_failed`, with a next action to inspect the guest bootstrap log privately and retry through Platform. The only helper error-log diagnostic was `Lima command failed: operation=shell exit_code=42`; the synthetic marker, request payload and guest bootstrap output did not appear in the status or helper error log. Platform retried the same claim and VM identity. The next attempt completed bootstrap; the NodeClaim then became Available and the tenant Node later became Ready. At the final check the same VM was Running, the ownership record had `phase=bootstrap_complete`, `ready=true` and no failure code. Removed the tenant and test provider through Platform/managed teardown; verified the temporary claim, VM, ownership record, LaunchAgent, provider, template and credential Secret were gone. Existing providers and VMs were not targeted.

This verifies the local status/watch and redacted failure guidance for one live macOS VZ worker, including a simulated recoverable guest-bootstrap failure. It does not expose intermediate progress in the Platform UI, change the synchronous `/nodes` API or establish a provisioning-time guarantee. The helper's `bootstrap_complete` phase is distinct from an Available Platform NodeClaim and a Ready tenant Node.

## Earlier shared-capacity validation

A separate live run on 2026-11-01 validated multiple tenants sharing one provider on macOS ARM64 with Lima 2.1.0, Platform 4.12.4 and tenant chart 0.37.1. Its aggregate managed worker count rose from two to four, returned to two through automatic empty-worker removal, then reached zero after tenant teardown. The matching Platform claims, helper ownership records and exact VM names were checked at each stage.

The original observations converged at 254s for baseline, 456s for scale-up, 563s for scale-down and 596s for tenant teardown, measured from the start of that run. They were sampled roughly every 20 seconds. Two manually managed VMs remained outside that lifecycle. These historical observations support shared-capacity behavior; the walkthrough uses the single tenant shown in the current screenshots.
