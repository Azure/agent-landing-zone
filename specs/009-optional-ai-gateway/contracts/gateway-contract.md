# Proposed native Gateway model-routing contract

This document defines acceptance boundaries, not shipped configuration keys
or an approved wire schema. The implementation must resolve exact parameter,
output, metadata, and consumer shapes before use.

## Selection

| Setting | Required outcome |
|---|---|
| `AI_GATEWAY_ENABLED=false` or absent | Preserve current direct model routing and make no Gateway calls. Create no Gateway. If a previously created Agent LZ-owned Gateway is tracked in `new` mode, restore direct routing before removing only that Gateway. Do not explicitly delete its role assignments; stale assignments may require operator cleanup. |
| `AI_GATEWAY_ENABLED=true`, mode `new` | Create one workload-owned native Azure AI Gateway and register verified supported model backends. |
| `AI_GATEWAY_ENABLED=true`, mode `existing` | Validate supplied native Gateway endpoint/resource ID and administrator-configured routes without changing the Gateway or its network. |
| Any supplied `AI_GATEWAY_TYPE` | Fail configuration validation with an actionable migration message. No alias, translation, or silent direct fallback. |

APIM service is not a selectable provider or mode in Agent LZ. Its separate
ownership boundary is the AI Gateway Landing Zone.

## Runtime route boundaries

The enablement contract applies to Orchestrator model inference and MCP NL2SQL
model inference. Chat and embedding operations must be verified separately;
an unsupported required operation fails closed without direct model fallback.

Foundry IQ Search-to-model remains direct and unchanged. MCP/Toolbox tool
discovery, invocation, transport, and authorization remain unchanged and are
not routed through the Gateway by this contract.

## Runtime publication and identity

When enabled, consumers receive the verified native Gateway model endpoint,
model alias, and supported caller authentication through a secure supported
configuration mode. Standard App Configuration publication uses label
`agent-lz`. Preserve existing direct settings when disabled.

Separate caller-to-Gateway from Gateway-to-model identities and permissions.
Verify token audience and runtime authorization. Prefer managed identity for
the Gateway backend. Gateway-side provider credentials must not reach agent
configuration. Never infer end-user authorization from a service identity or
claimed user header.

## RBAC assignment lifecycle

The caller role (`AI Gateway Models User`) and the backend role (`Foundry
User`) are separate assignments with different principals and scopes. In
`new` mode, Agent LZ creates the verified least-privilege assignments needed
for caller-to-Gateway and Gateway-to-Foundry access. On disable, Agent LZ
deletes only the owned Gateway and does not explicitly delete either
assignment. The backend assignment can remain stale after the Gateway
identity is deleted; the fate of a Gateway-scoped caller assignment on
Gateway deletion must be verified rather than assumed. Document safe manual
cleanup for stale assignments. Existing mode remains read-only.

## Resource lifecycle and network

The deployer owns only a newly created workload Gateway and creates the
verified Gateway-related role assignments needed for it. Disabling routing
removes only the Gateway when its prior Agent LZ ownership is proven; it does
not explicitly delete those assignments. In `existing` mode, disabling stops
calls but does not delete or change the administrator-owned Gateway or its
access. Preserve
Foundry accounts/deployments, resource groups, networks, subnets, private
endpoints, and unrelated role assignments. Bicep uses a Gateway-only
deployment stack with resource deletion enabled and resource-group deletion
detached; Terraform removes only the Gateway from state while retaining its
role-assignment resources on disable. Do not use complete mode or broad
cleanup. If ownership cannot be proven, fail closed. No subnet is created,
redelegated, or altered.

For private backend connectivity, the Gateway ARM schema documents an optional
`backend.subnet` delegated to `Microsoft.App/environments` in the Gateway
region; no CIDR size is documented. Private ingress, Gateway-specific DNS,
preview status, and private end-to-end validation remain blocked until
authoritative Microsoft guidance establishes their prerequisites. Do not
reuse the existing APIM-specific subnet.

## Observability and evidence

Record call outcome and supported attribution without sensitive content by
default. Offline contracts prove behavior of the declared shapes and compiled
graphs. Live evidence proves model routing from the deployed consumers and is
separate from offline tests. Do not represent a public test as private
validation or claim parity from mocks, compilation, or plans.
