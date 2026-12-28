# Feature Specification: Native Azure AI Gateway model routing

**Feature Branch**: `feature/ai-gateway-architecture`

**Proposed amendment**: `feature/hosted-native-ai-gateway` (target: Agent LZ `v7.7.1`)

**Created**: 2026-12-14

**Status**: Draft

**Input**: Azure/agent-landing-zone#1023, [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md), and proposed [ADR-0050](../../docs/adr/ADR-0050-ai-gateway-owned-resource-cleanup.md).

## Clarifications

### Session 2026-12-18

- Q: Which Gateway ownership modes should be supported? -> A: Both new workload-specific and existing administrator-managed Azure AI Gateways.
- Q: Which request paths should the opt-in affect? -> A: Orchestrator and MCP NL2SQL model inference only. Foundry IQ Search-to-model remains direct; MCP/Toolbox tool transport is unchanged.
- Q: What should happen when `AI_GATEWAY_TYPE` is supplied? -> A: Reject every supplied legacy value with an actionable error. Do not alias it or silently fall back.
- Agent Landing Zone supports only the dedicated Azure AI Gateway product (`Microsoft.ApiManagement/aigateways`). APIM service (`Microsoft.ApiManagement/service`), its provider/mode choices, and its own configuration remain outside this feature and belong to the separate AI Gateway Landing Zone.
- The single opt-in is `AI_GATEWAY_ENABLED`, default `false`. When false, preserve current direct model routing; when true, use the native Gateway for supported model-inference requests.
- Microsoft documents `backend.subnet` for Gateway-to-backend private connectivity, requiring delegation to `Microsoft.App/environments` and the Gateway region, without a documented CIDR size. The original supplied-only decision is amended below. The existing APIM reservation is not a native Gateway subnet and must not be reused.
- Gateway-specific inbound Private Link, private DNS, and preview/GA prerequisites were not established by the documentation reviewed on this date. Superseded by the 2026-12-22 private ingress amendment below. Do not infer service GA status from an ARM API version.

### Session 2026-12-20

- Q: What does disabling Gateway routing do to resources? -> A: It first restores direct model routing, then removes only the Agent LZ-owned native Gateway and its owned resources when the prior ownership mode was `new`. Agent LZ creates the required Gateway caller/backend role assignments when enabling `new` mode but does not explicitly delete them on disable; stale assignments may require manual cleanup. It never deletes Foundry accounts or deployments, resource groups, networks, subnets, unrelated private endpoints or unrelated role assignments. In `existing` mode, disabling stops Gateway calls and leaves the Gateway and its administrator-owned access unchanged.
- Provider lifecycle must prove Gateway ownership before deletion. Bicep must use a Gateway-only deployment stack with resource deletion enabled and resource-group deletion detached; Terraform may destroy only the Gateway while retaining role-assignment state. Do not use ARM complete mode or broad cleanup. If ownership cannot be proven, fail closed and leave the Gateway untouched.
- This lifecycle clarification requires a reviewed and merged spec-only PR before implementation.
- The caller and backend roles are distinct assignments. The selected lifecycle does not explicitly delete either one on disable; verify provider behavior and document stale-assignment recovery before implementation.

### Session 2026-12-22 (private ingress amendment)

- Q: Should a new Gateway support private ingress under network isolation? -> A: Yes. The AI Gateway product documentation ("Configure inbound access") now documents inbound private endpoints: group `Gateway`, the cluster-specific private DNS zone returned by the Gateway Private Link resource (`requiredZoneNames`, for example `privatelink.eastus2-01.ai.gateway.azure.com`), a subnet separate from the outbound integration subnet, and the `Microsoft.Network/AllowPrivateEndpoints` subscription feature, which is a preview that may require Microsoft approval.
- With `networkIsolation=true`, `new` mode creates a private Gateway: public network access `Disabled`, one Gateway-owned private endpoint in the existing landing-zone private-endpoint subnet and, unless `policyManagedPrivateDns=true`, a Gateway-owned private DNS zone (name read from the Gateway), its spoke VNet link and the endpoint DNS zone group. These resources live beside the Gateway and are removed with it. The backend subnet is required so the Gateway reaches the private Foundry account. See the amendment below for allocation.
- Agent LZ never registers the preview feature. If it is not `Registered`, provisioning fails closed before creating the Gateway and never falls back to public access.
- Hub-and-spoke DNS has two options. With `policyManagedPrivateDns=true`, Azure Policy owns the zone group. Or set the azd environment value `EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID` to an existing `privatelink.<cluster>.ai.gateway.azure.com` zone: the endpoint zone group references it, and Agent LZ never creates, links or deletes that zone. The zone's VNet links remain owned by the DNS owner. This is an environment-only input because `main.bicep` is at its 256-parameter limit; both providers receive it from the lifecycle.

### Session 2026-12-27 (proposed Hosted and outbound subnet amendment)

- Q: When should a fresh isolated deployment allocate the outbound subnet? -> A: Only on first use of a private `new` Gateway when Agent LZ manages subnets and no external ID was supplied. Keep it on disable and reuse it on re-enable. This supersedes the supplied-only restriction above, not the prohibition on converting existing subnets.
- Q: Which host and network combinations are in scope? -> A: Hosted and Container Apps, public and isolated. Hosted-to-private-Gateway reachability is unverified; until authoritative support and evidence exist, block that Hosted/private combination before publishing or changing routes. Do not block public Hosted or private Container Apps.
- Q: Who authorizes Hosted callers? -> A: The workload authorizes each publication for `new`; for `existing`, report the required grants to the administrator without changing access or making their presence a deployment prerequisite.
- Q: How does disablement handle running Hosted sessions? -> A: Stop their compute automatically, without deleting conversations. Allow explicit operator confirmation after independent verification. Unconfirmed callers block removal.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Preserve direct model routing by default (Priority: P1)

An operator deploys or updates a workload without opting in and retains the current direct model routing. Search-to-model and MCP/Toolbox tool flows are not changed by the model-routing setting.

**Why this priority**: Existing workloads must not be forced into new cost, resources, or authentication behavior.

**Independent Test**: Compare representative existing deployments with `AI_GATEWAY_ENABLED` omitted and set to `false`; verify model requests remain direct and no Gateway is created.

**Acceptance Scenarios**:

1. **Given** `AI_GATEWAY_ENABLED` is omitted or `false`, **When** the workload handles a model inference request, **Then** it uses the current direct route and does not create or call an Azure AI Gateway.
2. **Given** `AI_GATEWAY_ENABLED` is false, **When** Foundry IQ performs Search-to-model work or MCP/Toolbox handles tools, **Then** those existing flows remain unchanged.
3. **Given** any value is supplied for legacy `AI_GATEWAY_TYPE`, **When** configuration is validated, **Then** it fails with an actionable migration message rather than being ignored or translated.
4. **Given** a workload-created Gateway is disabled, **When** the workload is updated, **Then** direct model routing is restored before only the Agent LZ-owned Gateway and its owned resources are removed. Agent LZ does not explicitly delete its Gateway-related role assignments; stale assignments may remain for operator cleanup. No Foundry account/deployment, resource group, network, subnet, unrelated private endpoint, or unrelated role assignment is removed.
5. **Given** an administrator-owned Gateway is selected, **When** Gateway routing is disabled, **Then** the workload stops calling it without deleting or changing the Gateway or its administrator-owned access.

### User Story 2 - Use the native Gateway (Priority: P1)

An operator enables the dedicated Azure AI Gateway for a workload and chooses a new workload-specific Gateway or an administrator-managed existing Gateway.

**Why this priority**: The native Gateway provides the governed model-routing path while preserving both workload-specific and centrally managed ownership.

**Independent Test**: Enable routing in `new` and `existing` ownership modes; verify a supported model request uses the Gateway and unsupported operations fail explicitly without direct fallback.

**Acceptance Scenarios**:

1. **Given** a valid new Gateway configuration, **When** provisioning completes, **Then** one native Azure AI Gateway is owned by the workload and has supported model backends registered.
2. **Given** a valid existing Gateway configuration, **When** the workload is provisioned, **Then** it uses the administrator-configured Gateway without creating, changing, or deleting that Gateway.
3. **Given** a supported model operation and `AI_GATEWAY_ENABLED=true`, **When** Orchestrator or MCP NL2SQL performs inference, **Then** the request uses the Gateway and the agent does not receive a backend provider credential.
4. **Given** a required model operation or Gateway capability is unsupported or unverified, **When** the enabled route is configured or invoked, **Then** it fails explicitly and never silently falls back to direct access.

### User Story 3 - Keep distinct retrieval and tool flows separate (Priority: P1)

An operator enables Gateway model routing without changing Foundry IQ Search-to-model or MCP/Toolbox tool transport.

**Why this priority**: These paths have separate owners and authorization contracts and must not be conflated with model inference routing.

**Independent Test**: Exercise model inference, Foundry IQ Search-to-model, and MCP/Toolbox tool operations with the setting both false and true; confirm only the specified model-inference path changes.

**Acceptance Scenarios**:

1. **Given** Foundry IQ Search-to-model is enabled, **When** model routing is enabled or disabled, **Then** its configured Search/Foundry path is unchanged.
2. **Given** MCP/Toolbox tools are enabled, **When** model routing is enabled or disabled, **Then** tool discovery, invocation, and authorization continue through their existing path.
3. **Given** a model request originates from MCP NL2SQL, **When** Gateway routing is enabled and the required model operations are supported, **Then** those model requests use the Gateway without changing the MCP tool transport.

### User Story 4 - Govern usage and investigate calls (Priority: P2)

An operator configures supported model limits and uses Gateway records to understand model calls.

**Why this priority**: Governance must not imply enforcement or attribution that the Gateway does not provide.

**Independent Test**: Configure supported and unsupported limits, generate model calls, and inspect enforcement and available records.

**Acceptance Scenarios**:

1. **Given** a supported requested model limit, **When** calls exceed it, **Then** the Gateway enforces it according to its documented counting, estimation, and concurrency behavior.
2. **Given** an unsupported requested limit, **When** configuration is validated, **Then** it fails with an actionable explanation instead of claiming the limit is active.
3. **Given** an agent makes a model call, **When** Gateway telemetry is available, **Then** call and outcome records are sent to workload monitoring, supported attribution fields are available, and sensitive content is not logged by default.

### User Story 5 - Know the verified network boundary (Priority: P1)

An operator can run a new Gateway privately under network isolation, using documented Gateway private ingress and Gateway-to-backend networking, and knows which prerequisites block it.

**Why this priority**: Backend egress, caller ingress, DNS, regional availability, and preview status are distinct operational and security properties.

**Independent Test**: Compare fresh, supplied and retained outbound networks through enable, disable and re-enable. Check that inbound endpoints never occupy the outbound subnet.

**Acceptance Scenarios**:

1. **Given** a private backend requires Gateway VNet integration, **When** a compatible subnet is explicitly supplied, **Then** its delegation and same-region requirement are validated without changing the subnet.
2. **Given** a fresh isolated deployment with subnet creation enabled and no external ID, **When** a private `new` Gateway is first enabled, **Then** a single provisioning run creates its dedicated outbound subnet and security group before connecting the Gateway, without manual preparation.
3. **Given** `networkIsolation=true` and a new Gateway with a compatible backend subnet, **When** the workload is provisioned, **Then** the Gateway has public network access disabled and a private endpoint distinct from the Foundry endpoint in `pe-subnet` by default. DNS uses the Gateway-reported zone, a supplied hub zone or Policy as specified in FR-016.
4. **Given** a Gateway region is selected, **When** availability is checked, **Then** it is checked against Microsoft's current Gateway region list.
5. **Given** the `Microsoft.Network/AllowPrivateEndpoints` subscription feature is not `Registered`, **When** private ingress is required, **Then** provisioning fails closed before creating the Gateway and never registers the feature or falls back to public access.
6. **Given** a fresh installation, **When** routing is off, public without backend integration or `existing`, **Then** no outbound subnet, security group or APIM reservation is allocated for this feature.
7. **Given** a managed outbound subnet, **When** the operator disables and re-enables the Gateway, **Then** its subnet and security group keep their original identities.
8. **Given** an invalid supplied ID, incompatible legacy reservation or no authorized source of private connectivity, **When** provisioning runs, **Then** it reports the corrective action without converting a subnet or using a public route.
9. **Given** the reference architecture or Gateway runbook diagram, **When** an operator follows the network path, **Then** the diagrams distinguish both private endpoints in `pe-subnet`, Gateway egress through `ai-gateway-subnet`, mark Hosted-to-private-Gateway reachability as blocked pending evidence, and show no APIM on the native path.

### User Story 6 - Route Hosted inference through the Gateway (Priority: P1)

An operator can govern inference for conversational and workflow publications without deploying a Container Apps Orchestrator or enabling MCP.

**Why this priority**: Hosted is the default host. Its calling identities become available only after publication.

**Independent Test**: Simulate a first deployment, a partial failure in `both`, a retry, Gateway recreation and an interrupted disable with active sessions from different users.

**Acceptance Scenarios**:

1. **Given** no prior publications, **When** provisioning runs, **Then** it validates configuration without requiring future identities. After deployment, each selected publication has its own caller grant for `new` before its endpoint is advertised.
2. **Given** two publications and one failed grant, **When** the operator retries or recreates the Gateway, **Then** both identities receive exactly their required access without duplicates or partial success.
3. **Given** an administrator-managed Gateway, **When** deployment completes, **Then** the administrator receives the caller IDs, role and scope. A denied inference request fails without direct fallback.
4. **Given** active Hosted and optional Container Apps callers, **When** routing is disabled, **Then** every prior caller stops using the old route before removal. A failed attempt resumes this check even if configuration already says disabled.
5. **Given** a private Gateway and a Hosted publication, **When** reachability has not been authoritatively verified, **Then** provisioning fails before publishing or changing routes with a clear blocker. This applies to new and existing Gateways; public Hosted and private Container Apps remain unaffected.

### Edge Cases

- The Gateway endpoint or resource ID is missing, mismatched, inaccessible, or not a native Azure AI Gateway.
- `AI_GATEWAY_TYPE` is present, including legacy values `none`, `aiGateway`, or `apim`.
- A selected Gateway lacks the required caller identity method, backend route, model operation, telemetry field, or requested limit.
- Gateway model inference does not support a required NL2SQL embedding operation or model protocol.
- An external model provider requires a credential, which must remain gateway-side and protected.
- A user lacks access to a protected MCP tool or source; the existing tool path must preserve its current authorization behavior.
- A backend subnet has the wrong delegation or region, is inaccessible to the deployment identity, overlaps another subnet, is occupied, or conflicts with legacy ownership.
- Publication names collide, the host or mode changes, or session visibility covers only the deployment identity.
- The private-endpoint preview feature is not approved, the private-endpoint subnet is missing, or private DNS is centrally managed by Azure Policy.
- A deployment has no App Configuration store or cannot securely provide equivalent runtime settings.
- The selected Gateway is shared, its routes are changed externally, or a retry follows partial provisioning.
- A prior Gateway resource is missing from provider ownership state or a deployment stack is out of sync; Gateway cleanup must fail closed rather than infer ownership from a name or tag. Required role-assignment principals and scopes must be verified before creation.
- Disablement follows a partial cleanup failure; direct routing remains selected and a retry removes only the remaining Agent LZ-owned Gateway resources.
- A required model operation fails; enabled model routing must not switch to a direct endpoint.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `AI_GATEWAY_ENABLED` MUST be the single Gateway enablement setting and MUST default to `false`; absent or `false` MUST preserve current direct model routing.
- **FR-002**: Agent LZ MUST support only the dedicated Azure AI Gateway. APIM service selection, deployment, mode, and policy configuration MUST remain outside this feature.
- **FR-003**: When enabled, operators MUST be able to use a new workload-specific Gateway or supply an existing Gateway endpoint and resource ID. Existing mode MUST NOT create, modify, or delete the Gateway or its network.
- **FR-004**: When enabled, supported Orchestrator and MCP NL2SQL model-inference operations MUST use the native Gateway. Unsupported or unverified required operations MUST fail explicitly without direct fallback.
- **FR-005**: Foundry IQ Search-to-model MUST remain outside the Gateway integration. MCP/Toolbox tool discovery, invocation, and authorization MUST remain on their existing flow.
- **FR-006**: Any supplied `AI_GATEWAY_TYPE` MUST fail configuration validation with an actionable migration message. Values MUST NOT be aliased, ignored, or interpreted as permission to use APIM.
- **FR-007**: Agent-to-Gateway authentication MUST use Microsoft Entra ID and managed identity where supported. Required token audiences and authorization MUST be verified; unsupported paths MUST remain blocked.
- **FR-008**: Gateway-to-model authentication MUST prefer managed identity. A backend credential MAY be used when required by the provider, protected on the Gateway side and never passed to agents.
- **FR-009**: Role assignments MUST follow least privilege. Credentials, bearer tokens, and sensitive model or tool content MUST NOT be published in plaintext configuration, source code, or default logs.
- **FR-010**: Bicep and Terraform MUST implement equivalent supported Gateway inputs, defaults, ownership, outputs, metadata, runtime publication, identity, network behavior, and lifecycle.
- **FR-011**: Runtime configuration MUST use App Configuration in the standard mode and an equivalent secure mechanism in other supported modes. Unsafe or unsupported configuration modes MUST fail explicitly.
- **FR-012**: Operators MUST be able to configure supported model request, token, or cost limits where available. Unsupported requested limits MUST be rejected. No new generic limits are imposed by default.
- **FR-013**: Model-call and outcome records MUST be sent to workload monitoring where supported. Available caller, workload, agent, model, and token dimensions MUST be documented; sensitive content MUST NOT be logged by default.
- **FR-014**: When `AI_GATEWAY_ENABLED` becomes false or is absent, Agent LZ MUST restore direct model routing before cleanup. If the prior ownership mode is `new`, it MUST remove only the Agent LZ-owned native Gateway and MUST NOT explicitly delete Gateway-related role assignments created for that Gateway. Such assignments may become stale and require operator cleanup; provider behavior when deleting a Gateway-scoped assignment MUST be verified and documented. Agent LZ MUST preserve Foundry accounts and deployments, resource groups, networks, subnets, unrelated private endpoints and DNS zones, and unrelated role assignments. The Gateway-owned private endpoint, DNS zone, VNet link and zone group are removed with the Gateway. In `existing` mode, it MUST NOT delete or modify the administrator-owned Gateway or its access.
- **FR-015**: A private `new` Gateway MUST use a dedicated outbound subnet in its region, delegated only to `Microsoft.App/environments`. An explicit `AI_GATEWAY_BACKEND_SUBNET_ID` MUST be validated read-only, without duplicate allocation or substitution. Otherwise the foundation MUST reuse its proven managed subnet or create `ai-gateway-subnet` and its security group on demand when `DEPLOY_SUBNETS` and `DEPLOY_AI_GATEWAY_SUBNET` are true; no additional interactive confirmation is required. If either creation control is false, a valid supplied or retained subnet is required. Without a valid source, fail closed. Validate subscription scope against the documented Gateway API constraints and the deployment identity's permissions; do not infer a same-subscription rule or CIDR minimum from APIM. Preserve these foundation resources on disable or mode change. Never adopt, delete or redelegate an APIM reservation.
- **FR-016**: With `networkIsolation=true`, `new` mode MUST create a private Gateway (public network access `Disabled`) with a Gateway-owned private endpoint (group `Gateway`) in the existing private-endpoint subnet, separate from the outbound subnet. Unless `policyManagedPrivateDns=true`, create the endpoint DNS zone group and, unless `EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID` is supplied, a Gateway-owned private DNS zone named from the Gateway `requiredZoneNames` and its spoke VNet link. An existing zone MUST only be referenced by the zone group, never created, linked or deleted, and MUST be rejected outside a private `new` Gateway or together with policy-managed DNS. Require the FR-015 backend and fail closed unless `Microsoft.Network/AllowPrivateEndpoints` is `Registered`, without registering it or falling back to public access. Private end-to-end validation MUST NOT be claimed without deployed evidence.
- **FR-017**: The local model deployment setting MUST remain independent. Disabling local model deployments MUST NOT be represented as Gateway support.
- **FR-018**: Operator documentation MUST describe default-off direct routing, new and existing native Gateway ownership, model-path boundaries, regional availability, verified identity/network behavior, limitations, and explicit blockers. APIM may appear only in the separate ownership boundary.
- **FR-019**: Offline contracts MUST cover both infrastructure providers, default-off behavior, enabled route selection, invalid/legacy configuration, ownership modes, failure behavior, and unchanged Foundry IQ and MCP/Toolbox paths.
- **FR-020**: Required chat and NL2SQL embedding model operations MUST be verified against native Gateway capabilities before being declared supported. A blocked capability MUST NOT use a direct fallback.
- **FR-021**: Provider compilation, mocks, and plans MUST NOT be reported as deployed Azure parity or private-network validation. Missing evidence MUST be identified as blocked or unverified.
- **FR-022**: Lifecycle guidance MUST cover upgrades, repeated deployment, mode changes, false-triggered cleanup, rollback, and partial-failure recovery without silently deleting or changing a shared Gateway or its network.
- **FR-023**: Bicep and Terraform MUST implement the same false-triggered cleanup boundary: direct routing is applied before deleting only the new Gateway. Both providers MUST create the verified least-privilege caller/backend role assignments when enabling `new` mode and MUST NOT explicitly destroy those assignments when disabling it. Bicep deletion MUST use a Gateway-only deployment stack with resource-group deletion detached; Terraform MUST destroy only the state-owned Gateway while retaining role-assignment state. Provider behavior and stale-assignment recovery MUST be tested and documented. If Gateway ownership cannot be proven, cleanup MUST fail closed.

- **FR-024**: Both hosts MUST support the same Gateway inference route when the caller can reach the selected Gateway. Validate effective configuration, distinct publication names in `both`, and incompatible `SEARCH_RETRIEVAL_ENABLED=true` before changing routes. Keep the runtime rejection of that combination. Do not require a future Hosted identity, image digest or Container Apps caller at first provision.
- **FR-025**: For `new`, grant each verified Hosted runtime identity `AI Gateway Models User` only on the selected Gateway's default workspace. Reconcile existing publications on reprovision and missing grants on deploy or retry. For `existing`, report the required access without writing or requiring administrator grants at deployment.
- **FR-026**: Before removing the old Gateway, confirm all previously published callers have left the old route, including Hosted sessions across users and Container Apps replicas. Automatically stop old Hosted compute without deleting sessions. Persist pending work before switching configuration. Incomplete visibility, failure or timeout MUST block removal until retry succeeds or the operator explicitly confirms the route for all affected callers.
- **FR-027**: The central reference architecture and Gateway runbook diagrams MUST show Container Apps callers reaching the Gateway private endpoint where configured, the Gateway reaching the Foundry private endpoint through `ai-gateway-subnet`, both private endpoints in `pe-subnet` by default, Hosted-to-private-Gateway reachability marked blocked pending evidence, and no APIM reservation on the native path.
- **FR-028**: Until Microsoft documentation confirms a supported Hosted-to-private-Gateway network path and one explicitly authorized smoke test records a successful authenticated model inference from a Hosted publication through a private Gateway endpoint (including private DNS resolution to the endpoint), provisioning MUST reject a Hosted publication paired with a private Gateway (`publicNetworkAccess=Disabled`) before publishing or changing routes, for both new and existing Gateways. If the private/public status of an existing Gateway cannot be established read-only, fail closed for Hosted. This blocker MUST NOT affect public Hosted or private Container Apps. No enabled request may fall back to direct inference. Record the documentation and sanitized smoke-test evidence in `research.md`; this small test does not require provisioning the full Agent LZ.
- **FR-029**: In `new` mode, the native Gateway, Gateway-owned private endpoint, Agent LZ-owned private DNS zone and telemetry component MUST be owned in the Foundry resource group (`AZURE_RESOURCE_GROUP`). Network subnets remain in their configured network resource group; existing administrator-managed Gateways remain read-only and may be elsewhere. On upgrade, Bicep MUST discover and validate the legacy application-resource-group stack, verify the old route is disabled and Hosted drainage confirmed when applicable, then remove only that stack before creating the new Foundry-scoped stack. Ambiguous dual stacks or out-of-boundary resources MUST fail closed. Terraform MUST plan the equivalent parent-scope change without changing the network or deleting either resource group.

### Key Entities

- **Gateway selection**: The `AI_GATEWAY_ENABLED` value, ownership mode, endpoint, resource identity, and verified backend-network requirements.
- **Outbound allocation**: Foundation-owned or administrator-supplied network identity, independent of the disposable Gateway.
- **Hosted caller**: A verified publication, its version and runtime identity, and its active sessions during route changes.
- **Model route**: A supported model inference operation, Gateway endpoint, model alias, authentication, and operation-specific capability status.
- **Gateway policy**: A supported, explicitly configured model request, token, cost, or attribution control.
- **Call record**: Outcome and available attribution dimensions for one model inference operation.
- **Validation evidence**: A tested component combination, model operation, network scenario, observed result, or blocker.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every tested configuration with `AI_GATEWAY_ENABLED` absent or false preserves direct model routing and creates no new Agent LZ-owned Gateway resources; disabling a prior `new` deployment removes only its approved, state-tracked resources.
- **SC-002**: Every tested supported model-inference request with Gateway enabled uses the selected native Gateway; unsupported required operations fail without direct calls.
- **SC-003**: All tested `AI_GATEWAY_TYPE` values fail with a clear migration diagnostic.
- **SC-004**: Tests confirm Foundry IQ Search-to-model and MCP/Toolbox tool transport are unchanged when Gateway model routing is toggled.
- **SC-005**: Both new and existing Gateway ownership modes are testable; existing administrator-owned Gateway and network resources remain unchanged.
- **SC-006**: Both infrastructure providers satisfy the same default, input, ownership, output, identity, and runtime configuration contract.
- **SC-007**: Provider tests show the private Gateway shape (public access disabled, Gateway-owned endpoint and DNS, policy-managed DNS variant, feature gate). Private deployed validation is reported as blocked until the preview feature is approved and a deployed call from the VNet resolves the private IP.
- **SC-008**: Each supported model call produces a call and outcome record with available attribution and no sensitive content by default.
- **SC-009**: Provider tests and authorized lifecycle acceptance show that disabling `new` mode restores direct routing and removes only the Agent LZ-owned Gateway and its owned resources without explicitly deleting its Gateway-related role assignments. Tests document any stale assignments and safe operator cleanup, while proving that Foundry accounts/deployments, resource groups, networks, subnets, unrelated private endpoints and role assignments, and administrator-owned Gateways remain unchanged. Disabling `existing` mode leaves the admin Gateway and its access unchanged.
- **SC-010**: Both providers allocate zero outbound subnets before first use, exactly one on first managed private activation and zero additional subnets after retry or reactivation. External and legacy subnets have zero ownership or delegation changes.
- **SC-011**: For `new`, one publication yields one authorized Hosted caller, `both` yields two, and repeated deployment adds no duplicate grants. All tested enabled failures produce zero direct inference calls.
- **SC-012**: No tested disablement removes the Gateway with an unconfirmed caller. Retrying after an interrupted transition finishes without deleting conversations or the outbound allocation.
- **SC-013**: Updated draw.io, SVG and dependent diagram exports show the two distinct private endpoints, the native Gateway egress subnet, no APIM reservation in the native Gateway path, and the Hosted/private reachability blocker; the engineering workflow diagram remains unchanged.
- **SC-014**: Offline regressions reject Hosted plus a new or existing private Gateway before route mutation, including when an existing Gateway's network status cannot be established, while allowing public Hosted and private Container Apps. The blocker remains until `research.md` records both Microsoft documentation of the supported network path and the explicitly authorized successful private-DNS/authenticated-inference smoke test.

## Assumptions

- Operators have the permissions needed for their selected native Gateway ownership mode. Existing Gateways and their backends are configured by their owners.
- The current default behavior is direct model routing. The standard runtime configuration label remains `agent-lz`.
- Microsoft documents Chat Completions in its Gateway quickstart; support for each required embedding operation, workload caller identity, telemetry dimension, and control must be verified before that route is offered.
- The currently documented Gateway region list is authoritative for regional checks at implementation time. Stable ARM API versions do not alone establish service GA.
- No benchmark or universal latency, cost, or usage threshold is assumed. The operator chooses workload-specific limits.
- This specification does not authorize implementation before its spec-only PR is merged, production deployment, release publication, Azure validation, or changes to shared infrastructure.
