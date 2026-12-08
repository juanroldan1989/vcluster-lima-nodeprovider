# Pre-release security review

**Review date:** 2026-12-08

**Source revision:** `7136c1b`
**Review type:** scoped manual review of repository source, templates, tests and security documentation, supported by the offline suite and Bandit. This is not a third-party audit, penetration test, production approval or review of the upstream vCluster Platform, OpenTofu, Terraform provider, Lima, Kubernetes or host operating system.

## Scope and data flow

The review followed the provider password, registration payload and ownership state through these boundaries:

1. `helper/manage.py` creates a random per-installation API password, private TLS key/certificate, generated manifests and a Kubernetes Secret manifest. The local prepared directory is mode `0700`; generated files are mode `0600`.
2. `deploy` applies the provider credential Secret from standard input. The Platform Terraform runner obtains `REST_API_PASSWORD` from the provider-labelled Secret. The REST provider uses HTTPS, the prepared CA, Basic authentication and `debug = false`.
3. The Terraform resource contains Platform-generated `user_data`. It is marked sensitive, sent to the helper over TLS, and passed by the helper to `limactl` through standard input—not a command-line argument. Sensitive Terraform values can still be persisted in Platform/OpenTofu state.
4. The helper authenticates every API route before reading request bodies, compares the password with `hmac.compare_digest`, validates request fields and worker sizing, and saves ownership metadata without saving `user_data`.
5. The guest adapter executes trusted Platform bootstrap data as root in the worker VM. Guest stdout/stderr go to `/var/log/vcluster-lima-bootstrap.log`, which is created mode `0600` and may contain registration credentials. Host-side subprocess output is captured and suppressed from API errors/logs.
6. Managed teardown removes tenants and workers before deleting the provider Secret and generated local files. Failed or incomplete cleanup preserves private state for retry.

## Controls verified

- **Authentication and transport:** TLS 1.2 or newer; Basic Auth over TLS; random token generation; constant-time password comparison; unauthenticated requests are rejected before mutations. The generated certificate is self-signed, includes the configured endpoint in its SAN and is pinned as the REST client's root CA. The host-side check verifies authenticated access from Platform.
- **Credential handling:** password and private key are kept in the private prepared directory; the password is not embedded in provider Terraform source or printed in CLI arguments. The Secret is installed without a credential-bearing last-applied annotation. Bootstrap data is excluded from ownership records and helper responses.
- **Input and ownership:** request size and fields are constrained; node IDs and VM names are validated; sizing must match configuration; operations use explicit subprocess argument arrays; destructive VM deletion requires a matching ownership record. Helper operations are serialized.
- **Diagnostics:** HTTP request logging is suppressed; subprocess output is withheld because it can contain registration secrets; errors are generic. Guest bootstrap logs are explicitly documented as sensitive.
- **Local state and cleanup:** `.gitignore` excludes generated private state, Terraform/OpenTofu state and kubeconfigs; generated files have restrictive modes; teardown checks ownership, retains state until managed resources disappear and removes only known generated files.
- **Static/test evidence:** on the review date, `python3 -m unittest discover -s tests -q` passed 113 tests; `python3 scripts/check_repository.py` and `git diff --check` passed; `bandit -r helper -ll` reported zero medium/high findings. These checks do not prove the absence of security defects.

## Findings and residual risks

| Priority | Finding | Impact and required boundary |
| --- | --- | --- |
| **High if network boundary is violated** | The helper defaults to `0.0.0.0` so Platform can reach it. It has one installation-wide password and no per-tenant authorization or application firewall. Anyone who obtains the password can use the helper's worker lifecycle API across that installation. | This is for trusted single-host development only. Restrict the helper port at the host/network firewall to the necessary Platform/cluster traffic; do not expose it to the Internet or untrusted networks. Authentication is not a substitute for network isolation. |
| **High operational sensitivity** | The password is present in a Kubernetes Opaque Secret, and Platform/OpenTofu state can retain sensitive Terraform inputs including registration data. Kubernetes Secret encoding alone is not encryption at rest; `sensitive(...)` redacts presentation but does not remove values from state. | Restrict Secret and state-backend access, enable and verify encryption at rest and protect state backups. Do not publish state, Secret manifests, kubeconfigs or generated credential files. |
| **Medium operational limitation** | There is no supported in-place API-password rotation procedure. Repeated preparation intentionally preserves the existing token. The self-signed certificate is valid for 365 days; renewal is not automatic, and preparation rejects an expired certificate rather than silently replacing a live identity. | Plan a controlled replacement/migration before compromise or expiry. Do not edit the token or certificate while workers depend on the installation. A safe rotation runbook and automated certificate renewal are follow-up work. |
| **Medium trust-boundary limitation** | The Platform-provided bootstrap is executed as root inside a worker. Its output can contain registration credentials and is retained in the guest's root-readable log and VM disk. The host does not persist the payload in ownership records, but Platform state may retain it. | Treat Platform, its state backend and bootstrap source as trusted administrators. Inspect logs only locally and privately; never attach them to public issues. Guest bootstrap is not a sandbox for untrusted scripts. |
| **Low-to-medium lifecycle limitation** | Deleting a Lima VM through managed cleanup is not a guarantee of secure erasure of prior disk blocks, snapshots, backups or host storage. Cleanup also does not rotate credentials in external systems. | Protect host storage and backups, and separately revoke/rotate any external registration credential if compromise is suspected. |

The guest's `curl --insecure` call is only a connectivity probe to the Platform hostname and does not send the registration payload. It is not server-identity validation. The actual registration commands supplied through `user_data` must validate their TLS peer as appropriate; the repository cannot establish that for arbitrary Platform-generated input without inspecting the live payload.

## Review disposition

No release-blocking implementation defect was identified in the reviewed credential path for the documented trusted-local-development scope. The wildcard listener, single installation-wide credential, sensitive Platform state, guest root execution and lack of in-place rotation are material scope limitations—not approval for a public, shared or production deployment. The [deployment hardening checklist](security-hardening.md) makes the required host firewall, Secret/state access, encryption-at-rest and rotation boundaries explicit. The review checkbox records that this scoped review was performed; it does not mean the residual risks are eliminated or that external host/cluster controls have been configured.

## Files reviewed

The review covered [helper/manage.py](../helper/manage.py), [helper/server.py](../helper/server.py), [helper/guest_bootstrap.py](../helper/guest_bootstrap.py), [helper/cleanup.py](../helper/cleanup.py), [the Terraform node module](../terraform/node/main.tf.tmpl), [the NodeProvider manifest](../platform/node-provider.yaml.tmpl), [the tenant template](../platform/tenant-template.yaml.tmpl), [API tests](../tests/test_api.py), [process lifecycle tests](../tests/test_commands.py), [Platform integration tests](../tests/integration_platform.py), [installation guidance](installation.md), [helper contract](local-helper.md), [troubleshooting](troubleshooting.md), [SECURITY.md](../SECURITY.md) and [.gitignore](../.gitignore).
