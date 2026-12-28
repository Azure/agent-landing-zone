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

**Amendment (2026-12-22)**: The AI Gateway product documentation
([Configure inbound access](https://ai.gateway.azure.com/docs/networking/private-endpoints))
now documents inbound private endpoints. It was not part of the earlier review,
which covered Microsoft Learn and the Private Link supported-resource list
only. It requires a subnet separate from the outbound integration subnet, the
zone returned by the Gateway Private Link resource, and the
`Microsoft.Network/AllowPrivateEndpoints` subscription feature, a preview that
may need approval and should not be registered without Microsoft direction.

Live evidence in `eastus2` (temporary resource group, since deleted):

- `GET .../aigateways/<name>/privateLinkResources?api-version=2026-11-01`
  returned group `Gateway`, required member `Gateway`, and
  `requiredZoneNames: ["privatelink.eastus2-01.ai.gateway.azure.com"]`. The
  zone is cluster-specific (it matches the frontend hostname suffix), so it is
  read from the Gateway rather than derived from the region.
- `PATCH properties.publicNetworkAccess=Disabled` after creation succeeded.
- Creating the private endpoint failed with `SubscriptionNotRegisteredForFeature`
  for `Microsoft.Network/AllowPrivateEndpoints`. The registration requested
  during validation is `Pending` with `approvalType: ApprovalRequired`.

**Decision**: Under `networkIsolation=true`, `new` mode creates a private
Gateway (public access disabled) with a Gateway-owned private endpoint in the
existing landing-zone `pe-subnet` and, unless `policyManagedPrivateDns=true`, a
Gateway-owned zone named from `requiredZoneNames`, its spoke VNet link and the
zone group. Both providers keep these resources in the Gateway resource group
so they are removed together. The backend subnet is required because Foundry is
private. Provisioning fails closed unless the feature is `Registered`. Centralized
DNS uses `policyManagedPrivateDns`, or the environment-only
`EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID`, which the zone
group references without creating, linking or deleting the zone. It is not a
`main.bicep` parameter because that template is at the 256-parameter limit; the
lifecycle passes it to the Bicep stack and to Terraform. Live
private validation stays blocked until the feature is approved (T034).
## Regions and preview status

The current
[region availability page](https://learn.microsoft.com/azure/ai-gateway/region-availability)
lists Australia East, Canada East, Central US, East US, East US 2, France
Central, Japan East, North Central US, North Europe, South Central US,
Southeast Asia, Sweden Central, UK South, West Europe, West US, and West US 2.
Check the selected deployment region against the current list when
implementing.

The current ARM template documentation exposes stable API version
`2026-11-01` and preview API version `2026-09-01-preview`. Microsoft
[announced general availability for the standalone Gateway](https://techcommunity.microsoft.com/blog/IntegrationsonAzureBlog/azure-ai-gateway-is-now-generally-available-ship-faster-stay-in-control/4572644)
on November 17, 2026. Service GA does not establish support for every
networking configuration or deployment capacity in a specific subscription.

## Limits, costs, and telemetry

**Decision**: Offer only model controls the native Gateway documents and
actually enforces. Reject explicitly requested unsupported controls; do not
add generic limits by default. Record call and outcome information and expose
available attribution without sensitive content by default.

**Gate**: Verify policy schema, counting and concurrency behavior, cost
estimation versus hard enforcement, telemetry destinations, and available
attribution for the exact Gateway version. A spend estimate is not a billing
cap, and a telemetry option is not evidence that required fields are captured.

### Telemetry amendment (2026-12-22)

The AI Gateway labs ("Monitor usage, cost, and traces",
https://azure.github.io/aigateway/labs/13-monitoring/) document an
`OpenTelemetry` exporter
(`aigateways/workspaces/telemetryExporters@2026-11-01`) that sends metrics,
logs and traces with the Gateway managed identity to the OTLP endpoints of an
Application Insights component with OTLP ingestion. The Gateway identity needs
Monitoring Metrics Publisher on the component's managed Data Collection Rule.

Live check on the validation subscription (eastus2, temporary resource group,
deleted afterwards):

- The OTLP endpoints and the rule were reported about 2 seconds after the
  component was created with `AzureMonitorWorkspaceIngestionMode=Enabled`.
- The exporter reached `Succeeded` with `payloadCapture=false` and the four
  recommended claims.
- Six requests produced 6 `OTelLogs` and 80 `OTelSpans` rows within 3 minutes.
  The log attributes held status, `gen_ai.operation.name`,
  `gen_ai.request.model` and the `tid`, `oid` and `azp` claims, with no message
  content.
- Deleting the component removed its managed resource group in 60 seconds and
  the rule-scoped role assignment with it.

**Decision**: a `new` Gateway gets a Gateway-owned `<gateway>-insights`
component on the workload Log Analytics workspace and the exporter, by default
when the workspace exists. Payload capture stays off. The shared post-provision
lifecycle connects the exporter for both providers because the rule's deny
assignment blocks template role assignments and the endpoints appear
asynchronously. `existing` Gateways are not changed. `costLimit` remains
unverified and is not offered.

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

### Operator recovery for a stale assignment

1. Before new-mode cleanup, record the exact assignment resource IDs,
   scopes, role definition IDs, and principal object IDs for the caller and
   backend grants created by the workload. Record the Gateway's current
   identity separately so a recreated Gateway is not mistaken for the old
   one. Do not retain tokens or credentials in the evidence.
2. After removing the Gateway, read those same assignments using
   [Get By Id](https://learn.microsoft.com/rest/api/authorization/role-assignments/get-by-id?view=rest-authorization-2022-04-01).
   Record the HTTP status and Azure error code for each. If the assignment
   lookup returns `404`, check the
   [subscription inventory filtered by principal ID](https://learn.microsoft.com/rest/api/authorization/role-assignments/list-for-subscription?view=rest-authorization-2022-04-01),
   matching the exact assignment ID across all pages. Distinguish an
   assignment absent from both reads from one still listed when its scope
   is gone. A permission error or an incomplete inventory is not proof of
   absence.
3. If an assignment remains, verify that it matches the recorded grant and
   no longer serves an active caller or Gateway. In particular, check that
   a `Foundry User` assignment is for the former Gateway identity, not a
   replacement Gateway or a shared managed identity. Confirm that the
   current infrastructure configuration will not recreate the grant before
   cleaning it up manually.
4. An authorized operator can then
   [remove that single assignment by ID](https://learn.microsoft.com/rest/api/authorization/role-assignments/delete-by-id?view=rest-authorization-2022-04-01)
   and recheck the result. If the scope is not reachable or attribution is
   unclear, stop and investigate. Do not delete all assignments for a
   principal, use a parent scope as a substitute, or modify access on an
   administrator-owned Gateway. This procedure is not part of disablement.

### Implementation prerequisite evidence checked 2026-12-21

- The spec-only lifecycle change was merged to `develop` in
  [#1084](https://github.com/Azure/agent-landing-zone/pull/1084). T007 remains
  incomplete; the merge does not itself prove the provider lifecycle.
- Microsoft's
  [role-assignment guidance](https://learn.microsoft.com/azure/role-based-access-control/role-assignments)
  states that deleting a managed identity does not automatically remove its
  assignments and that unexpired tokens can continue to grant access. This
  confirms the stale-principal risk for a Foundry-scoped assignment, but does
  not establish what happens to a role assignment scoped to a deleted Gateway
  or its workspace.
- The [Gateway caller RBAC lab](https://azure.github.io/aigateway/labs/11-entra-rbac/)
  documents the app-only audience `https://ai.gateway.azure.com/.default` and
  the model-user role at the default workspace or model-alias scope. The
  [backend identity lab](https://azure.github.io/aigateway/labs/12-backend-identity/)
  documents the separate Foundry-account assignment and warns that recreating
  a Gateway with a system-assigned identity leaves a stale backend grant.
  A read-only Azure role-definition query confirmed both built-in IDs:
  `a6b68e3d-a1f0-4c60-8678-237c050cf4ea` for `AI Gateway Models User` and
  `53ca6127-db72-4b80-b1b0-d745d6d5456d` for `Foundry User`.
- [Terraform's lifecycle reference](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle)
  says resources omitted from configuration are destroyed even when
  `prevent_destroy` had been set. A conditional role assignment alone does not
  prove retention across disable/re-enable; prior-state provider tests must
  establish the exact state and identity behavior.
- The pinned [AzureRM 4.81.0 role-assignment read implementation](https://github.com/hashicorp/terraform-provider-azurerm/blob/v4.81.0/internal/services/authorization/role_assignment_resource.go)
  clears the assignment from state when Azure returns HTTP 404. If Azure
  returns 404 for the workspace-scoped assignment after Gateway deletion,
  retaining its HCL declaration will not retain its managed state after
  refresh. This is separate from Terraform explicitly deleting the
  assignment. The live test must record the exact assignment lookup before
  and after deletion to distinguish those cases.
- `azure.yaml` registers runtime publication through `postprovision`, and
  `scripts/postProvision.ps1` invokes `config.deployment.appconfig` there.
  The existing ordering therefore does not prove that consumers switch to
  direct routing *before* a provider destroys a Gateway. The paired lifecycle
  paths need a verified ordering design; success publishing a setting alone
  is not proof that consumers have applied it.

### Read-only Azure preflight checked 2026-12-21

- `az deployment sub validate --validation-level Provider` succeeded for a
  subscription-scoped template containing one nested
  `Microsoft.ApiManagement/aigateways@2026-11-01` resource in `eastus2`
  (`Standard`, capacity 1, system-assigned identity, public access). This is
  ARM preflight evidence only; it is not a deployment or a guarantee of
  capacity at create time. The preflight resource group does not exist after
  validation.
- The native Gateway subscription inventory and Resource Graph query both
  returned zero existing Gateways. The `Microsoft.ApiManagement` regional
  quota API still returns `BadRequest`; the same result was observed in
  `eastus2`, `eastus`, `southcentralus`, `swedencentral`, and `westus2`.
  This does not indicate exhausted capacity. Current Microsoft Learn region
  guidance lists `eastus2` as supported and says Gateway scaling is automatic.
- The `eastus2` Azure AI model catalog includes `gpt-5-nano` version
  `2025-08-07` and `text-embedding-3-large` version `1` for `AIServices`.
  The Foundry usage API reports GlobalStandard quotas of 16,000 and 2,000
  thousand tokens per minute, with 500 and 800 in use respectively. The same
  model versions appear in `eastus`, `southcentralus`, and `swedencentral`.
  Catalog presence and quota do not establish deployment capacity or prove
  compatibility with the pinned Orchestrator/MCP clients.
- A follow-up ARM validation succeeded at the `Provider` level for the same
  native Gateway resource type with `sku` omitted. The separate regional
  `checkNameAvailability` API returned `nameAvailable: true` for a name
  within its 24-character limit. The resource group was verified absent
  afterward. Neither check reserves capacity or returns a quota.
- The [Gateway CLI command reference](https://github.com/Azure/aigateway/blob/main/cli/command-reference.md)
  documents Gateway lifecycle and inference controls but does not document
  a quota query for provisioning native Gateway instances.
- The [Azure subscription and service limits reference](https://learn.microsoft.com/azure/azure-resource-manager/management/azure-subscription-service-limits)
  lists limits for Azure API Management, but does not list a native
  `Microsoft.ApiManagement/aigateways` instance limit. The supported-region
  list, a zero resource count, and a successful ARM preflight do not fill
  this gap. The operator authorized the isolated test; capacity remains
  unverified, not known to be exhausted.
- The provider operations response did not advertise a usage, capacity,
  quota, limit, or SKU operation for native Gateways or regional locations.
  A bounded 90-day Activity Log search found no successful native Gateway
  create/update or delete operation to use as prior lifecycle evidence.
- The existing offline contract runner was stopped after 13 of 27 contracts
  had completed successfully because it compiles and tests broad unrelated
  infrastructure. No Gateway-specific tests exist yet; this run is not
  feature validation.

### Live Gateway-scoped RBAC check, 2026-12-21

With operator authorization, an isolated test ran in a temporary resource
group in `eastus2` (subscription `mcaps-paulolacerda`):

1. `PUT Microsoft.ApiManagement/aigateways@2026-11-01` with only `location`
   and a system-assigned identity was accepted. Azure defaulted
   `sku.name` to `Standard` on the native resource type; no APIM `service`
   was created. Provisioning reached `Succeeded` in about one minute, so
   capacity for one native Gateway in `eastus2` was available.
2. ARM registers no child resource types under `aigateways`;
   `.../workspaces` is not a listable ARM path. It is, however, a valid
   role-assignment scope: `AI Gateway Models User` was assigned to a test
   user principal at `<gateway ID>/workspaces/default`, and Get By Id
   returned the assignment.
3. After deleting only the Gateway (`AIGatewayNotFound` within about 30
   seconds), Get By Id for the same assignment returned `404
   ResourceNotFound` for the parent Gateway. The paginated subscription
   inventory filtered by that principal (one page, 14 assignments, 13 at
   resource-group or resource scope, including child resource scopes) did
   not contain the assignment ID. **Azure removes a Gateway-scoped
   assignment together with the Gateway.**
4. The resource group was empty after the delete and was then removed.
   `az group exists` returned `false`. No other resource or assignment was
   touched.

Implications for the reviewed contract:

- The caller-side `AI Gateway Models User` assignment cannot become stale
  after `new`-mode cleanup; Agent LZ still does not delete it explicitly.
  Only the backend `Foundry User` assignment on the Foundry account can
  outlive the Gateway identity; the recovery procedure above applies to it.
  This test did not create Foundry resources and did not exercise that
  backend assignment.
- Terraform cannot retain managed state for the caller assignment after the
  Gateway is destroyed: AzureRM 4.81.0 drops it from state on the next
  refresh because Azure returns 404. This is Azure cascade behavior, not
  Terraform deleting the assignment. A later re-enable recreates both the
  Gateway and the assignment. The T005/T013 "retained role-assignment
  state" requirement must therefore be read as applying to the backend
  Foundry-scope assignment only, or the spec must be clarified; do not
  silently change it. Bicep is equivalent: the deployment stack deletes the
  Gateway, and Azure removes the workspace-scoped assignment with it.

Still unverified for T007: backend `Foundry User` retention with real
Foundry resources, both-provider state behavior in a real lifecycle,
consumer activation ordering before cleanup, and the pinned Orchestrator
and MCP Gateway routes. T007 remains incomplete.

### Current runtime protocol evidence

- The first-party [streaming lab](https://azure.github.io/aigateway/labs/23-streaming-responses/)
  demonstrates Responses and Chat Completions through the native Gateway,
  including `POST /default/models/openai/v1/responses`, streamed events,
  and continuation with `previous_response_id`. Together with the
  [embeddings lab](https://azure.github.io/aigateway/labs/26-embeddings/),
  it establishes that all three API shapes are available at the Gateway
  service level. It does not prove that the configured aliases, target
  models, or pinned components work together.
- The pinned Orchestrator constructs `FoundryChatClient` with the Foundry
  project endpoint and its existing credential. The
  [Agent Framework documentation](https://learn.microsoft.com/azure/agent-framework/integrations/by-component/model-providers/microsoft-foundry)
  confirms that this client uses the Foundry project Responses API.
  Keep Responses as the first Gateway integration candidate instead of
  assuming a switch to Chat Completions is needed. The component still
  needs an explicit Gateway endpoint, alias, and Entra token binding. Its
  separately constructed knowledge Toolbox and tool-composition paths must
  stay on their existing credentials and transports.
- The pinned MCP NL2SQL client uses `AsyncOpenAI` for Chat Completions and
  embeddings, but constructs its base URL from the Foundry endpoint, acquires
  a `https://cognitiveservices.azure.com/.default` token, and sends backend
  deployment names. The Gateway has compatible operations; the enabled path
  still needs a Gateway base URL, Gateway token audience, and model aliases.
- Upstream `develop` advanced the Orchestrator to v7.3.1
  (`b815b2d466989f4c66ce11dc0de5ec325b31e46c`) in
  [#1085](https://github.com/Azure/agent-landing-zone/pull/1085); the MCP pin
  is unchanged. The new Orchestrator still constructs `FoundryChatClient` with
  a Foundry project endpoint. It now also pins `agent-framework-openai`
  1.19.1, whose
  [Responses client](https://github.com/microsoft/agent-framework/blob/python-1.29.0/python/packages/openai/agent_framework_openai/_chat_client.py)
  accepts a base URL and a callable bearer-token provider through `api_key`.
  This is a candidate for an explicit Gateway route with the Gateway
  audience and model alias, not a Gateway route in the released component.
  The SDK also uses Responses retrieval for background polling or stream
  resumption when a continuation token is supplied. Do not equate that
  operation with the lab's `previous_response_id` follow-up; validate it
  separately if the integration uses it.

The existing deployment-input and deployment-mode Python suites passed
all 180 cases in this worktree. These are baseline regressions, not Gateway
or role-assignment validation. No component pin changed locally.

### Disable ordering on the pinned runtimes

- The pinned Orchestrator builds its model client from structural settings at
  startup. `src/native/config.py` detects structural changes during refresh
  and tells the operator to redeploy, rather than switching the existing
  client. MCP loads a startup-scoped snapshot in `src/shared/config.py`;
  `src/tools/nl2sql/runtime.py` creates the model client for the service
  lifespan. Neither behavior establishes that publishing configuration
  switches a running Gateway-bound client to direct routing.
- The T016 acceptance test must establish that both consumers actually
  apply direct routing before cleanup, including in the presence of old
  instances or in-flight model calls. If activation cannot be confirmed,
  leave the owned Gateway intact and report the incomplete transition. An
  App Configuration write or a successful infrastructure plan is not a
  substitute for runtime activation evidence.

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
  Native Gateway Responses support was not established in this initial check;
  see the current runtime protocol evidence above. Do not silently fall back
  to direct Foundry when enabled.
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

## Live end-to-end evidence (Bicep stack pattern, eastus2)

Run in a temporary resource group in the authorized validation subscription;
the group was torn down afterwards. No product deployment was performed.

- **Stack pass 1** (`gateway.bicep`, `publishModels=false`) created a stack
  whose only managed resource was the `Microsoft.ApiManagement/aigateways`
  resource. `actionOnUnmanage`: resources `delete`, resource groups and
  management groups `detach`, `resourcesWithoutDeleteSupport` `fail`; deny
  settings `none`.
- **Role assignments** (`role-assignments.bicep`) deployed outside the stack:
  Foundry User for the Gateway identity on the Foundry account and AI Gateway
  Models User for the caller at `<gateway>/workspaces/default`.
- **Stack pass 2** (`publishModels=true`) added the Foundry provider, the
  `gpt-5-nano` and `text-embedding-3-large` models and their aliases. The
  stack still managed only Gateway resources.
- **Runtime calls** to `https://<frontend.defaultHostname>/default/models/openai/v1`
  with a token for `https://ai.gateway.azure.com/.default`:
  - Chat Completions: 200.
  - Responses: 200.
  - Responses with `previous_response_id`: 200.
  - Embeddings: 200, 3,072 dimensions.
- **Not supported:** `GET /responses/{id}` returned 400 ("A model alias is
  required in the request body"). SDK background polling and stream resumption
  are therefore unsupported through the Gateway. Components must not rely on
  them on the Gateway route.
- **Policy:** `requestRateLimit` keyed to `identity` returned 429 with
  `Retry-After`. A token for the `cognitiveservices` audience was rejected with
  401. `costLimit` was not verified and is not offered. Telemetry exporters
  were verified later (see "Telemetry amendment").
- **Cleanup:** `az stack group delete --action-on-unmanage deleteResources`
  removed the Gateway and its children. The Foundry account, its deployments
  and the resource group were retained. Azure cascade-deleted the
  workspace-scoped caller assignment. The Foundry-scoped backend assignment
  remained for the deleted identity, as an orphan for operator cleanup.
- **Frontend hostname** is not deterministic; it is read from
  `properties.frontend.defaultHostname` at post-provision.

## Implementation decisions (2026-12-22)

- **Bicep ownership:** `main.bicep` no longer declares the Gateway; it already
  has the 64-output maximum, so no Gateway outputs were added.
  `config/deployment/ai_gateway_lifecycle.py reconcile` owns a Gateway-only
  stack named `agentlz-aigw-<env>`. Its passes are: Gateway, then role
  assignments outside the stack, then models and aliases. It deletes the stack
  only after proving that every managed resource is under one Gateway ID in
  the Foundry resource group. With no stack, nothing is deleted; names and
  tags never prove ownership.
- **Terraform ownership:** Terraform owns the Gateway, provider, models and
  aliases through state. Role assignments use PUT-only
  `azapi_resource_action` resources (`when = "apply"`), so destroy never
  issues a delete. This is the Terraform equivalent of "never delete role
  assignments". Literal retention in state is not achievable, because Azure
  cascade-deletes the caller assignment with the Gateway.
- **Disable ordering:** `ai_gateway_lifecycle prepare` runs in pre-provision
  for both providers. It runs when App Configuration publishes
  `AI_GATEWAY_ENABLED=true` and the next provision would not keep the same
  Gateway. It writes `AI_GATEWAY_ENABLED=false` and an empty endpoint with
  label `agent-lz`, restarts the active Orchestrator and MCP revisions, and
  waits for fresh running replicas before provisioning continues. It fails
  closed. Without restartable Container Apps callers, the operator must
  restart them and set `AI_GATEWAY_DIRECT_ROUTE_CONFIRMED=true`.
- **Runtime settings:** `AI_GATEWAY_ENABLED` and `AI_GATEWAY_ENDPOINT` are
  published only by post-provision `config.deployment.appconfig` after
  read-only verification of the Gateway. Gateway routing therefore requires
  `APP_RUNTIME_CONFIGURATION_MODE=appConfig`; both providers and the resolver
  reject other modes.
- **Backend subnet:** `AI_GATEWAY_BACKEND_SUBNET_ID` is optional, new mode
  only, and referenced as `properties.backend.subnet.id`. Pre-provision
  verifies read-only that it is delegated only to `Microsoft.App/environments`
  and is in `AZURE_LOCATION`. It is never created, redelegated or changed.
- `AI_GATEWAY_MODE` defaults to `new`.

## Proposed resource-group ownership amendment

New-mode Gateway resources are owned in the Foundry resource group
(`AZURE_RESOURCE_GROUP`). This includes the Gateway-only Bicep stack, Gateway,
Gateway-owned private endpoint, Agent LZ-owned private DNS zone and telemetry
component. Terraform uses the same Foundry resource-group parent for those
resources. Subnets stay in the network resource group. For Bicep upgrades, the
lifecycle checks the old application-resource-group stack, validates its
managed-resource boundary and requires the old route to be disabled before
removing it and creating the Foundry-scoped stack. Both old and new stacks, or
unverified ownership, block cleanup. Existing administrator-managed Gateways
remain read-only in their original resource group.

## Live Terraform evidence (state-owned Gateway, eastus2)

A harness applied the unmodified resource blocks of
`infra/terraform/main.ai_gateway.tf` with AzAPI 2.13.0 against a temporary
Foundry account. The account and its resource group were deleted and purged
afterwards.

- `aiGatewayEnabled=true` created 9 resources in one apply, in this order:
  Gateway, PUT role actions, provider, models, aliases. No second pass is
  needed in Terraform, because `depends_on` orders the provider after the
  backend role.
- Calls through the Gateway with an Entra token succeeded: Chat Completions
  200, Embeddings 200 (3,072 dimensions).
- `aiGatewayEnabled=false` destroyed 8 resources. The Terraform debug log
  showed ARM DELETE requests only for the Gateway, its two aliases, the
  provider and its two models. There were zero role-assignment DELETE
  requests.
- Afterwards, the backend Foundry User assignment still existed for the
  deleted Gateway identity. Azure cascade-deleted the workspace-scoped caller
  assignment, which returned 404 together with the Gateway.
- The precondition correctly rejected the disable plan while request limits
  were still configured.

## Component integration candidates

The following PR heads passed component CI. They are evidence for the
component implementations, not release pins or a validated deployed combination.

| Component PR | Observed commit | Test evidence |
|---|---|---|
| Azure/agent-app-orchestrator#509 | `366e54c388212043c8d93a811cefd89e606dcad0` | [Orchestrator CI](https://github.com/Azure/agent-app-orchestrator/actions/runs/51084664259) |
| Azure/agent-app-mcp#129 | `b17439245db28ca4adb443c7c3890c24fee508f8` | [MCP CI](https://github.com/Azure/agent-app-mcp/actions/runs/51086031731) |

After both component releases are available, verify the released combination
in the integrated workload, then update the umbrella manifest with those exact
tags and commits. Azure/AI-Landing-Zones#199 accompanies that release. If
rolling back, restore direct routing before reverting component pins. The
deferred private endpoint smoke test is separate from the public `new` and
`existing` integrated cases.

## Released component pins (2026-12-23)

| Component | Tag | Commit | Release CI |
|---|---|---|---|
| agent-app-mcp | `v2.1.0` | `33e85c1c169c6c45f27c6411bfa4beb4d39b26a7` | Azure/agent-app-mcp#132 merged, `main` CI passed |
| agent-app-orchestrator | `v7.4.0` | `ba68e6b7bf267d22461f875636c409c754b4ee49` | Azure/agent-app-orchestrator#515 merged, `main` CI passed |

Both releases have the same trees as the tested candidates.

Orchestrator `v7.4.2` (`6a947a1c25ae204be8696641ed0233caf04090ff`) superseded `v7.4.0` with dependency security updates only. It descended directly from `v7.4.0` (2 commits, no Gateway change), its `main` CI passed, and the original Gateway release pinned it.

## Integrated live acceptance attempt (T030, 2026-12-24 to 2026-12-25)

Scenario: `ORCHESTRATION_HOST=container_apps`, `NETWORK_ISOLATION=false`,
MCP with the NL2SQL toolset, eastus2, Gateway disabled for the direct
baseline. Both providers used the pinned components above. Terraform used a
local state backend because the subscription denies public Storage access.
State mechanics are not part of the Gateway contract.

Provider defects found and fixed in #1099 (not Gateway-specific):

- Terraform plan failed with "Inconsistent conditional result types" for
  Cosmos containers with different indexing or vector policies, which MCP
  NL2SQL always adds.
- Terraform sent unset nested index members as `null`, and AzAPI schema
  validation rejected `vectorIndexShardKey` and `indexingSearchListSize`.
- Bicep published `ORCHESTRATOR_APP_ENDPOINT=https://IngressDisabled` and
  deployment metadata failed with "Live app endpoint mismatch" for the
  bundled orchestrator without ingress. Terraform already omitted the key.

Blocked, not passed:

- **Non-isolated scenario.** The management-group `Azure_Security_Baseline`
  policy forces Key Vault and Storage `publicNetworkAccess=Disabled` and
  reverts changes. Post-provision governance could not read the audit HMAC
  secret (403), and the Container Apps would also lack a network path to Key
  Vault at runtime. A resource-group exemption needs management-group
  permissions, which the validator does not have.
- **Isolated scenario, `new` mode.** A new Gateway becomes private and needs
  `Microsoft.Network/AllowPrivateEndpoints`, which is still `Pending` (T034).
- **Isolated scenario, `existing` mode.** Not attempted. The owner-managed
  Gateway would need its own route to the private Foundry account.

Not verified live in the integrated workload: Gateway routing for the
Orchestrator and MCP, rollback to direct routing, and `existing` mode. The
earlier stack and Terraform harness evidence above remains the live evidence
for Gateway creation, RBAC, model calls, telemetry and disable ordering. The
standard release validation keeps the Gateway disabled, so it covers the
default direct route with both providers.

## Proposed Hosted and network amendment (2026-12-27)

The earlier findings describe the original implementation. The decisions
below apply to the proposed extension, not a new live acceptance run.

### Publication identity

**Decision:** Use the [Hosted instance identity](https://learn.microsoft.com/azure/foundry/agents/how-to/manage-hosted-agent#retrieve-the-agent-identity-for-role-assignments)
and the [Gateway caller role and audience](https://azure.github.io/aigateway/labs/11-entra-rbac/).
Reconcile prior publications at provision and new identities at deployment.

**Rationale:** `native_deploy.deploy_hosted` already discovers each runtime
principal after publishing. The pinned Orchestrator `v7.4.2` rejects Hosted
in `src/native/config.py`, but `model_client` already selects by routing
configuration. MCP `v2.1.0` selects NL2SQL inference independently of host.

**Alternatives:** Granting the project principal authorizes the wrong caller.
Requiring a Container App or pre-existing identity prevents first deployment.

### Route changes

**Decision:** Use [Hosted session management](https://learn.microsoft.com/azure/foundry/agents/how-to/manage-hosted-sessions)
to enumerate and stop old compute on disable. Require evidence of
[cross-user visibility](https://learn.microsoft.com/azure/foundry/agents/how-to/manage-hosted-sessions#view-and-manage-sessions-across-users).

**Rationale:** The Orchestrator treats route settings as structural. The
shared lifecycle records the prior host and publication names in the
`AI_GATEWAY_DRAIN_STATE` App Configuration key before publishing direct
routing. It pages through each Hosted publication's sessions, stops active
sessions, verifies terminal compute states and rechecks the session list.
Interrupted drains resume from the durable record, which is cleared only after
post-provision Gateway reconciliation succeeds. The existing PowerShell and
shell pre-provision hooks both invoke this shared module, so no hook-specific
branch is needed.

**Alternatives:** Republishing or stopping a snapshot of sessions alone does
not prevent new sessions from starting. Operator confirmation is required on
a retry of the recorded Hosted transition after independently verifying
that callers no longer use the previous Gateway.

**Validation boundary:** These are offline tests with a mocked session API.
Cross-user session visibility, the provisioner identity's `Foundry User`
permissions, and the observed status after stopping a real session remain
unverified until a separately authorized minimal live test. A list, stop,
status, pagination or timeout error blocks Gateway cleanup without independent
operator confirmation. An unverified App Configuration write blocks cleanup
even with confirmation.

### Outbound allocation

**Decision:** Separate [private ingress](https://ai.gateway.azure.com/docs/networking/private-endpoints)
from [dedicated outbound integration](https://ai.gateway.azure.com/docs/networking/vnet).
Use a managed allocation on first private activation or an explicit compatible ID.

**Rationale:** [Hosted egress](https://learn.microsoft.com/azure/foundry/agents/concepts/agents-networking-deep-dive)
originates from the agent subnet. It targets the Gateway PE, not the
outbound integration subnet. The [ARM contract](https://learn.microsoft.com/azure/templates/microsoft.apimanagement/2026-11-01/aigateways)
requires the outbound subnet in the Gateway region with the
`Microsoft.App/environments` delegation. It does not specify an APIM CIDR.

**Alternatives:** The existing `Microsoft.Web/serverFarms` reservation
is incompatible. Creating an empty reservation in every installation wastes
addresses. Selecting by enablement alone risks subnet deletion on disable.
The compatibility boundary is the existing allocation, not its default name.
No live check of the preview registration, Hosted routing or session restart
was performed for this amendment.

### Offline implementation evidence

- ALZ: focused Python regressions cover Hosted bootstrap, existing-mode
  read-only access, first Bicep provision without MCP, route readback,
  host/mode changes, mixed callers, and partial drain retries. The PowerShell
  preflight suite, three focused Bicep contracts, scoped graph normalization,
  and 251 Terraform mock scenarios passed. Neither provider was deployed.
- Orchestrator: [v7.5.0](https://github.com/Azure/agent-app-orchestrator/releases/tag/v7.5.0)
  is pinned at `32e9614d5e64d54c996d7ef4f8bac441ba20260f`. Its published
  configuration removes the Hosted restriction while retaining the Search
  guard. [The release PR](https://github.com/Azure/agent-app-orchestrator/pull/526)
  includes Hosted support and records 1,317 component tests and 12 subtests
  passed, with one optional cross-component UI test skipped. The earlier
  candidate passed 32 focused Gateway tests and 291 native runtime tests (one
  skipped), including no-direct-fallback coverage. This is not integrated
  live Gateway acceptance.
- MCP: the component and `v2.1.0` pin are unchanged. The published tag was
  verified against the manifest commit. Its [Gateway PR](https://github.com/Azure/agent-app-mcp/pull/129)
  passed its Python and quality CI. The local focused test did not start:
  the local MCP SDK is incompatible, and restoring the published dependency
  set failed on a TLS handshake to the package host.
- After the v7.5.0 pin, 372 focused ALZ tests and 136 subtests passed;
  seven cross-component binding tests were skipped because their real
  checkouts and dependencies were unavailable. Release and application
  contracts passed 109 tests and 115 subtests. Terraform passed 251 mock
  scenarios; scoped Bicep graph normalization rejected 114 graph and 135
  subnet/Basic/native-delta mutations. These offline checks do not establish
  deployed provider parity or live inference.