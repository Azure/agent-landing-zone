# Feature Specification: Private Endpoint Naming

**Feature Branch**: `[008-private-endpoint-naming]`

**Created**: 2026-12-11

**Status**: Draft

**Input**: User description: "Issue #968: Support custom private endpoint names independently of service resource names."

## Clarifications

### Session 2026-12-11

- Q: How should operators provide custom names for each private endpoint? → A: Use one optional map keyed by stable logical endpoint identifiers.
- Q: Which private endpoints should support custom names? → A: All private endpoints created by the accelerator, including those created inside service modules and optional endpoints when enabled.
- Q: Should custom names support renaming an endpoint that already exists? → A: No. Custom names apply only when an endpoint is first created. Renaming or migrating an existing endpoint is out of scope.
- Q: Should effective endpoint names be added to deployment outputs? → A: No. Bicep and Terraform previews must show effective names, and existing output contracts remain unchanged.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Apply organizational endpoint names (Priority: P1)

As an operator, I can set a name for each private endpoint created by the accelerator without renaming the service it connects to, so the deployment follows organizational naming standards.

**Why this priority**: This is the central outcome requested by the issue and removes the need to fork infrastructure source or rename service resources.

**Independent Test**: Configure a custom name for an enabled endpoint through each supported deployment path and verify that the endpoint has that name while its connected service retains its original name.

**Acceptance Scenarios**:

1. **Given** an enabled accelerator-created private endpoint and a valid custom name, **When** the operator deploys the configuration, **Then** the endpoint uses the custom name and the connected service name is unchanged.
2. **Given** private endpoints in both the Foundry/foundation and application-supporting areas, **When** the operator customizes their names, **Then** each configured endpoint uses its own effective name.

---

### User Story 2 - Keep existing deployments unchanged by default (Priority: P1)

As an existing operator, I can omit custom endpoint names and keep the accelerator's current generated names, so adopting the feature does not rename existing resources.

**Why this priority**: Preserving current names is required for compatibility and avoids unnecessary infrastructure replacement.

**Independent Test**: Deploy with every name override omitted and compare the resulting endpoint names with the current generated naming behavior.

**Acceptance Scenarios**:

1. **Given** an existing configuration with no endpoint-name overrides, **When** it is deployed, **Then** the same endpoint names and connectivity behavior are retained.
2. **Given** an override is empty, **When** the configuration is deployed, **Then** the existing generated name is used.

---

### User Story 3 - Name endpoints when first created (Priority: P2)

As an operator creating a new deployment, I can choose endpoint names up front, while existing deployments keep their generated names unless they were initially created with custom names.

**Why this priority**: This provides naming flexibility without adding resource migration or cleanup workflows to the accelerator.

**Independent Test**: Configure an override before the endpoint is first created and verify that it uses the custom name. Verify that changing a name for an already provisioned environment is documented as unsupported.

**Acceptance Scenarios**:

1. **Given** an endpoint has not yet been created, **When** a valid custom name is configured, **Then** the new endpoint is created with that name.
2. **Given** an endpoint already exists, **When** an operator considers changing its configured name, **Then** deployment guidance states that the change is unsupported and can replace or leave behind resources depending on provider behavior.

---

### User Story 4 - Reject invalid and conflicting names (Priority: P2)

As an operator, I receive clear feedback when a name is invalid, unsupported, or conflicts with another effective endpoint in its target resource group.

**Why this priority**: Early validation prevents avoidable deployment failures and endpoint name collisions.

**Independent Test**: Submit invalid, unsupported, and duplicate effective names and verify each is rejected with an actionable error before endpoint changes are applied.

**Acceptance Scenarios**:

1. **Given** an invalid name or duplicate effective names in the same target resource group, **When** the configuration is validated, **Then** it is rejected with an actionable error before endpoint changes are applied.
2. **Given** an override key does not identify a supported endpoint, **When** the configuration is validated, **Then** it is rejected instead of being silently ignored.

### Edge Cases

- Only a subset of enabled endpoints has custom names.
- An endpoint is disabled while an override remains configured.
- The target resource group or endpoint set changes between deployments.
- A name is syntactically valid but duplicates another effective endpoint name in the same target resource group.
- An operator adds a custom override to an existing deployment. This is not a supported migration and can replace the existing Terraform endpoint or leave the old endpoint behind with Bicep incremental deployment.
- Existing subnet selection, permissions, service names, private-link connections, DNS integration, and deployment outputs must remain compatible.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Operators MUST be able to provide optional, independent names for accelerator-created private endpoints in the Foundry/foundation and application-supporting areas through one optional map keyed by stable logical endpoint identifiers.
- **FR-002**: An endpoint's effective name MUST be independent of the name of the service resource to which it connects.
- **FR-003**: When an override is omitted or empty, the endpoint MUST retain its current generated name.
- **FR-004**: The supported deployment paths MUST provide equivalent endpoint-name override behavior and validation.
- **FR-005**: Supplied names MUST be validated against Azure private endpoint naming requirements before provisioning.
- **FR-006**: The effective names of endpoints in the same target resource group MUST be unique, and duplicates MUST be rejected before endpoint changes are applied.
- **FR-007**: An endpoint-name override MUST NOT change the connected service name, subnet selection, permissions, private-link connection name, DNS zone-group name, or DNS integration.
- **FR-008**: Where the existing provider implementation derives a custom network interface name from a private endpoint name, it MUST preserve that derivation and ensure the resulting name is valid and unique in the target resource group.
- **FR-009**: Bicep and Terraform change previews MUST show the effective private endpoint names. Existing deployment output contracts MUST remain unchanged.
- **FR-010**: Custom endpoint names MUST be treated as creation-time configuration. Renaming or migrating an already provisioned endpoint is out of scope and MUST be documented as unsupported, including provider-specific replacement and cleanup risks.
- **FR-011**: Every private endpoint created by the accelerator MUST be included in the override map, whether created centrally or inside a service module. Optional endpoint keys apply only when the corresponding endpoint is enabled.
- **FR-012**: Operators MUST be able to select the name of each endpoint before its first creation. The feature MUST NOT introduce retained-endpoint configuration, automated migration, or cleanup behavior.

### Key Entities *(include if feature involves data)*

- **Private endpoint**: A network connection resource linking a service to a private network, with a deployment name independent of the connected service's name.
- **Endpoint name override**: An optional operator-provided name associated with one stable logical private endpoint identifier in the override map.
- **Effective endpoint name**: The configured override when present, otherwise the existing generated name.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every in-scope accelerator-created private endpoint can use an independent custom name through each supported deployment path.
- **SC-002**: With overrides omitted or empty, all existing endpoint names remain unchanged.
- **SC-003**: Invalid names and duplicate effective names within a target resource group are rejected before endpoint changes are applied.
- **SC-004**: Custom endpoint names do not change service names, subnet selection, permissions, private-link connection names, DNS zone-group names, or DNS integration.
- **SC-005**: Operators can configure endpoint names before first creation without changing connected service names.
- **SC-006**: Focused automated checks cover defaults, custom names, invalid names, duplicates, and provider parity.

## Assumptions

- Endpoint-name overrides are optional deployment configuration and are not application data.
- Empty and omitted overrides select the current generated name.
- The scope includes accelerator-created private endpoints, not endpoints owned by customers or unrelated Azure resources.
- Endpoint names are unique within their target resource group.
- Custom endpoint names are supplied before first creation. Changing a name for an existing endpoint is unsupported because Terraform may replace it and Bicep incremental deployment may leave the prior endpoint behind.
- The feature uses the existing Bicep and Terraform deployment paths and their azd parameter-adaptation workflow.
- A supplied override for a disabled endpoint does not create that endpoint; unsupported logical keys are rejected.
- Existing deployments retain their current generated names when overrides are omitted.
- No migration or cleanup path for previously provisioned endpoints is delivered by this feature.
