# Feature Specification: Optional AI gateway

**Feature Branch**: `feature/ai-gateway-architecture`

**Created**: 2026-12-14

**Status**: Draft

**Input**: Azure/agent-landing-zone#1023 and maintainer decisions recorded in [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md).

## Clarifications

### Session 2026-12-14

- APIM Premium v2 is included only after its networking mode is specified and validated. Standard v2 is the initial private reference path.
- Include standalone Azure AI Gateway private networking in preview. An unavailable private test is blocked, not passed.
- For agent-to-gateway calls, use managed identity with Entra ID where supported. Block unsupported paths pending a safe alternative.
- For gateway-to-model calls, prefer managed identity and allow a protected backend credential when the provider requires it. Agents never receive backend credentials.
- For gateway-to-MCP calls, preserve user identity when required by tool permissions. Otherwise use managed identity where supported. Block undecided alternatives.
- An existing gateway is configured by its administrator. Deployment verifies the supplied integration without automatically changing the gateway.
- Block required MCP paths that are unsupported or unvalidated, without an automatic direct fallback.
- Reject requested unsupported limits. Do not impose new generic limit values by default.
- Require call and outcome records. Capture other attribution fields where supported, with limitations documented and no sensitive content logged by default.
- The private integration is not complete or validated until the required deployed-agent tests pass. Code may be prepared and reviewed while validation is blocked.
- Use App Configuration in the standard mode and provide equivalent secure configuration in other supported modes where viable. Reject unsafe modes rather than silently reverting to direct access.
- Support both isolated and non-isolated deployments, each with explicit security requirements and separate evidence.
- Q: What happens to a workload-created gateway when its operator selects `none`? → A: Stop using it but retain it. Removal is a separate explicit operation. Block the change if retention cannot be guaranteed.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Preserve deployments without a gateway (Priority: P1)

An operator continues to deploy and update an existing workload without enabling a gateway or changing model and tool connectivity.

**Why this priority**: Existing workloads must not be forced into new cost, resources or authentication behavior.

**Independent Test**: Compare representative existing deployments with gateway selection omitted and set to `none`.

**Acceptance Scenarios**:

1. **Given** a deployment without gateway inputs, **When** it is provisioned or updated, **Then** no gateway is created and existing model and tool behavior remains unchanged.
2. **Given** gateway type `none`, **When** either mode value is supplied, **Then** no gateway is provisioned or contacted and the mode does not change existing behavior.
3. **Given** local model deployments are disabled, **When** no gateway is configured, **Then** the setting alone is not represented as a working gateway integration.
4. **Given** an existing workload-created gateway, **When** the operator changes the selection to `none`, **Then** the workload stops using it and retains it for separately authorized removal. If safe retention cannot be guaranteed, the change fails without deleting the gateway.

### User Story 2 - Use a workload-specific gateway (Priority: P1)

An operator enables Azure AI Gateway or APIM for one workload so agents use governed model and MCP paths.

**Why this priority**: A workload-specific gateway is the primary requested governance pattern.

**Independent Test**: Configure each gateway type in `new` mode, verify its supported model and MCP paths and confirm unsupported capabilities fail explicitly.

**Acceptance Scenarios**:

1. **Given** a valid `new` gateway configuration, **When** deployment completes, **Then** the selected gateway is provisioned and supported workload model and MCP backends are registered.
2. **Given** an enabled gateway and a supported model route, **When** an agent invokes the model, **Then** the call uses the gateway and the agent has no backend provider credential.
3. **Given** a supported and validated MCP route, **When** an authorized agent discovers and invokes a tool, **Then** the gateway path is used and applicable user permissions are preserved.
4. **Given** an unsupported or unvalidated required MCP path, **When** it is configured or invoked, **Then** the path fails explicitly and does not silently connect directly.

### User Story 3 - Connect to an existing gateway (Priority: P1)

An operator connects to a centrally managed gateway without deploying another gateway or changing the existing one.

**Why this priority**: Organizations can reuse their existing governance and ownership boundaries.

**Independent Test**: Provide a valid existing gateway endpoint and resource ID, verify the integration and confirm the gateway and its network are not changed.

**Acceptance Scenarios**:

1. **Given** an administrator-configured existing gateway with valid routes, identities and connectivity, **When** the operator selects `existing`, **Then** the workload uses the supplied gateway and creates no replacement.
2. **Given** missing permissions, routes, connectivity or inconsistent gateway inputs, **When** validation runs, **Then** it reports the missing prerequisite and does not modify the existing gateway.
3. **Given** an existing gateway with an administrator-owned network, **When** the workload is deployed, updated or removed, **Then** the deployment does not change that gateway or its network.

### User Story 4 - Govern usage and investigate calls (Priority: P2)

A platform operator configures supported limits and uses gateway records to understand model and tool calls.

**Why this priority**: Governance must be observable and must not imply enforcement that is absent.

**Independent Test**: Configure supported and unsupported limits, generate model and tool calls, and inspect enforcement and available records.

**Acceptance Scenarios**:

1. **Given** a supported requested limit, **When** calls exceed it, **Then** the selected gateway enforces it according to its documented counting, estimation and concurrency behavior.
2. **Given** a requested unsupported limit, **When** configuration is validated, **Then** it fails with an actionable explanation instead of claiming the limit is active.
3. **Given** an agent makes a model or tool call, **When** gateway telemetry is available, **Then** call and outcome records are sent to workload monitoring, supported attribution fields are available, and sensitive content is not logged by default.

### User Story 5 - Validate private and non-isolated connectivity (Priority: P1)

An operator uses the selected gateway in an isolated or non-isolated deployment and knows which scenario has actually been validated.

**Why this priority**: Public connectivity, preview availability and private connectivity are distinct operational and security properties.

**Independent Test**: In an eligible isolated environment for each gateway, invoke a model, discover MCP tools and invoke one tool from the deployed agent through private DNS with public ingress disabled.

**Acceptance Scenarios**:

1. **Given** private prerequisites are met, **When** all three private-path operations succeed for a gateway, **Then** that gateway's tested private integration can be recorded as validated with evidence.
2. **Given** standalone gateway inbound Private Link is unavailable in the subscription, **When** private validation is attempted, **Then** the result is blocked and neither local tests nor a public smoke test are reported as private success.
3. **Given** a supported non-isolated configuration, **When** the gateway is used, **Then** its authentication and network controls are applied and its evidence is recorded separately from private validation.
4. **Given** a reused or occupied subnet, **When** gateway prerequisites are evaluated, **Then** incompatible delegation is reported rather than changed automatically.

### Edge Cases

- The gateway endpoint or resource ID is missing, mismatched, inaccessible or belongs to a different gateway type.
- A selected gateway lacks a required identity method, MCP route, telemetry field or requested limit.
- An external model provider requires a credential, which must remain gateway-side and protected.
- A user lacks access to a protected MCP tool or source, or delegated authorization is unavailable.
- A gateway's private DNS, endpoint, subnet, region, firewall or subscription preview prerequisite is missing.
- A deployment has no App Configuration store or cannot securely provide equivalent runtime settings.
- The selected gateway is shared, its routes are changed externally, or a retry follows partial provisioning.
- A legacy deployment is upgraded, gateway configuration is removed, or a gateway deployment is rolled back.
- A workload-created gateway is disabled or omitted from a subsequent deployment. Retention must not rely on an unverified provider behavior.
- APIM Premium v2 network mode has not been specified and validated.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Operators MUST select `none`, `aiGateway` or `apim`. Omission MUST default to `none` and preserve existing behavior.
- **FR-002**: For an enabled gateway, operators MUST select a new workload-specific or existing gateway. Existing mode MUST accept a gateway endpoint and resource ID, create no replacement and not automatically modify the gateway or its network.
- **FR-003**: A new gateway MUST register supported workload model backends and MCP paths. Existing gateway routes MUST be configured by its administrator and verified by the workload deployment.
- **FR-004**: With a gateway enabled, supported model and MCP calls MUST use their gateway routes. Unsupported or unvalidated required MCP routes MUST fail explicitly without automatic direct fallback.
- **FR-005**: Agent-to-gateway authentication MUST use Entra ID and managed identity where supported. Unsupported paths MUST be blocked pending a safe alternative.
- **FR-006**: Gateway-to-model authentication MUST prefer managed identity. A backend credential MAY be used when required by the provider, protected on the gateway side and never passed to agents.
- **FR-007**: Gateway-to-MCP authorization MUST preserve user identity when required for tool or source permissions. Otherwise it MUST use managed identity where supported. Undecided alternatives MUST fail closed.
- **FR-008**: Role assignments MUST follow least privilege. Credentials, bearer tokens and sensitive model or tool content MUST NOT be published in plaintext configuration, source code or default logs.
- **FR-009**: Standard v2 MUST be the initial APIM private reference path. Premium v2 MUST NOT be claimed as supported until its chosen networking mode is specified and validated.
- **FR-010**: Standalone Azure AI Gateway private networking MUST be identified as preview with its subnet, region and inbound Private Link enablement prerequisites. Missing preview access MUST block private validation.
- **FR-011**: The APIM Standard v2 subnet reservation MUST remain unchanged. New standalone gateway deployments MUST support a separately created dedicated compatible subnet or an explicitly supplied compatible subnet. Reused or occupied subnet delegation MUST NOT be changed automatically.
- **FR-012**: Bicep and Terraform MUST implement equivalent supported gateway inputs, defaults, ownership, outputs, metadata, runtime publication, identity, network behavior and lifecycle.
- **FR-013**: Runtime configuration MUST use App Configuration in the standard mode and an equivalent secure mechanism for other supported configuration modes. Modes that cannot supply required configuration securely MUST fail explicitly.
- **FR-014**: Operators MUST be able to configure supported request, token and cost limits and cost attribution dimensions. Unsupported requested limits MUST be rejected. No new generic limits are imposed by default.
- **FR-015**: Calls and outcomes MUST be recorded to workload monitoring. Caller, workload, agent, model, tool and token attribution MUST be captured where supported, with unavailable fields documented.
- **FR-016**: Isolated and non-isolated gateway deployment scenarios MUST be supported with their own documented security requirements and validation.
- **FR-017**: The model deployment toggle MUST remain independent of gateway selection. Disabling local models MUST NOT be presented as working gateway support by itself.
- **FR-018**: Operator documentation MUST describe product choice, new and existing modes, prerequisites, regional availability, security, cost, network configuration, limits, telemetry, preview status, limitations and side-by-side migration.
- **FR-019**: Offline contracts MUST cover all type and mode combinations in both providers, including defaults, invalid configuration and unsupported options.
- **FR-020**: For each gateway, private validation MUST demonstrate a model call, MCP discovery and MCP tool call from the deployed agent via private DNS with public ingress disabled. Until all pass, private integration MUST NOT be reported complete or validated.
- **FR-021**: Missing service support, permissions or validation prerequisites MUST be reported as blocked or unsupported. Public tests, mocks and compilation MUST NOT be reported as private deployed parity.
- **FR-022**: Lifecycle guidance MUST cover upgrade, repeated deployment, removal and rollback without silently deleting or changing a shared gateway or its network.
- **FR-023**: Changing the selection to `none` MUST stop gateway use without deleting a previously workload-created gateway. Gateway removal MUST be separate and explicit. If safe retention cannot be guaranteed, the change MUST fail without deleting the gateway.

### Key Entities

- **Gateway selection**: Product, ownership mode, endpoint, resource identity and applicable network configuration.
- **Backend route**: A configured model or MCP tool path and its authentication and authorization requirements.
- **Gateway policy**: A supported, explicitly configured request, token, cost or attribution control.
- **Call record**: Outcome and the attribution dimensions available for one governed operation.
- **Validation evidence**: A product, network scenario, tested component combination, operations and observed result or blocker.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All tested existing configurations retain their established behavior when gateway selection is omitted or `none`, with zero new gateway resources.
- **SC-002**: For each gateway product, both a new workload gateway and an administrator-configured existing gateway can be selected, subject to explicitly documented capabilities and prerequisites.
- **SC-003**: For each validated private gateway path, all three required deployed-agent operations succeed without public gateway ingress. A blocked or public-only result is never counted as private success.
- **SC-004**: In every tested unauthorized or unsupported required MCP case, the call fails without silently using a direct route or exposing a backend credential to the agent.
- **SC-005**: Every tested unsupported requested limit is rejected, and every supported configured limit has an observable enforcement result consistent with its documented counting and concurrency behavior.
- **SC-006**: Every tested gateway call produces a call and outcome record, with supported attribution dimensions and no sensitive content by default.
- **SC-007**: Both infrastructure providers satisfy the same supported gateway type and ownership-mode contract and report separately any missing live evidence.

## Assumptions

- Operators and administrators have the permissions and private connectivity needed for their chosen mode. Existing gateways are preconfigured by their owners.
- Product and region capability, supported identities, MCP forwarding, preview access, available telemetry and enforcement must be verified before an individual path is offered as supported.
- No benchmark or universal latency, cost or usage threshold is assumed. The operator chooses workload-specific limits.
- This specification does not authorize implementation, production deployment, release publication or changes to shared infrastructure.
