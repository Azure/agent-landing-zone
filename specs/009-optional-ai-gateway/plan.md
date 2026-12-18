# Implementation Plan: Native Azure AI Gateway model routing

**Branch**: `placerda-native-ai-gateway-scope` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Azure/agent-landing-zone#1023 and [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md)

## Summary

Add one opt-in, default-off native Azure AI Gateway model-routing contract.
Preserve `new` and `existing` ownership modes. Route supported Orchestrator and
MCP NL2SQL model inference through the Gateway; keep Foundry IQ Search-to-model
direct and MCP/Toolbox tool transport unchanged. APIM remains outside Agent LZ
and belongs to the separate AI Gateway Landing Zone. Private ingress remains
blocked pending authoritative Gateway-specific networking and DNS evidence.

This feature is gated on review and merge of its specification-only PR.

## Technical Context

**Language/Version**: Bicep, Terraform with the committed provider lock and
module pins, Python, and paired PowerShell/shell azd hooks. Use repository CI
tool versions; do not add toolchain pins in the specification.

**Primary Dependencies**: Dedicated Azure AI Gateway
(`Microsoft.ApiManagement/aigateways`), Microsoft Foundry model backends,
Entra ID, managed identity, App Configuration, workload monitoring, and the
Orchestrator and MCP components pinned by `manifest.json`. API support for the
required NL2SQL embedding operation and runtime token audiences must be
verified before claiming those paths supported.

**Storage**: Existing configuration, metadata, and monitoring resources. No
new state store is selected.

**Testing**: Bicep compiled contracts, Terraform native tests and interface
checks, Python unit/integration tests with mocked Azure boundaries,
PowerShell/shell hook parity, component contract tests, and separately
authorized live Azure acceptance.

**Target Platform**: Azure. Gateway region and backend subnet requirements
must be checked against current Microsoft documentation. Private Gateway
ingress is blocked pending authoritative service-specific evidence.

**Project Type**: Cross-repository infrastructure, runtime configuration,
identity, and deployment lifecycle.

**Performance Goals**: Do not invent traffic, latency, or cost targets.
Enforce only explicitly configured supported limits; report throttling and
failures without silent bypass.

**Constraints**: `AI_GATEWAY_ENABLED` defaults to false and preserves direct
model routing. Reject supplied `AI_GATEWAY_TYPE`; do not map APIM to the
native Gateway. Both new and existing Gateway ownership modes remain
available. No direct fallback for enabled model calls. Foundry IQ
Search-to-model and MCP/Toolbox tool transport remain unchanged. Do not create,
redelegate, or alter subnets. Keep Gateway-created resources on disablement;
cleanup is explicit. Do not deploy or run live validation without explicit
authorization.

**Scale/Scope**: One native Gateway model-routing setting per workload. One
selected ownership mode while enabled. No Agent LZ APIM deployment or APIM
configuration.

## Constitution Check

| Principle | Design gate |
|---|---|
| I. Repository boundaries | Agent LZ owns foundation/configuration; Orchestrator and MCP own runtime model calls. No component code is copied into Agent LZ. |
| II. Compatible contracts | Define typed `AI_GATEWAY_ENABLED=false`, publish under `agent-lz`, and coordinate every consumer. Reject the unshipped provider enum rather than aliasing it. |
| III. Identity and confidentiality | Verify caller token audience and backend identity separately; prefer managed identity; never expose backend credentials. Keep MCP/Toolbox authorization unchanged. |
| IV. Observable failures | Invalid, inaccessible, unsupported, or unverified enabled model paths fail actionably and never silently use direct endpoints. |
| V. Evidence | Require focused offline, security, lifecycle, and exact-component evidence. Live Azure/private validation is separate, explicitly authorized, and cannot be replaced by mocks. |
| VI. Provider parity | Implement Bicep and Terraform together; compare defaults, resources, identity, network, outputs, App Configuration, and lifecycle. |
| Documentation | Update affected central AI Landing Zones pages with shipped behavior; preserve the engineering workflow diagram. |
| Architecture | ADR-0046 must record the native-only boundary and evidence-based network blocker before implementation. |

No principle is waived. Native Gateway API/embedding support, caller identity,
private ingress, and provider-safe resource retention remain evidence gates.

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
Agent LZ: main.parameters.json, infra/bicep/, infra/terraform/,
          config/deployment/, scripts/, tests/
Azure/agent-app-orchestrator: src/native/, tests/
Azure/agent-app-mcp: src/tools/nl2sql/, tests/
Azure/AI-Landing-Zones: affected central documentation source and diagram
```

This file is a design artifact, not permission to edit implementation paths.

## Implementation Approach

1. Reconcile the merged spec-only baseline with the clarified scope, verify the
   exact current component pins, and document Gateway API, chat/embedding,
   authentication, and network evidence. Stop for a maintainer decision if a
   required capability cannot be supported safely.
2. Define one typed Boolean contract (`AI_GATEWAY_ENABLED`, default false),
   ownership mode and non-secret endpoint/resource identifiers. Define
   explicit rejection for legacy `AI_GATEWAY_TYPE`. Confirm an absent or false
   value preserves every current direct model route.
3. Implement Bicep and Terraform together for the new/existing ownership modes,
   least-privilege identity, outputs, and lifecycle. Do not provision APIM or
   alter any subnet. Only accept an already compatible backend subnet when
   private backend connectivity is required.
4. Coordinate Orchestrator model routing and MCP NL2SQL model inference.
   Preserve Foundry IQ Search-to-model, MCP/Toolbox tool transport, user
   authorization, and no-direct-fallback behavior. Keep any unsupported
   embedding operation blocked.
5. Add focused offline provider, configuration, and component regressions.
   Verify controls and telemetry only where the native Gateway documents real
   support. Map acceptance criteria to evidence and explicit blockers.
6. Update central operator documentation in the same coordinated delivery.
   Preserve the engineering workflow diagram and update depicted steps only
   when the supported workflow changes.
7. Request explicit authorization before live Azure validation. Do not report
   private ingress or deployed parity as validated until authoritative network
   prerequisites and live evidence exist.

## Complexity Tracking

This feature crosses both infrastructure providers and two runtime consumers.
The complexity is required by the existing repository boundaries; it does not
justify deferring provider parity or weakening identity requirements. No
private-ingress design or subnet allocation is approved by this plan.
