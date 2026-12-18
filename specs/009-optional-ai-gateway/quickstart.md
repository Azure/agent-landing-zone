# Validation guide

This guide describes validation after implementation. It does not claim that
the feature is implemented, deployed, or live-validated.

## Prerequisites

- The native-only specification and ADR have been reviewed and merged before
  implementation begins.
- Agent LZ, Orchestrator, and MCP changes use a compatible component
  combination; the exact pins are recorded from `manifest.json` and the
  component PRs.
- Existing repository toolchains and the committed Terraform provider lock
  and module pins are used. Do not add credentials or generated environment
  values to source.
- Explicit authorization is required before creating, changing, or deleting
  Azure resources or running live Azure validation.
- Private Gateway ingress and Gateway-specific DNS remain blocked until
  authoritative Microsoft guidance establishes the supported setup. Do not
  create, redelegate, or alter subnets.

## Offline validation

From the Agent LZ repository root, after focused tests have been added:

```powershell
pwsh -NoProfile -File infra\tests\Invoke-OfflineContracts.ps1
terraform -chdir=infra\terraform fmt -check
terraform -chdir=infra\terraform init -backend=false -lockfile=readonly
terraform -chdir=infra\terraform validate
terraform -chdir=infra\terraform test
python -m pytest tests\test_deployment_inputs.py tests\test_deployment_modes.py -q
```

Run the relevant existing hook checks for both PowerShell and shell if
lifecycle hooks change. In `Azure/agent-app-orchestrator`, run the focused
native runtime tests covering `src/native/agent.py` and `src/native/config.py`.
In `Azure/agent-app-mcp`, run the focused NL2SQL model runtime tests in
`tests/test_models_runtime.py`.

Verify the contract matrix: default/false direct routing; true new/existing
Gateway routing; explicit rejection of every legacy `AI_GATEWAY_TYPE` value;
no direct fallback; unchanged Foundry IQ Search-to-model; unchanged
MCP/Toolbox tool transport; and the same supported defaults and behavior in
Bicep and Terraform. Confirm the Terraform suite discovers the intended tests
and reports a nonzero test count. Offline checks do not prove deployed Azure
parity or private connectivity.

## Live acceptance gate

Run only after explicit user authorization and after the required
Gateway-specific service, identity, and network prerequisites are
authoritatively established.

1. Record approved target, Gateway ownership mode, region, non-sensitive
   resource identifiers, and exact component commits/tags. Do not publish
   private environment names or credentials.
2. With the setting omitted/false, verify direct model behavior and absence of
   Gateway calls/resources.
3. For each supported model operation, verify the enabled route through a
   new and an administrator-configured existing Gateway. Confirm the existing
   Gateway and its network are not changed.
4. Verify caller authentication, Gateway-to-model identity, backend
   credential isolation, call/outcome telemetry, and supported configured
   limits.
5. Verify Foundry IQ Search-to-model and MCP/Toolbox tool transport remain
   unchanged.
6. Test disablement, retry, retention, rollback, and separately authorized
   Gateway cleanup.
7. Keep private ingress and private validation marked blocked until the
   Gateway-specific inbound Private Link and DNS evidence gate is resolved.

A public smoke test, mock, deployment success, or DNS lookup alone is not
private validation. Record missing prerequisites as blocked, not passed.
