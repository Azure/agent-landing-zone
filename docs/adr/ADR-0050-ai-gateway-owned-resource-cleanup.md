# ADR-0050: Remove Agent LZ-owned AI Gateway resources on disable

**Status:** Proposed<br>
**Date:** 2026-12-20<br>
**Owners:** Agent Landing Zone maintainers<br>
**Related issue:** [#1023](https://github.com/Azure/agent-landing-zone/issues/1023)<br>
**Supersedes:** The Gateway-retention lifecycle portion of [ADR-0046](ADR-0046-optional-ai-gateway.md), if accepted

## Context

The native Azure AI Gateway integration is optional and defaults off. The
operator clarified that setting `AI_GATEWAY_ENABLED=false` must restore direct
model routing and remove only the Agent LZ-owned Gateway in `new` mode. Agent
LZ creates required caller/backend role assignments when enabling `new` mode
but does not explicitly delete them on disable; stale assignments may require
manual cleanup.
Administrator-owned Gateways and their access, Foundry accounts and
deployments, resource groups, networks, subnets, unrelated private endpoints, and
unrelated role assignments must remain unchanged. `existing` mode is
read-only and never deletes the administrator's Gateway.

The current Agent LZ Bicep root template deploys at resource-group scope.
Azure Resource Manager incremental deployments leave omitted resources
unchanged. Complete mode can delete resources outside a feature's boundary and
Microsoft recommends deployment stacks for template-driven deletion.
Terraform can destroy resources whose counted instances are removed, but only
when the resource addresses are owned by the current state. Provider parity
therefore requires distinct mechanisms with the same observable cleanup
boundary.

Affected work includes Agent LZ Bicep, Terraform, deployment/configuration
hooks, both runtime consumers, and central operator documentation. This ADR
changes the proposed resource lifecycle contract. The spec-driven issue
requires a reviewed and merged spec-only PR before implementation; this ADR
does not authorize implementation, Azure changes, live validation, or PR
publication.

Prioritized characteristics and measures:

| Characteristic | Fitness measure |
|---|---|
| Safe ownership | Delete only the Gateway proven to be Agent LZ-owned; never broaden cleanup to role assignments or unrelated resources |
| Routing continuity | Apply direct routing before deleting a new-mode Gateway; existing mode never changes the admin Gateway |
| Provider parity | Bicep stack and Terraform state produce the same owned-resource deletion and preserve all unrelated resources |
| Network integrity | Disablement preserves subnets, VNets, unrelated private endpoints and resource groups |
| Recovery | Partial cleanup is surfaced and retryable without broadening the deletion scope |

## Alternatives considered

### Option A: Retain the Gateway when routing is disabled

- Benefits: Avoids resource deletion during ordinary disablement and permits
  later re-enablement without Gateway recreation.
- Costs and risks: Leaves workload-owned resources and their cost in place;
  Bicep incremental deployments retain omitted resources, while Terraform
  needs an explicit retention mechanism to prevent `count`-based destruction.
- Security and identity: Retains the Gateway identity and its backend role
  assignment after routing is disabled.
- Operational consequences: Requires a separate cleanup path and introduces
  another lifecycle operation for operators to learn and authorize.
- Component compatibility: Runtime consumers can switch back to direct
  routing, but infrastructure state remains provisioned.
- Reversibility: Re-enablement is straightforward; cleanup remains separate.

### Option B: False-triggered, ownership-scoped cleanup

- Benefits: One setting disables routing and removes the workload-owned
  Gateway; no cleanup toggle or broad deletion is needed.
- Costs and risks: Re-enablement provisions a new Gateway; ordering and
  ownership evidence must be tested in both providers.
- Security and identity: Existing/admin-owned Gateways remain read-only.
  Gateway cleanup requires proof from the Bicep deployment stack or Terraform
  state, not names or tags alone. Required role assignments are created on
  enable and retained on disable; stale entries are an accepted operational
  risk requiring operator cleanup.
- Operational consequences: Direct routing must be active before teardown.
  Bicep needs a dedicated Gateway-only deployment stack with resource deletion
  enabled and resource-group deletion detached; Terraform destroys only the
  state-owned Gateway and retains role-assignment state.
- Component compatibility: Runtime consumers must apply the false setting
  before infrastructure cleanup; unsupported enabled operations still fail
  closed without direct fallback.
- Reversibility: Setting true again creates a fresh Gateway and required
  assignments; rollback does not restore deleted Gateway configuration and
  prior assignments may remain stale.

### Option C: Use ARM complete mode or broad resource-group cleanup

- Benefits: A broad deployment can remove resources absent from its template.
- Costs and risks: Can delete Foundry, networking, or other resources outside
  this feature. Microsoft recommends deployment stacks instead of complete
  mode for template-driven deletion.
- Security and identity: Grants or exercises deletion scope beyond the
  Gateway boundary.
- Operational consequences: Requires broad what-if review and risks unrelated
  workload outages.
- Component compatibility: Couples Gateway lifecycle to unrelated foundation
  resources.
- Reversibility: Recovery may require recreating unrelated infrastructure.

### Do not change

- Benefits: Preserves the existing accepted retention decision and avoids
  lifecycle changes.
- Costs and risks: Conflicts with the clarified operator requirement and
  retains Gateway cost and access after disablement.

## Decision

**Adopt Option B, subject to review and merge of the spec-only PR.** In
`new` mode, disabling routing first applies the direct model configuration,
then removes only the Agent LZ-owned native Gateway. Agent LZ creates the
verified least-privilege caller-side `AI Gateway Models User` and backend-side
`Foundry User` assignments when enabling `new` mode, but does not explicitly
delete either assignment on disable. A Foundry-account assignment may remain
orphaned after the Gateway identity is deleted; the behavior for an assignment
scoped to the Gateway itself must be verified and documented. Operators are
responsible for manual cleanup of stale assignments.

The Bicep implementation uses a separate resource-group deployment stack
whose managed template contains only that Gateway. Required role assignments
are managed outside the deletion stack. Its unmanage action deletes the
Gateway and detaches resource groups. The root deployment must not use ARM
complete mode, and the stack must not contain Foundry, resource-group,
shared networking, subnet, unrelated private-endpoint, or role-assignment resources.

Terraform manages the Gateway and required role assignments as separate
state-owned resources. Disabling destroys only the Gateway and retains the
role-assignment resources in state. Existing mode does not create Agent
LZ-owned Gateway resources; disabling it changes runtime routing only and
leaves the administrator-owned Gateway and access unchanged. Do not adopt an
existing Gateway into the new-mode stack/state or infer ownership from a
matching name or tag.

If the runtime setting cannot be applied before cleanup, required assignments
cannot be created at verified least-privilege scopes, a provider cannot retain
assignment state on disable, the deployment stack is out of sync, or the
Terraform Gateway ownership record is missing, stop and surface the blocker.
Do not broaden scope or silently claim disablement completed.

### Proposed amendment 2026-12-27: Hosted drain and network retention

The removal set includes the Gateway-owned endpoint and DNS resources from
[ADR-0046](ADR-0046-optional-ai-gateway.md), not the Foundry endpoint, hub
zone, shared VNet, outbound subnet or NSG. This distinction supersedes the
blanket endpoint exclusion above. The [network foundation](ADR-0027-architecture-subnet-layout.md)
retains managed allocations even when the Gateway is removed.

Identify callers of the previously published route, not just the target
host and mode. Record a pending transition before changing configuration.
On disable, verify the direct settings, refresh Container Apps replicas and
stop old Hosted compute across **all** publications and users, without
deleting sessions. Confirm completion within the bounded drain window.
Stopping compute can interrupt in-flight turns. Do not promise resumption.

Publishing a version or changing configuration alone does not prove old
compute has stopped. Manual-only confirmation would burden every operator.
Prefer automatic drain; allow explicit confirmation of independently
verified direct routing for the current transition only. Never infer
completion from a user-filtered list, a successful MCP restart or a false
flag. Incomplete visibility, timeout or partial failure blocks the Bicep
stack deletion and Terraform apply. Resume pending work on retry. A failed
enabled route is not a request to disable it.

Test mixed callers, multi-user pagination, interrupted disable after the
configuration write, retries and unchanged network IDs. Reassess if Hosted
session visibility, stop semantics or configuration reload behavior changes.

## Consequences

### Positive

- Disabling recovers the workload-owned Gateway resource without affecting
  shared foundation or networking resources.
- The default-off and existing-Gateway behaviors remain compatible with
  direct routing and administrator ownership.
- Provider-specific deletion mechanics share a testable resource boundary.

### Negative or accepted

- Re-enabling `new` mode creates a new Gateway; prior backend registrations or
  Gateway configuration must be reconstructed from declared inputs.
- Bicep requires a dedicated deployment-stack lifecycle and paired hook
  coverage; Terraform state must retain role-assignment addresses even after
  the Gateway identity is deleted.
- Stale role assignments may remain after disable and re-enable; operators
  must identify and clean them up manually when appropriate.
- An untracked resource cannot be safely auto-cleaned. An operator must
  resolve ownership outside this feature before retrying.

## Adoption and migration

1. Review and merge the spec-only PR containing the updated `specs/009-optional-ai-gateway/`
   artifacts and this ADR. Do not implement before that gate.
2. In a separate coordinated implementation, update Bicep and Terraform
   together. Keep the Bicep deletion stack limited to the Gateway; create
   required role assignments separately. Terraform must retain role-
   assignment state when destroying the Gateway.
3. Ensure runtime configuration is false and direct model routing is active
   before cleanup. On failure, leave routing disabled, report the remaining
   owned resource, and support a safe retry.
4. Keep Foundry accounts/deployments, existing/admin-owned Gateways,
   resource groups, networks, subnets, unrelated private endpoints and role
   assignments unchanged.
5. Coordinate the Orchestrator and MCP NL2SQL contract and central
   documentation. Validate the exact pinned component combination before
   changing `manifest.json`.
6. Require explicit authorization before live Azure validation or any
   deployment. The spec-only change authorizes neither.

## Compliance verification

- Offline Bicep contract tests prove the dedicated stack contains only the
  Gateway and configures resource deletion without resource-group deletion;
  role assignments are outside the stack.
- Terraform tests prove the false plan destroys only the state-owned Gateway
  and retains role-assignment state; existing mode yields no Gateway-resource
  destroy.
- Configuration tests prove direct settings are active before cleanup and
  that failure to prove Gateway ownership is surfaced without a delete.
- Provider/lifecycle tests prove Foundry accounts/deployments, resource
  groups, networks, subnets, unrelated private endpoints and role
  assignments remain unchanged; stale Gateway-related assignments are
  identified for operator cleanup.
- Authorized live acceptance verifies deletion and partial-failure retry in
  `new` mode and no resource/access changes when disabling `existing` mode.
  Plans, mocks, and compilation alone are not deployed Azure parity evidence.

## Documentation impact

Update the central `Azure/AI-Landing-Zones` operator documentation to state
that disabling `new` mode removes only the Agent LZ-owned Gateway after
direct routing is active and leaves role-assignment cleanup to operators, while disabling
`existing` mode leaves administrator-owned resources unchanged. Document
recreation on re-enable, failure behavior, and the non-deletion of Foundry and
network resources. Preserve the engineering workflow diagram.

## Review trigger

Reassess if Microsoft changes deployment-stack deletion semantics, the
Gateway/role-assignment resource scopes, the runtime configuration refresh
contract, or the ownership boundary. Stop implementation if a provider
cannot enforce the stated deletion set without broad cleanup.
