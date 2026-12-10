# Install the Lima NodeProvider

This guide installs the provider into an existing vCluster Platform. It does not install Platform or a host Kubernetes cluster. The tested reference profiles are macOS Apple Silicon with Lima VZ and Ubuntu ARM64 guests, and Ubuntu 24.04 x86_64 with Lima QEMU/KVM. See the [compatibility matrix](compatibility.md) for exact versions and unvalidated combinations, [Linux support](#linux-support), and the separate [worker VM startup limitation](#linux-worker-vm-startup-after-host-reboot).

## Linux support

Linux is supported on the tested Ubuntu 24.04 x86_64 profile with Lima's QEMU backend, KVM and Ubuntu x86_64 worker guests. Other Linux distributions, architectures and unlisted version combinations require separate validation. See the [compatibility matrix](compatibility.md) for the tested versions and the [Linux acceptance record](autoscaling-validation.md#linux-ubuntuqemu-end-to-end-acceptance) for details.

## Linux worker VM startup after host reboot

Systemd manages the helper service, not the Lima worker VMs. With systemd lingering enabled, the helper starts without an interactive login, but managed worker VMs do not automatically start or recover after an Ubuntu host reboot. Lima 2.3.0's `boot` autostart condition is macOS-only; Linux `login` autostart with lingering is not validated. See [troubleshooting for a stopped managed VM](troubleshooting.md#a-managed-vm-is-missing-or-stopped).

On Linux, preparation uses the current kubectl context (or the context supplied with `--context`) and automatically discovers the helper URL from its node `InternalIP` when it exposes one unique routable IPv4 address. This is intended for the common single-node local cluster, where the helper and Platform run on the same host. The address is added to the generated certificate and used by the Platform connectivity check. The normal local setup therefore does not need `--api-url`:

```bash
./setup.sh prepare --platform-host YOUR-PLATFORM-HOSTNAME \
  --max-nodes 2 --pool-nodes 2
```

Automatic discovery uses the selected host Kubernetes context and requires `kubectl` access to its Node objects. If no unique routable IPv4 `InternalIP` is available (for example, in a multi-node or remote cluster), pass `--api-url https://REACHABLE-HELPER-HOST:18443` explicitly. In all cases, run `./setup.sh check`: it tests that Platform Pods can resolve and reach the selected address, trust the generated certificate and authenticate. Discovery picks a candidate address; it does not assume every cluster network can route to it. Before preparing, confirm the user can read and write `/dev/kvm` and `qemu-system-x86_64` is on `PATH`. `./setup.sh start` installs and starts a systemd **user** service. Its unit restarts the helper API without killing Lima's separate QEMU/host-agent worker processes, so active managed VMs and ownership records survive helper restarts. `./setup.sh stop` stops the service while preserving its unit and private state. For the helper to start when no user session is logged in, configure systemd lingering for the development account according to your Linux distribution's policy. Inspect service diagnostics with `systemctl --user status UNIT` and `journalctl --user -u UNIT`; the generated unit name is reported in the start error and is stored in private configuration.

For foreground debugging instead of service management, run `python3 -m helper.server --config .local/config.json` from the repository root and stop it with Ctrl+C. Keep the terminal open while testing; do not start a second helper against the same state directory.

The Linux installation steps below apply to the supported Ubuntu profile. Other Linux host and guest combinations require separate validation.

## Prerequisites

- Python 3.11 or newer, OpenSSL and Lima installed on the host.
- `limactl` available in `PATH`, or an explicit `--limactl` path.
- A running host Kubernetes cluster reachable with `kubectl`; macOS defaults to `k3d-host-cluster`, while Linux uses the current kubectl context unless `--context` is supplied.
- vCluster Platform installed and connected to this cluster. The official plan matrix lists Private Nodes Auto Nodes and Terraform Node Provider in the no-cost Free tier; Free activation requires a vCluster Platform account/connectivity, but no paid license, trial or credit card. The standalone OSS vCluster does not need Platform, but it does not provide this Platform-managed NodeProvider workflow. See [Open Source vs Free tier](https://www.vcluster.com/docs/vcluster/overview/oss-vs-free) and the [Free tier feature matrix](https://www.vcluster.com/docs/vcluster/overview/oss-vs-free#feature-comparison-by-license-plan).
- Platform administrator access to create NodeProviders, tenant templates and credential Secrets.
- The vCluster CLI logged into Platform, with permission to create and delete tenants in your chosen project. That project must allow the template ID you install.
- Platform able to reach the host helper over HTTPS and Lima guests able to reach Platform's registration endpoint.

The generated tenant chart defaults to **0.37.4**. Set `--chart-version VERSION` during preparation to select another explicit chart version. This pin does not automatically follow future Platform defaults or upgrade existing tenants; see [version mismatch troubleshooting](troubleshooting.md#platform-reports-a-new-vcluster-version).

Before starting the helper, follow the [deployment security hardening checklist](security-hardening.md): restrict the wildcard-bound port to verified Platform traffic and confirm Kubernetes Secret and Platform/OpenTofu state access controls and encryption at rest. These protections are administrator-managed and are not configured by this installer.

The original prototype used Platform 4.12.1, vCluster 0.37.1 and Lima 2.1.0 on macOS ARM64. Historical test versions remain recorded below; they are not a supported version matrix.

Platform executes OpenTofu inside its own environment. Installing OpenTofu on the host is optional unless you want to run the [module integration test](../CONTRIBUTING.md#testing-the-opentofu-integration). See the upstream [Terraform NodeProvider documentation](https://www.vcluster.com/docs/platform/administer/node-providers/terraform) for the Platform lifecycle and credential discovery contract.

## Prepare and deploy

Run the following commands from the repository root.

For a read-only check of the supported host profile, Python/Lima/OpenSSL/kubectl/vCluster CLI availability and the selected host-cluster API, run `./setup.sh check-prerequisites` before preparing. It does not create resources or prove Platform administrator permissions or Platform-to-helper reachability: `./setup.sh check` verifies authenticated network access and `deploy` exercises Platform resource permissions.

### Private state directory and future archive installs

For source-checkout use, generated private files continue to default to the ignored `.local/` directory beside the checkout. To keep state independent from replaceable release files, choose one stable private directory before the first `prepare` and use it for every lifecycle command and upgrade. You can set it once in the invoking environment:

```bash
export VCLUSTER_LIMA_STATE_DIR="$HOME/.local/share/vcluster-lima-nodeprovider"
```

Or pass the global `--state-dir PATH` option before the subcommand. An explicit option takes precedence over the environment variable. The directory contains credentials, certificates, configuration, helper logs and worker ownership records; keep it private and do not move or rename it while managed workers exist. Using a different state path changes the installation identity. The versioned archive installer remains experimental; check [GitHub Releases](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/releases) for availability. Its upgrade/rollback flow has passed live validation on both documented reference profiles. This state setting keeps private data separate from replaceable files.

The archive installer and upgrade commands remain experimental; check [GitHub Releases](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/releases) for available assets. When assets are available, verify their checksums and signed provenance as described in [release packaging status](release-packaging.md). Live upgrade/rollback behavior is recorded for the tested Ubuntu and macOS reference profiles; other combinations remain unvalidated.

### 1. Find your Platform hostname

Use the hostname from your Platform browser URL, without `https://` or a path:

| Browser URL | `YOUR-PLATFORM-HOSTNAME` |
| --- | --- |
| `https://example.loft.host/clusters` | `example.loft.host` |

You can omit `--platform-host` when `~/.vcluster/config.json` contains exactly one Platform hostname. Preparation fails if that configuration is missing or ambiguous. Login credentials are not printed.

### 2. Prepare the configuration

```bash
./setup.sh prepare --platform-host YOUR-PLATFORM-HOSTNAME \
  --max-nodes 4 --pool-nodes 2
```

This walkthrough uses four shared worker slots and allows up to two workers per tenant.

This generates private configuration and manifests under ignored `.local/`, plus a host-specific service definition:

- Helper configuration and a private API password.
- A self-signed TLS certificate and key.
- NodeProvider, credential Secret and tenant template manifests.
- A macOS LaunchAgent definition, or a Linux systemd user unit under the user's systemd configuration directory.

Preparation does not create a tenant or VM.

### 3. Start the helper and verify connectivity

```bash
./setup.sh start
./setup.sh check
```

`start` registers the helper with the host's user service manager (launchd on macOS, systemd on Linux) and waits for authenticated health. The service keeps running after the terminal closes; keep the repository and private directory at their prepared paths. For Linux operation without an active login, configure systemd lingering for the development account. Worker VM startup after a host reboot is a separate limitation described above.

`check` verifies authenticated TLS both locally and from the Platform deployment. Both connections must succeed before deployment.

### 4. Deploy the provider and inspect its status

```bash
./setup.sh deploy
./setup.sh status
```

`deploy` repeats the connectivity check, validates manifests with Kubernetes server-side dry runs, installs the credential Secret, then applies the NodeProvider and tenant template. Existing resources must carry this installation's ownership label and directory-derived annotation.

`status` reports helper health, managed worker records and Platform provider, node type and NodeClaim resources. Tenant creation is covered in [Create a tenant and observe a worker](#create-a-tenant-and-observe-a-worker).

While a tenant is provisioning, follow helper-side steps from another terminal:

```bash
./setup.sh status --watch
```

Use `--interval 5` to poll less often. Status labels VM start, guest package setup and bootstrap separately, and reports the Lima VM state and Platform NodeClaims. **Helper bootstrap complete is not the same as a Ready tenant Node**; confirm Kubernetes readiness inside the tenant below. For a failed helper phase, status prints a safe failure code and suggested next action; inspect private logs only when needed.

While a tenant is provisioning, follow helper-side steps from another terminal:

```bash
./setup.sh status --watch
```

Use `--interval 5` to poll less often. Status labels VM start, guest package setup and bootstrap separately, and reports the Lima VM state and Platform NodeClaims. **Helper bootstrap complete is not the same as a Ready tenant Node**; confirm Kubernetes readiness inside the tenant below. For a failed helper phase, status prints a safe failure code and suggested next action; inspect private logs only when needed.

![Idle Lima NodeProvider with four available slots and zero claimed workers](images/screenshots/lima-node-provider-shows-0-claimed-nodes.png)

*The Lima provider is Available with four free worker slots and zero claimed nodes. This idle view was captured after tenant cleanup.*

### Connection settings

The default macOS configuration assumes Docker Desktop networking:

| Setting | Default | Override during preparation |
| --- | --- | --- |
| Host Kubernetes context | `k3d-host-cluster` | `--context` |
| Platform namespace | `vcluster-platform` | `--namespace` |
| Platform deployment | `loft` | `--deployment` |
| Helper HTTPS endpoint | `https://host.docker.internal:18443` | `--api-url` |

For another context, namespace or deployment, use:

```bash
./setup.sh --context MY-HOST-CONTEXT --namespace MY-PLATFORM-NAMESPACE prepare \
  --platform-host YOUR-PLATFORM-HOSTNAME \
  --deployment MY-PLATFORM-DEPLOYMENT \
  --max-nodes 4 --pool-nodes 2
```

Place the global `--context` and `--namespace` options **before** `prepare`. Subsequent commands use the saved values and do not change your current kubeconfig context.

Linux preparation discovers an endpoint from the selected Kubernetes node address when possible; `--api-url` overrides discovery for multi-node, remote or otherwise unusual network layouts. Linux never defaults to Docker Desktop's `host.docker.internal`. Other host environments must provide a reachable HTTPS endpoint with `--api-url` and an appropriate `--listen-host` address. The helper endpoint connects Platform to the host; `--platform-host` configures guest registration connectivity.

If you choose a private directory with the global `--state-dir` option, repeat that option on every command. Paths inside the repository must be under `.local/`; paths outside the repository are also accepted.

## Worker sizing and capacity

Each installation supports one worker shape. Configure the individual VM size and capacity budgets during preparation.

### Choose a worker profile

This example uses the default profile and limits:

```bash
./setup.sh prepare --platform-host YOUR-PLATFORM-HOSTNAME \
  --cpus 1 --memory-gib 2 --disk-gib 30 \
  --max-nodes 8 --pool-nodes 4
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `--cpus` | `1` | CPUs per worker VM. |
| `--memory-gib` | `2` | RAM per worker VM, in GiB. |
| `--disk-gib` | `30` | Virtual disk capacity per worker VM, in GiB. |
| `--max-nodes` | `8` | Shared worker cap across tenants using this installation. |
| `--pool-nodes` | Smaller of `4` and `--max-nodes` | Worker cap for each tenant pool. |

The helper and OpenTofu module use the same worker profile. The NodeProvider advertises its CPU and memory capacity, with 200m CPU and 512Mi memory reserved per worker for Kubernetes overhead. Workloads therefore have less allocatable capacity than the VM's total resources.

### Understand the capacity budgets

The shared cap is applied in two places: the NodeProvider's `maxCapacity` and the helper's `max_nodes`. The tenant pool has its own aggregate node, CPU and memory limits.

For four workers sized at 1 CPU / 2Gi each, the generated pool limits are:

| Pool setting | Generated value | Meaning |
| --- | --- | --- |
| `nodes` | `"4"` | At most four workers in this tenant pool. |
| `cpu` | `"4"` | At most four CPUs across those workers. |
| `memory` | `8Gi` | At most 8Gi RAM across those workers. |

These are combined worker capacities. Each individual VM still has 1 CPU / 2Gi RAM.

When choosing limits, account for the following:

- Caps are positive integers with no built-in upper ceiling; a larger cap does not establish that the host has enough resources.
- Host-resource budgeting is manual. Lima shares host resources with Kubernetes, Platform and other processes/VMs.
- Virtual disk capacity does not reserve free space on the host disk.

### Change the worker profile or shared cap

1. Remove this installation's tenants and wait for [managed worker cleanup](#cleanup-before-removing-platform).
2. Run `./setup.sh stop`.
3. Repeat `./setup.sh prepare` with the complete settings you want to use.
4. Run the helper and deployment commands again:

```bash
./setup.sh start
./setup.sh check
./setup.sh deploy
```

Preparation refuses configuration changes while managed records remain. Repeating preparation preserves the token and valid certificate. Changing the endpoint hostname may require certificate replacement after all workers are removed.

**Preparation defaults:** Every omitted option returns to its documented default; it does not inherit the previous invocation. If you use a custom `--state-dir`, repeat it on every command as described in [Prepare and deploy](#prepare-and-deploy).

### Adjust tenant pool limits

You can edit the generated tenant template before deployment. Keep its node, CPU and memory totals consistent with the intended worker profile.

Template changes do not automatically update existing tenant instances; update their configuration separately through Platform. Re-running `prepare` regenerates the template files.

## Create a tenant and observe a worker

### 1. Allow the template in your project

In Platform project settings, ensure the target project's allowed templates include the generated template ID. An administrator can allow the specific ID; a project allowing `*` already includes it.

Deploying a template does not change this allowlist. For template lookup errors, see [Tenant creation cannot find an allowed template](troubleshooting.md#tenant-creation-cannot-find-an-allowed-template).

### 2. Create the tenant

`private-nodes-lima-auto` is the default ID of the `VirtualClusterTemplate` included in this repository. Its source is [platform/tenant-template.yaml.tmpl](../platform/tenant-template.yaml.tmpl).

| Step | What this repository provides |
| --- | --- |
| Source | `platform/tenant-template.yaml.tmpl` defines the private-node template with placeholders for its ID, provider, worker profile and pool limits. |
| `./setup.sh prepare` | Renders that source into `.local/tenant-template.yaml` using your configuration. |
| `./setup.sh deploy` | Applies the generated manifest to Platform, creating the `VirtualClusterTemplate` resource. |
| `vcluster create --template private-nodes-lima-auto` | Creates a tenant from that installed resource. |

The default ID is configured by `--template-name` in [helper/manage.py](../helper/manage.py). If you override it during preparation, use the same ID in the creation command below. A custom `--state-dir` also changes the generated manifest's location.

This workflow supplies the template from this project; no template from a separate lab or previous installation is required. After deployment, verify that the resource exists:

```bash
kubectl --context k3d-host-cluster get virtualclustertemplate private-nodes-lima-auto
```

Use your configured host context and template ID if you changed the defaults.

In Platform, select **Private Nodes Template (Lima Auto)**. If you changed the default template ID during preparation, select that ID.

Alternatively, create the tenant with the CLI:

```bash
vcluster create lima-demo --driver platform \
  --template private-nodes-lima-auto \
  --project YOUR-PROJECT --cluster YOUR-CONNECTED-CLUSTER \
  --connect=false
```

| Value | What to use |
| --- | --- |
| `lima-demo` | The name for your new tenant. |
| `private-nodes-lima-auto` | The resource ID generated and installed by this project; replace it if you set `--template-name`. |
| `YOUR-PROJECT` | Your Platform project name. |
| `YOUR-CONNECTED-CLUSTER` | The connected cluster name in Platform, rather than the kubectl context name. |

`--connect=false` keeps your current kubeconfig context while creating the tenant.

### 3. Observe provisioning from the host

```bash
./setup.sh status
kubectl --context k3d-host-cluster get nodeclaims.storage.loft.sh -A
limactl list
```

Use your saved host context in place of `k3d-host-cluster` if you configured a different one.

Auto Nodes requests capacity when tenant Pods need it. The pool limit does not pre-create that many workers; tenant system Pods may trigger the first worker. Application requests must fit the remaining worker capacity.

### 4. Confirm readiness inside the tenant

```bash
vcluster connect lima-demo --project YOUR-PROJECT
kubectl get nodes -o wide
kubectl get pods -A
```

Confirm the worker's status is **Ready**. Helper health and completed bootstrap alone do not establish Kubernetes readiness.

`vcluster connect` switches your kubeconfig context into the tenant. Use explicit `--context` for subsequent host commands.

![Tenant A Nodes view with its first Ready Lima worker](images/screenshots/lima-demo-a-node-baseline.png)

*Example from the tenant A capture session: one joined Lima worker is Ready. This guide uses lima-demo in its commands.*

### Template defaults

| Setting | Generated configuration |
| --- | --- |
| Worker provisioning | Private nodes with a dynamic Auto Nodes pool. |
| Worker networking | VPN enabled, including node-to-node connectivity. |
| Control-plane backing store | Embedded etcd. |
| Pod CIDR | `10.66.0.0/16` |
| Service CIDR | `10.130.0.0/16` |

Use `--pod-cidr` and `--service-cidr` during preparation if these networks conflict with your environment. See the upstream [Auto Nodes configuration](https://www.vcluster.com/docs/vcluster/configure/vcluster-yaml/private-nodes/auto-nodes) for pool settings.

![Private Nodes Template Lima Auto in the Platform template catalog](images/screenshots/lima-auto-template-list.png)

*The installed template targets vCluster 0.37.4 and advertises two 1-CPU / 2Gi workers per tenant within four shared provider slots.*

### Worker removal behavior

| Disruption setting | Generated value |
| --- | --- |
| `consolidationPolicy` | `WhenEmptyOrUnderutilized` |
| `consolidateAfter` | `1m` |

Auto Nodes handles scheduling and disruption decisions; the provider supplies the VM lifecycle. Actual removal depends on scheduling and disruption constraints. The one-minute setting is not a guarantee that a worker disappears one minute after scaling down.

The generated pool selects the canonical Platform type ID, `<provider>.<node-type>`, so vCluster and Karpenter use matching instance-type labels. See [type-selector troubleshooting](troubleshooting.md#instance-type-not-found) if a worker cannot consolidate. The [occupied-worker consolidation test](autoscaling-validation.md#occupied-worker-consolidation) records the validation scope.

For a complete tenant autoscaling exercise with a workload, shared capacity controls and VM deletion checks, follow the [autoscaling example](../examples/autoscaling/README.md). The [autoscaling validation record](autoscaling-validation.md) documents the observed environment and results.

## Private files and credentials

| Artifact under `.local/` | Purpose |
| --- | --- |
| `config.json` | Helper paths, profile, limits and saved Platform settings. |
| `api-token`, `server.key`, `server.crt` | Basic-auth password and TLS identity. |
| `node.tf`, `node-provider.yaml` | Rendered module and provider; contain the public CA and endpoint, without the password. |
| `credentials.json` | Credential Secret manifest containing the password; keep private. |
| `tenant-template.yaml` | Rendered private-node template and aggregate pool limits. |
| `launchagent.plist`, `helper.log`, `helper.err` | macOS service definition and private logs; Linux uses a systemd user unit in the user's systemd configuration directory and writes helper logs under the private directory. |
| `nodes/*.json` | Durable ownership records needed for retries and safe deletion. |

The private directory uses mode `0700`; generated configuration, token, key and manifests use `0600`. The public certificate is pinned in the module. The helper requires authenticated TLS for every endpoint. Its default listener accepts connections on all host interfaces so Platform can reach it; use the [host firewall hardening procedure](security-hardening.md#restrict-helper-network-access) to allow only the verified Platform traffic. The single installation credential grants access to the full helper API; this is not a public or untrusted multi-user service.

The Secret in the Platform namespace is labelled `terraform.vcluster.com/provider: <provider-name>`. Platform supplies `REST_API_PASSWORD` to the Mastercard REST client through the environment. Deployment creates or replaces this Secret without a credential-bearing last-applied annotation. It validates ownership before changing existing resources. The password is neither embedded in the node module nor passed in command-line arguments during health checks.

Generated credentials, ownership records, guest logs and OpenTofu state must stay private. A sensitive Terraform value is still stored in state. Verify backend access controls and encryption at rest for Platform state and Kubernetes Secret storage using the [hardening checklist](security-hardening.md#protect-cluster-secrets-and-platform-state). Preserve ownership records while workers exist. There is no supported in-place API-password rotation procedure. The certificate expires after one year; preparation reuses it only while valid and does not silently rotate a running installation's identity. Plan a controlled replacement before expiry or compromise. See [SECURITY.md](../SECURITY.md), the [pre-release security review](security-review.md) and the [helper trust boundary](local-helper.md#guest-bootstrap-boundary).

## Cleanup before removing Platform

Remove the whole prepared installation with one command:

```bash
./setup.sh teardown
```

This deletes tenants using the configured template or associated provider NodeClaims, including their workloads and tenant data. Preview the exact scope first when needed:

```bash
./setup.sh teardown --dry-run
```

The command performs cleanup in this order:

1. Checks resource ownership and lists the tenants, claims and mapped VMs to remove.
2. Requests managed tenant deletion while retaining the template that Platform needs to resolve worker cleanup.
3. Keeps Platform and the helper available until tenant control-plane namespaces, NodeClaims, ownership records and mapped Lima VMs are gone. Orphan claims for this provider are deleted through Platform's lifecycle.
4. Removes the template, NodeProvider, generated node types and credential Secret.
5. Stops the helper and waits for its process to exit.
6. Removes generated configuration, credentials, certificates, manifests, logs and lab kubeconfigs under the installation's `autoscaling/` directory. Unrecognised local files are preserved.

Platform itself, the host Kubernetes cluster, unrelated tenants and manually managed VMs stay available. Teardown does not bypass finalizers or delete VMs outside the managed helper lifecycle.

### Teardown in Platform

[![Watch the Lima provider disappear during teardown](images/screenshots/lima-node-provider-teardown-poster.png)](images/screenshots/lima-node-provider-removed-by-teardown-script.mp4)

*Watch the 4.2-second recording: the idle provider disappears from Nodes & Providers during full installation teardown. [Open MP4](images/screenshots/lima-node-provider-removed-by-teardown-script.mp4) · [Original MOV](images/screenshots/lima-node-provider-removed-by-teardown-script.mov).*

![Empty provider table extracted from the teardown recording](images/screenshots/lima-node-provider-after-teardown.png)

*At approximately 3.2 seconds in the recording, the provider row has disappeared. This frame is extracted from the original footage.*

### Repeat the installation

After successful teardown, repeat the original commands with the default provider and template names:

```bash
./setup.sh prepare --platform-host YOUR-PLATFORM-HOSTNAME \
  --cpus 1 --memory-gib 2 --disk-gib 30 \
  --max-nodes 4 --pool-nodes 2
./setup.sh start
./setup.sh check
./setup.sh deploy
```

For a custom private directory, pass the same global `--state-dir` option before `teardown`. See the troubleshooting guide for [inactive legacy resources](troubleshooting.md#remove-inactive-resources-from-an-older-setup), [cleanup failures and timeout settings](troubleshooting.md#teardown-fails-or-times-out) or [missing configuration](troubleshooting.md#teardown-cannot-find-its-configuration).

## Troubleshooting

Use the [scenario index](troubleshooting.md#scenario-index) for setup, connectivity, provisioning, scaling and cleanup issues. Deployment ownership errors are covered in [Resolve existing resource conflicts](troubleshooting.md#resolve-existing-resource-conflicts).

## Validation record

### Manual worker lifecycle

**Test date:** 2026-11-01

| Component | Tested configuration |
| --- | --- |
| Host | macOS ARM64 |
| Lima | 2.1.0 |
| vCluster Platform | 4.12.4 |
| Tenant chart | 0.37.1 |
| Worker size | 1 CPU / 2Gi RAM |

The smoke test verified the following sequence:

1. Prepared separate private state and deployed provider `lima-repo-smoke` with its tenant template.
2. Verified authenticated TLS connectivity from Platform to the Mac helper.
3. Created a tenant in a project that allowed the template and confirmed one worker reached Kubernetes `Ready`.
4. Deleted the tenant through Platform and confirmed its ownership record and Lima VM were removed.
5. Removed the temporary provider resources.

### Full teardown and default-name reinstall

**Test date:** 2026-11-07, on macOS ARM64 with Lima 2.1.0 and vCluster Platform 4.12.4.

The test used provider `lima-local`, template `private-nodes-lima-auto`, 1 CPU / 2Gi workers, a shared cap of four workers and a tenant pool cap of two.

| Check | Observed result |
| --- | --- |
| Legacy reset | Inactive legacy template and credential Secret removed through the explicit opt-in. |
| Fresh default installation | Original provider and template names installed without conflicts. |
| Live workload | One tenant worker and one nginx replica reached `Ready`. |
| Preview | Dry run identified the test tenant, claim, VM and installation resources without changing them. |
| Full teardown | Tenant, host namespace, NodeClaim, mapped VM, ownership record, worker OpenTofu state, template, provider, node type and credential Secret removed. |
| Local cleanup | Helper stopped; generated private files and exported lab kubeconfig removed. |
| Repeat installation | Original setup commands installed the default names again successfully. |
| Repeat cleanup | Final teardown succeeded; another teardown reported no prepared configuration and changed nothing. |
| Shared environment | Unrelated tenants remained available. |

Platform needs the referenced template while finalizing worker cleanup. Teardown therefore retains the template, provider and credentials until dependent tenants and workers are gone. Cleanup failures retain private configuration so the operation can be retried.

### Module integration

| Component | Local test configuration |
| --- | --- |
| CLI | Terraform 1.14.0 |
| REST client provider | Mastercard/restapi 3.0.0 |
| Transport | Real HTTPS |
| VM operations | Fake Lima; no real VMs created |
| Result | Passed |

The GitHub workflow is configured to repeat the integration test with **OpenTofu 1.10.6**. Local results do not establish that the remote workflow has passed.

**Validation scope:** This smoke test covers one worker in one observed environment. For workload-driven scaling and consolidation results, see the [autoscaling validation record](autoscaling-validation.md). These observations do not establish a support guarantee. Automated live-worker acceptance remains planned.
