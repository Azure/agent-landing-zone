# Tasks: Multiple Foundry projects per deployment

**Input**: Design documents from `specs/008-multiple-foundry-projects/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, and `contracts/foundry-projects.schema.json`

**Tests**: Required by FR-013. Add focused regression and provider-contract tests before implementation and verify the assertions fail for the missing behavior.

## Phase 1: Setup

**Purpose**: Reuse the repository's existing Bicep, Terraform, preflight, and offline contract tooling. No new project setup or provider pin is required.

## Phase 2: Foundational decision gate

**Purpose**: Verify the accepted architectural decision before any implementation.

- [X] T001 Verify the accepted inventory, ownership-marker, retain-on-omission, and `azd`-only Bicep multi-project boundary decisions in `docs/adr/ADR-0045-multiple-foundry-projects.md`. If complete inventory cannot be proven with the pinned provider, stop and request a revised decision before implementation.

**Checkpoint**: No implementation task may start until T001 is complete and the spec-only PR has merged to `develop`.

## Phase 3: User Story 1 - Create multiple projects under one Foundry resource (Priority: P1)

**Goal**: Configure, create, retain, validate, and expose additional project resources without changing the existing primary project.

**Independent Test**: With Agent Service disabled, configure two valid additional projects. Verify distinct project IDs and identities under the same account, current-collection metadata outputs, and retention after one entry is omitted. Invalid names, duplicate names, unowned name conflicts, or incomplete inventory must fail before dependent resource changes.

### Tests for User Story 1

- [X] T002 [P] [US1] Add compiled Bicep contract tests for valid and invalid project names, case-insensitive duplicates, primary-project collisions, two child projects, the metadata output shape, and the 64-output limit in `infra/tests/contracts/Test-MultipleFoundryProjectsContract.ps1`.
- [X] T003 [P] [US1] Add Terraform tests for typed inputs, case-insensitive duplicates, primary-project-name collisions, unowned collisions, omitted-project retention, failed inventory, and incomplete inventory in `infra/terraform/tests/foundry_projects.tftest.hcl`.
- [X] T004 [P] [US1] Add read-only Foundry project preflight tests for duplicate and unowned name conflicts in `infra/tests/scripts/Invoke-PreflightChecks.Tests.ps1`.

### Implementation for User Story 1

- [X] T005 [P] [US1] Add the empty-default typed `additionalAiFoundryProjects` input and validate `AdditionalProjectDefinition.name`, `AdditionalProjectDefinition.displayName`, and `AdditionalProjectDefinition.description` as defined in `specs/008-multiple-foundry-projects/data-model.md` in `infra/bicep/main.bicep`.
- [X] T006 [P] [US1] Add the empty-default Terraform input and matching validation for `AdditionalProjectDefinition.name`, `AdditionalProjectDefinition.displayName`, and `AdditionalProjectDefinition.description` as defined in `specs/008-multiple-foundry-projects/data-model.md` in `infra/terraform/variables.tf`.
- [X] T007 [US1] Pass the Bicep collection into the Foundry module and create one serialized child-project module per configured entry, implementing `Foundry project resource.resourceId`, `Foundry project resource.endpoint`, and `Foundry project resource.principalId`, and applying `Foundry project resource.ownershipTag` as defined in `specs/008-multiple-foundry-projects/data-model.md` in `infra/bicep/main.bicep`, `infra/bicep/modules/ai-foundry/foundry/main.bicep`, and `infra/bicep/modules/ai-foundry/foundry/modules/project/main.bicep`.
- [X] T008 [P] [US1] Implement the Terraform child-project inventory and effective resource map in `infra/terraform/main.foundry.tf`, applying `Foundry project resource.ownershipTag` from `specs/008-multiple-foundry-projects/data-model.md`, retaining only accelerator-tagged projects, preserving known `for_each` keys after omission, rejecting unowned name conflicts, and failing closed on list errors or incomplete results.
- [X] T009 [P] [US1] Extend the existing read-only preflight in `scripts/infra/Invoke-PreflightChecks.ps1` to detect invalid additional-project names and unowned name conflicts. In `scripts/preProvision.ps1` and `scripts/preProvision.sh`, inspect the resolved parameter file before honoring `PREFLIGHT_SKIP` and fail with an actionable error when the additional-project collection is non-empty. Add PowerShell and shell regression coverage in `infra/tests/scripts/Test-MultipleFoundryPreflight.Tests.ps1`, register it in `infra/tests/Invoke-OfflineContracts.ps1`, and prove both wrappers reject the bypass for multi-project input while preserving the existing single-project bypass.
- [X] T010 [US1] Add the current configured project list under `DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects` in `infra/bicep/main.bicep` and `infra/terraform/outputs.tf`, mapping `Foundry project resource.resourceId`, `Foundry project resource.endpoint`, `Foundry project resource.principalId`, `AdditionalProjectOutput.name`, `AdditionalProjectOutput.resourceId`, `AdditionalProjectOutput.endpoint`, and `AdditionalProjectOutput.principalId` from `specs/008-multiple-foundry-projects/data-model.md` without adding a root Bicep output.

**Checkpoint**: With Agent Service disabled, both providers create and expose the configured additional projects. Omission retains projects, and invalid or incomplete inventory fails closed.

## Phase 4: User Story 2 - Provision capability hosts for each project (Priority: P1)

**Goal**: Give each project an explicit Agent Service capability host and least-privilege access to the shared backing resources while preserving the existing account-host network behavior.

**Independent Test**: Configure two projects with Agent Service enabled. Verify one project host per project, explicit Cosmos/Storage/Search connections, required platform grants only, a single account host where currently supported, and no explicitly created account host in the existing agent-subnet injection mode.

### Tests for User Story 2

- [X] T011 [P] [US2] Add Bicep contract tests for per-project hosts, explicit shared-resource connections, serialized deployment ordering, platform grants, and account-host behavior across network modes in `infra/tests/contracts/Test-MultipleFoundryProjectHostsContract.ps1`.
- [X] T012 [P] [US2] Add Terraform plan tests for per-project hosts, explicit shared-resource connections, scoped grants, account locking/retries, and account-host behavior across network modes in `infra/terraform/tests/foundry_project_hosts.tftest.hcl`.

### Implementation for User Story 2

- [X] T013 [P] [US2] Create one deterministic project capability host per project and connect it to that project's shared-resource connections in `infra/bicep/modules/ai-foundry/foundry/modules/project/main.bicep`, preserving the existing single account host and injected-network path.
- [X] T014 [P] [US2] Add Terraform project-scoped Cosmos, Storage, and Search connections plus one deterministic host per project in `infra/terraform/main.foundry.tf`, retaining the existing account locks, retries, and dependency order.
- [X] T015 [US2] Add the existing platform-required role assignments for each Bicep project identity at the same resource scopes and with the same conditions as the current primary-project path in `infra/bicep/modules/ai-foundry/foundry/modules/project/main.bicep`, `infra/bicep/modules/ai-foundry/foundry/modules/project/role-assignments/cosmosDb.bicep`, `infra/bicep/modules/ai-foundry/foundry/modules/project/role-assignments/cosmosDbDataPlane.bicep`, `infra/bicep/modules/ai-foundry/foundry/modules/project/role-assignments/storageAccount.bicep`, `infra/bicep/modules/ai-foundry/foundry/modules/project/role-assignments/storageAccountDataPlane.bicep`, and `infra/bicep/modules/ai-foundry/foundry/modules/project/role-assignments/aiSearch.bicep`.
- [X] T016 [P] [US2] Extend Terraform identity grants to every configured or retained Agent Service project identity in `infra/terraform/main.identity.tf`, preserving resource scopes and adding no customer user/group RBAC.

**Checkpoint**: Both providers produce equivalent per-project host, connection, and platform-grant behavior without changing account-level network behavior.

## Phase 5: User Story 3 - Preserve existing single-project deployments (Priority: P1)

**Goal**: Prove that the empty default collection preserves existing project identity, endpoint, outputs, and application binding.

**Independent Test**: Use only existing single-project inputs. Compare primary-project outputs and runtime configuration to the current contract and verify no additional project or App Configuration key is created.

### Tests and compatibility work for User Story 3

- [X] T017 [P] [US3] Extend `infra/tests/contracts/DeploymentMetadataNormalization.ps1` and `infra/tests/contracts/fixtures/deployment-metadata-normalization.json` to assert an empty additional-project output by default, preserve existing metadata fields, and retain exactly 64 Bicep root outputs.
- [X] T018 [P] [US3] Add Terraform regression coverage proving an omitted collection preserves the existing primary project ID, endpoint, output values, and runtime binding without creating additional projects in `infra/terraform/tests/foundry_projects_compatibility.tftest.hcl`.

**Checkpoint**: Existing single-project deployments retain their behavior and outputs in both providers.

## Phase 6: Polish and cross-cutting concerns

**Purpose**: Document the shipped behavior, run provider checks, and retain evidence and residual risks.

- [X] T019 Update every affected page in the `Azure/AI-Landing-Zones` documentation source on its feature branch, covering project inputs, primary-project runtime binding, omission and explicit retirement, shared data/cost scope, default-project capability limitations, Cosmos capacity implications, the `azd`-only Bicep multi-project path, and rejection of `PREFLIGHT_SKIP` for non-empty collections.
- [X] T020 Run the Bicep build/lint and `infra/tests/Invoke-OfflineContracts.ps1`, Terraform fmt/init/validate/test, and `python -m pytest tests --quiet`; include the PowerShell and shell preprovision bypass regression coverage, then record both-provider results, any unverified Azure scenarios, and residual risk in the implementation handoff and `docs/adr/ADR-0045-multiple-foundry-projects.md`.

## Dependencies and execution order

### Phase dependencies

- **Setup**: Uses the existing repository tooling and provider pins.
- **Foundational decision gate**: T001 and the spec-only PR merge to `develop` block every implementation task.
- **User Story 1**: Starts after T001. T002-T004 may be written in parallel. T005 and T006 may proceed in parallel after the tests are written. T007 depends on T005. T008 depends on T006. T009 can proceed after T004. T010 depends on the provider project resources and outputs from T007 and T008.
- **User Story 2**: Depends on US1 project resources and identities. T011 and T012 may be written in parallel. T013 and T014 may proceed in parallel after US1. T015 depends on T013. T016 depends on T014.
- **User Story 3**: Depends on the US1 metadata contract and US2 capability behavior. T017 and T018 may proceed in parallel.
- **Polish**: T019 follows implementation behavior stabilization. T020 follows all code and documentation changes.

### Parallel opportunities

- US1 provider tests T002 and T003 and the preflight tests T004 touch separate files.
- US1 input definitions T005 and T006 can proceed independently. Provider resource work T007 and T008 can proceed independently after their respective input contracts.
- US2 provider tests T011 and T012 and provider host changes T013 and T014 can proceed in parallel across Bicep and Terraform.
- US3 provider compatibility tests T017 and T018 can proceed in parallel.

## Implementation strategy

All three user stories are P1 release requirements. US1 with Agent Service disabled is a useful engineering increment, but not a releasable MVP. Complete US2 host and grant parity plus US3 compatibility before calling the feature ready. Do not deploy to Azure or publish a release as part of these tasks without separate explicit authorization.
