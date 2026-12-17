# Implementation Plan: Optional AI gateway

**Branch**: `feature/ai-gateway-architecture` | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Azure/agent-landing-zone#1023 and [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md)

## Summary

Design opt-in Azure AI Gateway and APIM paths with new or administrator-owned
existing gateways. Preserve `none` as the default. Route supported model and MCP
operations through the selected gateway, protect delegated permissions, and
fail closed where the required identity, routing or verification is unavailable.
Do not treat this plan as proof that either product currently supports every path.

## Technical Context

**Language/Version**: Bicep, Terraform with the committed provider lock and
module pins, Python and paired PowerShell/shell azd hooks. Use repository CI
tool versions rather than introducing new pins in this specification.

**Primary Dependencies**: Azure AI Gateway, APIM, Foundry model and MCP
backends, Entra ID, managed identity, private networking, monitoring, App
Configuration and the orchestrator and MCP components pinned by `manifest.json`.
Specific API versions, gateway-to-MCP authentication and product feature
availability require the evidence gates in [research.md](research.md).

**Storage**: Existing configuration, metadata and monitoring resources.
No new state store is selected. Provider-safe retention of disabled
workload-created gateways is a design gate, not an assumed Terraform behavior.

**Testing**: Bicep compiled contracts, Terraform native tests and interface
checks, Python unit and integration tests with mocked Azure boundaries,
PowerShell/shell hook parity, component contract tests and separate live Azure
acceptance on both providers and gateway products.

**Target Platform**: Azure with isolated and non-isolated paths. Private
standalone networking and inbound Private Link have preview prerequisites.

**Project Type**: Cross-repository infrastructure, runtime configuration,
identity and deployment lifecycle.

**Performance Goals**: Do not invent traffic, latency or cost targets.
Enforce only explicitly configured supported limits, prove their behavior,
and report throttling and failures without silent bypass.

**Constraints**: `none` retains established behavior and creates no gateway.
No direct fallback for enabled model or required MCP routes. User-delegated
authorization must not become service-wide access. Do not expose backend
credentials to agents. An existing gateway and its network are administrator
owned. `none` after a managed gateway retains it or fails before deletion.
Do not change delegation of reused or occupied subnets.

**Scale/Scope**: One selected product and one ownership mode per workload.
The existing gateway may be shared. This does not imply a limit on backend
count or prescribe a cross-tenant topology.

## Constitution Check

| Principle | Design gate |
|---|---|
| I. Repository boundaries | Foundation in both infrastructure providers. Provisioning and runtime stay with their existing owners. No component code is copied into this repository. |
| II. Compatible contracts | Default behavior unchanged. Specify additive typed configuration and metadata with explicit label `agent-lz` and coordinated consumer rollout. |
| III. Identity and confidentiality | Verify each direction separately, preserve user delegation and source RBAC, fail closed, use protected gateway-side credentials only when required. |
| IV. Observable failures | Invalid, inaccessible, unsupported or unverifiable paths fail with actionable diagnostics and never silently use direct routes. |
| V. Evidence | Require focused offline, security, lifecycle and exact-component integration evidence. Live private acceptance is separate and cannot be replaced by mocks. |
| VI. Provider parity | Plan and validate both providers' defaults, resources, identity, network, outputs, metadata, runtime publication and full lifecycle. Any necessary difference needs explicit maintainer approval. |
| Documentation | Update affected central documentation in the coordinated implementation, not as a claim of shipped behavior in this spec. |
| Architecture | ADR-0046 is proposed. Complete evidence and maintainer review before implementation. This spec-only PR must merge before implementation starts. |

Post-design review: no principle is waived. Capability support, lifecycle
retention, delegated MCP authorization and live private validation remain
explicit blocking evidence gates. An unsupported product capability is not
silently treated as implemented or as a provider parity exception.

## Project Structure

### Specification artifacts

```text
specs/009-optional-ai-gateway/
  spec.md
  plan.md
  research.md
  data-model.md
  contracts/gateway-contract.md
  quickstart.md
  checklists/requirements.md
  tasks.md
docs/adr/ADR-0046-optional-ai-gateway.md
```

### Implementation and evidence boundaries

```text
main.parameters.json
infra/bicep/main.bicep and focused gateway/network/security modules
infra/terraform/ and infra/terraform/tests/
infra/shared/ and infra/tests/contracts/
config/deployment/ and focused gateway setup
scripts/preProvision.* and scripts/postProvision.*
tests/ and affected shared lifecycle tests
Azure/agent-app-orchestrator and Azure/agent-app-mcp
Azure/AI-Landing-Zones documentation source
```

The list identifies owners, not permission to change these paths in the
specification PR. Product registration and workload application changes must
respect the foundation/application boundary. New shared wire contracts, if
needed, require versioning and integrity updates in implementation.

## Implementation Approach

1. Establish capability and security evidence for each selected product,
   gateway direction and MCP transport. Record unsupported paths, requested
   limits and unavailable telemetry. Resolve provider-safe retention before
   creating resources. Stop for maintainer review when a required path has no
   proven compliant design.
2. Define typed provider-neutral inputs, selection semantics and metadata.
   Cover `none`, both enabled types and both ownership modes, including
   invalid combinations, conflict checks, independent local-model deployment
   selection and equivalent runtime configuration modes.
3. Implement Bicep and Terraform resource ownership, private networking and
   scoped identity in the same coordinated change. Preserve APIM Standard v2
   reservation and use a separate compatible standalone subnet. Correct
   ADR-0027 wording as part of implementation. Never mutate existing gateways.
4. Configure and verify new or existing routes and supported policies, using
   gateway-side credential references if required. Fail closed if capability
   or verification is unavailable. Publish no sensitive data in outputs.
5. Coordinate runtime changes in the pinned-component repositories. Validate
   both model and MCP paths, transport and audience behavior, user permission
   preservation and no direct fallback. Pin only the validated combination.
6. Exercise both provider contracts and PowerShell/shell hooks, then live
   non-isolated and private scenarios separately. Keep preview blockers visible.
   Update operator guidance and produce migration and rollback evidence.

## Complexity Tracking

Both infrastructure providers and multiple runtime repositories are required
by the requested product and security boundaries. Their complexity does not
justify deferring provider parity or relaxing identity and private validation.
No additional persistent state or credential-distribution mechanism has been
approved. If a safe retention implementation requires one, return to the
maintainer before adoption.
