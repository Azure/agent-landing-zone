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

Both `hosted` and `container_apps` use `https://ai.gateway.azure.com/.default`
and the Gateway `/default/models/openai/v1` route. Reject effective
`SEARCH_RETRIEVAL_ENABLED=true` with Gateway routing during provisioning and
at runtime; this is not a ban on provisioning Search. Require `appConfig`,
one chat alias and one embedding alias. Validate Hosted prerequisites,
including distinct selected publication names, without requiring the future
image digest, endpoints, identities or MCP at first provision.

Private Gateway reachability from a Hosted publication is unverified. Until
authoritative service support and minimum authorized evidence are recorded,
reject that host/network pairing before publishing or changing routes. This
does not block public Hosted or private Container Apps; an enabled runtime
failure never falls back to direct inference.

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

For each Hosted publication, verify project and version before using
`instance_identity.principal_id`. In `new` mode the only added role is
`AI Gateway Models User` (`a6b68e3d-a1f0-4c60-8678-237c050cf4ea`) on
`<verified-workload-gateway-id>/workspaces/default`. Verify subscription,
Foundry resource group and Gateway name. Reconcile by principal, role and
scope; retry transient propagation errors within a bound. Defer only confirmed
absence before publication. Do not announce partial success in `both`.
In `existing` mode report IDs, role and scope to the administrator, with no
grant writes or deploy-time grant requirement. Denied inference fails closed.

## Caller transition

Before disablement, record all prior callers, including a previous host or
publication mode. Write and read back `AI_GATEWAY_ENABLED=false` and an empty
`AI_GATEWAY_ENDPOINT` under `agent-lz`. Restart and verify fresh Container
Apps replicas. Persist the transition in `AI_GATEWAY_DRAIN_STATE` before
changing route settings. For each prior Hosted publication, with cross-user
management access, page through
`GET /agents/{name}/endpoint/sessions` for each old Hosted publication.
Stop old compute via `POST /agents/{name}/endpoint/sessions/{id}:stop`
without deleting sessions and confirm terminal states. Recheck for remaining
old compute before cleanup. Keep the drain record until post-provision
reconciliation succeeds so a failed provision resumes the same transition.
Stop can interrupt active work. Because stopping a snapshot of sessions does
not prevent new sessions from starting, Hosted cleanup also requires the
operator to independently verify that every publication no longer routes to
the previous Gateway and set `AI_GATEWAY_DIRECT_ROUTE_CONFIRMED=true` for a
retry of the recorded transition. Confirmation is not accepted on the first
attempt of a new Hosted transition. Without confirmation, provisioning stops
before Gateway cleanup. If the confirmation was already `true` when the
transition began, set it to `false` and retry first; independently verify the
current transition, then set it to `true` on a subsequent retry. This prevents
a previous confirmation from authorizing a later transition.

Missing visibility, partial results, errors or timeout must stop cleanup for
both providers. Retry the recorded transition, not just the published flag.
`AI_GATEWAY_DIRECT_ROUTE_CONFIRMED=true` requires independent confirmation
of all callers for this disablement; it cannot waive ownership checks or
authorize fallback on an enabled route.

## Resource lifecycle and network

The deployer owns only a newly created workload Gateway and creates the
verified Gateway-related role assignments needed for it. Disabling routing
removes only the Gateway when its prior Agent LZ ownership is proven; it does
not explicitly delete those assignments. In `existing` mode, disabling stops
calls but does not delete or change the administrator-owned Gateway or its
access. Preserve
Foundry accounts/deployments, resource groups, networks, subnets, unrelated
private endpoints and role assignments. Bicep uses a Gateway-only
deployment stack with resource deletion enabled and resource-group deletion
detached; Terraform removes only the Gateway from state while retaining its
role-assignment resources on disable. Do not use complete mode or broad
cleanup. If ownership cannot be proven, fail closed.

### Outbound selection, in precedence order

| Input or prior state | Result |
|---|---|
| Disabled or `existing` | No new allocation or backend attachment. Preserve retained network resources. Reject a backend ID in `existing`. |
| `new` with `AI_GATEWAY_BACKEND_SUBNET_ID` | Validate this ID read-only. Never silently substitute, modify or duplicate a supplied subnet. |
| Public `new` without ID | No automatic outbound allocation or attachment. |
| Private `new` with verified managed allocation | Reuse the recorded ID. Conflicting ownership or attempted implicit replacement blocks apply. |
| First private `new` with `DEPLOY_SUBNETS=true` and `DEPLOY_AI_GATEWAY_SUBNET=true` (defaults) | Foundation creates `AZURE_AI_GATEWAY_SUBNET_NAME` (`ai-gateway-subnet`) and NSG using `AZURE_AI_GATEWAY_SUBNET_PREFIX` (`192.168.5.0/24`). Pass its actual ID at Gateway creation in the same `azd provision`. |
| No eligible source | Fail before changing routing. Identify the disabled creation control or required external ID. |

Require a dedicated subnet delegated only to `Microsoft.App/environments`
in the Gateway region. Validate the resource ID, deployment identity's access,
managed address space, conflicts, NSG and network ownership. Apply subscription
scope restrictions only when required by the current Gateway API; do not
assume a same-subscription requirement. Do not infer an APIM minimum, adopt
an existing reservation or share the Hosted, Container Apps or PE subnets.
The foundation owns managed egress independently of the Gateway removal set.

Private ingress (`networkIsolation=true`, `new` mode only):

| Element | Contract |
|---|---|
| Gateway | `publicNetworkAccess: Disabled`; backend subnet required |
| Private endpoint | `pe-<gatewayName>` in the Gateway resource group, existing landing-zone private-endpoint subnet, group `Gateway` |
| Private DNS zone | Name read from the Gateway Private Link resource `requiredZoneNames` (`privatelink.<cluster>.ai.gateway.azure.com`); Gateway-owned, in the Gateway resource group, linked to the spoke VNet; omitted with `policyManagedPrivateDns=true` or an existing zone |
| Existing DNS zone | Optional azd environment value `EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID` (no `main.bicep` parameter). Must be a `privatelink.<cluster>.ai.gateway.azure.com` zone ID. Only referenced by the zone group; never created, linked or deleted. Rejected when the Gateway is disabled, not private `new` mode, or with `policyManagedPrivateDns=true` |
| DNS zone group | `aiGatewayDnsZoneGroup` on the endpoint, pointing to the created or existing zone; omitted with `policyManagedPrivateDns=true` |
| Preview gate | `Microsoft.Network/AllowPrivateEndpoints` must be `Registered`; otherwise fail closed before creating the Gateway; never registered by Agent LZ |
| Lifecycle | Remove only Gateway-owned endpoint and DNS resources with the Gateway. Retain the outbound subnet, NSG, PE subnet, Foundry PE, VNet and hub-owned DNS. |

Clients keep using the Gateway hostname; private DNS resolves it to the
endpoint IP from linked networks. Peered or on-premises networks need their own
zone link or DNS forwarding.

## Observability and evidence

A `new` Gateway exports OpenTelemetry metrics, logs and traces to the workload Log Analytics workspace when one is deployed. `AI_GATEWAY_TELEMETRY_ENABLED` (azd environment, default `true`) turns it off with `false`; `true` is rejected for a disabled or `existing` Gateway, whose telemetry the owner manages.

| Item | Contract |
|---|---|
| Destination | Gateway-owned `<gateway>-insights` Application Insights component with OTLP ingestion (`AzureMonitorWorkspaceIngestionMode=Enabled`) on the workload workspace. Bicep: in the Gateway-only stack; Terraform: `azapi_resource.ai_gateway_telemetry`. Removed with the Gateway; Azure removes its managed resource group (Data Collection Rule, endpoint and Azure Monitor workspace). |
| Exporter | `aigateways/workspaces/default/telemetryExporters/appinsights`, type `OpenTelemetry`, `payloadCapture=false`, managed-identity audience `https://monitor.azure.com`. Created by the shared post-provision lifecycle for both providers, after the component reports its OTLP endpoints (up to 15 minutes; otherwise provisioning fails with a rerun instruction). Removed with the Gateway. |
| Identity | Gateway system identity gets Monitoring Metrics Publisher on the managed Data Collection Rule through the role assignment API (the rule's deny assignment blocks template deployments). It is removed with the rule. |
| Attribution | Entra caller claims `tid`, `oid` (logs, traces, metrics), `appid`, `azp` (logs, traces), plus `gen_ai.request.model`, `gen_ai.operation.name`, status and token usage. Records land in `OTelLogs` and `OTelSpans`; prompts and completions are never captured. |

## Resource-group ownership

For `new` mode, the Gateway, Gateway-owned private endpoint, Agent LZ-owned
private DNS zone and telemetry component are deployed in the Foundry resource
group (`AZURE_RESOURCE_GROUP`). The Bicep Gateway-only stack is scoped there.
The outbound and private-endpoint subnets remain in their configured network
resource groups. The Bicep role-assignment deployment also runs in the Foundry
resource group so its existing Gateway reference resolves correctly; the
assignments retain their own target scopes.

On upgrade from a Bicep stack in the application resource group, discover and
validate that exact legacy stack, verify the published route is disabled (and
the Hosted drain confirmation is present when applicable), delete that stack,
then create the Gateway in the Foundry resource group. If both stacks exist
or ownership cannot be proven, stop without deleting either. Terraform keeps
state ownership and plans the equivalent resource-parent change. Existing
administrator-managed Gateways are not moved or constrained to the Foundry
resource group.

Record call outcome and supported attribution without sensitive content by
default. Offline contracts prove behavior of the declared shapes and compiled
graphs. Live evidence proves model routing from the deployed consumers and is
separate from offline tests. Do not represent a public test as private
validation or claim parity from mocks, compilation, or plans.
