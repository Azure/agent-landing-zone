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
- Disabling model routing restores direct calls first. In `new` mode, it
  removes only the Gateway. Agent LZ creates verified caller/backend role
  assignments on enable and does not explicitly delete them on disable; stale
  assignments may require manual cleanup. In `existing` mode, it leaves the
  administrator-owned Gateway and its access unchanged. Existing networks and
  unrelated resources remain untouched.
- Implement both Bicep and Terraform contracts together. Coordinate the
  Orchestrator and MCP NL2SQL consumers and validate exact component pins.
- Offline tests can establish route selection, provider contract parity, and
  unchanged Foundry IQ/tool behavior. They cannot establish private network
  reachability or deployed Azure parity.
- Live Azure validation requires explicit authorization. Do not deploy, alter
  Azure, or run live checks as part of the specification-only change.

## Owned-resource disable lifecycle evidence

The user clarified that setting `AI_GATEWAY_ENABLED=false` disables Gateway
calls, restores direct routing, and removes only the Agent LZ-owned Gateway in
`new` mode. Agent LZ creates the required caller/backend assignments on enable
but does not explicitly delete them on disable. The caller-side `AI Gateway
Models User` assignment and backend-side `Foundry User` assignment have
different principals and scopes; stale assignments may require operator
cleanup. Existing/admin-owned Gateways, Foundry accounts and deployments,
resource groups, networks, subnets, private endpoints, and unrelated role
assignments are not deleted. `existing` mode remains read-only.

Microsoft's
[ARM deployment modes guidance](https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deployment-modes)
states that incremental deployments leave resources not present in the
template unchanged. Complete mode deletes resources absent from a template,
but Microsoft recommends deployment stacks for template-driven deletion
because complete mode can delete resources outside the intended feature
boundary. Microsoft's
[Bicep deployment stacks guidance](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deployment-stacks)
documents stack updates that delete or detach resources no longer managed
according to the stack's `actionOnUnmanage` setting; `deleteResources` targets
managed resources without deleting resource groups.

The current Agent LZ root Bicep template is resource-group scoped. `azure.yaml`
uses the `azd` Bicep provider and has paired PowerShell/shell `postprovision`
hooks. The proposed implementation design is a separate resource-group deployment
stack whose managed template contains only the new native Gateway. Required
caller/backend role assignments are provisioned outside that deletion stack
and retained on disable. Direct routing must be activated before the stack is
updated to remove the Gateway; resource groups are detached, never deleted.
Do not use ARM complete mode or include Foundry, network, subnet,
private-endpoint, or role-assignment resources in this stack.

Terraform must destroy only the state-owned Gateway when disabled while
retaining state for the role assignments. It must not import or delete an
administrator-owned Gateway. Both providers must fail closed if Gateway
ownership is missing or inconsistent; resource names or tags alone do not
authorize cleanup. A cleanup failure must be surfaced, leaving direct routing
selected and permitting an idempotent retry.

The proposed lifecycle is documented but not implemented or live-validated
here. Before implementation, tests and review must confirm the Bicep stack
deletes only the Gateway, required role assignments are managed outside that
stack, runtime configuration is disabled before resource deletion, and
Terraform retains role-assignment state without unrelated destroy actions.
Verify the fate of a Gateway-scoped assignment and document any stale
Foundry-scope assignment and recovery. If those boundaries cannot be proven,
stop rather than broaden cleanup.

### RBAC creation and retention

The first-party [Entra ID and RBAC lab](https://azure.github.io/aigateway/labs/11-entra-rbac/)
documents the caller-side `AI Gateway Models User` role
(`a6b68e3d-a1f0-4c60-8678-237c050cf4ea`) on the Gateway's default workspace
(or a narrower model alias). The separate
[backend managed-identity lab](https://azure.github.io/aigateway/labs/12-backend-identity/)
documents `Foundry User`
(`53ca6127-db72-4b80-b1b0-d745d6d5456d`) for the Gateway backend identity on
the Foundry account. These assignments have different principals, scopes, and
trust-boundary roles. The user chose to create the required least-privilege
assignments when enabling `new` mode and not explicitly delete them on
disable. Confirm principals and scopes for the pinned component combination.
The Foundry-account assignment may remain after the Gateway identity is
deleted; Azure's behavior for the Gateway-scoped caller assignment must be
verified. Document manual cleanup and do not claim that deleting the Gateway
removes all access records. Existing mode remains read-only.

## Implementation evidence checked 2026-12-20

### Baseline and owners

- Specification PR [#1080](https://github.com/Azure/agent-landing-zone/pull/1080)
  is merged to `develop`; issue
  [#1023](https://github.com/Azure/agent-landing-zone/issues/1023) remains
  open and In progress.
- `manifest.json` pins `agent-app-orchestrator` v7.3.0 at
  `fee2993e67af1dd390c5f19e062e77362f39d7c4` and `agent-app-mcp` v2.0.7 at
  `2219436035d1eedb02c730dc7fdb1b1eaeed613e`. Agent LZ owns Bicep,
  Terraform, deployment inputs, and runtime-setting publication. The
  Orchestrator owns its model client; MCP owns NL2SQL model calls. Neither
  component pin changes in this worktree.

### Native API and caller evidence

- The current [Gateway concepts](https://learn.microsoft.com/azure/ai-gateway/concepts),
  [creation quickstart](https://learn.microsoft.com/azure/ai-gateway/quickstart-create-ai-gateway),
  and [region list](https://learn.microsoft.com/azure/ai-gateway/region-availability)
  describe the native `Microsoft.ApiManagement/aigateways` resource,
  Chat Completions, distinct caller/backend identities, and supported regions.
- The first-party
  [Entra ID and RBAC lab](https://azure.github.io/aigateway/labs/11-entra-rbac/)
  (updated 2026-12-10) documents app-only caller scope
  `https://ai.gateway.azure.com/.default` and the AI Gateway Models User
  runtime role. This is separate from Gateway-to-backend identity.
- The first-party
  [embeddings lab](https://azure.github.io/aigateway/labs/26-embeddings/)
  (updated 2026-12-10) documents the OpenAI-compatible embeddings route
  `/default/models/openai/v1/embeddings`.
- At the pinned MCP commit, `src/tools/nl2sql/models.py` uses `AsyncOpenAI`
  for Chat Completions and embeddings; `pyproject.toml` pins `openai==2.8.0`.
  The native Gateway chat and embeddings API shapes are documented, but the
  MCP runtime adapter and fail-closed behavior still require component-owned
  changes and tests.
- At the pinned Orchestrator commit, `src/native/agent.py` constructs
  `FoundryChatClient`; its current native route does not select an AI Gateway.
  Agent Framework documents OpenAI-compatible Chat Completions and Responses
  clients, but the reviewed native Gateway documentation confirms Chat
  Completions, not the Responses operation used by the default client.
  Therefore Orchestrator Gateway routing through Responses remains blocked
  until native Gateway support is verified or a component-owned Chat
  Completions integration is tested. Do not silently fall back to direct
  Foundry when enabled.
- The Gateway's current region page lists Australia East, Canada East,
  Central US, East US, East US 2, France Central, Japan East, North Central
  US, North Europe, South Central US, Southeast Asia, Sweden Central, UK
  South, West Europe, West US, and West US 2. Check this list at deployment
  time; no live regional validation was performed.

### Central documentation source map

The central product documentation is maintained in `Azure/AI-Landing-Zones`.
Review these source pages for the native Gateway contract; the engineering
workflow diagram is not changed by this feature and must remain intact:

- `docs/agent-landing-zone/configuration.md`
- `docs/agent-landing-zone/build-your-own-app.md`
- `docs/agent-landing-zone/hosted-agents.md`
- `docs/agent-landing-zone/network-isolation.md`
- `docs/agent-landing-zone/operations.md`
- `docs/agent-landing-zone/planning.md`
- `docs/agent-landing-zone/troubleshooting.md`
- Preserve `docs/agent-landing-zone/engineering-workflow.md` and
  `docs/media/runbooks/engineering-workflow.svg`.
- `docs/agent-landing-zone/whats-new.md` is historical release evidence, not
  the current configuration guide.

### Worktree and scope boundary

Separate worktrees contain prior uncommitted implementation activity in Agent
LZ, Orchestrator, and MCP. That work is not modified or copied here. Its
provider/lifecycle changes are not reused. This spec-only draft changes the
proposed lifecycle to false-triggered cleanup of only the new-mode
Agent LZ-owned Gateway, while retaining role-assignment resources created
for it. Existing/admin-owned resources remain unchanged. No implementation,
deployment, or live validation
has been performed. Component runtime changes, central product-doc edits, and
a manifest pin update remain cross-repository work and cannot be claimed
complete by this Agent LZ-only checkout. Keep the current manifest pins until
the coordinated component combination has acceptance evidence.
