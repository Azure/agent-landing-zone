---
description: "Implementation tasks for optional AI gateway"
---

# Tasks: Optional AI gateway

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md), [gateway contract](contracts/gateway-contract.md)
and [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md).

**Gate**: This is a specification-only change. Do not start implementation
until the spec-only PR merges into `develop`, the ADR is reviewed, and the
relevant capability and safety gates are resolved. Required tests are part of
the feature, not optional. Never mark blocked live evidence as passed.

## Phase 1: Setup

- [ ] T001 Confirm the merged specification, ADR review and current component pins in `manifest.json`; record exact versions and implementation ownership in `specs/009-optional-ai-gateway/research.md`.
- [ ] T002 [P] Inspect central documentation references in `Azure/AI-Landing-Zones` and record affected pages in `specs/009-optional-ai-gateway/research.md`.
- [ ] T003 [P] Verify product and region capability, actual runtime model protocol and all three identity paths against `specs/009-optional-ai-gateway/research.md`; record exact evidence and explicit blockers before claiming support.

## Phase 2: Foundational gates

- [ ] T004 Prove or design safe provider-native retention of workload-created gateways when selecting `none`, including Terraform plan/apply and Bicep update behavior, in `specs/009-optional-ai-gateway/research.md`; stop for maintainer review if safe retention cannot be demonstrated.
- [ ] T005 Prove the MCP identity and authorization design using two differently authorized users against the actual pinned component boundaries documented in `specs/009-optional-ai-gateway/research.md`; if unsupported, retain the affected path as blocked.
- [ ] T006 Define compatible runtime publication, output and metadata contracts, migration ordering and rollback in `specs/009-optional-ai-gateway/contracts/gateway-contract.md`; do not invent unsupported service capabilities or expose secrets.
- [ ] T007 Add both-provider invalid selection and identity contract tests in `infra/tests/contracts/` and `infra/terraform/tests/` for the six combinations in `specs/009-optional-ai-gateway/contracts/gateway-contract.md`.
- [ ] T008 Implement typed selection bindings in `main.parameters.json`, `infra/bicep/main.bicep`, `infra/terraform/variables.tf` and `config/deployment/input_types.py`, following [Gateway selection.type, Gateway selection.mode and Gateway selection.endpoint and resource ID](data-model.md#gateway-selection).
- [ ] T009 Implement parity for supported configuration modes and network prerequisites in `config/deployment/`, `infra/bicep/main.bicep` and `infra/terraform/`, following [Gateway selection.runtime configuration mode and Gateway selection.network](data-model.md#gateway-selection). Reject insecure or unsupported combinations.
- [ ] T010 Implement provider-neutral non-secret metadata and `agent-lz` publication in `config/deployment/`, `infra/bicep/main.bicep` and `infra/terraform/`, with matching consumers and contract integrity updates if a versioned schema changes.

**Checkpoint**: Affected product paths have evidence, and unknown identity,
retention or security behavior cannot silently authorize implementation.

## Phase 3: User Story 1 - Preserve deployments without a gateway (P1)

**Independent test**: Omitted and `none` selection preserve existing behavior
with no gateway created. Switching to `none` retains a managed gateway.

- [ ] T011 [P] [US1] Add compiled Bicep and Terraform regression tests for default `none`, both ignored mode values and no new gateway resources in `infra/tests/contracts/` and `infra/terraform/tests/`.
- [ ] T012 [P] [US1] Add retention, no-delete and failed-inventory lifecycle regressions in `infra/terraform/tests/`, `infra/tests/contracts/` and `tests/`.
- [ ] T013 [US1] Implement and validate default-off and safe retention behavior in `infra/bicep/main.bicep` and `infra/terraform/`; stop before destructive plans when ownership or retention is uncertain.
- [ ] T014 [US1] Preserve independent `deployModelDeployments` behavior and existing model metadata in `infra/tests/contracts/Test-ExternalGatewayModelFreeContract.ps1` and `infra/terraform/tests/`.

## Phase 4: User Story 2 - Use a workload-specific gateway (P1)

**Independent test**: Create each supported product with a verified model
route and MCP route, then reject unsupported identities and bypass attempts.

- [ ] T015 [P] [US2] Add resource, scoped identity, route and no-secret contracts in `infra/tests/contracts/` and `infra/terraform/tests/` for both gateway products.
- [ ] T016 [P] [US2] Add agent-to-gateway, gateway-to-model and gateway-to-MCP positive and negative tests in `Azure/agent-app-orchestrator/tests/` and `Azure/agent-app-mcp/tests/`, including two-user authorization and no direct fallback.
- [ ] T017 [US2] Implement new-gateway foundation and least-privilege RBAC in `infra/bicep/`, `infra/terraform/` and `infra/shared/` using only product APIs and identities verified by T003 and T005.
- [ ] T018 [US2] Implement new-gateway backend registration, protected credentials, route verification and explicit errors in focused `config/deployment/` modules and both `scripts/postProvision` variants.
- [ ] T019 [US2] Coordinate compatible model and MCP routing in `Azure/agent-app-orchestrator/src/` and `Azure/agent-app-mcp/src/`, preserving user permissions and blocking unverified paths.
- [ ] T020 [US2] Update shared contract fixtures and exact component compatibility tests in `contracts/`, `tests/` and the affected runtime repositories if implementation changes a versioned boundary.

## Phase 5: User Story 3 - Connect to an existing gateway (P1)

**Independent test**: Validate an administrator-configured endpoint and
resource ID without creating, changing or deleting the shared gateway.

- [ ] T021 [P] [US3] Add both-provider tests for existing gateway inputs, wrong resource type, endpoint mismatch, inaccessible or incomplete routes and zero shared-resource mutation in `infra/tests/contracts/` and `infra/terraform/tests/`.
- [ ] T022 [P] [US3] Add administrator-owned gateway validation and failure-path tests in `tests/` for `config/deployment/`.
- [ ] T023 [US3] Implement read-only verification and actionable diagnostics in `config/deployment/`, `scripts/preProvision.ps1` and `scripts/preProvision.sh`, with no modification of existing gateways or their networks.
- [ ] T024 [US3] Validate existing mode endpoint and resource identity consistently in `infra/bicep/main.bicep` and `infra/terraform/` against [Gateway selection.endpoint and resource ID](data-model.md#gateway-selection).

## Phase 6: User Story 5 - Validate private and non-isolated connectivity (P1)

**Independent test**: From a deployed agent, perform all three operations via
private DNS with public gateway ingress disabled for each gateway product.

- [ ] T025 [P] [US5] Add provider networking contracts for APIM Standard v2, standalone preview, custom dedicated subnet, private endpoints, DNS and forbidden re-delegation in `infra/tests/contracts/` and `infra/terraform/tests/`.
- [ ] T026 [P] [US5] Add preflight and lifecycle parity tests for unsupported regions, preview registration, wrong delegation and existing gateway no-mutation in `infra/tests/scripts/` and `tests/`.
- [ ] T027 [US5] Implement equivalent supported isolated and non-isolated networks in `infra/bicep/` and `infra/terraform/`; use Standard v2 as APIM private reference and keep Premium v2 unclaimed until its chosen mode is validated.
- [ ] T028 [US5] Reconcile Premium v2 delegation and networking language in `docs/adr/ADR-0027-architecture-subnet-layout.md` as part of implementation.
- [ ] T029 [US5] With explicit Azure authorization, run the three deployed-agent private operations per product and provider in `specs/009-optional-ai-gateway/quickstart.md`; report unavailable preview access as blocked and retain evidence without private names.
- [ ] T030 [US5] Verify authorized non-isolated scenarios separately and record their evidence in `specs/009-optional-ai-gateway/quickstart.md`; do not use it as private-path proof.

## Phase 7: User Story 4 - Govern usage and investigate calls (P2)

**Independent test**: Enforce supported configured limits, reject unsupported
ones and observe call/outcome records without sensitive content by default.

- [ ] T031 [P] [US4] Add provider and setup tests for supported request/token/cost controls, unsupported requested limits, no new default limits and product-specific concurrency behavior in `infra/terraform/tests/`, `infra/tests/contracts/` and `tests/`.
- [ ] T032 [P] [US4] Add call/outcome telemetry, available attribution, unavailable dimension and redaction tests in `tests/` and affected `Azure/agent-app-orchestrator/tests/` and `Azure/agent-app-mcp/tests/`.
- [ ] T033 [US4] Implement verified limits and attribution controls for each gateway in `infra/bicep/`, `infra/terraform/` and focused `config/deployment/`; reject unsupported requests rather than implying enforcement.
- [ ] T034 [US4] Connect gateway telemetry to workload monitoring in `infra/bicep/` and `infra/terraform/`, with explicit failure when mandatory call/outcome capture cannot be established.

## Phase 8: Cross-cutting completion

- [ ] T035 Run the real provider, shared, Python and paired hook checks in `specs/009-optional-ai-gateway/quickstart.md`, retaining per-provider results and unverified scenarios.
- [ ] T036 Verify upgrade, repeat deployment, mode change, retained gateway, safe rollback and authorized cleanup for both providers in `specs/009-optional-ai-gateway/quickstart.md`.
- [ ] T037 Update the affected central `Azure/AI-Landing-Zones` documentation for supported behavior, configuration, limits, monitoring, preview, network, security, cost and migration identified by T002.
- [ ] T038 Record compatible component commits or tags and validate them together before updating `manifest.json`; coordinate release and rollback order without publishing a release.
- [ ] T039 Map every acceptance criterion in `specs/009-optional-ai-gateway/spec.md` to its evidence or blocker and obtain maintainer approval for any required provider difference.

## Dependencies and execution order

- T001 and T002-T003 establish current inputs and independent investigation.
- T004-T006 are blocking security, lifecycle and contract gates. T007-T010
  depend on the resolved contracts and block story implementation.
- US1 establishes safe default and retention. US2 and US3 share foundational
  contracts but have separate new/existing ownership tests. US5 depends on
  relevant US2 or US3 routes before live validation. US4 depends on verified
  product capabilities and actual route implementations.
- Within each story, write focused tests before implementation. Do not run
  competing edits on the same files in parallel. Tasks marked `[P]` can run
  concurrently only after their prerequisites and on distinct files.
- Cross-cutting completion requires all applicable story work and evidence.
  An unavailable private preview keeps the corresponding acceptance blocked.

## Parallel examples

- US1: T011 and T012 can prepare separate default and retention tests.
- US2: T015 and T016 can prepare separate provider and component tests.
- US3: T021 and T022 can prepare separate infrastructure and setup tests.
- US5: T025 and T026 can prepare separate network and lifecycle tests.
- US4: T031 and T032 can prepare separate policy and telemetry tests.

## Implementation strategy

Start with the safety gates and unchanged default, then implement independently
testable new and existing ownership paths with both providers together. Add
private networking and supported governance. No individual increment may be
presented as complete gateway support until its required routing, identity,
provider parity and applicable deployed evidence have passed.
