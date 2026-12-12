# Tasks: Customer-managed routing for existing VNet deployments

**Input**: Design documents from `specs/008-customer-managed-routing/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`,
`contracts/routing-scenario-matrix.md`, and `quickstart.md`

**Tests**: Required by issue #967 and the acceptance criteria. Write the shared
provider and preflight regression matrix before implementation.

**Organization**: Tasks are grouped by user story after shared setup and test
prerequisites. Do not start implementation until the spec-only PR has merged and
the user has approved the plan and proposed ADR.

## Phase 1: Setup

**Purpose**: Establish the compliant implementation workspace.

- [X] T001 Create a fresh implementation branch from `develop` after the spec-only PR merges, following `.github/copilot-instructions.md`; do not implement from the current `main`-based worktree.

---

## Phase 2: Foundational

**Purpose**: Add the acceptance tests that define behavior for both stories.

- [X] T002 [P] Add Terraform networking tests in `infra/terraform/tests/customer_managed_routing.tftest.hcl` for the exact mode and neighboring cases. Derive the condition from `data-model.md` fields `RoutingSelection.networkIsolation`, `RoutingSelection.useExistingVNet`, `RoutingSelection.deploySubnets`, `RoutingSelection.deployAzureFirewall`, `RoutingSelection.hubIntegrationEgressNextHopIp`, and `RoutingSelection.hubIntegrationExistingRouteTableResourceId`. Assert no route-table module, default route, firewall, or subnet route association for a new customer-managed deployment.
- [X] T003 [P] Add a compiled Bicep contract in `infra/tests/contracts/Test-CustomerManagedRoutingContract.ps1` that verifies the exact mode creates no local route table or default route and preserves the existing subnet and firewall resource gates.
- [X] T004 [P] Extend `infra/tests/scripts/Invoke-PreflightChecks.Tests.ps1` to assert an informational customer-managed result for the exact mode and retain the existing failures for each out-of-scope flag combination, conflicting egress inputs, and accelerator-managed networking.

**Checkpoint**: The new positive scenario and neighboring behavior have failing or baseline-verified regression coverage before provider implementation.

---

## Phase 3: User Story 1 - Reuse customer-managed VNet and subnet routing (Priority: P1)

**Goal**: Accept the exact customer-managed scenario without adding egress inputs or creating routing resources in a new deployment.

**Independent Test**: Apply the exact mode to the Terraform plan, compiled Bicep graph, and shared preflight tests. Expect successful configuration validation, no local routing resources, and an informational responsibility message.

### Implementation

- [X] T005 [P] [US1] Update `infra/bicep/main.bicep` so only the exact customer-managed mode bypasses the missing-egress failure and suppresses local route-table creation for new deployments. Keep the existing default-route, firewall, external-routing, and subnet gates unchanged outside this mode.
- [X] T006 [P] [US1] Update `infra/terraform/main.networking.tf` to implement the same exact-mode guard and suppress local route-table and default-route creation for new deployments. Preserve existing explicit-routing behavior and do not change provider pins or the lock file.
- [X] T007 [P] [US1] Update `scripts/infra/Invoke-PreflightChecks.ps1` to report customer-managed routing as informational. Skip `EXTERNAL_EGRESS_REQUIRED` and the redundant missing-hub-parameters warning only in the exact mode. Keep the egress mutex, firewall conflict, and unrelated subnet validation active.

**Checkpoint**: User Story 1 passes in both providers and shared preflight, without a live connectivity claim.

---

## Phase 4: User Story 2 - Preserve selected routing and managed-network behavior (Priority: P1)

**Goal**: Preserve explicit egress choices, accelerator-managed networking safeguards, and existing route resources during the approved upgrade transition.

**Independent Test**: Run the boundary matrix for explicit next-hop, existing route table, local firewall, and each mode flag changed individually. For an existing Terraform deployment, follow the state-handoff guide and verify a reviewed plan does not destroy the retained route table or route.

### Compatibility and documentation

- [X] T008 [US2] Finalize the existing-deployment handoff and rollback steps in `specs/008-customer-managed-routing/quickstart.md`. Require a secure state backup, verified addresses from `terraform state list`, no wildcard state removal, a reviewed plan with no routing-resource destroy, and post-apply verification.
- [X] T009 [P] [US2] Update `Azure/AI-Landing-Zones/docs/agent-landing-zone/configuration.md` and `Azure/AI-Landing-Zones/docs/bicep/parameterization.md` with the exact accepted mode, unchanged defaults, customer responsibilities, and the Terraform state handoff for existing deployments.
- [X] T010 [P] [US2] Update `Azure/AI-Landing-Zones/docs/bicep/how-to-deploy.md` and `Azure/AI-Landing-Zones/docs/bicep/deployed-resources.md` to explain customer-managed routing, preserved existing routing resources, the no-connectivity-guarantee boundary, and unchanged explicit hub-egress behavior.

**Checkpoint**: Explicit routing and accelerator-managed scenarios retain their existing contract, and operators can safely identify the Terraform transition requirements.

---

## Phase 5: Polish and cross-cutting validation

**Purpose**: Verify the full contract and report limitations accurately.

- [X] T011 Run the focused provider and preflight checks from `specs/008-customer-managed-routing/quickstart.md`, including the Terraform test filter and confirming at least one test executed.
- [ ] T012 Run `pwsh -NoProfile -File infra/tests/Invoke-OfflineContracts.ps1`, review the final diff for unchanged defaults, outputs, runtime components and provider pins, and record that offline tests do not prove live Azure connectivity or deployed parity.

---

## Dependencies and Execution Order

### Phase dependencies

- **Setup (Phase 1)**: Requires the spec-only PR to be merged and a new branch
  from `develop`.
- **Foundational (Phase 2)**: Depends on Setup. The test matrix must exist
  before implementation.
- **User Story 1 (Phase 3)**: Depends on the foundational regression tests.
- **User Story 2 (Phase 4)**: Depends on User Story 1 implementation because
  documentation must describe the shipped behavior.
- **Polish (Phase 5)**: Depends on both stories.

### User story dependencies

- **User Story 1 (P1)**: Can be implemented after Phase 2. It establishes the
  new no-egress customer-managed case.
- **User Story 2 (P1)**: Depends on User Story 1. It completes compatibility,
  Terraform state-transition guidance, and operator documentation.

### Parallel opportunities

- T002, T003, and T004 can run in parallel because they add tests in separate
  files.
- T005, T006, and T007 can run in parallel after the tests are in place because
  they change separate provider or preflight files.
- T009 and T010 can run in parallel because they update separate central
  documentation pages.

## Parallel Example: Foundational Tests

```text
Task: T002 - Terraform routing scenario tests in infra/terraform/tests/customer_managed_routing.tftest.hcl
Task: T003 - Compiled Bicep routing contract in infra/tests/contracts/Test-CustomerManagedRoutingContract.ps1
Task: T004 - Shared preflight cases in infra/tests/scripts/Invoke-PreflightChecks.Tests.ps1
```

## Implementation Strategy

1. Complete T001 after the spec-only PR is approved and merged.
2. Complete T002-T004 and verify the exact scenario plus negative boundaries.
3. Implement T005-T007 and validate User Story 1 independently.
4. Complete T008-T010 for compatibility and operator guidance.
5. Run T011-T012 before handoff.

User Story 1 is the smallest demonstration of the requested capability, but it
must not ship without User Story 2's regression coverage and migration guidance.
