# Feature Specification: Customer-managed routing for existing VNet deployments

**Feature Branch**: `feature/customer-managed-routing-spec`

**Created**: 2026-12-11

**Status**: Draft

**Input**: [Issue #967](https://github.com/Azure/agent-landing-zone/issues/967): Allow customer-managed routing for existing VNet and subnet deployments without explicit egress inputs.

## Clarifications

### Session 2026-12-11

- Q: If an existing deployment already has an accelerator-created route table from a previously supplied next-hop IP, what should happen when the egress input is removed and the customer-managed mode is selected? → A: Preserve the route table and route without changes for existing deployments. New deployments in customer-managed mode must not create those resources.
- Q: What transition should be used for existing Terraform deployments that must preserve their route table and route after the next-hop input is removed? → A: Back up Terraform state, remove the old routing resources from that state before applying the customer-managed configuration, and transfer ongoing ownership to the customer.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reuse customer-managed VNet and subnet routing (Priority: P1)

An operator deploys the solution into an existing VNet while leaving its subnets and routing under the customer's network team's control. The operator does not have to declare an egress next hop or route table that the accelerator will not manage.

**Why this priority**: This removes the deployment blocker for customers whose networking team already owns subnet routing and outbound connectivity.

**Independent Test**: Select network isolation, an existing VNet, disabled subnet deployment, and a disabled local firewall without either external egress input. Verify the deployment validations accept the configuration and that existing routing ownership is left unchanged.

**Acceptance Scenarios**:

1. **Given** `networkIsolation=true`, `useExistingVNet=true`, `deploySubnets=false`, and `deployAzureFirewall=false`, **when** neither external egress input is supplied, **then** validation accepts customer-managed routing without claiming that connectivity has been verified.
2. **Given** a new deployment with the same configuration, **when** deployment is evaluated, **then** the accelerator does not create a firewall, route table, default route, or subnet routing association.
3. **Given** an existing Terraform deployment with a route table and route created by an earlier explicit next-hop input, **when** the operator backs up state and follows the documented ownership handoff before applying the customer-managed configuration, **then** the existing route table and route remain in Azure unchanged and are no longer managed by Terraform.
4. **Given** the same configuration, **when** existing network requirements are checked, **then** private endpoint behavior, public-access restrictions, subnet existence, required delegations, and service-endpoint checks remain in effect.
5. **Given** the same configuration, **when** the deployment preflight reports its result, **then** it identifies routing as customer-managed with an informational message, not an egress failure.

---

### User Story 2 - Preserve selected routing and managed-network behavior (Priority: P1)

An operator who chooses an accelerator-managed firewall, supplies an external next hop or existing route table, or asks the accelerator to manage subnets retains the current validation and routing behavior.

**Why this priority**: The new option must not weaken egress safeguards or change the resource ownership selected by existing deployments.

**Independent Test**: Exercise the customer-managed configuration and neighboring routing configurations with and without explicit routing inputs. Compare validation outcomes and routing resources with the existing behavior.

**Acceptance Scenarios**:

1. **Given** a network-isolated configuration outside the customer-managed combination, **when** its routing inputs are incomplete or conflicting, **then** the existing validation failure remains.
2. **Given** an explicitly selected external next hop or existing route table, **when** the configuration is validated, **then** its current routing behavior and mutual-exclusion checks remain unchanged.
3. **Given** a deployment where the accelerator manages its VNet or subnets, **when** no valid egress owner is selected, **then** existing egress safeguards continue to block deployment.

### Edge Cases

- Each required mode setting is changed individually. The exception applies only when all four settings match the customer-managed scenario.
- One or both external egress inputs are supplied for the otherwise customer-managed scenario. Existing handling remains in force, including rejection of mutually exclusive inputs.
- An existing Terraform deployment transitions from an explicit next-hop input to customer-managed routing. A state backup and documented ownership handoff are required before applying the new configuration.
- Network isolation is disabled, an existing VNet is not selected, subnet deployment is enabled, or a local firewall is enabled. Existing behavior remains.
- Existing subnet routing is absent or does not provide connectivity. Passing the accelerator's configuration validation does not assert that customer networking is complete or reachable.
- Required subnet delegations, service endpoints, private endpoint behavior, and public-access restrictions remain independently validated.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The deployment MUST accept the customer-managed routing scenario when network isolation is enabled, an existing VNet is selected, subnet deployment is disabled, and the local firewall is disabled, even when neither external egress input is supplied.
- **FR-002**: The exception to the explicit-egress requirement MUST apply only when all four conditions in FR-001 are true and both external egress inputs are absent.
- **FR-003**: For a new deployment in that scenario, the accelerator MUST NOT create a firewall, route table, default route, or routing association on customer-managed subnets.
- **FR-004**: The scenario MUST preserve existing private endpoint behavior, public-access restrictions, subnet existence checks, required delegations, and service-endpoint validation.
- **FR-005**: Deployment preflight MUST identify the selected routing mode with an informational message and explain that the customer remains responsible for subnet routing, outbound connectivity, DNS, and applicable network security controls. Passing validation MUST NOT be represented as proof of connectivity.
- **FR-006**: An existing Terraform deployment transitioning from an explicit next-hop input MUST use a documented, one-time ownership handoff before applying the customer-managed configuration. The procedure MUST require a state backup and leave the Azure route table and route unchanged while removing them from Terraform management.
- **FR-007**: Explicitly selected routing options MUST retain their existing handling and validation, including mutual exclusion of an external next-hop IP and an existing route table.
- **FR-008**: Network-isolated deployments outside the exact customer-managed scenario MUST retain the current egress safeguards and resource ownership behavior.
- **FR-009**: Both supported infrastructure providers and shared preflight validation MUST accept and reject the same routing scenarios and preserve existing route resources according to the agreed transition behavior.
- **FR-010**: Regression evidence MUST cover the customer-managed scenario, existing-deployment transition, each condition that takes it out of scope, explicit routing options, and accelerator-managed networking.
- **FR-011**: Operator documentation MUST describe customer-managed routing and connectivity responsibilities, the Terraform ownership handoff, and that successful deployment validation does not verify customer network connectivity.
- **FR-012**: The feature MUST NOT change application runtime behavior, application data storage, or the validated runtime component combination.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of the approved customer-managed routing cases pass validation without an external egress input in both supported infrastructure providers and shared preflight checks.
- **SC-002**: New deployments in customer-managed mode create zero firewalls, route tables, default routes, or subnet routing associations.
- **SC-003**: Existing Terraform deployments following the documented state handoff retain their pre-existing route table and route in Azure without deletion or modification.
- **SC-004**: 100% of regression cases outside the exact customer-managed combination retain their existing validation result and routing ownership behavior.
- **SC-005**: All required subnet and public-access checks remain enforced in the customer-managed routing case.
- **SC-006**: The customer-managed routing case produces an informational preflight result and no egress-required error.
- **SC-007**: Operator guidance identifies customer routing, egress, DNS, and network security as customer responsibilities and does not imply that configuration validation proves connectivity.

## Assumptions

- Issue #967 defines the exact configuration combination and intended ownership boundary.
- The customer-managed exception applies only when both external egress inputs are absent. When either is supplied, existing handling applies.
- The accelerator continues to validate required existing-subnet properties even though it does not manage routing on those subnets.
- Product documentation belongs in the central AI Landing Zones documentation site. No runtime component changes are in scope.
