# Changelog

## [0.1.0] — Experimental

This is the initial experimental release of the Lima NodeProvider for vCluster
Platform. It is intended for trusted, single-host local development, not as a
multi-tenant service or a supported production platform.

### Added

- A vCluster Platform NodeProvider that provisions and removes Lima worker VMs
  through a local authenticated helper and OpenTofu module.
- Platform-managed worker lifecycle, workload-driven scaling, capacity limits,
  helper-side provisioning progress, safe failure guidance, and managed cleanup.
- Versioned macOS Apple Silicon and Ubuntu Linux x86_64 Python source archives,
  a no-root user installer, checksum verification, stable launchers, and
  explicit upgrade/rollback commands.
- Installation, compatibility, security-hardening, troubleshooting, and
  autoscaling documentation, with offline tests and integration checks.

### Validation and scope

- Live install/upgrade/rollback and worker-continuity checks passed on the exact
  macOS Apple Silicon/VZ and Ubuntu 24.04 x86_64/QEMU/KVM reference profiles in
  the [compatibility matrix](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/blob/main/docs/compatibility.md).
  These observations do not guarantee compatibility with other host or
  component versions.
- The published archives are Python source bundles, not self-contained
  executables. Users provide Python, Lima, OpenSSL, host virtualization, a
  reachable Kubernetes cluster, and vCluster Platform access. Follow the
  [installation guide](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/blob/main/docs/installation.md)
  and [release packaging notes](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/blob/main/docs/release-packaging.md).
- Linux worker VMs do not automatically start after a host reboot in the
  tested configuration. Other known limitations and unvalidated combinations
  are listed in the [compatibility matrix](docs/compatibility.md).
- The helper is for trusted local development, uses an installation-wide
  credential, and does not provide per-tenant authorization. The pre-release
  security review is scoped; it is not a penetration test or third-party audit.
- Host firewall rules, Kubernetes Secret encryption and RBAC, and
  Platform/OpenTofu state encryption are administrator responsibilities; this
  project does not configure or verify those controls. Developer
  comprehension/usability testing of the release documentation was not
  performed.
- No supported security-fix branch or guaranteed vulnerability response time
  is provided. See [SECURITY.md](https://github.com/juanroldan1989/vcluster-lima-nodeprovider/blob/main/SECURITY.md)
  for private reporting guidance.
