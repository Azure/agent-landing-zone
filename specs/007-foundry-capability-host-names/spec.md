# Feature Specification: Custom Foundry capability-host names

**Feature Branch**: `feature/foundry-capability-host-names`

**Created**: 2026-12-02

**Status**: Draft

**Input**: [Issue #969](https://github.com/Azure/agent-landing-zone/issues/969):
"Support custom names for Foundry account and project capability hosts."
The current `spec-driven` label requires specification review before a separate
implementation change. The user's workflow correction did not approve any
proposed input names or VNet behavior.

## Clarifications

### Session 2026-12-02

- Q: Should overrides apply only when creating a capability host, or also allow
  changing the name of an existing host? -> A: Creation only. Reject a name
  change for an existing host.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Name a project capability host independently (Priority: P1)

An operator applies an organizational name to the project capability host
without changing the Foundry project, account, private endpoints or source code.

**Why this priority**: Independent project-host naming is the main capability
requested and must work regardless of how the account host is provisioned.

**Independent Test**: Select a valid project-host override in each supported
deployment mode. Verify the resulting host name and identifier and verify that
the parent names, connections, permissions and private-endpoint names remain
unchanged.

**Acceptance Scenarios**:

1. **Given** a fresh deployment with project capability-host creation enabled,
   **When** a valid project-host name is supplied, **Then** that exact name is
   used without deriving it from the project or account name.
2. **Given** only a project-host override, **When** deployment is prepared,
   **Then** the account-host naming behavior remains unchanged.
3. **Given** the same supported selection through either infrastructure provider
   or the deployment input-adaptation workflow, **When** the host is provisioned,
   **Then** the selected name and supported behavior are equivalent.

---

### User Story 2 - Name an explicitly created account capability host (Priority: P1)

An operator applies an organizational name to an account capability host that
the accelerator explicitly creates, independently of the project-host name.

**Why this priority**: Account and project hosts have distinct ownership and
naming requirements. A project-only override does not satisfy the issue.

**Independent Test**: In a mode that explicitly creates the account host, select
an account-host override alone and together with a project-host override.
Verify both effective names and the unchanged parent and network bindings.

**Acceptance Scenarios**:

1. **Given** explicit account-host provisioning is supported and enabled,
   **When** a valid account-host override is supplied, **Then** the host uses
   that exact name without changing the account name.
2. **Given** two different valid account-host and project-host overrides,
   **When** provisioning completes, **Then** each host uses its own selected
   name and retains its original parent and connections.
3. **Given** an invalid name or a supplied name for an unsupported or disabled
   host path, **When** inputs are validated, **Then** deployment fails with an
   actionable explanation before dependent provisioning changes rather than
   silently ignoring or altering the supplied value.

---

### User Story 3 - Preserve existing deployment names (Priority: P1)

An operator upgrades or reprovisions an existing environment without selecting
new host names and retains the current names and resource identities.

**Why this priority**: Adding optional naming controls must not cause
naming-related replacements or create additional hosts in existing environments.

**Independent Test**: Compare the effective host names, identifiers and
deployment changes before and after the feature with no overrides, using
representative naming modes and network configurations.

**Acceptance Scenarios**:

1. **Given** no host-name overrides, **When** a deployment is prepared or
   repeated, **Then** the existing generated host names are preserved exactly
   for that provider and configuration.
2. **Given** an existing deployment and omitted overrides, **When** its update
   is reviewed, **Then** no host replacement, deletion or additional host is
   introduced by this naming feature.
3. **Given** an operator proposes changing an existing host's name, **When**
   deployment is validated, **Then** it rejects the change before dependent
   provisioning changes. Documentation explains that the override is for new
   hosts and that replacement, downtime, state effects and recovery require a
   separate supported lifecycle procedure.
4. **Given** an existing host whose name matches an explicitly supplied
   override, **When** provisioning is repeated, **Then** the unchanged name is
   accepted without replacement or migration.

---

### User Story 4 - Understand naming support with VNet injection (Priority: P1)

An operator using an injected agent subnet knows whether the automatically
provisioned account host can safely honor a custom name.

**Why this priority**: Silently ignoring an override or creating a second host
can violate organizational policy or disrupt service-owned networking.

**Independent Test**: Establish a supported-service feasibility conclusion,
then verify the documented result through both providers and the deployment
input workflow. Distinguish documentation and offline checks from any live
service evidence.

**Acceptance Scenarios**:

1. **Given** account-host provisioning is automatic with VNet injection,
   **When** custom naming support is assessed, **Then** the conclusion cites the
   supported service behavior and lifecycle rather than inferring support from
   a general resource-name field.
2. **Given** a supported flow can safely honor a custom account-host name,
   **When** it is implemented and verified, **Then** it preserves the injected
   subnet, resource ownership and provisioning order and does not create a
   conflicting second host.
3. **Given** no supported safe custom-name flow is established, **When** an
   account-host override is supplied for that mode, **Then** validation rejects
   it clearly and the documentation explains the limitation.
4. **Given** VNet injection and no account-host override, **When** provisioning
   runs, **Then** existing service-managed account-host behavior is preserved.
5. **Given** a proposal would recreate a host, overwrite service-owned networking
   or change resource ownership to enforce naming, **When** it is reviewed,
   **Then** it is not included in this feature as an implicit workaround.

### Edge Cases

- Each override supplied separately and both supplied together.
- Omitted and explicitly unset optional values, distinguished from a supplied
  invalid value according to the final input contract.
- Shortest and longest supported names, invalid first characters, unsupported
  characters, whitespace, path separators and names beyond the length limit.
- Project or Agent Service creation disabled while an override is supplied.
- Network isolation with and without agent-subnet injection. Isolation alone
  must not be used as a substitute for determining host ownership.
- Accelerator-owned and supported reused backing resources.
- Both generated parent-naming modes and explicitly named parent resources.
- Repeated provisioning and an attempted name change on an existing host.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Operators MUST be able to supply a separate optional name for a
  project capability host when its provisioning is supported and enabled.
- **FR-002**: Operators MUST be able to supply a separate optional name for an
  explicitly provisioned account capability host.
- **FR-003**: Omitting either override MUST preserve its current generated name
  or service-managed naming behavior, without naming-related replacements.
- **FR-004**: A supplied valid override MUST be used exactly, without silent
  truncation, sanitization, case conversion or coupling to parent names.
- **FR-005**: Host-name changes MUST NOT change parent or private-endpoint names.
- **FR-006**: Names MUST be validated against the applicable supported service
  constraints, with actionable errors for invalid values.
- **FR-007**: A supplied override that cannot be honored in the selected mode
  MUST fail clearly before dependent provisioning changes, not be ignored.
- **FR-008**: Both infrastructure providers and the deployment input-adaptation
  workflow MUST expose equivalent supported naming behavior and validation.
- **FR-009**: Existing connections, subnet bindings, identities, permissions,
  output semantics and dependency ordering MUST remain intact.
- **FR-010**: The feasibility of custom naming for automatically provisioned
  account hosts with VNet injection MUST be researched and recorded against
  supported service behavior before selecting its implementation.
- **FR-011**: Naming controls MUST NOT create a conflicting second account host,
  overwrite service-owned networking or recreate a host solely to enforce a
  naming convention.
- **FR-012**: Documentation and examples MUST explain supported inputs, defaults,
  ownership differences, validation errors and lifecycle or recovery limitations.
- **FR-013**: Automated evidence MUST cover defaults, independent and combined
  overrides, invalid names, disabled capabilities and relevant network modes.
- **FR-014**: Evidence MUST distinguish offline checks and deployment previews
  from observed live service behavior.
- **FR-015**: This work MUST NOT add application data storage, modify application
  runtime behavior or change the validated runtime-component combination.
- **FR-016**: Changing the requested name of an already provisioned host MUST
  be rejected before dependent provisioning changes. Overrides are for initial
  host creation, not renaming an existing host. Repeating an explicitly supplied
  name that matches the existing host is not a name change.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every supported fresh-deployment scenario with a valid override
  produces exactly the requested host name while retaining parent and
  private-endpoint names.
- **SC-002**: Every no-override regression scenario retains its previous host
  name and identifier, with zero naming-related replacements or extra hosts.
- **SC-003**: Every invalid-name and unsupported-mode case in the agreed
  acceptance matrix fails with an actionable explanation before dependent
  provisioning changes.
- **SC-004**: The acceptance matrix has equivalent supported outcomes across
  both providers and the deployment input-adaptation workflow.
- **SC-005**: The VNet-injected account-host path has a cited feasibility result,
  a documented supported outcome and no conflicting extra host.
- **SC-006**: Operators can configure each supported override using the central
  guidance without modifying infrastructure source, and can identify the
  risks of changing a name in an existing environment.
- **SC-007**: Every tested attempt to change the name of an existing host is
  rejected without creating, deleting or replacing a host. Repeating the
  current name remains idempotent.

## Assumptions

- Issue #969 and its current acceptance criteria define the scope. Its one
  existing triage comment does not select public input identifiers.
- Proposed parameter identifiers and exact unset-value handling remain design
  topics for the subsequent planning phase, not approved user decisions.
- The accepted clarification in FR-016 restricts overrides to initial creation
  and rejects a different requested name for an existing host.
- VNet feasibility is a research dependency, not an assumption that automatic
  account hosts can or cannot be renamed.
- Existing-host migration is not automated by this feature. A supported manual
  procedure may be documented only when backed by service evidence.
- The optional read-only naming preview and a separate migration utility are
  stretch goals and are not required for this feature.
- Product guidance belongs in `Azure/AI-Landing-Zones`. No application component
  implementation changes are expected.
