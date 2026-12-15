# Feature Specification: Multiple Foundry projects per deployment

**Feature Branch**: `feature/issue-966-multiple-foundry-projects`

**Created**: 2026-12-12

**Status**: Draft

**Input**: Azure/agent-landing-zone#966: allow one Agent Landing Zone deployment to create multiple Foundry projects within one Foundry resource and assign capability hosts to projects.

## Clarifications

### Session 2026-12-12

- Q: Should the new project collection supplement the existing default project or represent the entire project set, and what should happen when a project is omitted later? → A: Use an additive collection. Keep the existing single project as the primary/default, add collection entries under the same accelerator-managed Foundry resource, and retain omitted projects. Decommissioning requires a separate explicit process. Existing single-project inputs and outputs stay unchanged.
- Q: How should capability hosts and role assignments be provisioned for each additional project? → A: Preserve the existing account-level capability-host behavior for the selected network mode, create one project-level capability host per project when Agent Service is enabled, connect those hosts to the current shared Storage, Search, and Cosmos resources, and grant only platform-required identity permissions. Defer customer user/group RBAC.
- Q: Should additional Foundry projects be infrastructure resources only, or must the Agent Landing Zone application components select and use them individually? → A: Keep the existing default project as the sole application/runtime binding. Expose additional project identities through infrastructure outputs only and do not change application component contracts.
- Q: Is project-level access separation sufficient when backing services and some capabilities remain shared? → A: Yes. Promise project-level access and visibility only. Document shared data and cost scope, plus default-project-only capability limitations. Strictly independent data or cost boundaries require a separate Foundry resource or a later design.
- Q: How should Terraform handle an additional project removed from the configuration list? → A: Omission must retain the project while subsequent deployments continue. Plan a durable inventory and ownership mechanism, and stop for maintainer review if safe retention cannot be proven.
- Q: Which Bicep deployment path supports a non-empty additional-project collection? → A: Use the existing `azd` preprovision path only. Reject `PREFLIGHT_SKIP` when the collection is non-empty. Direct Bicep deployments with additional projects are unsupported. Existing single-project deployments retain the current preflight behavior.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Create multiple projects under one Foundry resource (Priority: P1)

An operator configures more than one Foundry project for a team or business unit while retaining a shared Foundry resource.

**Why this priority**: Multiple projects provide project-level access, visibility, and collaboration boundaries without requiring a separate Foundry resource for each team. They do not provide full data or cost isolation when projects use shared resource-level services.

**Independent Test**: Configure one deployment with at least two valid project definitions. Verify that both projects exist under the same Foundry resource and can be identified separately.

**Acceptance Scenarios**:

1. **Given** a deployment configured with two valid project definitions, **When** provisioning completes, **Then** both projects exist under the same Foundry resource and each has a distinct identity.
2. **Given** a project definition with a name already used under that resource, **When** inputs are validated, **Then** the deployment reports the conflict clearly rather than silently merging or replacing project settings.
3. **Given** a project definition that is invalid, **When** inputs are validated, **Then** the deployment reports the invalid value before making dependent provisioning changes.
4. **Given** a deployment with multiple projects, **When** provisioning completes, **Then** the outputs identify every additional project in the current configuration without changing the existing primary-project output contract.
5. **Given** the shared backing-resource design, **When** operators review the deployment guidance, **Then** it explains that data access and costs for shared resource-level services are not isolated per project.
6. **Given** an additional project name already exists under the Foundry resource but is not accelerator-managed, **When** the deployment is validated, **Then** it fails without adopting or changing that project.

---

### User Story 2 - Provision capability hosts for each project (Priority: P1)

An operator can use Agent Service across multiple projects, with each project receiving the required capability host and backing-resource access without changing the shared Foundry resource or another project's identity.

**Why this priority**: Every project enabled for Agent Service needs its own project-level host. The account-level host behavior and project identity permissions must remain compatible with current network modes.

**Independent Test**: Configure two projects with Agent Service enabled. Verify that each receives a project-level host connected to the shared backing resources and the required platform identity grants, while the existing account-level behavior remains unchanged.

**Acceptance Scenarios**:

1. **Given** Agent Service is enabled for a deployment with multiple projects, **When** provisioning completes, **Then** each project has a project-level capability host connected to the shared backing resources.
2. **Given** Agent Service is disabled or a network mode changes the existing account-level host behavior, **When** provisioning completes, **Then** host creation follows the existing capability and network rules without adding an unsupported account-level host.
3. **Given** a project host needs access to a shared backing resource, **When** provisioning completes, **Then** it receives only the platform-required identity permissions and no customer user/group RBAC is added.

---

### User Story 3 - Preserve existing single-project deployments (Priority: P1)

An operator continues to deploy or update an existing single-project environment without changing its project identity, endpoint, or application behavior.

**Why this priority**: The new multi-project capability must not disrupt existing deployments or force customers to migrate configuration just to retain current behavior.

**Independent Test**: Provision and update a representative configuration that uses only the existing single-project inputs. Compare the project identity and deployment outputs before and after the change.

**Acceptance Scenarios**:

1. **Given** a deployment that uses the existing single-project configuration and no new project collection, **When** it is provisioned or updated, **Then** it continues to create and expose the same project as before.
2. **Given** an existing accelerator-managed Foundry resource and project, **When** another project is added using the agreed collection behavior, **Then** the existing resource and project identities remain unchanged.
3. **Given** an additional project is omitted from a later configuration, **When** the deployment is updated, **Then** the project remains in Azure and can be retired only through a separate explicit process.

### Edge Cases

- The new project collection is omitted, empty, or contains one entry. Omission retains the existing primary/default project.
- Existing single-project settings are supplied together with the new collection.
- Two entries resolve to the same project identity, including differences only in letter case.
- A deployment adds a project to an already provisioned accelerator-managed Foundry resource.
- A project is removed from a later configuration or a provisioning operation is retried after a partial failure.
- The Foundry resource or project already exists but is not managed by the accelerator.
- Agent Service or a project's capability-host prerequisites are disabled.
- A project requires a role assignment that conflicts with the selected capability-host or resource-sharing configuration.
- Additional projects are provisioned while application configuration still refers to the current single project.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Operators MUST be able to configure additional Foundry projects under one Foundry resource using a documented collection. Each entry MUST have a unique project name and MAY include a display name and description. The existing single-project inputs continue to define the primary/default project, and the collection adds projects without changing existing single-project inputs or outputs.
- **FR-002**: Each project definition MUST have a distinct, valid project identity and MUST be provisioned independently under the same configured Foundry resource.
- **FR-003**: When the new collection is omitted, the existing single-project configuration MUST continue to produce the same project identity and behavior.
- **FR-004**: Adding a project to an existing accelerator-managed deployment MUST NOT replace or rename the Foundry resource or any existing project.
- **FR-005**: Omitting a previously configured additional project from a later collection MUST retain that project. Decommissioning a project requires a separate explicit process and MUST NOT occur as a side effect of editing the collection.
- **FR-006**: When Agent Service is enabled, each project MUST receive a project-level capability host connected to the current shared Storage, Search, and Cosmos resources and the platform-required identity grants. Account-level capability-host behavior MUST remain unchanged for the selected network mode. Customer user/group RBAC is out of scope.
- **FR-007**: Invalid project definitions, duplicate project identities, unowned name conflicts, and unsupported capability-host or authorization selections MUST produce actionable validation errors before dependent provisioning changes on supported deployment paths. Bicep multi-project deployments MUST use the `azd` preprovision path, and `PREFLIGHT_SKIP` MUST be rejected when the additional-project collection is non-empty. Direct Bicep deployments with additional projects are unsupported.
- **FR-008**: Every project in the current additional-project collection MUST be individually identifiable to operators through the agreed deployment outputs, without changing the existing single-project output contract.
- **FR-009**: The existing default project MUST remain the sole application/runtime binding. Additional projects MUST be exposed to operators through infrastructure outputs and MUST NOT change application component contracts.
- **FR-010**: Bicep and Terraform MUST provide equivalent supported project configuration, capability-host behavior, validation, resource ownership, outputs, and update behavior.
- **FR-011**: The feature MUST preserve existing Foundry account settings, network isolation, private endpoints, shared resource connections, project identities, and role assignments except for explicitly approved per-project changes.
- **FR-012**: User and operator guidance MUST describe the project collection, defaults, capability-host and authorization behavior, update/removal lifecycle, and compatibility with existing deployments.
- **FR-013**: Automated evidence MUST cover legacy single-project behavior, multiple projects, duplicate and invalid definitions, incremental updates, removal behavior, per-project capability-host choices, and parity between infrastructure providers.
- **FR-014**: Evidence MUST distinguish local validation and deployment previews from observed behavior in a live Azure environment.
- **FR-015**: User and operator guidance MUST NOT promise independent data or cost isolation for projects using shared resource-level services. It MUST describe non-default project capability limitations and the shared-resource capacity and cost implications.
- **FR-016**: Omitting an additional project from a later configuration MUST NOT delete that project or block otherwise valid updates. The infrastructure providers MUST retain accelerator-managed projects through a reliable ownership and inventory mechanism. Incomplete or failed inventory MUST fail closed before dependent changes.
- **FR-017**: The output collection MUST identify projects in the current configuration. Previously configured projects retained after omission remain Azure resources and MUST NOT be represented as deleted.

### Key Entities

- **Foundry resource**: The shared parent resource that contains one or more projects.
- **Project definition**: An operator-supplied project identity and its optional descriptive and provisioning settings.
- **Capability host**: The project-level host associated with one project, connected to the shared backing resources and granted the permissions required for platform operation.
- **Project role assignment**: An authorization grant associated with a project's identity or an explicitly configured user or group, if included in scope.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A deployment requesting two or more projects creates or retains every configured project under the shared Foundry resource, and each configured project is separately identifiable.
- **SC-002**: A deployment using only the existing single-project inputs retains the same project identity, endpoint, and established outputs, with no additional project created.
- **SC-003**: Adding a project to an existing accelerator-managed deployment leaves the Foundry resource and every previously configured project unchanged.
- **SC-004**: Every project enabled for Agent Service has a verifiable project-level capability host, the expected shared-resource connections, and only the required platform identity grants.
- **SC-005**: Equivalent supported inputs produce equivalent project identities, ownership, authorization, outputs, and update behavior in Bicep and Terraform.
- **SC-006**: Operators can configure supported multi-project deployments from published guidance without modifying infrastructure source.
- **SC-007**: Automated checks detect duplicate or invalid project definitions and unsafe project-removal changes before dependent provisioning changes.
- **SC-008**: A successful Terraform update after omitting a previously provisioned additional project retains that project. An inventory read failure or incomplete inventory does not produce a destructive plan.
- **SC-009**: The deployment metadata identifies every project in the current additional-project collection, while the existing primary-project outputs and runtime binding remain unchanged.
- **SC-010**: Published guidance distinguishes project-level access separation from shared-service data, capability, and cost boundaries.

## Assumptions

- The requested change is owned by Agent Landing Zone infrastructure, consistent with the component selection on issue #966. Application component changes are not assumed unless the runtime-scope clarification requires them.
- The initial scope targets a Foundry resource managed by the Agent Landing Zone deployment. Adopting an externally managed Foundry resource is not assumed because the current deployment contract does not expose an existing-account selection.
- Existing deployments must continue to use their current single project when the new collection is not supplied.
- The new project collection is additive. Its entries represent projects beyond the existing primary/default project, and omitting an entry later does not delete that project.
- Additional projects are infrastructure resources only. Existing application components continue to consume the primary/default project.
- Additional projects share the current Storage, Search, and Cosmos resources. Project separation does not imply per-project billing, independent resource-level file access, or full feature parity with the default project.
- Per-project customer user/group RBAC is identified as a stretch goal in issue #966 and is deferred. Platform-required identity grants are provisioned for each project-level capability host.
- Additional projects omitted from configuration are retained in Azure, but the deployment output collection represents the currently configured entries. A retained, omitted project remains discoverable as a child resource of the Foundry resource.
- Deployment changes must not modify live Azure resources without explicit authorization.
