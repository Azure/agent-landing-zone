---
description: "Implementation tasks for native Azure AI Gateway model routing"
---

# Tasks: Native Azure AI Gateway model routing

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md), [Gateway contract](contracts/gateway-contract.md),
and [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md).

**Gate**: This package is specification-only. Do not start implementation
until its spec-only PR is reviewed and merged. Do not open a PR without an
explicit request. Do not deploy or run Azure validation without explicit
authorization. Private ingress remains blocked pending authoritative
Gateway-specific evidence.

## Phase 1: Setup

- [ ] T001 Confirm the merged spec-only decision, current component pins in `manifest.json`, and implementation owners in `specs/009-optional-ai-gateway/research.md`.
- [ ] T002 [P] Identify affected central documentation source pages and the engineering workflow diagram in `Azure/AI-Landing-Zones`; record their exact paths in `specs/009-optional-ai-gateway/research.md`.
- [ ] T003 [P] Verify native Gateway chat, embedding, caller identity, and regional support against the pinned Orchestrator/MCP component contracts and current first-party documentation; record blockers in `specs/009-optional-ai-gateway/research.md`.

## Phase 2: Foundational contracts

- [ ] T004 Define the typed `AI_GATEWAY_ENABLED` default, ownership mode, endpoint/resource identity, legacy-key failure, and `agent-lz` publication contract in `specs/009-optional-ai-gateway/contracts/gateway-contract.md` and `specs/009-optional-ai-gateway/data-model.md`.
- [ ] T005 Add Bicep and Terraform contract tests for default-off direct routing, enabled selection, invalid configuration, and legacy-key rejection in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [ ] T006 Prove no subnet creation, redelegation, or alteration in the native Gateway contract and provider tests in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [ ] T007 Resolve Gateway caller identity, token audience, and required chat/embedding API support for the exact component versions in `specs/009-optional-ai-gateway/research.md`; block unsupported paths before implementation.

## Phase 3: User Story 1 - Preserve direct model routing by default (P1)

**Goal**: Preserve all existing direct model behavior when Gateway routing is absent or false.

**Independent Test**: `AI_GATEWAY_ENABLED` omitted/false produces direct model requests and no Gateway creation or calls.

- [ ] T008 [P] [US1] Add provider regressions for the false default and absence of Gateway resources in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [ ] T009 [P] [US1] Add configuration regressions for default false and actionable failure on `AI_GATEWAY_TYPE` in `tests/test_deployment_inputs.py` and `tests/test_deployment_modes.py`.
- [ ] T010 [US1] Implement equivalent default-off settings and outputs in `main.parameters.json`, `infra/bicep/main.bicep`, and `infra/terraform/variables.tf`.
- [ ] T011 [US1] Publish the typed runtime setting through `config/deployment/ai_gateway.py` using App Configuration label `agent-lz`, preserving direct model configuration when disabled.

## Phase 4: User Story 2 - Use the native Gateway (P1)

**Goal**: Support new workload-owned and existing administrator-owned native Gateways without any APIM mode.

**Independent Test**: New mode creates only the native Gateway; existing mode validates the supplied Gateway without mutation.

- [ ] T012 [P] [US2] Add Bicep contract tests for native Gateway resource ownership, new/existing inputs, identity, outputs, and no subnet mutation in `infra/tests/contracts/Test-AiGatewayContract.ps1`.
- [ ] T013 [P] [US2] Add Terraform tests for new/existing Gateway ownership, validation, and no mutation of administrator-owned resources in `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [ ] T014 [US2] Implement only the dedicated `Microsoft.ApiManagement/aigateways` resource and verified outputs in `infra/bicep/main.bicep`; do not deploy `Microsoft.ApiManagement/service`.
- [ ] T015 [US2] Implement equivalent Terraform Gateway ownership and outputs in `infra/terraform/main.tf`, preserving `infra/terraform/.terraform.lock.hcl` and explicit module pins.
- [ ] T016 [US2] Implement Gateway backend registration, safe identity, and actionable capability errors in `config/deployment/ai_gateway.py`.

## Phase 5: User Story 3 - Keep distinct retrieval and tool flows separate (P1)

**Goal**: Route supported model inference while preserving Foundry IQ Search-to-model and MCP/Toolbox tool behavior.

**Independent Test**: Only the agreed Orchestrator and MCP NL2SQL model calls change when the setting is true; Foundry IQ and tool flows do not.

- [ ] T017 [P] [US3] Add Orchestrator tests for direct mode, Gateway model routing, token refresh, and no direct fallback in `Azure/agent-app-orchestrator/tests/test_native_runtime.py`.
- [ ] T018 [P] [US3] Add MCP NL2SQL chat/embedding route tests and capability failure behavior in `Azure/agent-app-mcp/tests/test_models_runtime.py`.
- [ ] T019 [US3] Implement the typed Gateway model route in `Azure/agent-app-orchestrator/src/native/config.py` and `Azure/agent-app-orchestrator/src/native/agent.py` without changing `src/native/knowledge.py` Foundry IQ routing or `src/native/tools.py` Toolbox transport.
- [ ] T020 [US3] Implement the MCP NL2SQL model route in `Azure/agent-app-mcp/src/tools/nl2sql/config.py` and `Azure/agent-app-mcp/src/tools/nl2sql/models.py`; block any required unsupported model operation without direct fallback.
- [ ] T021 [US3] Add regressions proving Foundry IQ Search-to-model and MCP/Toolbox tool discovery/invocation remain unchanged in `Azure/agent-app-orchestrator/tests/test_native_runtime.py` and `Azure/agent-app-mcp/tests/test_models_runtime.py`.

## Phase 6: User Story 5 - Know the verified network boundary (P1)

**Goal**: Validate only documented backend subnet prerequisites and keep private ingress blocked until authoritative support is established.

**Independent Test**: A supplied compatible backend subnet is validated without mutation; no unsupported inbound private or DNS claim is made.

- [ ] T022 [P] [US5] Add provider tests for optional `backend.subnet`, `Microsoft.App/environments` delegation, same-region validation, and no subnet mutation in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [ ] T023 [US5] Keep private ingress and private end-to-end tests blocked in `specs/009-optional-ai-gateway/quickstart.md` until official Gateway-specific endpoint/DNS prerequisites are available.

## Phase 7: User Story 4 - Govern usage and investigate calls (P2)

**Goal**: Expose only verified model limits and telemetry without implying unsupported enforcement.

**Independent Test**: Supported controls have observable enforcement; unsupported controls fail; call/outcome data excludes sensitive content by default.

- [ ] T024 [P] [US4] Add focused tests for supported/unsupported model limits and available telemetry fields in `tests/test_ai_gateway_policy.py`.
- [ ] T025 [US4] Implement verified Gateway model controls and monitoring publication in `infra/bicep/main.bicep`, `infra/terraform/main.tf`, and `config/deployment/ai_gateway.py`.

## Phase 8: Polish and cross-cutting completion

- [ ] T026 Update the affected documentation pages enumerated in `specs/009-optional-ai-gateway/research.md` under `Azure/AI-Landing-Zones/docs/`, register new pages in `Azure/AI-Landing-Zones/mkdocs.yml`, and retain the engineering workflow diagram.
- [ ] T027 Run the established offline contract, Terraform, Python, and affected component checks documented in `specs/009-optional-ai-gateway/quickstart.md`.
- [ ] T028 Verify both-provider compatibility, upgrade, disablement, retention, rollback, and explicit cleanup in `specs/009-optional-ai-gateway/quickstart.md`.
- [ ] T029 Record exact compatible component commits/tags and acceptance evidence in `specs/009-optional-ai-gateway/research.md`; update compatible pins in `manifest.json` only after acceptance evidence is complete, and do not publish or deploy.
- [ ] T030 Obtain explicit authorization before any live Azure validation; record private ingress as blocked in `specs/009-optional-ai-gateway/quickstart.md` until its authoritative evidence gate is resolved.

## Dependencies and execution order

- T001-T003 establish current versions, owners, documentation, and capability
  evidence.
- T004-T007 are blocking contract and identity gates. T008-T011 establish the
  unchanged default before any enabled route is implemented.
- US2 creates or validates the Gateway. US3 consumes the shared contract;
  chat and embedding operations are independently gated. Foundry IQ and
  MCP/Toolbox remain regression-tested unchanged flows.
- US5 does not create or alter subnets. Private ingress stays blocked unless
  the evidence gate is resolved with authoritative Microsoft guidance.
- T026-T030 depend on the applicable implementation and offline checks.
  Live validation remains a separate authorization gate.

## Parallel examples

- T008 and T009 can prepare separate provider and configuration regressions.
- T012 and T013 can prepare Bicep and Terraform contract tests on distinct
  files after T004.
- T017 and T018 can prepare Orchestrator and MCP model tests after T007.

## Implementation strategy

Start with default-off behavior and typed cross-repository contract. Implement
the native Gateway new/existing paths with both providers together, then
coordinate Orchestrator and MCP NL2SQL model inference. Keep unsupported model
operations and private ingress blocked rather than bypassing to direct routes.
Complete offline evidence and documentation before separately authorized live
validation.
