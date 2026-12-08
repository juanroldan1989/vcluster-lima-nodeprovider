# Deployment security hardening

This project is intended for trusted, single-host local development. The helper uses a wildcard listener by default so Platform can reach it. It has one installation-wide credential and does not provide per-tenant authorization. Do not expose it to the Internet, a shared/untrusted network or an untrusted Platform cluster.

This repository does **not** configure the host firewall, Kubernetes encryption at rest, Platform/OpenTofu state-backend encryption or cluster RBAC. The host/cluster administrator must verify these controls before using the provider.

## Verify the target environment

This repository does not inspect or configure the active host firewall, Kubernetes Secret encryption, Platform/OpenTofu state-backend encryption or cluster RBAC. Verify them for each deployment; do not treat this checklist as evidence that an environment is already hardened. Confirm the Platform traffic's source as observed by the host before choosing a firewall allowlist because Pod traffic may be SNATed. No firewall, Kubernetes or Platform settings are changed by this project.

## Restrict helper network access

1. Determine the prepared helper port from the private configuration (default `18443`) and the Platform Pod's actual source address as observed by the host. Pod traffic may be SNATed to a node address; do not assume the PodCIDR is the source.
2. Configure the host firewall to allow inbound TCP to that port only from the verified Platform/cluster source address or narrowly scoped source CIDR. Deny other sources. Keep required host administration access (for example SSH) and local loopback intact.
3. Keep the listener's default wildcard binding only when the firewall policy is active and tested. If the firewall is disabled or the source cannot be verified, do not start the helper on an untrusted network. Changing the listener to loopback is not a substitute unless Platform has a separately configured secure route to it.
4. From Platform, run `./setup.sh check` and confirm authenticated TLS works. From a host outside the allowed source network, confirm the helper port is unreachable. Recheck after Pod, node, CIDR, routing or firewall changes.

Use the host's supported firewall manager and its documented rule-ordering procedure. Do not enable a firewall, reset its rules or change the default inbound policy on a remote host until you have confirmed the administration path and a recovery route; a mistaken rule can disconnect the host or Platform.

## Protect cluster Secrets and Platform state

- Enable and verify Kubernetes API encryption at rest for Secrets using the cluster's supported mechanism. For K3s, verify the `secrets-encrypt` feature is enabled and that existing Secret data has been re-encrypted; do not assume default cluster settings provide encryption.
- Restrict `get`, `list` and `watch` access to the provider credential Secret to the Platform components that require it and authorized administrators. Avoid broad user/group bindings and do not export Secret values for troubleshooting.
- Identify where the Platform Terraform/OpenTofu backend stores resource state. Restrict state read/write access to the Platform runner and authorized administrators, enable encryption at rest for state and backups, and apply the same retention/access controls to replicas and snapshots.
- `sensitive(...)` hides a value from normal command output; it does not remove `user_data` or registration credentials from state. Treat state and backups as credentials. The Kubernetes Opaque Secret is base64-encoded at the API boundary, not inherently encrypted by that encoding.

## Credential, certificate and incident limitations

- The helper API password is installation-wide. There is no supported in-place password-rotation procedure; running `prepare` again with the same private directory deliberately preserves the token. Plan a controlled replacement/migration before compromise. Do not delete ownership state or rotate credentials while managed workers still depend on the installation.
- The generated self-signed certificate expires after 365 days. Renewal is not automatic, and preparation will not silently replace an expired or active installation identity. Schedule a controlled provider/tenant migration before expiry.
- If compromise is suspected, first restrict network access to the helper and preserve private state for investigation. Do not assume reinstalling or repeating `prepare` rotates the existing token. Revoke or rotate external registration credentials separately through their owning system and plan cleanup/migration through the managed Platform lifecycle.
- Host state, Terraform/OpenTofu state, Kubernetes Secrets, guest bootstrap logs and VM disks may contain or retain sensitive material. Teardown is ownership-aware cleanup, not guaranteed cryptographic erasure of disk blocks, snapshots or backups.

See the [pre-release security review](security-review.md) for the code-level data-flow review, and [SECURITY.md](../SECURITY.md) for the project's reporting policy.
