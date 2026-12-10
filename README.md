<p align="center">
  <img src="docs/images/vcluster-plus-lima.png" alt="vCluster and Lima" width="640">
</p>

<h1 align="center">Lima NodeProvider for vCluster</h1>

<p align="center">
  A community vCluster Platform NodeProvider that provisions and removes local Lima worker VMs.
</p>

<p align="center">
  <a href="https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/test.yml"><img src="https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/test.yml/badge.svg?branch=main&label=CI%20Pipeline" alt="CI Pipeline status"></a>
  <a href="https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/lint.yml"><img src="https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/lint.yml/badge.svg?branch=main" alt="Lint workflow status"></a>
  <a href="https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/security.yml"><img src="https://github.com/juanroldan1989/vcluster-lima-nodeprovider/actions/workflows/security.yml/badge.svg?branch=main" alt="Security workflow status"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-blue" alt="Python 3.11 or newer">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue.svg" alt="License: Apache 2.0"></a>
  <img src="https://img.shields.io/badge/Platforms-macOS%20%7C%20Ubuntu%20Linux-lightgrey" alt="Platforms: macOS and Ubuntu Linux">
</p>

<p align="center">
  <a href="#features">Features</a> · <a href="#goals">Goals</a> · <a href="#project-status">Project status</a> · <a href="#architecture">Architecture</a> · <a href="examples/autoscaling/README.md">Autoscaling</a> · <a href="#showcase">Showcase</a> · <a href="#getting-started">Getting started</a> · <a href="#checks">Checks</a> · <a href="CONTRIBUTING.md">Contributing</a>
</p>

<a name="features"></a>

## Features

- Provision Lima VMs in response to vCluster Platform NodeClaims and register them as tenant workers.
- Support workload-driven scale-up and removal of unneeded workers through vCluster Auto Nodes.
- Bridge Platform's OpenTofu execution to trusted host-side `limactl` operations through a local authenticated HTTPS helper that associates each VM with its tenant and NodeClaim.
- Let vCluster Auto Nodes and its built-in Karpenter handle scheduling and consolidation while this project manages Lima workers; tenant networking, shared endpoints and persistent storage remain application configuration.

<a name="goals"></a>

## Goals

- Help platform engineers learn dynamic VM provisioning on their own machine without cloud VM charges.
- Make bootstrap progress, failures, recovery and cleanup understandable.

<a name="project-status"></a>

## 📌 Project status

**Early development.** This independent community project provides an authenticated helper, guest bootstrap adapter, OpenTofu module, Platform manifests and setup commands for local Lima workers. It targets single-host local development, with validated profiles for macOS Apple Silicon/VZ and Ubuntu 24.04 x86_64/QEMU/KVM. Live tests demonstrate workload-driven scaling, consolidation and Platform-managed cleanup; the [autoscaling example](examples/autoscaling/README.md) shows how to reproduce them. Check [GitHub Releases](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/releases) for current download availability. See the [validation record](docs/autoscaling-validation.md) and [roadmap](ROADMAP.md) for evidence and remaining work.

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

<a name="showcase"></a>

## 🎬 Showcase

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
| Host | macOS Apple Silicon, or Ubuntu 24.04 x86_64 with Lima QEMU/KVM. |
| Local tools | Python 3.11 or newer, OpenSSL and Lima; Linux also needs accessible `/dev/kvm` and QEMU. |
| Host cluster | A running Kubernetes cluster accessible with `kubectl`. |
| vCluster Platform | Required for Platform-managed NodeClaims and Terraform NodeProviders. Auto Nodes and Terraform Node Provider are available in the no-cost Free tier; it requires Platform activation/account connectivity but no paid license, trial or credit card. |
| Platform access | Administrator permissions for installation and a logged-in vCluster CLI. |

See the [installation prerequisites](docs/installation.md#prerequisites) for networking and project access requirements. Standalone OSS vCluster needs no Platform connection, but this repository's provider integration depends on Platform APIs; the official [Free tier](https://www.vcluster.com/docs/vcluster/overview/oss-vs-free) can be used without payment or a credit card.

**Release installer status:** platform-labelled Python source archive and no-root installer candidates have passed live install, upgrade and rollback validation on the documented [macOS Apple Silicon](docs/compatibility.md) and [Ubuntu 24.04 x86_64](docs/compatibility.md) reference profiles. Check [GitHub Releases](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/releases) for current download availability; broader host/component compatibility is not implied. If no tagged assets are available, follow the source-checkout steps below. See the [v0.1.0 release notes](CHANGELOG.md) and [release packaging progress](docs/release-packaging.md) for validation evidence and publication scope.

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

The [compatibility matrix](docs/compatibility.md) lists the exact tested macOS and Ubuntu Linux profiles, component versions, unvalidated combinations and Linux worker-reboot limitation. Detailed observations are in the [validation record](docs/autoscaling-validation.md).

Review the [roadmap](ROADMAP.md) for remaining work or follow the [contribution guide](CONTRIBUTING.md) to help.

<a name="checks"></a>

## ✅ Checks

| Badge | What it covers |
| --- | --- |
| Test | Offline unit tests on Ubuntu with Python 3.11–3.14 and macOS with Python 3.13, plus an OpenTofu/HTTPS lifecycle integration using fake Lima. These tests do not create real VMs. |
| Acceptance | Planned: automated live worker creation, registration, scale-down and VM cleanup. Manual live validation is recorded in [docs/autoscaling-validation.md](docs/autoscaling-validation.md). |
| Lint | Ruff checks Python code; the repository checker validates syntax, local Markdown links, image references and text formatting. |
| Security | Bandit scans helper code for medium-severity and higher Python findings. This static scan is not a security certification. |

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
