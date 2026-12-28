# ADR-0046: Use only the dedicated Azure AI Gateway for Agent LZ model routing

**Status:** Proposed<br>
**Date:** 2026-12-18<br>
**Owners:** Agent Landing Zone maintainers<br>
**Related issue:** [#1023](https://github.com/Azure/agent-landing-zone/issues/1023)

## Context

Workloads need an optional, governed path for model inference while existing
deployments retain direct model routing by default. The integration spans
Agent LZ infrastructure/configuration, the Orchestrator, MCP NL2SQL model
inference, and central operator documentation.

The feature offers only the dedicated Azure AI Gateway product
(`Microsoft.ApiManagement/aigateways`). Azure API Management service
(`Microsoft.ApiManagement/service`) is outside Agent LZ and remains the
responsibility of the separate
[AI Gateway Landing Zone](https://github.com/Azure/terraform-ai-gateway-landing-zone).
Although both resources use the `Microsoft.ApiManagement` provider namespace,
they are distinct resource types and products.

Prioritized characteristics are unchanged defaults, fail-closed model
authorization/routing, explicit ownership, bidirectional Bicep/Terraform
parity, and operational evidence without unverified network claims.

## Alternatives considered

### Dedicated Azure AI Gateway only

- Benefits: Provides the requested native model-routing path, one enablement
  contract, and clear ownership for new or administrator-managed Gateways.
- Costs and risks: Requires coordinated infrastructure/runtime changes and
  proof of model APIs, caller identity, and regional support.
- Security and identity: Separates caller-to-Gateway identity from
  Gateway-to-backend identity; requires exact token audience and permission
  evidence.
- Operational consequences: Adds Gateway ownership, monitoring, configuration,
  and cost when enabled.
- Component compatibility: Orchestrator and MCP NL2SQL must support the
  Gateway's chat and required embedding operations.
- Reversibility: Disable Gateway routing to restore direct model calls; retain
  created resources for separate explicit cleanup.

### Add APIM service as an Agent LZ provider

- Benefits: Could serve organizations requiring APIM-specific API lifecycle
  features.
- Costs and risks: Adds a second service, provider/mode selection, a separate
  network model, and duplicated validation to Agent LZ.
- Security and identity: Adds distinct policy, credentials, and network
  boundaries that are not required for this feature.
- Operational consequences: Duplicates APIM ownership already assigned to the
  separate AI Gateway Landing Zone.
- Component compatibility: Would require independent APIM contracts and
  runtime validation.
- Reversibility: Adds a second provider/migration path and is not required for
  the native Gateway outcome.

### Do not change

- Benefits: Preserves all existing direct calls and avoids new Gateway cost or
  dependencies.
- Costs and risks: Does not deliver governed model routing through the native
  Gateway.

## Decision

Use the dedicated Azure AI Gateway only for Agent LZ model routing. Define one
`AI_GATEWAY_ENABLED` Boolean, defaulting to `false`. False preserves current
direct model routing; true routes supported Orchestrator and MCP NL2SQL model
inference through the native Gateway.

Preserve `new` workload-specific and `existing` administrator-managed
ownership modes. Existing Gateways and their networks are read-only to the
workload deployment. Disabling routing stops Gateway calls but does not delete
a workload-created Gateway; cleanup is a separate explicit operation.

Reject any supplied `AI_GATEWAY_TYPE` with an actionable diagnostic. The
current `develop` runtime/contracts do not consume that proposed enum. Do not
translate `apim` to the native product or silently route directly when an
enabled path is invalid or unsupported.

Foundry IQ Search-to-model stays outside this integration. MCP/Toolbox tool
discovery, invocation, transport, and authorization remain unchanged. Only the
MCP NL2SQL model-inference path uses the shared model-routing contract.

## Networking evidence and constraints

Microsoft documents the dedicated Gateway resource separately from APIM
service. The current
[Gateway ARM schema](https://learn.microsoft.com/azure/templates/microsoft.apimanagement/2026-11-01/aigateways)
exposes optional `backend.subnet` for Gateway-to-backend connectivity. If
provided, the subnet must be delegated to `Microsoft.App/environments` and be
in the Gateway region. The schema does not state a CIDR requirement.

The [Gateway quickstart](https://learn.microsoft.com/azure/ai-gateway/quickstart-create-ai-gateway)
uses public routing and public network access, directs other network scenarios
to in-product guidance, and says networking settings are read-only after
creation. The [region availability page](https://learn.microsoft.com/azure/ai-gateway/region-availability)
currently lists 16 regions. The current template documentation contains a
stable API version (`2026-11-01`) and a preview version (`2026-09-01-preview`);
this does not establish service-wide preview or GA status.

The Gateway API exposes a private-endpoint-connection resource, but the
[Microsoft private-endpoint supported-resource list](https://learn.microsoft.com/azure/private-link/private-endpoint-overview#private-link-resource)
does not list `Microsoft.ApiManagement/aigateways`. The reviewed Gateway
documentation does not establish inbound Private Link prerequisites, a
Gateway-specific private DNS zone, or private-ingress regional/preview
constraints.

Therefore:

- Do not infer an APIM subnet, CIDR, private-ingress pattern, or DNS zone.
- Do not create, redelegate, or alter any subnet. Preserve the existing
  APIM-specific subnet reservation unchanged and do not reuse it for the native
  Gateway.
- Use an explicitly supplied compatible subnet only if private backend
  connectivity is required; otherwise keep that path blocked.
- Mark inbound private access and private end-to-end validation blocked until
  authoritative Gateway-specific Microsoft guidance establishes support,
  DNS, regions, and prerequisites.

### Amendment 2026-12-22: private ingress

The review trigger below fired. The AI Gateway product documentation
([Configure inbound access](https://ai.gateway.azure.com/docs/networking/private-endpoints))
now documents inbound private endpoints: group `Gateway`, the cluster-specific
zone returned by the Gateway Private Link resource (`requiredZoneNames`), a
subnet separate from the outbound integration subnet, and the
`Microsoft.Network/AllowPrivateEndpoints` subscription feature, a preview that
may require Microsoft approval. Live checks confirmed the Private Link resource
shape and that public network access can be disabled after creation.

Decision: with `networkIsolation=true`, `new` mode creates a private Gateway
with public access disabled, a Gateway-owned private endpoint in the existing
landing-zone private-endpoint subnet and, unless `policyManagedPrivateDns=true`,
a Gateway-owned private DNS zone, spoke VNet link and zone group. These are
removed with the Gateway. A hub-owned zone can be supplied instead through the
environment-only `EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID`; the
zone group references it and Agent LZ never creates, links or deletes it. The backend subnet becomes required because Foundry is
private. Provisioning fails closed unless the feature is `Registered`; Agent LZ
never registers it or falls back to public access. No subnet is created or
changed, and `existing` mode keeps the owner-managed private access. The
bullets above remain for history; this amendment supersedes the private-ingress
block.

### Amendment 2026-12-22: telemetry

The AI Gateway labs document an OpenTelemetry exporter that sends metrics,
logs and traces with the Gateway managed identity to an OTLP-enabled
Application Insights component; a live check confirmed records in the
workspace without message content. Decision: a `new` Gateway owns a
`<gateway>-insights` component on the workload Log Analytics workspace and the
exporter, on by default when that workspace exists and turned off with
`AI_GATEWAY_TELEMETRY_ENABLED=false`. Payload capture stays off. The shared
post-provision lifecycle assigns Monitoring Metrics Publisher on the managed
Data Collection Rule and creates the exporter for both providers. Everything is
removed with the Gateway; `existing` Gateways are not changed.

### Proposed amendment 2026-12-27: Hosted callers and private egress

Use the same model client selection and Gateway audience for Hosted and
Container Apps. Keeping the host restriction excludes the default host;
granting the project identity instead would not authorize the runtime caller.
Authorize the verified instance identity of each publication, not the
deployer, project or Gateway identity. In `new` mode reconcile exact
`AI Gateway Models User` grants on `workspaces/default` before advertising
endpoints, including two independent grants for `both`. Existing publications
must also regain their grants after Gateway recreation. In `existing` mode
report the required grants, without mutating or waiting for administrator
access. Authorization failure must never trigger direct inference.

Supersede the supplied-only backend rule with the
[ADR-0027 amendment](ADR-0027-architecture-subnet-layout.md). The network
foundation may create a dedicated outbound subnet, never convert an existing
APIM reservation. The Gateway references it from creation. Keep the separate
Gateway and Foundry private endpoints in the PE subnet, not the outbound
subnet. Retain the private access, preview and DNS gates above. This design
does not establish deployed Hosted connectivity.

## Consequences

The default creates no Gateway resource and preserves the existing direct
model path. Enabling Gateway adds service cost, operational ownership,
identities, and configuration. The native Gateway docs demonstrate Chat
Completions and backend managed identity but do not by themselves establish
all runtime caller token audiences or the NL2SQL embedding operations.
Required capability gaps block those paths; they do not justify direct
fallback.

The APIM service is not an Agent LZ option. Keeping the separate repository
boundary avoids duplicate ownership and does not change the existing Agent LZ
subnet reservation.

### Proposed amendment: Gateway resource-group ownership

The native Gateway and its Gateway-owned resources belong in the Foundry
resource group (`AZURE_RESOURCE_GROUP`), not the application resource group.
This includes the Gateway, its private endpoint, Agent LZ-owned private DNS
zone and telemetry component. The Bicep deployment stack follows the same
scope. The outbound and private-endpoint subnets remain in their configured
network resource groups; VNet links remain children of the DNS zone.
Administrator-managed Gateways remain read-only and may live in another
resource group. Role assignments retain their current target scopes; the
Bicep role-assignment deployment also runs in the Foundry resource group to
resolve its existing Gateway reference.

Keeping the Gateway beside Foundry makes ownership follow its backend and
prevents application-resource-group placement from suggesting that the
Gateway is an application runtime. Bicep must validate and remove only a
legacy Gateway-only stack in the application resource group after direct
routing and Hosted caller drainage are confirmed, then create the replacement
in the Foundry resource group. Terraform applies the resource-group change to
its state-owned resources. If both stacks are found, or any stack manages
resources outside its expected Gateway boundary, fail closed. Never delete a
resource group or move the network resources.

## Adoption and migration

1. Review and merge the specification-only PR before implementation.
2. Implement Bicep and Terraform together and publish `AI_GATEWAY_ENABLED`
   under App Configuration label `agent-lz`.
3. Update Orchestrator model inference and MCP NL2SQL model inference to
   consume the same typed contract. Preserve Foundry IQ and MCP/Toolbox flows.
4. Validate the exact pinned component combination before updating the
   manifest.
5. Follow [ADR-0050](ADR-0050-ai-gateway-owned-resource-cleanup.md) to drain
   callers before owned-resource cleanup. Retain the network allocation and
   restore the previous runtime pin only after direct routing is confirmed.
6. Reject any legacy `AI_GATEWAY_TYPE` value; do not alias or migrate APIM
   configuration into the native Gateway.

Live Azure validation and any resource mutation require explicit
authorization. The specification-only PR does not authorize implementation
deployment, release publication, or production changes.

## Compliance verification

- Offline contracts prove `AI_GATEWAY_ENABLED=false` defaults, direct routing,
  enabled selection, legacy-key rejection, new/existing ownership, and
  equivalent Bicep/Terraform behavior.
- Component tests prove Orchestrator and MCP NL2SQL use the Gateway for
  supported model operations with no direct fallback.
- Regression tests prove Foundry IQ Search-to-model and MCP/Toolbox tool flow
  are unchanged.
- Identity tests verify caller token audience, backend identity, credential
  isolation, and least privilege.
- Network checks verify managed allocation and retention, read-only external
  references, delegation, subscription and region. Private ingress is verified by
  provider contracts and, once the preview feature is approved, by authorized
  live validation from the VNet.
- Mocks, compilation, plans, public smoke tests, and a successful deployment
  are not private deployed parity evidence.

## Documentation impact

Update the central `Azure/AI-Landing-Zones` documentation for the native
Gateway model-routing behavior, configuration, identity, verified networking,
limitations, and rollback. Preserve the engineering workflow diagram and keep
it consistent with the accepted delivery steps. Mention APIM only to state its
separate ownership boundary.

## Review trigger

Review when Microsoft publishes Gateway-specific private-ingress/DNS
guidance, changes Gateway model/API or identity support, changes regional
availability or preview/GA status, or when the component contract changes.
