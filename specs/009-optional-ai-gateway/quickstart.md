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
  Azure resources or running live Azure validation. In the proposed lifecycle,
  an operator-initiated disable in `new` mode deletes only resources proven to
  be owned by this feature; this specification work authorizes no Azure change.
- Private Gateway ingress (`networkIsolation=true`) requires the approved
  `Microsoft.Network/AllowPrivateEndpoints` preview feature, an existing
  private-endpoint subnet, and [managed or supplied egress](contracts/gateway-contract.md).
  Do not register the feature, convert an APIM reservation or alter a supplied subnet.
- Agent LZ creates verified caller/backend RBAC assignments when enabling
  `new` mode but does not explicitly delete them on disable. Verify how Azure
  handles a Gateway-scoped assignment when deleting its Gateway; identify any
  stale Foundry-scope assignment and document operator cleanup. Do not claim
  provider parity until both implementations retain assignment state.

## Offline validation

For the Hosted amendment, start with these focused checks from the Agent LZ
root after implementation. Mock Azure calls; no full deployment is required.

```powershell
python -m pytest -q tests\test_ai_gateway.py tests\test_ai_gateway_lifecycle.py tests\test_deployment_inputs.py tests\test_hosted_access.py tests\test_subnet_provider_preflight.py
```

| Scenario | Expected outcome |
|---|---|
| Fresh disabled, public or `existing` | No automatic outbound allocation or APIM reservation. |
| Private `new`, no external ID | With creation enabled, provision once without a future identity or manual ID. Use the managed ID on the first Gateway request. With creation disabled and no retained allocation, return a corrective error. |
| Supplied ID, legacy reservation or partial network creation | No duplicate, conversion or implicit adoption. Reject conflicting scope, occupied subnet, delegation, region or prefix. Retry only verified intent. |
| Enabled → disabled → enabled | Use prior state, not three independent fresh plans. Keep subnet and NSG IDs and verify no deletion or replacement in either provider. |
| Hosted without MCP, then `both` | One then two distinct grants on the correct workspace. Recover a failed second grant and recreate missing grants on reprovision. `existing` reports only. |
| Hosted with private Gateway (`new`, `existing`, or unknown existing network status) | Offline preflight rejects before route publication; public Hosted and private Container Apps remain allowed. This blocker is removed only after the evidence in FR-028 is recorded. |
| Mixed callers, changed host, interrupted disable | Page sessions across users, stop old compute and refresh replicas. Inject partial visibility and timeout after the flag changes. Block deletion and resume on retry. |
| Invalid Search mode, token error, denied request or timeout | Reject invalid inputs before switching; runtime makes zero direct calls on enabled failure. |

Use the existing compiled Gateway and subnet contracts and mock-provider
`ai_gateway.tftest.hcl` and `networking.tftest.hcl` tests. Check matching
PowerShell and shell behavior. Broader repository checks, when required:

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
Bicep and Terraform. Add a configuration regression proving the independent
local model-deployment setting is unchanged. Add lifecycle regressions proving
a disable in `new` mode restores direct routing before deleting only the
stack/state-owned Gateway and does not explicitly delete role assignments.
Verify and document stale-assignment behavior while preserving Foundry
accounts/deployments, resource groups, networks, subnets, unrelated private endpoints,
and unrelated role assignments. Prove disabling
`existing` mode does not delete or modify its administrator-owned Gateway or
access. Confirm the Terraform suite discovers the intended tests and reports
a nonzero test count. Offline checks do not prove deployed Azure parity or
private connectivity.

## Separately authorized live evidence

For the Hosted amendment, limit any approved smoke test to a temporary
resource group with one public Gateway and minimal Hosted publication.
Check an authenticated streaming call, stop the session and verify a new
execution reads the changed route. Remove only the approved temporary
resources. This does not establish private connectivity, deployed parity
or the standard release promotion checks.

To establish Hosted-to-private-Gateway support, use a separately authorized,
minimal smoke test with one Hosted publication and one private Gateway
endpoint. Confirm the Gateway hostname resolves to the endpoint's private IP
from the Hosted execution and that an authenticated model inference succeeds
through that endpoint. Record sanitized evidence in `research.md`. Do not
provision the full Agent LZ for this test; until evidence is recorded, keep
the Hosted/private combination blocked.

The broader scenarios below describe the original acceptance matrix;
they are not prerequisites for local amendment checks.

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
   limits. For a `new` Gateway, confirm the `appinsights` telemetry exporter
   is `Succeeded` with `payloadCapture=false` and that
   `OTelLogs | take 10` in the workload workspace shows the call with caller
   claims and no message content.
5. Verify Foundry IQ Search-to-model and MCP/Toolbox tool transport remain
   unchanged.
6. In `new` mode, disable routing and verify direct configuration is active
   before the Gateway-only Bicep deployment stack or Terraform state removes
   the owned Gateway. Verify that Agent LZ does not explicitly delete role
   assignments; record any stale assignment and its manual cleanup procedure.
   Verify Foundry accounts and deployments, resource groups, networks,
   subnets, unrelated private endpoints, unrelated role assignments, and other
   resources remain unchanged. In `existing` mode, verify disablement leaves
   the administrator-owned Gateway and its access unchanged. Exercise
   partial-cleanup retry, mode changes, and rollback; fail closed if ownership
   is not proven. Do not run this step until the spec-only PR is reviewed and
   merged and Azure validation is separately authorized.
7. Private ingress: with the feature `Registered`, provision `new` mode with
   `NETWORK_ISOLATION=true`. Verify public network access is `Disabled`, the
   endpoint connection is `Approved`, the zone matches `requiredZoneNames`,
   the Gateway hostname resolves to the endpoint IP from the VNet, a call from
   the public internet is rejected, and Orchestrator/MCP calls from the VNet
   succeed. Disable and verify the endpoint, zone and link are removed with the
   Gateway while the subnet and VNet are unchanged. For hub-owned DNS, repeat
   with `azd env set EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID <zone-id>`
   (a zone already linked to the VNet): the zone group must reference that
   zone, no zone or link is created, and disabling leaves the zone intact.

A public smoke test, mock, deployment success, or DNS lookup alone is not
private validation. Record missing prerequisites as blocked, not passed.

## Validation status (2026-12-22)

Executed, with evidence in `research.md`:

- Offline: the [umbrella quality gate](https://github.com/Azure/agent-landing-zone/actions/runs/51155079297)
  passed at `009117f`, including the compiled Bicep contracts and Windows/Linux
  Terraform and deployment/hook jobs. Focused checks covered 20 Gateway
  Terraform scenarios, 34 Bicep assertions and 228 Python tests for the
  resolver, policies, lifecycle (`prepare`/`reconcile`) and inputs.
- Live, resource-pattern level, in temporary resource groups:
  - Bicep: Gateway-only stack in two passes, with roles outside the stack.
  - Terraform: state-owned Gateway with PUT-only roles.
  - Calls: chat, Responses, and embeddings.
  - Limits and audience: request limit and caller audience enforced.
  - Disable: removes only Gateway resources, with no role-assignment DELETE.

Not yet executed:

- A full `azd provision` of the Agent LZ topology in `new` and `existing` mode.
- Steps 2, 3 and 5 against the deployed Orchestrator and MCP. The component
  PRs pass their own CI, but those checks do not prove integrated routing.
- Partial-cleanup retry and rollback on a full deployment.
- Private ingress (step 7): implemented and covered offline (Terraform runs,
  Bicep contract, lifecycle tests). Live endpoint creation is blocked: the
  `Microsoft.Network/AllowPrivateEndpoints` preview feature is `Pending`
  (`ApprovalRequired`) on the validation subscription. Verified live: the
  Gateway Private Link resource (group `Gateway`, zone
  `privatelink.eastus2-01.ai.gateway.azure.com`) and switching public network
  access to `Disabled`. Deliver the implementation with the prerequisite
  intact; only the live private test (T034) is deferred. Subscriptions that
  lack the feature fail closed, without public ingress as a fallback.
