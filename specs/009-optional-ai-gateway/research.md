# Research and capability gates

Evidence checked on 2026-12-18. First-party service documentation describes
Azure capabilities, not proof that this repository or its pinned runtime
combination supports a route. An evidence gap blocks the affected support
claim; it is not permission to weaken the specification.

## Product boundary and ownership

**Decision**: Agent Landing Zone integrates only with the dedicated Azure AI
Gateway. Azure API Management service is a separate product and is outside
this feature.

**Evidence**: [Azure AI Gateway overview](https://learn.microsoft.com/azure/ai-gateway/overview)
describes the dedicated Gateway as a separate product from the APIM service.
Both use the `Microsoft.ApiManagement` resource provider but have different
resource types: `Microsoft.ApiManagement/aigateways` and
`Microsoft.ApiManagement/service`. The separate
[AI Gateway Landing Zone](https://github.com/Azure/terraform-ai-gateway-landing-zone)
is the ownership boundary for APIM work.

**Contract**: Use one `AI_GATEWAY_ENABLED` Boolean, default `false`, for the
model-routing opt-in. Preserve `new` and `existing` ownership modes while
enabled. The current `develop` runtime/contracts do not consume
`AI_GATEWAY_TYPE`; reject any supplied legacy value with an actionable error.
Do not map APIM configuration to the native Gateway.

## Model paths and authentication

**Evidence**: [AI Gateway concepts](https://learn.microsoft.com/azure/ai-gateway/concepts)
describes model providers, registered models, aliases, runtime endpoints, and
separate administrator, caller, and Gateway-to-backend identity relationships.
The [Gateway quickstart](https://learn.microsoft.com/azure/ai-gateway/quickstart-create-ai-gateway)
demonstrates Chat Completions, a Gateway runtime API key for the caller, and a
Gateway managed identity for Foundry backend access. The quickstart's runtime
key grants Gateway-wide access. Concepts also lists Microsoft Entra runtime
access as a caller option.

**Decision**: Route supported Orchestrator model inference and MCP NL2SQL model
inference through the Gateway when enabled. Foundry IQ Search-to-model remains
direct. MCP/Toolbox discovery and tool invocation remain on their current
transport and authorization path.

**Gate**: The reviewed Gateway quickstart demonstrates Chat Completions but
does not establish the required NL2SQL embedding API, every runtime caller
token audience, or the exact pinned component protocol. Verify chat and
embedding operations, the runtime principal, and token audience against
first-party service guidance and the exact component versions. If a required
operation or identity path is not supported, keep that route blocked and do
not fall back to direct model access. Never expose backend credentials to an
agent.

## Networking

**Evidence**: The
[Gateway ARM schema](https://learn.microsoft.com/azure/templates/microsoft.apimanagement/2026-11-01/aigateways)
exposes `properties.backend.subnet` for Gateway-to-backend networking. When
used, the subnet must be delegated to `Microsoft.App/environments` and be in
the Gateway region. The schema gives no CIDR-size requirement. The
[Gateway quickstart](https://learn.microsoft.com/azure/ai-gateway/quickstart-create-ai-gateway)
uses public routing and public network access, directs other network scenarios
to in-product guidance, and says networking settings are read-only after
creation.

The
[Gateway private-endpoint connection schema](https://learn.microsoft.com/azure/templates/microsoft.apimanagement/2026-11-01/aigateways/privateendpointconnections)
exposes a connection resource. However, Microsoft's
[private-endpoint supported-resource list](https://learn.microsoft.com/azure/private-link/private-endpoint-overview#private-link-resource)
does not list `Microsoft.ApiManagement/aigateways`. The reviewed Gateway
documentation does not provide authoritative inbound Private Link
prerequisites, Gateway-specific private DNS zones, or a regional/preview matrix
for private ingress.

**Decision**: Do not infer an APIM subnet, CIDR, DNS zone, private-ingress
pattern, or preview support. Do not create, redelegate, or alter any subnet.
Keep the existing APIM-specific reservation unchanged and do not reuse it for
the native Gateway. `backend.subnet` is relevant only when private backend
connectivity is required; that path must use an explicitly supplied,
compatible subnet or remain blocked. Private ingress and private end-to-end
validation remain blocked until Gateway-specific Microsoft guidance resolves
endpoint support, DNS, regional availability, and prerequisites.

## Regions and preview status

The current
[region availability page](https://learn.microsoft.com/azure/ai-gateway/region-availability)
lists Australia East, Canada East, Central US, East US, East US 2, France
Central, Japan East, North Central US, North Europe, South Central US,
Southeast Asia, Sweden Central, UK South, West Europe, West US, and West US 2.
Check the selected deployment region against the current list when
implementing.

The current ARM template documentation exposes stable API version
`2026-11-01` and preview API version `2026-09-01-preview`. API version status
does not establish the service's overall preview or GA status. Do not claim a
service-wide lifecycle state without current authoritative release guidance.

## Limits, costs, and telemetry

**Decision**: Offer only model controls the native Gateway documents and
actually enforces. Reject explicitly requested unsupported controls; do not
add generic limits by default. Record call and outcome information and expose
available attribution without sensitive content by default.

**Gate**: Verify policy schema, counting and concurrency behavior, cost
estimation versus hard enforcement, telemetry destinations, and available
attribution for the exact Gateway version. A spend estimate is not a billing
cap, and a telemetry option is not evidence that required fields are captured.

## Rollout, compatibility, and evidence

- The absent `AI_GATEWAY_ENABLED` setting defaults to direct routing. App
  Configuration uses the existing `agent-lz` label.
- No shipped runtime contract consumes `AI_GATEWAY_TYPE` on the current
  `develop` branch. Reject it rather than introducing an unapproved alias;
  document that APIM configuration belongs to the separate Gateway Landing
  Zone.
- Disabling model routing stops Gateway calls but does not delete a
  workload-created Gateway. Existing Gateways and their networks remain
  administrator-owned.
- Implement both Bicep and Terraform contracts together. Coordinate the
  Orchestrator and MCP NL2SQL consumers and validate exact component pins.
- Offline tests can establish route selection, provider contract parity, and
  unchanged Foundry IQ/tool behavior. They cannot establish private network
  reachability or deployed Azure parity.
- Live Azure validation requires explicit authorization. Do not deploy, alter
  Azure, or run live checks as part of the specification-only change.
