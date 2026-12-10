# Troubleshooting

Use this guide when installation, provisioning, scaling or cleanup does not behave as expected. For the normal workflow, follow the [installation guide](installation.md) or [tenant autoscaling example](../examples/autoscaling/README.md).

Run commands from the repository root. Examples use the default private directory `.local/`, host context `k3d-host-cluster` and the autoscaling example's tenant names. Substitute your configured values. With a custom private directory, pass the same global `--state-dir` option before each setup command. If you configured `lima_home`, use that inventory when running `limactl` directly.

## Scenario index

| Stage | Scenario |
| --- | --- |
| Preparation | [Cannot find the Platform hostname](#preparation-cannot-find-the-platform-hostname) |
| Helper | [Port already in use](#helper-startup-reports-a-port-conflict) |
| Helper | [Startup is delayed or times out](#helper-startup-is-delayed-or-times-out) |
| Helper | [Old worker sizing or capacity limits](#helper-uses-old-sizing-or-limits) |
| Connectivity | [Platform cannot reach the helper](#platform-cannot-reach-the-helper) |
| Deployment | [Existing provider, template or credential Secret](#resolve-existing-resource-conflicts) |
| Versions | [Platform reports a newer vCluster version](#platform-reports-a-new-vcluster-version) |
| Cleanup | [Inactive resources from an older installation](#remove-inactive-resources-from-an-older-setup) |
| Tenant creation | [Cannot find an allowed template](#tenant-creation-cannot-find-an-allowed-template) |
| Diagnostics | [Subprocess failure without detailed output](#a-subprocess-fails-without-detailed-output) |
| Provisioning | [First worker takes several minutes](#first-provisioning-takes-several-minutes) |
| Provisioning | [NodeClaim stays Provisioning or bootstrap fails](#nodeclaim-stays-provisioning-or-bootstrap-fails) |
| Scheduling | [Pods stay Pending](#pods-stay-pending) |
| Capacity | [Request returns capacity exhausted](#request-returns-capacity-exhausted) |
| Recovery | [Command or terminal was interrupted](#a-command-or-terminal-was-interrupted) |
| Recovery | [Helper process restarts](#helper-process-restarts) |
| Recovery | [Managed VM is missing or stopped](#a-managed-vm-is-missing-or-stopped) |
| Scale-down | [An occupied worker remains](#if-an-occupied-worker-remains) |
| Cleanup | [Teardown fails or times out](#teardown-fails-or-times-out) |
| Cleanup | [Teardown cannot find its configuration](#teardown-cannot-find-its-configuration) |
| Cleanup | [Platform was removed before worker cleanup](#platform-was-removed-before-cleanup) |

## Preparation cannot find the Platform hostname

Log the vCluster CLI into Platform or pass the browser hostname explicitly:

```bash
./setup.sh prepare --platform-host YOUR-PLATFORM-HOSTNAME
```

Use the hostname without `https://` or a URL path. Automatic discovery requires exactly one Platform hostname in `~/.vcluster/config.json`; missing or multiple entries require an explicit choice. See [Find your Platform hostname](installation.md#1-find-your-platform-hostname).

When repeating preparation, include your complete worker, capacity and connection settings. Omitted options return to their defaults.

## Helper startup reports a port conflict

Identify the listener, replacing `18443` if you configured another port:

```bash
lsof -nP -iTCP:18443 -sTCP:LISTEN
```

Removing tenants or a NodeProvider in Platform does not stop the helper service. Stop an obsolete helper through its host service manager, then restart this installation:

```bash
./setup.sh stop
./setup.sh start
./setup.sh check
```

If the other service is still needed, repeat preparation with a free `--port` and your complete settings. A custom `--api-url` must use the chosen port. Remove managed workers before changing an existing installation's configuration.

## Helper startup is delayed or times out

`start` waits up to 30 seconds for authenticated health. A healthy registered helper returns immediately. `stop` waits for its own process to exit so the next start can reuse the port.

If startup times out, inspect the private `helper.err` file identified by the error. Resolve any reported configuration or service error before retrying `./setup.sh start`. If a listener already occupies the port, follow [port conflict checks](#helper-startup-reports-a-port-conflict).

## Helper uses old sizing or limits

The health response's `config_id` detects stale settings. Remove managed workers, stop the helper, prepare the complete desired configuration and restart it before redeploying. Follow [Change the worker profile or shared cap](installation.md#change-the-worker-profile-or-shared-cap).

Preparation rejects configuration changes while ownership records remain. Preserve those records until managed worker cleanup finishes.

## Platform cannot reach the helper

```bash
./setup.sh check
```

Check host networking, the configured port, the certificate's subject alternative names and the host firewall. Platform must reach the prepared HTTPS endpoint from inside its deployment; a successful local health probe alone does not establish container-to-host connectivity. Linux preparation auto-discovers a unique routable IPv4 node `InternalIP` from the selected Kubernetes context. For multi-node, remote or otherwise unusual layouts, override it with a DNS name or stable Ubuntu address using `--api-url`; for the normal non-host-networked Platform deployment, loopback addresses refer to the Pod itself rather than the Ubuntu host. The check error includes the context, Platform deployment and endpoint to help isolate kubectl access, missing Pod tools, route/firewall and CA-trust issues.

The check requires `sh`, `curl`, `base64` and `mktemp` in the Platform deployment. Review the [connection settings](installation.md#connection-settings), including `--api-url` and `--listen-host`, for environments that differ from Docker Desktop.

## Resolve existing resource conflicts

Deployment checks the NodeProvider, tenant template and provider credential Secret before making changes. Existing names can belong to an earlier setup or carry ownership metadata for another private directory.

The error lists the host context, installation directory and every conflicting resource identity. Secrets are identified by name and namespace; their contents are excluded. The installer does not adopt or overwrite resources belonging to another installation.

### Reuse the original names

For your own earlier installation, preview and remove it before repeating the normal setup:

```bash
./setup.sh teardown --dry-run
./setup.sh teardown
```

This deletes that installation's tenants and their data. Use its original private directory if it differs from the current one. Then repeat [Prepare and deploy](installation.md#prepare-and-deploy) with the original names.

For older resources without ownership metadata, follow [inactive legacy cleanup](#remove-inactive-resources-from-an-older-setup).

### Keep existing resources with different names

Copy the recovery commands printed by `deploy` and run them from the repository root:

1. Stop this installation's helper before changing its provider name. The provider name is part of the macOS launchd service label.
2. Prepare the suggested provider and template names. The printed command preserves your current hostname, VM size, capacity limits, context, namespace, networking and custom paths.
3. Start the helper, check Platform connectivity and deploy again.
4. Use the new template ID with `vcluster create --template ...` and allow that ID in the target project.

These commands reuse the private directory and credentials. If this installation has managed workers, remove its tenants and wait for worker cleanup before changing names.

After a blocked deployment, `status` may show a healthy helper but `No resources found.` for NodeProviders or NodeClaims. Helper readiness and provider installation are separate stages.

## Platform reports a new vCluster version

The UI compares a template or tenant's vCluster chart version with Platform's default. This project's installer pins **0.37.4** by default. Updating the installer does not change older prepared configuration, installed templates or running tenants.

For a fresh installation, follow the normal preparation steps. To select a different published version, include `--chart-version VERSION` with your complete preparation settings. If you already prepared an older version, regenerate and deploy the template after removing managed workers as described in [Change the worker profile or shared cap](installation.md#change-the-worker-profile-or-shared-cap).

For existing tenants, update their installed template's `spec.template.helmRelease.chart.version` to the intended version, keeping its source manifest aligned. An unversioned template change requires a one-time sync on each tenant; changing the template alone does not upgrade it. For an existing `lima-demo-a` tenant in project `default`:

```bash
kubectl --context k3d-host-cluster -n p-default patch virtualclusterinstance lima-demo-a \
  --type=merge -p '{"spec":{"templateRef":{"syncOnce":true}}}'
```

Apply this only after reviewing all pending template changes; the sync applies the resolved template configuration. Platform resets `syncOnce` after resolution. Wait for the tenant control plane to become Ready and confirm its running image uses the target version before taking screenshots. Template version numbers and the vCluster chart version are separate settings. See [upstream template propagation](https://www.vcluster.com/docs/platform/administer/templates/versioning#how-template-changes-propagate-to-existing-resources).

## Remove inactive resources from an older setup

Older templates or credential Secrets may predate this project's ownership labels. For inactive resources at the configured names, use the explicit opt-in:

```bash
./setup.sh teardown --include-unmanaged --dry-run
./setup.sh teardown --include-unmanaged
```

This option only accepts resources without another installation's ownership ID. It refuses legacy cleanup while associated tenants, claims or worker records remain; clean those through the original installation first. Resources owned by another labelled installation require its original private directory.

After cleanup, repeat the [normal installation](installation.md#prepare-and-deploy) using the default provider and template names.

## Tenant creation cannot find an allowed template

Check that the generated template exists in the configured host cluster:

```bash
kubectl --context k3d-host-cluster get virtualclustertemplate private-nodes-lima-auto
```

Then check the target project's allowed templates in Platform. A globally installed template is not automatically allowed in every project. An administrator can allow its specific ID; a project allowing `*` already includes it.

Use the installed ID in `vcluster create --template ...`, including any override set with `--template-name`. See [Allow the template in your project](installation.md#1-allow-the-template-in-your-project).

## A subprocess fails without detailed output

Subprocess output is intentionally withheld because errors can contain credentials or registration data. The private `helper.err` log identifies the failed Lima operation and exit code or reports the exception type and source location for an unexpected API failure. For a macOS VZ `start` failure, check whether a custom `--lima-home` is too long: Lima places PID-suffixed Unix sockets under the inventory and the provider now rejects paths that exceed the supported socket length. Use a short path such as `/tmp/lima-test` for an isolated test inventory. Do not enable REST provider debugging or publish full OpenTofu state, kubeconfigs, registration payloads or unredacted bootstrap logs.

For provisioning failures, use the [claim and bootstrap checks](#nodeclaim-stays-provisioning-or-bootstrap-fails). For helper startup, inspect its private `helper.err` file. See [SECURITY.md](../SECURITY.md) before sharing diagnostic material.

## First provisioning takes several minutes

Lima may need to download an Ubuntu image. Package installation, worker bootstrap and the nginx image pull add separate delays. The helper serializes VM operations, so a long bootstrap can queue another tenant's creation or deletion.

Run `./setup.sh status --watch` in another terminal to see the helper's current phase, elapsed time and Lima VM state alongside Platform NodeClaims. Use `--interval 5` to reduce polling. The `bootstrap_complete` phase only means the guest bootstrap process exited successfully; verify the tenant Node is Ready separately. Readiness waits are bounded observations, not provisioning guarantees.

## NodeClaim stays Provisioning or bootstrap fails

Compare Platform claims, helper phases and actual Lima inventory:

```bash
./setup.sh status --watch
kubectl --context k3d-host-cluster get nodeclaims.storage.loft.sh -A
limactl list
```

The helper status gives a phase-specific next action and preserves progress across helper restarts. For `vm_start_failed` or `vm_resume_failed`, inspect the private `helper.err` and Lima host logs. For `guest_package_update_failed` or `guest_dependencies_failed`, check guest network access, package repositories and disk space. For `guest_bootstrap_failed`, inspect the guest's root-readable `/var/log/vcluster-lima-bootstrap.log` privately; it can contain registration data. Also inspect Platform status and events. First-boot downloads and registration can take several minutes. Bootstrap completion alone does not prove Kubernetes Node readiness; confirm the worker inside the tenant using the [readiness checks](installation.md#4-confirm-readiness-inside-the-tenant).

Failed bootstrap leaves `ready: false` in the ownership record and retains the reservation and stable identity for a managed retry. Retry through Platform rather than erasing ownership state. Registration logs can contain secrets; inspect them privately.

![Tenant A status showing its first NodeClaim provisioning](images/screenshots/lima-demo-a-tenant-node-claim-pending.png)

*The Node Claim Pending condition reports provisioning for lima-demo-a-952f2. The control-plane steps have completed while the worker is being prepared.*

## Pods stay Pending

Inspect Pod events inside the affected tenant. For tenant A in the autoscaling example:

```bash
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig -n default get pods -o wide
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig -n default describe pods -l app=lima-scale-test
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig get nodes -o wide
```

Check Pod resource requests against worker allocatable capacity and the tenant pool's node, CPU and memory limits. Then check shared NodeProvider capacity and helper reservations. The [autoscaling example](../examples/autoscaling/README.md#the-three-capacity-controls) uses up to two of the four shared slots when lima-demo-a runs two replicas. Other tenants can consume the remaining slots.

If a worker is still starting, follow [provisioning checks](#nodeclaim-stays-provisioning-or-bootstrap-fails). Pool limits permit capacity; they do not pre-create workers or guarantee resources on the Mac.

![Second nginx Pod Pending while the original Pod remains Running](images/screenshots/lima-demo-a-tenant-second-pod-scheduled-requires-new-node.png)

*The additional nginx Pod is Pending without an assigned node. Its CPU request cannot fit alongside the original replica on one worker.*

## Request returns capacity exhausted

Inspect managed ownership records and all `vclima-*` VMs in the selected Lima inventory with `./setup.sh status` and `limactl list`. The helper counts the union of records and matching VM names against `max_nodes`; failed or missing workers can retain reservations.

Unrecorded VMs with that prefix consume capacity but are not automatically adopted or deleted. Retry the managed operation through Platform or delete the owning tenant. Do not erase ownership files while resources remain.

Review the [capacity budgets](installation.md#understand-the-capacity-budgets) before raising limits. Host-resource budgeting is manual; increasing a cap does not establish that the host has enough resources.

## A command or terminal was interrupted

Leave Platform and the helper running. Reconnect using the [saved tenant kubeconfig](../examples/autoscaling/README.md#save-a-private-kubeconfig), inspect current replica counts and compare NodeClaims, ownership records and Lima VMs before continuing.

The launchd-managed macOS helper and systemd-managed Linux helper keep running when the terminal closes. For a Linux service intended to survive logout and start before login, configure systemd lingering for the development account. If cleanup was interrupted, follow [teardown recovery](#teardown-fails-or-times-out).

## Helper process restarts

Reuse the same private configuration, certificate, token and ownership directory:

```bash
./setup.sh start
./setup.sh check
```

`start` starts the service if needed; `check` verifies its configuration and Platform reachability. Keep one helper process per installation. Multiple processes sharing ownership state are unsupported.

## A managed VM is missing or stopped

An API read exposes a missing or stopped VM by setting its ownership record to `ready: false`. A managed create/update retry recreates a missing VM or resumes a stopped one with the same identity, then reruns bootstrap. There is no independent repair loop, so recovery waits for Platform to retry the managed resource. A host reboot stops QEMU-backed Lima worker VMs by default; this integration starts the helper but does not automatically restart them after host reboot. See the [opt-in Linux recovery acceptance](../CONTRIBUTING.md#opt-in-linux-qemukvm-worker-smoke-test) for the real-VM recovery checks.

Preserve the record and reconcile the worker through Platform. Do not create an untracked replacement or delete state to hide the discrepancy. The [helper lifecycle contract](local-helper.md#ownership-retries-and-capacity) explains ownership and deletion.

## If an occupied worker remains

The generated policy is `WhenEmptyOrUnderutilized` with `consolidateAfter: 1m`. That delay is not a removal deadline. Karpenter can reschedule eligible application Pods and Deployment-backed system Pods to consolidate occupied workers. DaemonSet Pods, such as kube-proxy and Flannel, do not by themselves make a worker non-empty for consolidation. Capacity, scheduling requirements, PodDisruptionBudgets and disruption annotations can still block a move. See [Karpenter disruption](https://karpenter.sh/docs/concepts/disruption/).

### Instance type not found

A legacy template selected the short type name, such as `lima-local-1cpu-2gi`, through `vcluster.com/node-type`. Workers then received that short value in both type labels, while Karpenter identified the instance type as `lima-local.lima-local-1cpu-2gi`. This produced `Unconsolidatable` events reporting `Instance Type "lima-local-1cpu-2gi" not found`.

The generated template now selects the canonical Platform ID, `<provider>.<node-type>`. The provider also omits the unused short `instance-type` property. Keep the provider-local type name in the NodeProvider definition; its globally qualified ID belongs in the tenant pool selector.

![Lima template configuration showing the dynamic pool and worker limits](images/screenshots/lima-auto-template.png)

*The template view shows the dynamic pool, two-worker limit and VPN settings. Use the generated manifest for the current type selector.*

### Migrate an existing tenant

1. Update the repository, then repeat preparation with the same complete settings used for this installation. Preparation can regenerate manifests while worker records exist when those settings are unchanged. Run `./setup.sh deploy` to install the updated template.
2. Apply a [one-time template sync](#platform-reports-a-new-vcluster-version) to the existing tenant. Confirm its node pool selector uses the canonical ID before repairing legacy labels:

```bash
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig get nodepool lima-workers-dynamic \
  -o jsonpath='{.spec.template.spec.requirements}'
```

3. Compare each existing worker with its matching Karpenter NodeClaim:

```bash
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig get nodeclaims \
  -o 'custom-columns=CLAIM:.metadata.name,NODE:.status.nodeName,TYPE:.metadata.labels.node\.kubernetes\.io/instance-type'
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig get nodes \
  -L vcluster.com/node-type,node.kubernetes.io/instance-type
```

4. For a legacy worker with the short labels, repair **both** labels to the exact type shown on its matching NodeClaim. This example uses the default provider and worker profile; substitute the actual node and type for a custom installation:

```bash
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig label node YOUR-LIMA-NODE \
  vcluster.com/node-type=lima-local.lima-local-1cpu-2gi \
  node.kubernetes.io/instance-type=lima-local.lima-local-1cpu-2gi --overwrite
```

Changing only `node.kubernetes.io/instance-type` is insufficient: vCluster can derive it again from the short `vcluster.com/node-type` label. The repair above is a one-time migration after updating the template. Fresh workers should initialize with both canonical labels automatically.

Keep Platform and the helper running during migration. The selector change can trigger normal Karpenter drift replacement of legacy workers. Validate a fresh worker and a subsequent workload-driven scale-up/down cycle; a manual label repair alone does not establish that future provisioning is fixed. See the [occupied-worker consolidation results](autoscaling-validation.md#occupied-worker-consolidation).

### Other consolidation constraints

Inspect tenant events for `Unconsolidatable` or `DisruptionBlocked` reasons. Check Pod requests against remaining allocatable resources, scheduling constraints, PodDisruptionBudgets and `karpenter.sh/do-not-disrupt` annotations. A system Pod managed by a Deployment needs a safe destination; its namespace alone does not make it immovable.

To isolate empty-worker removal from Pod placement in the tenant autoscaling example, temporarily remove its test replicas:

```bash
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig -n default scale deployment/lima-scale-test --replicas=0
```

Repeat the [Node, claim, ownership and VM checks](../examples/autoscaling/README.md#5-reduce-demand-and-verify-vm-removal). Restore the application after observing cleanup:

```bash
kubectl --kubeconfig .local/autoscaling/lima-demo-a.kubeconfig -n default scale deployment/lima-scale-test --replicas=1
```

A zero-replica test demonstrates empty-worker removal and does not resolve an instance-type mismatch. Record whether consolidation succeeded at one replica or required the zero-replica step. The upstream [Auto Nodes configuration](https://www.vcluster.com/docs/vcluster/configure/vcluster-yaml/private-nodes/auto-nodes) documents disruption settings.

## Teardown fails or times out

Keep Platform and the helper available. Inspect the resources reported as pending and compare claims, ownership records and actual Lima VMs using the [provisioning checks](#nodeclaim-stays-provisioning-or-bootstrap-fails). The helper serializes VM operations, so cleanup may queue behind an ongoing bootstrap.

Teardown retains the template, provider and credentials while dependent tenants and workers are removed. Platform needs the referenced template to finalize worker cleanup. Do not delete it early, bypass finalizers or delete arbitrary VMs to hide a failed lifecycle operation.

If worker cleanup fails or times out, private configuration and credentials remain available for recovery. Resolve the pending operation, then retry:

```bash
./setup.sh teardown
```

The default timeout is 900 seconds. To use another timeout:

```bash
./setup.sh teardown --timeout 1800
```

If you were only deleting the example tenants rather than the whole installation, retry their deletion through Platform while retaining the helper and provider. Preserve ownership records and credentials until workers are gone. See [normal teardown](installation.md#cleanup-before-removing-platform) for scope and order.

## Teardown cannot find its configuration

Without the prepared `config.json`, teardown cannot identify the installation's remaining resources and makes no changes. After a successful full teardown, this is expected on another invocation.

If resources remain, use the original private directory or restore its original configuration and credentials before retrying. Do not prepare a new identity over lost state and assume it will adopt existing resources. A custom directory must be selected with the global `--state-dir` option before `teardown`.

## Platform was removed before cleanup

Normal managed destroy can no longer run. Preserve remaining state and VM identities for manual reconciliation. Reinstalling Platform alone does not reconstruct lost ownership or OpenTofu state.

Complete [managed teardown](installation.md#cleanup-before-removing-platform) before removing Platform in future runs.
