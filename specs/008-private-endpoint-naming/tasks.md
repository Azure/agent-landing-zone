# Tasks: Private Endpoint Naming

**Input**: Design documents from `specs/008-private-endpoint-naming/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`,
`contracts/private-endpoint-names.md`, `quickstart.md`

**Tests**: Focused automated checks are required by SC-006 and the repository
constitution. Write the regression checks before the corresponding
implementation.

**Implementation boundary**: These tasks are for a separate implementation
change after the specification pull request and ADR have been reviewed and
merged. Do not implement code in the specification-only change.

## Phase 1: Setup

**Purpose**: Establish the complete, provider-parity endpoint inventory before
implementation.

- [X] T001 [P] Reconcile every accelerator-owned private endpoint and pinned AVM name input in `infra/bicep/main.bicep`, `infra/bicep/modules/`, and `infra/terraform/main.networking.tf`, then update the key inventory in `specs/008-private-endpoint-naming/data-model.md` and `specs/008-private-endpoint-naming/contracts/private-endpoint-names.md`

## Phase 2: Foundational

**Purpose**: Add the optional map to existing azd and provider input paths.

- [X] T002 Add regression cases for omitted, empty, and supplied `AZURE_PRIVATE_ENDPOINT_NAMES` values, including unchanged generated endpoint and derived NIC names when omitted or empty, in `tests/test_deployment_inputs.py`, `tests/test_infra_provider_hooks.py`, `infra/tests/contracts/Test-PrivateEndpointNamesContract.ps1`, and `infra/terraform/tests/networking.tftest.hcl`
- [X] T003 Add and pass the optional endpoint-name map through `main.parameters.json`, `infra/bicep/main.parameters.json`, `config/deployment/input_types.py`, `config/deployment/composition.py`, `config/deployment/terraform_inputs.py`, and `infra/terraform/variables.tf`; verify generic environment import forwards it through `scripts/preProvision.ps1` and `scripts/preProvision.sh`

**Checkpoint**: The same optional map reaches Bicep and Terraform without
changing current behavior when it is omitted.

## Phase 3: User Story 1 - Apply organizational endpoint names (Priority: P1)

**Goal**: Configure each accelerator-created endpoint independently from its
connected service name across both providers.

**Independent Test**: Set custom names for application and Foundry endpoints
through each provider. Verify the deployed endpoint names and confirm service
names, connectivity, DNS, and output contracts remain unchanged.

- [X] T004 [P] [US1] Add Bicep offline contract cases for custom names across central, standalone, and AVM-owned endpoints, confirming targets, subnets, permissions, connection settings, DNS, and output contracts remain unchanged in `infra/tests/contracts/Test-PrivateEndpointNamesContract.ps1`
- [X] T005 [P] [US1] Add Terraform plan contract cases for custom application and Foundry endpoint names, confirming targets, subnets, permissions, connection settings, DNS, and output contracts remain unchanged in `infra/terraform/tests/networking.tftest.hcl`
- [X] T006 [US1] Apply each supported override to central, standalone, and pinned AVM-owned Bicep private endpoints in `infra/bicep/main.bicep` and the affected files under `infra/bicep/modules/`
- [X] T007 [US1] Apply each supported override to application and Foundry Terraform private endpoints in `infra/terraform/main.networking.tf`

## Phase 4: User Story 2 - Keep existing deployments unchanged by default (Priority: P1)

**Goal**: Preserve every existing generated endpoint name when an override is
omitted or empty.

**Independent Test**: Run both provider contract suites with no map and with
empty values. Compare each effective name to the pre-feature generated name.

- [X] T008 [US2] Preserve the exact existing fallback expressions for all endpoint names in `infra/bicep/main.bicep`, affected files under `infra/bicep/modules/`, and `infra/terraform/main.networking.tf`

## Phase 5: User Story 3 - Name endpoints when first created (Priority: P2)

**Goal**: Support custom names for new endpoints and clearly mark renaming an
already provisioned endpoint as unsupported.

**Independent Test**: Validate the creation-time example and confirm the
operator documentation states the different Terraform replacement and Bicep
incremental-deployment risks without offering migration or cleanup behavior.

- [ ] T009 [P] [US3] Update affected operator pages in the `Azure/AI-Landing-Zones` documentation source with the creation-time map example, unchanged defaults, and unsupported-existing-name warning
- [X] T010 [P] [US3] Verify the lifecycle warning and example in `specs/008-private-endpoint-naming/quickstart.md` match the shipped input and provider behavior

## Phase 6: User Story 4 - Reject invalid and conflicting names (Priority: P2)

**Goal**: Reject malformed maps, unsupported keys, invalid names, duplicate
effective names, and invalid derived network-interface names before applying
endpoint changes.

**Independent Test**: Submit invalid syntax, unknown keys, invalid names,
duplicates in one target resource group, and valid overrides for disabled
endpoints. Confirm actionable failures for invalid input and no endpoint
creation for disabled services.

- [X] T011 [US4] Add regression cases for malformed JSON, unknown keys, invalid names, duplicate effective names, disabled endpoints, and derived NIC-name validity and collisions in `tests/test_deployment_inputs.py`, `infra/tests/contracts/Test-PrivateEndpointNamesContract.ps1`, and `infra/terraform/tests/networking.tftest.hcl`; verify existing private-network tests remain unchanged
- [X] T012 [US4] Implement shared map, key, endpoint-name, derived NIC-name syntax, and duplicate effective endpoint/NIC-name validation with actionable pre-provisioning errors in `config/deployment/input_types.py`, `config/deployment/composition.py`, and `config/deployment/terraform_inputs.py`; follow `specs/008-private-endpoint-naming/data-model.md` for `Private Endpoint Name Override.logicalKey`, `Private Endpoint Name Override.name`, `Private Endpoint.effectiveName`, and `Private Endpoint.derivedNicName`
- [X] T013 [US4] Add provider assertions for unique effective endpoint and derived NIC names in each target resource group in `infra/bicep/main.bicep`, `infra/terraform/main.networking.tf`, `infra/tests/contracts/Test-PrivateEndpointNamesContract.ps1`, and `infra/terraform/tests/networking.tftest.hcl`

## Final Phase: Polish and Cross-Cutting Concerns

**Purpose**: Complete parity evidence and verify the feature against its
contract.

- [ ] T014 Run the focused Python, PowerShell/shell, Bicep, and Terraform checks in `specs/008-private-endpoint-naming/quickstart.md`; verify Bicep what-if and Terraform plan previews show effective endpoint names without changing output contracts, then record provider parity, unverified Azure scenarios, and residual risks in the implementation pull request

## Dependencies and Execution Order

### Phase Dependencies

- **Setup**: T001 must complete before provider implementation because the
  complete key inventory and pinned AVM interfaces must be known.
- **Foundational**: T002 precedes T003. Both must complete before user stories.
- **User stories**: US1 and US2 depend on the foundational input path and T001.
  US2's independent default-name test is established by T002. US3 documentation
  depends on the final public input contract. US4 validation depends on the
  complete key inventory and foundational input path.
- **Polish**: T014 depends on all implementation and documentation tasks.

### User Story Dependencies

- **US1 (P1)**: Can start after Foundation. Bicep and Terraform work can proceed
  in parallel after T004 and T005 establish the contract tests.
- **US2 (P1)**: Can start after Foundation and T001. T002 includes both
  provider regression checks; T008 confirms provider fallback expressions.
- **US3 (P2)**: Can start after the public map contract is stable. Documentation
  can proceed independently from provider code once that contract is confirmed.
- **US4 (P2)**: Can start after Foundation and T001. Tests can be added before
  shared validation implementation.

### Parallel Opportunities

- T004 and T005 are independent provider test work.
- T006 and T007 are independent provider implementations after T004 and T005.
- T009 can proceed in parallel with provider work after the input contract is
  stable.

## Parallel Examples

### User Story 1

```text
Task: Add Bicep offline custom-name cases in infra/tests/contracts/Test-PrivateEndpointNamesContract.ps1
Task: Add Terraform custom-name cases in infra/terraform/tests/networking.tftest.hcl
```

### User Story 2

No safe parallel implementation is identified. T002 establishes the
cross-provider default-name regressions, and T008 updates both providers
together to preserve parity.

### User Story 3

```text
Task: Update affected pages in the Azure/AI-Landing-Zones documentation source
Task: Verify the creation-time warning in specs/008-private-endpoint-naming/quickstart.md
```

### User Story 4

No safe parallel work is identified within this story. Complete T011 regression
tests before implementing validation in T012 and T013.

## Implementation Strategy

1. Complete the endpoint inventory and confirm all pinned AVM interfaces.
2. Add the azd/provider input map and verify both hooks pass it consistently.
3. Implement and independently validate US1 and US2 in Bicep and Terraform.
4. Add shared preflight validation and prove invalid inputs fail before
   endpoint changes.
5. Update the central operator documentation with creation-only behavior.
6. Run the exact quickstart checks, then report any missing live Azure evidence.

## Notes

- Every task uses the checklist format with a sequential ID, optional
  parallelization marker, story label where required, and explicit paths.
- Do not add a rename, migration, retained-endpoint, or cleanup workflow.
- Do not change service names, endpoint targets, private-link settings, DNS,
  permissions, outputs, module pins, or the Terraform lock file.
