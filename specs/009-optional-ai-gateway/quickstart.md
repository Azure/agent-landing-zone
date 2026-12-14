# Validation guide

This guide describes future validation after implementation. It does not claim
these checks have been executed or that any gateway integration exists today.

## Prerequisites

- An approved specification and ADR, coordinated component changes and an
  authorized Azure test subscription and operator.
- Existing repository toolchain, locked Terraform providers and Bicep registry
  dependencies. No credentials or generated environment values in source.
- For private standalone AI Gateway validation, inbound Private Link preview
  enabled in the subscription and private client connectivity. If unavailable,
  record the private result as blocked.
- A disposable test workload and explicit permission before creating, changing
  or deleting any Azure resources. An existing centralized gateway and its
  network remain administrator-owned.

## Offline provider and shared checks

From the repository root, after the implementation has added focused tests:

```powershell
pwsh -NoProfile -File infra\tests\Invoke-OfflineContracts.ps1
terraform -chdir=infra\terraform fmt -check
terraform -chdir=infra\terraform init -backend=false -lockfile=readonly
terraform -chdir=infra\terraform validate
terraform -chdir=infra\terraform test
python -m pytest tests\test_terraform_interface.py -q
```

Run the relevant component tests and both PowerShell and shell hook tests
identified by the implementation. Confirm Terraform discovers the intended
tests and produces a nonzero test count. Verify the matrix in
[gateway-contract.md](contracts/gateway-contract.md), fail-closed access,
retention on `none`, direct-route rejection, identity, limits and telemetry.
These checks do not prove deployed Azure parity.

## Live acceptance

1. Record approved target, product, mode, provider, region, network settings,
   non-sensitive resource identifiers and exact component commits or tags.
   Never publish private environment names or credentials.
2. With no gateway and with type `none`, verify the current runtime behavior
   and absence of gateway creation.
3. For each product and each provider, test new and existing ownership modes
   against administrator-prepared backends. Confirm no mutation of an existing
   gateway. Exercise authorized and unauthorized model and MCP paths.
4. In a private environment, resolve the gateway hostname privately and verify
   public ingress is disabled. From the deployed agent, perform one model call,
   MCP discovery and one MCP invocation. Record each result separately.
5. Verify user-specific MCP denial, gateway-side credential isolation,
   available call/outcome telemetry and configured supported limits. Record
   unavailable dimensions and blocked or unsupported capabilities explicitly.
6. Test non-isolated connectivity independently. Verify safe update, retry,
   retention when selecting `none`, rollback and separately authorized cleanup.

If any prerequisite or operation fails, record the affected row as blocked or
failed with evidence. A public smoke test, mock, deployment success or DNS
lookup alone does not establish private validation.
