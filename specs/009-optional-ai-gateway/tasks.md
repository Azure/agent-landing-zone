---
description: "Implementation tasks for native Azure AI Gateway model routing"
---

# Tasks: Native Azure AI Gateway model routing

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md), [Gateway contract](contracts/gateway-contract.md),
and [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md),
[ADR-0050](../../docs/adr/ADR-0050-ai-gateway-owned-resource-cleanup.md).

**Gate**: This package is specification-only. Do not start implementation
until its spec-only PR is reviewed and merged. Do not open a PR without an
explicit request. Do not deploy or run Azure validation without explicit
authorization. Private ingress remains blocked pending authoritative
Gateway-specific evidence.

## Phase 1: Setup

- [X] T001 Confirm the merged spec-only decision, current component pins in `manifest.json`, and implementation owners in `specs/009-optional-ai-gateway/research.md`.
- [X] T002 [P] Identify affected central documentation source pages and the engineering workflow diagram in `Azure/AI-Landing-Zones`; record their exact paths in `specs/009-optional-ai-gateway/research.md`.
- [X] T003 [P] Verify native Gateway chat, embedding, caller identity, and regional support against the pinned Orchestrator/MCP component contracts and current first-party documentation; record blockers in `specs/009-optional-ai-gateway/research.md`.

## Phase 2: Foundational contracts

- [X] T004 Define `GatewaySelection.aiGatewayEnabled`, `.ownershipMode`, `.endpoint`, `.resourceId`, `.legacyType`, and `.cleanupOwnership`, including default, allowed values, validation, `agent-lz` publication, Gateway-only disable cleanup, and retained RBAC assignments in `specs/009-optional-ai-gateway/contracts/gateway-contract.md` and `specs/009-optional-ai-gateway/data-model.md`.
- [X] T005 Add Bicep and Terraform contract tests for default-off direct routing, enabled selection, invalid configuration, legacy-key rejection, Gateway-only false-triggered cleanup, and retained role-assignment state in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [X] T006 Prove `GatewaySelection.backendSubnet` causes no subnet creation, redelegation, or alteration in the native Gateway contract and provider tests in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [X] T007 Verify Gateway caller identity, token audience, required chat/embedding API support, and the role definitions, principals, and scopes created in `new` mode for the pinned component versions; prove both providers can retain role-assignment state when the Gateway is disabled, verify Azure behavior for Gateway-scoped assignments, and document orphaned-assignment recovery in `specs/009-optional-ai-gateway/research.md`.

## Phase 3: User Story 1 - Preserve direct model routing by default (P1)

**Goal**: Preserve all existing direct model behavior when Gateway routing is absent or false.

**Independent Test**: `AI_GATEWAY_ENABLED` omitted/false produces direct model requests and no Gateway creation or calls.

- [X] T008 [P] [US1] Add provider regressions for the false default and absence of Gateway resources in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [X] T009 [P] [US1] Add configuration regressions for `GatewaySelection.aiGatewayEnabled` default false, actionable failure on `GatewaySelection.legacyType` (`AI_GATEWAY_TYPE`), and independence of the existing local model-deployment setting in `tests/test_deployment_inputs.py` and `tests/test_deployment_modes.py`.
- [X] T010 [US1] Implement equivalent `GatewaySelection.aiGatewayEnabled` default-off settings and outputs in `main.parameters.json`, `infra/bicep/main.bicep`, and `infra/terraform/variables.tf`.
- [X] T011 [US1] Publish the typed runtime setting through `config/deployment/ai_gateway.py` using App Configuration label `agent-lz`, preserving direct model configuration when disabled and respecting `GatewaySelection.runtimeConfigurationMode`.

## Phase 4: User Story 2 - Use the native Gateway (P1)

**Goal**: Support new workload-owned and existing administrator-owned native Gateways without any APIM mode.

**Independent Test**: New mode creates only the native Gateway; existing mode validates the supplied Gateway without mutation.

- [X] T012 [P] [US2] Add Bicep contract tests for `GatewaySelection.ownershipMode`, `.endpoint`, `.resourceId`, identity, outputs, a Gateway-only deployment stack that detaches resource groups, least-privilege role assignment creation outside the stack, and no role-assignment deletion on disable in `infra/tests/contracts/Test-AiGatewayContract.ps1`.
- [X] T013 [P] [US2] Add Terraform tests for `GatewaySelection.ownershipMode`, `.endpoint`, `.resourceId`, validation, role assignment creation/retention, and a false plan that destroys only the state-owned Gateway while retaining role-assignment state and leaving administrator-owned resources unchanged in `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [X] T014 [US2] Implement the dedicated `Microsoft.ApiManagement/aigateways` resource and verified outputs in a Gateway-only Bicep deployment stack; create required least-privilege caller/backend role assignments outside the deletion stack. Use resource deletion with resource-group detachment, and never ARM complete mode or `Microsoft.ApiManagement/service`.
- [X] T015 [US2] Implement equivalent Terraform Gateway ownership, outputs, least-privilege caller/backend assignments, and state-scoped false-triggered Gateway cleanup while retaining role-assignment resources on disable in `infra/terraform/main.tf`; preserve `infra/terraform/.terraform.lock.hcl` and explicit module pins.
- [X] T016 [US2] Ensure `AI_GATEWAY_ENABLED=false` is published and applied to runtime consumers before deleting the Gateway; retain role assignments and test partial failure/retry. If hooks change, update PowerShell and shell implementations together in `azure.yaml` and the relevant `scripts/*Provision*` files.
- [X] T017 [US2] Implement Gateway backend registration, safe identity, and actionable capability errors in `config/deployment/ai_gateway.py`.

## Phase 5: User Story 3 - Keep distinct retrieval and tool flows separate (P1)

**Goal**: Route supported model inference while preserving Foundry IQ Search-to-model and MCP/Toolbox tool behavior.

**Independent Test**: Only the agreed Orchestrator and MCP NL2SQL model calls change when the setting is true; Foundry IQ and tool flows do not.

- [X] T018 [P] [US3] Add Orchestrator tests for direct mode, Gateway model routing, token refresh, and no direct fallback in `Azure/agent-app-orchestrator/tests/test_native_runtime.py`.
- [X] T019 [P] [US3] Add MCP NL2SQL chat/embedding route tests and capability failure behavior in `Azure/agent-app-mcp/tests/test_models_runtime.py`. (Azure/agent-app-mcp#129)
- [X] T020 [US3] Implement the typed Gateway model route in `Azure/agent-app-orchestrator/src/native/config.py` and `Azure/agent-app-orchestrator/src/native/agent.py` without changing `src/native/knowledge.py` Foundry IQ routing or `src/native/tools.py` Toolbox transport.
- [X] T021 [US3] Implement the MCP NL2SQL model route in `Azure/agent-app-mcp/src/tools/nl2sql/config.py` and `Azure/agent-app-mcp/src/tools/nl2sql/models.py`; block any required unsupported model operation without direct fallback.
- [X] T022 [US3] Add regressions proving Foundry IQ Search-to-model and MCP/Toolbox tool discovery/invocation remain unchanged in `Azure/agent-app-orchestrator/tests/test_native_runtime.py` and `Azure/agent-app-mcp/tests/test_models_runtime.py`.

## Phase 6: User Story 5 - Know the verified network boundary (P1)

**Goal**: Validate documented backend subnet prerequisites and provide documented Gateway private ingress under network isolation, gated by the preview feature.

**Independent Test**: A supplied compatible backend subnet is validated without mutation; a private new Gateway owns only its endpoint and DNS, and fails closed without the approved feature.

- [X] T023 [P] [US5] Add provider tests for `GatewaySelection.backendSubnet`, `Microsoft.App/environments` delegation, same-region validation, and no subnet mutation in `infra/tests/contracts/Test-AiGatewayContract.ps1` and `infra/terraform/tests/ai_gateway.tftest.hcl`.
- [X] T024 [US5] Keep private ingress and private end-to-end tests blocked in `specs/009-optional-ai-gateway/quickstart.md` until official Gateway-specific endpoint/DNS prerequisites are available. (Superseded by T032-T034 after the 2026-12-22 amendment.)
- [X] T032 [US5] Implement private ingress for `new` mode under network isolation in `infra/bicep/modules/ai-gateway/gateway.bicep`, `config/deployment/ai_gateway_lifecycle.py` and `infra/terraform/main.ai_gateway.tf`: public access disabled, Gateway-owned endpoint and DNS, policy-managed DNS variant, required backend subnet, and the `AllowPrivateEndpoints` feature gate.
- [X] T033 [P] [US5] Add provider and lifecycle tests for the private shape, policy-managed DNS, feature gate, missing subnet and stack ownership of private ingress in `infra/terraform/tests/ai_gateway.tftest.hcl`, `infra/tests/contracts/Test-AiGatewayContract.ps1`, `tests/test_ai_gateway.py` and `tests/test_ai_gateway_lifecycle.py`.
- [X] T035 [US5] Accept an existing Gateway private DNS zone through the environment-only `EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID` in `config/deployment/ai_gateway.py`, `config/deployment/ai_gateway_lifecycle.py`, `config/deployment/terraform_inputs.py`, `infra/bicep/modules/ai-gateway/gateway.bicep` and `infra/terraform/main.ai_gateway.tf`, with resolver, lifecycle, input and Terraform tests.
- [ ] T034 [US5] Validate private ingress live per quickstart step 7 once `Microsoft.Network/AllowPrivateEndpoints` is approved on the validation subscription. (Deferred by maintainer on 2026-12-22. Deliver the private ingress implementation with its Azure feature gate intact; live validation is a separate follow-up.)

## Phase 7: User Story 4 - Govern usage and investigate calls (P2)

**Goal**: Expose only verified model limits and telemetry without implying unsupported enforcement.

**Independent Test**: Supported controls have observable enforcement; unsupported controls fail; call/outcome data excludes sensitive content by default.

- [X] T025 [P] [US4] Add focused tests for supported/unsupported model limits and available telemetry fields in `tests/test_ai_gateway_policy.py`.
- [X] T026 [US4] Implement verified Gateway model controls and monitoring publication in `infra/bicep/main.bicep`, `infra/terraform/main.tf`, and `config/deployment/ai_gateway.py`. (Request and token limits shipped earlier; telemetry is implemented in `infra/bicep/modules/ai-gateway/gateway.bicep`, `infra/terraform/main.ai_gateway.tf` and `config/deployment/ai_gateway_lifecycle.py`, because `main.bicep` no longer declares the Gateway.)

## Phase 8: Polish and cross-cutting completion

- [X] T027 Update the affected documentation pages enumerated in `specs/009-optional-ai-gateway/research.md` under `Azure/AI-Landing-Zones/docs/`, document retained/stale role assignments and operator cleanup, register new pages in `Azure/AI-Landing-Zones/mkdocs.yml`, and retain the engineering workflow diagram. (Draft Azure/AI-Landing-Zones#199 passed [documentation CI](https://github.com/Azure/AI-Landing-Zones/actions/runs/51155003751) at `edbf926`; no new page was needed. Merge with the release.)
- [X] T028 Run the established offline contract, Terraform, Python, and affected component checks documented in `specs/009-optional-ai-gateway/quickstart.md`; include PowerShell/shell parity if lifecycle hooks change. ([Umbrella quality gate](https://github.com/Azure/agent-landing-zone/actions/runs/51155079297) passed at `009117f`: Bicep build, lint and offline contracts, plus Terraform and deployment/hook jobs on Windows and Linux. Focused Gateway checks passed: 228 Python tests, 20 Terraform scenarios and 34 Bicep assertions. Both component candidates passed their own CI. This does not close T030 or T034.)
- [X] T029 Verify both-provider compatibility, upgrade, Gateway-only false-triggered cleanup, retained role-assignment state, mode changes, rollback, and partial-cleanup recovery in `specs/009-optional-ai-gateway/quickstart.md`.
- [ ] T030 Record exact compatible component commits/tags and acceptance evidence in `specs/009-optional-ai-gateway/research.md`; update compatible pins in `manifest.json` only after acceptance evidence is complete, and do not publish or deploy. (Released pins MCP `v2.1.0` and Orchestrator `v7.4.2` (security update over the Gateway-capable `v7.4.0`) are recorded and pinned. Integrated live acceptance is blocked in the validation subscription by a management-group Key Vault and Storage network policy and by the pending private endpoint feature. See research.md. Provider defects found during the attempt are fixed in #1099.)
- [X] T031 Obtain explicit authorization before any live Azure validation; record private ingress as blocked in `specs/009-optional-ai-gateway/quickstart.md` until its authoritative evidence gate is resolved.

## Dependencies and execution order

- T001-T003 establish current versions, owners, documentation, and capability
  evidence.
- T004-T007 are blocking contract, identity, and provider-retention gates. T005, T012, and T013
  must prove the Gateway-only cleanup boundary and assignment retention after T007 and before provider
  implementation; no provider resource implementation starts before T007 is
  complete. T008-T011 establish the
  unchanged default before any enabled route is implemented.
- T016 depends on the false-setting publication and both provider ownership
  paths; it must apply direct routing before cleanup and precede lifecycle
  completion tests.
- US2 creates or validates the Gateway. US3 consumes the shared contract;
  chat and embedding operations are independently gated. Foundry IQ and
  MCP/Toolbox remain regression-tested unchanged flows.
- US5 does not create or alter subnets. Private ingress is delivered behind
  the documented Azure subscription feature gate. T034 remains open for
  live evidence and does not block the rest of the implementation.
- T027-T031 depend on the applicable implementation and offline checks.
  Live validation remains a separate authorization gate.

## Parallel examples

- T008 and T009 can prepare separate provider and configuration regressions.
- T012 and T013 can prepare Bicep and Terraform contract tests on distinct
  files after T007 verifies role-assignment creation and retention behavior.
- T018 and T019 can prepare Orchestrator and MCP model tests after T007.

## Implementation strategy

Start with default-off behavior and typed cross-repository contract. Do not
implement provider changes until T007 verifies role-assignment creation and
retention semantics. Implement the native Gateway new/existing paths with both
providers together. For false in `new` mode, activate direct routing first,
then delete only the Gateway; do not explicitly delete its role assignments.
The Bicep deletion stack must contain only the Gateway; provision role
assignments outside that stack. Terraform must retain role-assignment state
when deleting the Gateway. Existing mode remains read-only. Then
coordinate Orchestrator and MCP NL2SQL model inference. Reject unsupported
model operations and fail closed when private ingress prerequisites are
missing. Complete offline evidence and documentation before separately
authorized live validation.
