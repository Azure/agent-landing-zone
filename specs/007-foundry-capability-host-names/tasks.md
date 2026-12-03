# Tasks: Custom Foundry capability-host names

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md), [contract](contracts/naming-inputs.md) and
[validation guide](quickstart.md).

**Status**: Implementation authorized through `/speckit-implement` after
specification PR #1024 merged into `develop`. Open tasks remain unchecked.
Do not open an implementation PR, merge or make Azure changes without the
required separate authorization.

**Implementation outcome**: All local implementation and evidence tasks are
complete. Accepted ADR-0043 uses a resource-free Terraform plan-time barrier,
without parent lifecycle propagation. The maintainer separately approved
native inventory reads without overrides to protect clearing custom inputs.
Focused Python checks passed 158 tests and native Terraform passed 80.
The final complete Bicep rerun passed all 26 scripts after the assertion
correction, as recorded in `quickstart.md`. T022 is satisfied by recording live
acceptance as unverified, not by claiming an Azure deployment.

**Tests**: Required by FR-013 and the repository constitution. Add focused
failing cases before behavior changes. Paths below identify intended files,
including explicitly proposed new modules and tests.

## Format and Path Conventions

Tasks use `- [ ] Tnnn [P?] [USn?] description with path`. `[P]` identifies
independent files within the stated phase, not permission to bypass its gates.
Paths are repository-relative unless qualified with `Azure/AI-Landing-Zones:`.

## Phase 1: Setup

- [X] T001 Confirm specification approval/merge and create the separately authorized implementation branch from `develop`, recording the implementation baseline in `specs/007-foundry-capability-host-names/quickstart.md`.
- [X] T002 Record the default-name, output, subnet, connection and dependency baseline from both roots in `specs/007-foundry-capability-host-names/quickstart.md`, using existing tests without changing provider locks or historical fingerprints. The recorded Python baseline includes two unresolved Bash-hook timeouts, not a passing claim.

## Phase 2: Foundational

**Goal**: Establish the shared contract and safe creation-intent boundary.

- [X] T003 Add failing name, null/empty, disabled-mode and inventory-error tests in proposed `tests/test_capability_host_names.py`, covering every transition in `specs/007-foundry-capability-host-names/data-model.md`.
- [X] T004 Implement focused offline normalization and validation in proposed `config/deployment/capability_hosts.py` and integrate `config/deployment/resolution.py` and `input_types.py`, implementing `data-model.md` fields `NamingRequest.accountOverride`, `NamingRequest.projectOverride`, `NamingRequest.effectiveName` and `NamingRequest.mode`.
- [X] T005 Implement read-only creation-intent verification in `config/deployment/capability_hosts.py`, reusing verified provider/metadata targets and existing CLI/logging helpers, implementing `data-model.md` fields `ParentIdentity.accountId`, `ParentIdentity.projectId`, `HostInventory.parentId`, `HostInventory.entries` and `HostInventory.status`. Reject unresolved, unauthorized, malformed, paginated-incomplete and in-progress observations without guessing absence.

**Checkpoint**: Shared name and scope decisions are tested. No automatic host
adoption, new inventory store or Azure resource creation in Python.

## Phase 3: User Story 1 - Independent project-host name (P1)

**Goal**: Configure the project host without changing its parent or account.
**Independent Test**: Project-only override in both providers, with unchanged
parents, private endpoints, payloads and downstream ID consumers.

- [X] T006 [P] [US1] Add project override/default compiled-graph and negative syntax cases in proposed `infra/tests/contracts/Test-FoundryCapabilityHostNamesContract.ps1`.
- [X] T007 [P] [US1] Add project override, boundary-name and actual-ID consumer assertions in `infra/terraform/tests/services.tftest.hcl`.
- [X] T008 [US1] Declare the proposed project input in `main.parameters.json`, `infra/bicep/main.bicep` and `infra/terraform/variables.tf`, then thread it through Bicep's typed `infra/bicep/modules/ai-foundry/foundry/main.bicep` into `modules/project/main.bicep` and Terraform's `main.foundry.tf`. Implement `data-model.md` fields `NamingRequest.projectOverride` and `NamingRequest.effectiveName` without changing defaults or dependencies.
- [X] T009 [US1] Add azd placeholder/null/empty passthrough and shared interface assertions in `tests/test_terraform_preparation.py` and `tests/test_terraform_interface.py`, including Bicep's tracked seed contract.

## Phase 4: User Story 2 - Independent explicit account-host name (P1)

**Goal**: Configure an explicitly created account host independently.
**Independent Test**: Account-only and combined overrides with unchanged parent,
project and private-endpoint names.

- [X] T010 [US2] Extend `infra/tests/contracts/Test-FoundryCapabilityHostNamesContract.ps1` and `infra/terraform/tests/services.tftest.hcl` with account-only, combined, invalid and disabled-host cases before implementation.
- [X] T011 [US2] Declare and thread the proposed account input through `main.parameters.json`, `infra/bicep/main.bicep`, typed Foundry/project modules, `infra/terraform/variables.tf` and `main.foundry.tf`, implementing `data-model.md` fields `NamingRequest.accountOverride`, `NamingRequest.effectiveName` and `NamingRequest.mode`.
- [X] T012 [US2] Extend `tests/test_terraform_preparation.py` and `tests/test_terraform_interface.py` to prove both independent inputs reach native providers without an ARM envelope or parent-name coupling.

## Phase 5: User Story 3 - Preserve existing hosts (P1)

**Goal**: No default-name changes or renaming of occupied scopes.
**Independent Test**: No-override update, same-name reprovision and different-name
rejection, proving the existing host is never destroyed or replaced.

- [X] T013 [US3] Add occupied-scope, same-name and fail-closed read tests in `tests/test_capability_host_names.py`, plus default graph and ID regressions in `infra/tests/contracts/Test-FoundryCapabilityHostNamesContract.ps1` and `infra/terraform/tests/services.tftest.hcl`.
- [X] T014 [US3] Wire mandatory creation-intent checks into `scripts/preProvision.ps1` and `scripts/preProvision.sh`, then verify both provider paths and error propagation in `tests/test_infra_provider_hooks.py`. Generic preflight skip options and missing PowerShell must not bypass supplied-name protection.
- [X] T015 [US3] Add native Terraform inventory preconditions and safe name-replacement ordering in `infra/terraform/main.foundry.tf` and corresponding cases in `infra/terraform/tests/services.tftest.hcl`. Prove deferred reads cannot permit destroy-before-validation and normal teardown remains available.
- [X] T016 [US3] Document and verify native Bicep preflight/incremental safety and native Terraform saved-plan checks in `specs/007-foundry-capability-host-names/quickstart.md`, mapping observed behavior to FR-016 and SC-007. Stop for review if target resolution or native ordering cannot satisfy creation-only scope.

## Phase 6: User Story 4 - Explain injected-account support (P1)

**Goal**: Preserve automatic account-host management and reject unsupported input.
**Independent Test**: Injection allows a project override but rejects an account
override, while isolation without injection still permits explicit account naming.

- [X] T017 [P] [US4] Add injection, no-injection and disabled-capability adapter cases in `tests/test_capability_host_names.py`, including preservation of service-owned names outside the explicit-input regex.
- [X] T018 [P] [US4] Extend `infra/tests/contracts/Test-FoundryCapabilityHostNamesContract.ps1` and `infra/terraform/tests/services.tftest.hcl` with the full mode matrix and zero explicit account hosts under injection.
- [X] T019 [US4] Enforce native mode rejection in `infra/bicep/main.bicep` using the existing validation pattern and in `infra/terraform/variables.tf`/`main.foundry.tf`, retaining the existing subnet ownership and account-host creation gate defined by `data-model.md` field `NamingRequest.mode`.

## Phase 7: Polish and Cross-Cutting Evidence

- [X] T020 Update affected `Azure/AI-Landing-Zones:docs/agent-landing-zone/resource-naming.md`, `configuration.md` and `deployment-operations.md`, searching network/provider pages for additional affected guidance. Explain initial-creation-only names, service-managed injection, errors and recovery without publishing unshipped behavior.
- [X] T021 Run focused tests, existing interface/hook regressions, native Terraform validation/tests and Bicep offline contracts from `specs/007-foundry-capability-host-names/quickstart.md`, checking Windows/Linux parity and bounded graph deltas without relaxing fixtures.
- [X] T022 With separate Azure authorization, run both providers' fresh explicit/injected, same-name and mismatched-name scenarios from `specs/007-foundry-capability-host-names/quickstart.md`. Record actual IDs/counts and untouched subnet/connection ownership, or explicitly leave live acceptance unverified.
- [X] T023 Map every FR/SC to commands and results in `specs/007-foundry-capability-host-names/quickstart.md` and the eventual requested implementation PR description. Identify counterpart changes, native lifecycle proof, documentation delivery and every unmet acceptance criterion.

T022 disposition: live results remain unverified. The maintainer subsequently
authorized a minimal disposable provisioning check and confirmed its target
and cleanup. Results belong in the requested implementation PR to `develop`.
Full-stack and injected-network acceptance are deferred to release revalidation.
T023's full mapping is in `quickstart.md`. Authorization is not a live result.

## Dependencies and Execution Order

1. T001 precedes every implementation task. T002 precedes baseline-sensitive
   changes. T003 precedes T004 and T005. T004 precedes T005.
2. US1 and US2 require T004/T005, then their failing cases precede their
   implementation. T008 precedes T009. T011 precedes T012.
3. US3 requires T005. T013 precedes T014/T015, and both precede T016.
   The integrated no-override baseline also requires T008/T011.
4. US4 requires T004/T005. T017/T018 precede T019, and final combined-mode
   assertions require T008/T011.
5. T020 uses the final accepted contract. T021 requires all four stories.
   T022 requires T021 and separate authorization. T023 requires T020/T021 and
   either T022 results or explicit unmet live criteria.

Story completion graph: shared foundation -> independent US1/US2/US3/US4
acceptance paths -> integrated parity, docs and evidence. Shared-file edits
must be serialized even when the acceptance paths are independently testable.

## Parallel Examples

| Story | Safe opportunity |
| --- | --- |
| US1 | T006 compiled Bicep cases alongside T007 native Terraform cases |
| US2 | Bicep and Terraform portions of T010 can be split after shared files are free |
| US3 | Hook-test work and native Terraform tests can proceed independently after T013 |
| US4 | T017 adapter cases alongside T018 provider graph cases |

Do not run two writers against the same test or root file.

## Implementation Strategy and Completion

The smallest useful demonstration is a project-only override after foundational
checks. It is not a shippable shortcut: default stability, creation-only
protection and unsupported-mode rejection are mandatory for any release.
Integrate all four P1 stories before declaring the feature complete.

There are 23 tasks: setup 2, foundation 3, US1 4, US2 3, US3 4, US4 3 and
cross-cutting 4. Every task has an ID, path and required story label where
applicable. Public identifiers and shared native naming extraction are
implemented. Native lifecycle safety follows accepted ADR-0043. Platform
changes are authorized for an implementation PR to `develop`, documentation
remains staged rather than published, and the separately approved minimal live
check does not authorize full-stack provisioning or merge.
