# Gateway configuration and lifecycle model

This is a conceptual cross-repository contract. Exact wire formats,
configuration publication details, and metadata schema changes require
coordinated implementation review.

## Gateway selection

| Canonical field | Rule |
|---|---|
| `GatewaySelection.aiGatewayEnabled` (`AI_GATEWAY_ENABLED`) | Boolean; default `false`. False preserves direct model routing. True selects native Azure AI Gateway routing for supported model inference. |
| `GatewaySelection.ownershipMode` | Enum `new` or `existing` when enabled. Ignored when disabled; prior ownership state determines cleanup. |
| `GatewaySelection.endpoint` | Required for `existing`; validate correspondence and configured model routes without mutation. |
| `GatewaySelection.resourceId` | Required for `existing`; validate that it identifies the same native Gateway as `endpoint`. |
| `GatewaySelection.backendSubnet` | `backend.subnet` is relevant only for private Gateway-to-backend connectivity. If supplied, it must be delegated to `Microsoft.App/environments` and be in the Gateway region. Do not infer a CIDR size. |
| `GatewaySelection.runtimeConfigurationMode` | `appConfig`, `containerEnv`, or `none` per the existing platform contract. Support only a secure equivalent; fail explicitly if required settings cannot be provided securely. |
| `GatewaySelection.legacyType` (`AI_GATEWAY_TYPE`) | Any supplied value is invalid and fails with an actionable migration message. It is not translated. |
| `GatewaySelection.cleanupOwnership` | Prior Terraform state or the dedicated Bicep deployment stack proves Gateway ownership. Names or tags alone are insufficient to authorize deletion. Agent LZ creates verified least-privilege caller/backend role assignments on enable and does not explicitly delete them on disable; stale assignments may require operator cleanup. |

Do not add sensitive values to selection or metadata. APIM service is not an
Agent LZ Gateway type. No subnet is created, redelegated, or altered.

## Model route

A route identifies the model operation, Gateway endpoint, model alias,
authentication, and verified capability. The enabled route covers Orchestrator
and MCP NL2SQL model inference only. An unsupported or unverified operation
fails without direct fallback.

Foundry IQ Search-to-model remains direct. MCP/Toolbox tool discovery and
invocation remain on their existing transport and authorization path.

## Policy and telemetry

A policy contains a requested model limit only when configured and supported.
An unsupported request fails; absence of a configured limit does not imply
unlimited service quota. A call record contains call outcome and available
caller, workload, agent, model, and token dimensions. Default records exclude
sensitive content. For a `new` Gateway these are OpenTelemetry records in the
workload Log Analytics workspace (`OTelLogs`, `OTelSpans`) and metrics in the
component's managed Azure Monitor workspace, with the Entra caller claims
`tid`, `oid`, `appid` and `azp`; `AI_GATEWAY_TELEMETRY_ENABLED=false` turns
them off.

## Lifecycle

| Transition | Required result |
|---|---|
| disabled to disabled | Preserve direct model behavior. Create no Gateway. If a prior `new` deployment remains in provider ownership state, finish its scoped cleanup idempotently. |
| disabled to new | Provision only after prerequisites and ownership are established. |
| disabled to existing | Verify an administrator-configured Gateway without changing it. |
| enabled `new` to disabled | Restore direct model routing first, then remove only the Agent LZ-owned Gateway. Do not explicitly delete its role assignments; identify and document any stale assignments for operator cleanup. Preserve all Foundry accounts/deployments, resource groups, networks, subnets, private endpoints, and unrelated role assignments. |
| enabled `existing` to disabled | Stop Gateway model calls and preserve the administrator-owned Gateway and its access unchanged. |
| enabled `new` to `existing` | Remove only the prior Agent LZ-owned Gateway; do not explicitly delete its role assignments. Validate and use the administrator-owned Gateway without mutation. |
| partial cleanup failure | Keep direct routing selected, report the failed owned resource, and allow an idempotent retry. Never broaden cleanup or infer ownership. |
| existing Gateway route update | Verify administrator-owned routes without changing the Gateway or its network. |
| retry | Report actual progress and retry safely without adopting or changing an unowned Gateway. |

Terraform state and Bicep deployment-stack ownership must not relax the cleanup
boundary. Bicep uses a Gateway-only deployment stack configured to delete
unmanaged Gateway resources while detaching (never deleting) resource groups.
Terraform removes only its Agent LZ-owned Gateway and retains the role-
assignment resources on disable. Neither provider may use broad resource-group
cleanup or ARM complete mode.

## Configuration migration

`AI_GATEWAY_ENABLED` is the canonical single enablement setting and defaults
to false. The proposed `AI_GATEWAY_TYPE` selector was not shipped on the
current `develop` baseline. Reject any supplied legacy value; do not map
`none`, `aiGateway`, or `apim`. APIM configuration belongs to the separate AI
Gateway Landing Zone.
