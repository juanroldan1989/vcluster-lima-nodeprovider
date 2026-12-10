# Security policy

## Current support scope

This repository contains an experimental local helper, guest bootstrap adapter and Platform integration. Any published runtime release is experimental; there is no supported security-fix branch or guaranteed vulnerability response time. The helper can create VMs and execute Platform-generated worker bootstrap commands under the host user's account; the adapter executes those trusted commands as root inside the guest.

The initial scope is trusted local development. An authenticated helper connection does not by itself provide per-tenant authorization or make the service suitable for untrusted public exposure.

## Reporting a vulnerability

If GitHub private vulnerability reporting is enabled for this repository, use [Report a vulnerability](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/security/advisories/new).

Otherwise, use a private contact method on the [maintainer's profile](https://github.com/juanroldan1989). If no private method is available, open an issue asking how to send a private report, without publishing the vulnerability details or credentials. Enabling private vulnerability reporting is a repository setting and is not enabled by adding this file.

Include the affected revision, prerequisites, impact and a minimal reproduction using synthetic data. Do not send working join tokens, API passwords, private keys, kubeconfigs, or unredacted bootstrap logs. There is no guaranteed response time or paid support arrangement.

## Handling local state

Keep generated credentials, private keys, Terraform/OpenTofu state, ownership records, VM disks and runtime logs out of version control. [.gitignore](.gitignore) establishes exclusions; it is not a secret scanner.

Marking a Terraform value sensitive redacts its display but does not remove it from state. Preserve ownership records while managed workers exist and remove workers through their managed lifecycle before tearing down Platform. The [local helper guide](docs/local-helper.md) documents the current authentication, synchronous API, private state and bootstrap boundaries. The [installation guide](docs/installation.md#private-files-and-credentials) describes generated artifacts, certificate trust and the provider-labelled credential Secret. Setup refuses to overwrite Platform resources belonging to another installation.

Follow the [deployment hardening checklist](docs/security-hardening.md) to restrict helper network access and protect cluster Secrets and Platform/OpenTofu state. In-place helper-password rotation and automatic certificate renewal are not supported.

See the dated [pre-release security review](docs/security-review.md) for the reviewed credential path, verified controls, residual risks and rotation limitations. It is a scoped code/documentation review, not a penetration test or third-party audit.
