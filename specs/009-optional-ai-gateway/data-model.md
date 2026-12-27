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
| `GatewaySelection.backendSubnet` | Effective ID for `new` only: validated external reference or foundation allocation. Required for private `new`, independent of the PE subnet. |
| `GatewaySelection.runtimeConfigurationMode` | Enabled Gateway routing requires `appConfig`. Reject other modes before route changes. |
| `GatewaySelection.legacyType` (`AI_GATEWAY_TYPE`) | Any supplied value is invalid and fails with an actionable migration message. It is not translated. |
| `GatewaySelection.cleanupOwnership` | Prior Terraform state or the dedicated Bicep deployment stack proves Gateway ownership. Names or tags alone are insufficient to authorize deletion. Agent LZ creates verified least-privilege caller/backend role assignments on enable and does not explicitly delete them on disable; stale assignments may require operator cleanup. |

Do not add sensitive values to selection or metadata. APIM service is not an
Agent LZ Gateway type. An existing APIM reservation is never an outbound allocation.

## Durable lifecycle state

| Entity | Identity and transitions |
|---|---|
| Outbound allocation | Bind environment, provider, subscription, VNet, subnet name, prefix and NSG. Absent → creation intent → verified managed ID → retained → reused. Record intent before apply and reconcile partial creation against provider ownership on retry. A supplied ID is a read-only reference, not a managed allocation. Never copy a managed ID back into `AI_GATEWAY_BACKEND_SUBNET_ID`. |
| Hosted publication | Scope by project, publication name, published version and verified runtime principal. `both` has two records. Absence before first deployment is distinct from an inaccessible publication or invalid identity. Reconcile each principal, role and scope independently. |
| Route transition | Bind a pending drain to the prior Gateway, published caller set and intended route before updating settings. Pending → configuration verified → old compute stopped or explicitly confirmed → cleanup eligible. Resume pending work on retry, even with a false flag. A stale confirmation cannot authorize a different transition. |

Resolve conflicts before mutation. If a previous deployment lacks trustworthy
ownership evidence, preserve its resources and require explicit recovery.
Store only non-secret identifiers and progress, never bearer tokens or
conversation content. Do not use the removal of a Gateway as a signal to
release the network allocation.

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
| disabled to disabled | Preserve direct model behavior. Create no Gateway. Resume any prior drain before finishing scoped cleanup idempotently. |
| disabled to new | Provision only after prerequisites and ownership are established. |
| disabled to existing | Verify an administrator-configured Gateway without changing it. |
| enabled `new` to disabled | Restore direct routing and drain old callers before removing the owned Gateway and its resources. Retain the outbound allocation, Foundry, resource groups, unrelated PEs and role assignments. Report stale grants for operator cleanup. |
| enabled `existing` to disabled | Stop Gateway model calls and preserve the administrator-owned Gateway and its access unchanged. |
| enabled `new` to `existing` | Validate the destination, confirm old callers have left the previous route, and remove only the prior owned Gateway resources. Retain network and grants. Never use a direct route to mask an enabled failure. |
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
