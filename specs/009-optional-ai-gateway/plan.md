# Implementation Plan: Native Azure AI Gateway model routing

**Branch**: `placerda-native-ai-gateway-scope` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Amendment**: `feature/hosted-native-ai-gateway` | **Target**: Agent LZ `v7.7.1`

**Input**: Azure/agent-landing-zone#1023, [ADR-0046](../../docs/adr/ADR-0046-optional-ai-gateway.md), and proposed [ADR-0050](../../docs/adr/ADR-0050-ai-gateway-owned-resource-cleanup.md)

## Summary

Add one opt-in, default-off native Azure AI Gateway model-routing contract.
Preserve `new` and `existing` ownership modes. Route supported Orchestrator and
MCP NL2SQL model inference through the Gateway; keep Foundry IQ Search-to-model
direct and MCP/Toolbox tool transport unchanged. When disabled, restore direct
routing before removing only the Agent LZ-owned Gateway in `new` mode. Agent
LZ creates required caller/backend role assignments when enabling the Gateway
but does not explicitly delete them on disable; stale assignments may require
operator cleanup. Preserve Foundry accounts and
deployments, resource groups, networks, subnets, unrelated private endpoints
and role assignments, and administrator-owned Gateways. APIM remains outside Agent
LZ and belongs to the separate AI Gateway Landing Zone. Under network
isolation (2026-12-22 amendment), `new` mode creates a private Gateway with a
Gateway-owned private endpoint and DNS, gated by the approved
`Microsoft.Network/AllowPrivateEndpoints` preview feature. Private Hosted
reachability to that endpoint is unverified and is rejected before route
publication until authoritative support and minimum authorized evidence exist;
public Hosted and private Container Apps are unaffected.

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

**Storage**: Existing configuration, metadata, and monitoring resources. A
resource-group-scoped Bicep deployment stack tracks only the workload-owned
Gateway. Role assignments are managed separately and retained when routing
is disabled; no new data store is selected.

**Testing**: Bicep compiled contracts, Terraform native tests and interface
checks, Python unit/integration tests with mocked Azure boundaries,
PowerShell/shell hook parity, component contract tests, and separately
authorized live Azure acceptance.

**Target Platform**: Azure. Gateway region and backend subnet requirements
must be checked against current Microsoft documentation. Private Gateway
ingress follows the AI Gateway "Configure inbound access" documentation and
requires the approved private-endpoint preview feature.

**Project Type**: Cross-repository infrastructure, runtime configuration,
identity, and deployment lifecycle.

**Performance Goals**: Do not invent traffic, latency, or cost targets.
Enforce only explicitly configured supported limits; report throttling and
failures without silent bypass.

**Constraints**: `AI_GATEWAY_ENABLED` defaults to false and preserves direct
model routing. Reject supplied `AI_GATEWAY_TYPE`; do not map APIM to the
native Gateway. Both new and existing Gateway ownership modes remain
available. No direct fallback for enabled model calls. Foundry IQ
Search-to-model and MCP/Toolbox tool transport remain unchanged. Only the
foundation may allocate dedicated egress on demand. Never adopt or modify
external or legacy subnets. Disabling restores direct routing before
false-triggered cleanup of only the workload-owned Gateway in `new` mode.
Agent LZ creates verified least-privilege caller/backend role assignments on
enable but does not explicitly delete them on disable; provider behavior and
stale-assignment recovery must be verified. Existing/admin-owned resources remain
untouched. Ownership must be proven by Terraform state or the dedicated
Bicep deployment stack. Never use ARM complete mode or broad resource-group
cleanup. Do not deploy or run live validation without explicit authorization.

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
| V. Evidence | Require focused offline, security, lifecycle, ownership-boundary, and exact-component evidence. Live Azure/private validation is separate, explicitly authorized, and cannot be replaced by mocks. |
| VI. Provider parity | Implement Bicep and Terraform together; compare defaults, resources, identity, network, outputs, App Configuration, and false-triggered cleanup. |
| Documentation | Update affected central AI Landing Zones pages with shipped behavior; preserve the engineering workflow diagram. |
| Architecture | The ADR-0027, ADR-0046 and ADR-0050 amendments cover allocation, Hosted authorization and cleanup. Review and merge before implementation. |

No principle is waived. Native Gateway API/embedding support, caller identity,
deployed private ingress, and provider-safe owned-resource cleanup remain evidence gates.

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
docs/adr/ADR-0027-architecture-subnet-layout.md
docs/adr/ADR-0046-optional-ai-gateway.md
docs/adr/ADR-0050-ai-gateway-owned-resource-cleanup.md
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
   authentication, role-assignment principals/scopes, and network evidence.
   Verify that both providers can retain assignments when deleting the
   Gateway. Stop if a required capability or ownership boundary cannot be
   supported safely.
2. Define one typed Boolean contract (`AI_GATEWAY_ENABLED`, default false),
   ownership mode and non-secret endpoint/resource identifiers. Define
   explicit rejection for legacy `AI_GATEWAY_TYPE`. Confirm an absent or false
   value preserves every current direct model route.
3. Implement Bicep and Terraform together for the new/existing ownership modes,
   least-privilege identity, outputs, and lifecycle. Use a dedicated Bicep
   deployment stack containing only the new Gateway; manage required role
   assignments separately and retain them on disable. Publish direct routing
   first, then delete only the stack/state-owned Gateway. Existing mode remains
   read-only. Never use ARM complete mode or broad cleanup. Do not provision
   APIM. Resolve the outbound allocation separately from Gateway ownership.
4. Coordinate Orchestrator model routing and MCP NL2SQL model inference.
   Preserve Foundry IQ Search-to-model, MCP/Toolbox tool transport, user
   authorization, and no-direct-fallback behavior. Keep any unsupported
   embedding operation blocked. Split Orchestrator regression tests from its
   runtime change. Reject private Hosted routing until the network path is
   verified; this does not block public Hosted or private Container Apps.
5. Add focused offline provider, configuration, and component regressions.
   Verify controls and telemetry only where the native Gateway documents real
   support. Map acceptance criteria to evidence and explicit blockers.
6. Update central operator documentation in the same coordinated delivery.
   Correct the reference architecture and Gateway runbook diagrams to show
   both private endpoints, Gateway egress through `ai-gateway-subnet`, and no
   APIM reservation on the native path. Preserve the engineering workflow
   diagram.
7. Request explicit authorization before live Azure validation. Do not report
   private ingress or deployed parity as validated until authoritative network
   prerequisites and live evidence exist.
   To lift the Hosted/private blocker, require Microsoft documentation of the
   supported network path and one explicitly authorized smoke test showing
   private DNS resolution and successful authenticated inference from a
   Hosted publication through the private Gateway endpoint. Record sanitized
   results in `research.md`; this does not require full ALZ provisioning.

### Hosted and private egress amendment

1. Before changing the route, validate the effective inputs for both providers
   in `_resolve_application_overrides`. Reuse Hosted prerequisites without
   requiring a future digest or principal. Check distinct publication names,
   effective `agent-lz` Search settings after merge, aliases, `appConfig`,
   network association, DNS and the [outbound selection](contracts/gateway-contract.md).
   Reject Hosted with a private Gateway before route publication until
   Microsoft documents the supported network path and an explicitly authorized
   smoke test records private DNS resolution and successful authenticated
   inference. Do not infer the incompatible Search option from deployed Search
   resources.
2. Recover the [network binding](data-model.md) before composition and record
   allocation intent before applying infrastructure. Reuse the existing subnet
   controls; do not add a root Bicep parameter beyond the template limit.
   Preserve retained and legacy allocations independently of route selection.
   Validate supplied IDs read-only before apply, but do not look up a
   not-yet-created managed subnet. Align regional and subnet preflight, NSG,
   address validation, both VNet ownership paths and both hook languages.
3. Bicep creates the subnet in the foundation. Resolve and verify its ID from
   the effective VNet output and configured name before passing `backendSubnetId`
   to both Gateway stack passes. Terraform uses a plan-known selection for
   resource counts and the network module's real subnet ID for `backend.subnet.id`,
   not a guessed ID or a dependency from the network back to the Gateway.
   Keep the allocation in the Bicep VNet collection and Terraform module keys
   across disable. Preserve the provider lock, pins and backend bindings.
4. Extend `hosted_access` with the scoped caller role. Reconcile existing
   publications after Gateway creation, including the Terraform return path,
   before publishing the route. Allow an empty Container Apps caller list for Hosted.
   Grant newly discovered identities per publication during `deploy_hosted`.
   On activation, ensure warm callers reload or fail closed before serving.
   On disable, resume any [pending drain](data-model.md) before provider cleanup.
5. In `Azure/agent-app-orchestrator` add runtime regressions, then remove only
   the host restriction; retain the Search restriction and existing client
   selection. No MCP code change.
   Validate the exact compatible Orchestrator release before updating the
   component pin, application definition and pin fixture together. Stage the
   changelog under Unreleased. Drain and confirm direct routing before reverting
   the pin. Do not roll back network templates over allocated subnets.
6. Coordinate `Azure/AI-Landing-Zones` pages `native-ai-gateway.md`,
   `hosted-agents.md`, `configuration.md` and affected subnet references.
   Distinguish external models from native routing. Update Standalone and
   Platform Hub draw.io pages, PNGs, runbook SVG and README references:
   Container Apps and optional MCP reach the Gateway PE where configured; do
   not depict Hosted reaching a private Gateway while that path is blocked.
   The native Gateway in the application RG reaches the Foundry PE via
   `ai-gateway-subnet`. Both PEs share `pe-subnet` by default. No APIM icon or
   reservation on this path. Leave the separate APIM landing zone intact. Use
   `Release: Azure/agent-landing-zone@v7.7.1` in the documentation PR for the
   planned release; the Orchestrator version is independent.
   Correct the reference architecture and `native-ai-gateway.svg`; verify
   diagram exports match the network contract and mark the Hosted/private
   reachability blocker.

## Complexity Tracking

This feature crosses both infrastructure providers and two runtime consumers.
The complexity is required by the existing repository boundaries; it does not
justify deferring provider parity or weakening identity requirements. Private
ingress reuses the PE subnet. Outbound capacity remains allocated after
first use to avoid destructive changes when switching routes. The
Bicep stack and Terraform state must prove Gateway ownership and limit
false-triggered deletion to the Gateway. Required role assignments are created
with least privilege and retained when disabled; verify state handling and
manual cleanup guidance in both providers.
