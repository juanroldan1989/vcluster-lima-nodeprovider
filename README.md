<p align="center">
  <img src="docs/images/vcluster-plus-lima.png" alt="vCluster and Lima" width="640">
</p>

# Lima NodeProvider for vCluster

A community Lima NodeProvider for vCluster Platform that dynamically provisions and removes local private-worker VMs on macOS and experimentally on Linux x86_64.

[![test](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/test.yml)
[![acceptance: planned](https://img.shields.io/badge/acceptance-planned-lightgrey)](ROADMAP.md)
[![lint](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/lint.yml/badge.svg?branch=main)](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/lint.yml)
[![security](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/security.yml)

[Goals](#goals) · [Architecture](#architecture) · [Autoscaling example](examples/autoscaling/README.md) · [Showcase videos](#showcase-videos) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

<a name="project-status"></a>

## 📌 Project status

**Early development.** The repository contains the authenticated helper, guest bootstrap adapter, OpenTofu node module, Platform manifests and setup commands. The macOS Apple Silicon/VZ path has prior live validation. Experimental Ubuntu 24.04 x86_64/QEMU/KVM validation has passed Platform-Pod connectivity, single-tenant autoscaling, cross-worker networking, helper restart recovery, managed tenant teardown, and a two-tenant shared-capacity/slot-reuse check. The macOS offline regression job passed on GitHub Actions; a live MacBook/VZ regression, Linux service persistence across logout/reboot and other Linux version combinations remain open. See the [Linux autoscaling validation record](docs/autoscaling-validation.md#linux-ubuntuqemu-end-to-end-acceptance) and [roadmap](ROADMAP.md). There is no packaged release yet.

Live validation scaled a tenant from one to two managed VMs, then returned to one as application demand fell. Tenant deletion removed its remaining VM and ownership record. The [tenant autoscaling example](examples/autoscaling/README.md) provides the workload, shared capacity budget, observation commands and managed teardown instructions. See the [worker validation record](docs/installation.md#validation-record), [autoscaling validation record](docs/autoscaling-validation.md) and [roadmap](ROADMAP.md) for evidence and remaining release work.

This is an independent community project, maintained by [Juan Roldan](https://github.com/juanroldan1989). It is not an official vCluster or Lima distribution.

<a name="why-this-project"></a>

## 💡 Why this project?

vCluster Auto Nodes can request private workers as application demand grows. Lima provides Linux VMs on a local machine. This project connects the two so platform engineers can explore the private-worker lifecycle locally, without provisioning cloud worker VMs.

The important execution boundary is between OpenTofu running inside vCluster Platform and `limactl` running under the trusted developer account on the VM host. A local HTTPS helper bridges that boundary and associates each VM with its tenant and NodeClaim.

The intended audience is platform engineers, vCluster users and people building reproducible local Kubernetes labs.

<a name="goals"></a>

## 🎯 Goals

- Provision Lima VMs in response to vCluster Platform NodeClaims and register them as tenant workers.
- Help platform engineers learn dynamic VM provisioning on their own machine without cloud VM charges.
- Support workload-driven scale-up and removal of unneeded workers through vCluster Auto Nodes.
- Preserve stable worker identity across retries and delete only VMs owned by this integration.
- Provide explicit worker sizing and shared capacity controls suitable for a local development host.
- Make bootstrap progress, failures, recovery and cleanup understandable.
- Provide a reproducible installation, a tenant autoscaling example and documented compatibility.

<a name="scope"></a>

## 🧭 Scope

The established implementation targets macOS on Apple Silicon, Lima's VZ backend and Ubuntu ARM64 guests. An experimental profile targets Ubuntu 24.04 x86_64, Lima QEMU/KVM and Ubuntu x86_64 guests. Other Linux distributions/architectures and unlisted version combinations require separate validation.

The initial release focuses on one trusted local host and development use. Production hosting, a general-purpose remote VM service, multiple hosts and support for every Lima configuration are outside the initial scope.

Auto Nodes and its built-in Karpenter make scheduling and consolidation decisions. This integration supplies the Lima worker lifecycle; it does not implement a new autoscaler. Tenant application connectivity, shared model endpoints and persistent storage require their own configuration.

<a name="architecture"></a>

## 🏗️ Architecture

The architecture below shows the provisioning path implemented by this repository:

```mermaid
flowchart TB
    subgraph demand["Tenant demand"]
        direction LR
        A["Pending<br/>tenant Pods"] --> B["vCluster<br/>Auto Nodes"]
    end

    subgraph platform["vCluster Platform"]
        direction LR
        C["Platform<br/>NodeClaim"] --> D["OpenTofu<br/>node module"]
    end

    subgraph local["Local developer host"]
        direction LR
        E["NodeProvider helper"] -->|limactl| F["Lima<br/>worker VM"]
        F -->|Bootstrap and join| G["Tenant<br/>Kubernetes node"]
    end

    demand --> platform
    platform -->|Authenticated HTTPS| local
```

| Component | Responsibility |
| --- | --- |
| vCluster Auto Nodes | Decide when worker capacity is needed or can be removed. |
| vCluster Platform | Manage NodeClaims and execute the provider's OpenTofu module. |
| OpenTofu module | Translate resource lifecycle operations into helper API requests. |
| Local helper | Manage owned Lima VMs, enforce local capacity and execute worker bootstrap. |
| Lima worker VM | Run the Kubernetes worker components and tenant workloads. |

### Scale-down follows the managed lifecycle in reverse

Auto Nodes retires a worker, Platform destroys its managed resource and the helper deletes the associated Lima VM and ownership record. Auto Nodes evaluates Pod placement and disruption constraints before retiring a worker.

```mermaid
flowchart TB
    subgraph demand["Tenant demand and safe removal"]
        direction LR
        A["Fewer workload<br/>Pods"] --> B["Auto Nodes checks<br/>disruption constraints"]
        B --> C["Retire and drain<br/>unneeded worker"]
    end

    subgraph platform["vCluster Platform"]
        direction LR
        D["Delete Platform<br/>NodeClaim"] --> E["OpenTofu destroys<br/>managed node resource"]
    end

    subgraph local["Local developer host"]
        direction LR
        F["Helper receives<br/>DELETE /nodes/id"] -->|limactl delete| G["Delete owned<br/>Lima VM"]
        G --> H["Remove ownership record<br/>and release capacity"]
    end

    demand --> platform
    platform -->|Authenticated HTTPS| local
```

<a name="showcase-videos"></a>

## 🎬 Showcase videos

**This project fills the blue “Node Manager (or Cloud Provider)” role below, using Lima VMs on the local host.** The videos below show the previously validated Mac workflow.

vCluster Auto Nodes (Karpenter) decides when more worker capacity is needed.

Platform then uses this provider to create Lima VMs and join them as tenant workers. When Auto Nodes retires a worker, the provider removes its VM.

![vCluster Auto Nodes and Karpenter flow showing the node manager provisioning tenant workers](docs/images/vcluster-autonodes-karpenter.png)

Watch two recorded vCluster Platform workflows. Each video is 60 seconds; provisioning waits have been shortened.

### Create a tenant

Create `lima-demo-a` using the `private-nodes-lima-auto` template, then watch its first Lima worker and system Pods become Ready.

https://github.com/user-attachments/assets/342ef4c5-8286-4644-b2a3-942f51c8a2b0

### Scale a workload and watch workers join

Start with one Ready `nginx` replica, request two replicas through launching a `nginx` Deployment (through CLI or vCluster UI) and watch Auto Nodes provision a second Lima worker in Platform. Both replicas finish Ready on separate workers.

https://github.com/user-attachments/assets/ca66eb5f-962a-4839-83c1-bc01e5a6e303

### Final CLI view

Inspect the provisioned Lima VMs after scale-up:

```bash
limactl list
```

![CLI view showing two provisioned Lima worker VMs Running](docs/images/screenshots/limactl-list-shows-both-vms-running-for-tenant-a.png)

*Two Lima worker VMs are Running, each with 1 CPU, 2GiB RAM and a 30GiB virtual disk.*

Follow the [autoscaling walkthrough](examples/autoscaling/README.md) to reproduce the workload setup, scale-up, scale-down and cleanup.

<a name="getting-started"></a>

## 🚀 Getting started

### 1. Check the prerequisites

| Component | Requirement |
| --- | --- |
| Host | macOS Apple Silicon is the established path; Ubuntu 24.04 x86_64 with QEMU/KVM is experimentally validated. |
| Local tools | Python 3.11 or newer, OpenSSL and Lima; Linux also needs accessible `/dev/kvm` and QEMU. |
| Host cluster | A running Kubernetes cluster accessible with `kubectl`. |
| vCluster Platform | Required for Platform-managed NodeClaims and Terraform NodeProviders. Auto Nodes and Terraform Node Provider are available in the no-cost Free tier; it requires Platform activation/account connectivity but no paid license, trial or credit card. |
| Platform access | Administrator permissions for installation and a logged-in vCluster CLI. |

See the [installation prerequisites](docs/installation.md#prerequisites) for networking and project access requirements. Standalone OSS vCluster needs no Platform connection, but this repository's provider integration depends on Platform APIs; the official [Free tier](https://www.vcluster.com/docs/vcluster/overview/oss-vs-free) can be used without payment or a credit card.

### 2. Prepare and deploy the provider

From the repository root:

```bash
./setup.sh prepare --platform-host YOUR-PLATFORM-HOSTNAME \
  --max-nodes 4 --pool-nodes 2
./setup.sh start
./setup.sh check
./setup.sh deploy
./setup.sh status
```

Use the hostname from your Platform browser URL for `YOUR-PLATFORM-HOSTNAME`, without `https://` or a path. For example, `https://example.loft.host/clusters` becomes `example.loft.host`.

These commands prepare private credentials, start the helper, verify Platform connectivity and install a NodeProvider plus a private-worker tenant template.

The [installation guide](docs/installation.md#prepare-and-deploy) explains each step, connection settings, worker sizing and capacity limits.

### 3. Create your first tenant

Follow [Create a tenant and observe a worker](docs/installation.md#create-a-tenant-and-observe-a-worker) to allow the template in your project, create a tenant and confirm its worker reaches Kubernetes `Ready`.

To explore workload-driven scale-up and worker removal in a tenant, follow the [autoscaling example](examples/autoscaling/README.md). The tenant can use up to two workers from a shared four-worker provider budget.

Provider deployment does not create a tenant or VM. After testing, remove the complete prepared installation with:

```bash
./setup.sh teardown
```

Use `./setup.sh teardown --dry-run` to preview the affected resources. See [Cleanup before removing Platform](docs/installation.md#cleanup-before-removing-platform) for cleanup order and reinstallation with the default names. For setup, provisioning, scaling or cleanup issues, use the [troubleshooting scenario index](docs/troubleshooting.md#scenario-index).

### Optional: run the offline checks

You can exercise the helper with Python 3.11 or newer, without installing Lima or vCluster Platform:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/check_repository.py
```

The tests use temporary state and a fake Lima executable. They do not start VMs, execute guest bootstrap commands or contact a live cluster. Read the [local helper guide](docs/local-helper.md) for the API, ownership model, configuration and bootstrap boundaries.

### Validation and compatibility

The original prototype used Platform 4.12.1, vCluster 0.37.1 and Lima 2.1.0 on macOS ARM64. Linux live validation is recorded in the [autoscaling validation record](docs/autoscaling-validation.md#linux-ubuntuqemu-end-to-end-acceptance); the tested version matrix remains a release milestone.

Review the [roadmap](ROADMAP.md) for remaining work or follow the [contribution guide](CONTRIBUTING.md) to help.

<a name="checks"></a>

## ✅ Checks

| Badge | What it covers |
| --- | --- |
| Test | The offline suite on Python 3.11 through 3.14 plus a real OpenTofu/HTTPS lifecycle test using fake Lima. |
| Acceptance | Planned: automated real-worker creation, registration, scale-down and VM cleanup. |
| Lint | Ruff checks plus source syntax, local documentation links and text formatting. |
| Security | Bandit scans the helper for medium- and high-severity Python findings. This is a static check, not a security certification. |

The test, lint and security badges display this repository's latest workflow result on `main`. They will show a result after the workflows are pushed and run on GitHub; local checks do not set their status. The acceptance badge remains marked planned until automated live acceptance tests exist. See [CONTRIBUTING.md](CONTRIBUTING.md#running-lint-and-security-checks) for local commands.

<a name="related-projects"></a>

## 🔗 Related projects

- [vCluster](https://github.com/loft-sh/vcluster): tenant Kubernetes clusters and Auto Nodes.
- [Lima](https://github.com/lima-vm/lima): the local Linux VM runtime.
- [Mastercard/restapi](https://github.com/Mastercard/terraform-provider-restapi): the generic Terraform REST client used by the node module to call the local helper.

<a name="community"></a>

## 🤝 Community

Contributions and questions are welcome through this repository's [issues](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/issues) and pull requests. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md) before participating. Follow [SECURITY.md](SECURITY.md) for sensitive reports.

<a name="license"></a>

## 📄 License

Licensed under the [Apache License, Version 2.0](LICENSE). Upstream dependencies retain their own licenses.
