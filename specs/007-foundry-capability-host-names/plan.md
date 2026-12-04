# Implementation Plan: Custom Foundry capability-host names

**Branch**: `feature/foundry-capability-host-names`
**Date**: 2026-12-02
**Spec**: [spec.md](spec.md)
**Status**: Proposed design for review, not authorization to implement.

## Summary

Expose two independent optional capability-host name inputs through both
foundation providers and the existing azd input adapters. Preserve current
`chagent` generation when absent. Reject invalid names, disabled-host overrides,
account-host overrides with agent-subnet injection, and attempts to rename an
existing host.

The supported public `networkInjections` contract has no host-name selector.
Official guidance describes an implicitly created, singleton account host.
Preserve that service-owned path rather than racing it or creating another
host. See [research.md](research.md) for the evidence and its limits.

Review the specification artifacts first. Do not open a PR without a request.
Repository policy requires a specification-only PR to `develop` and its merge
before a separate implementation PR.

## Technical Context

**Language/Version**: Existing Bicep, Terraform HCL and Python deployment tooling.
Use repository CI compiler versions, currently Bicep 0.42.1 and Terraform
1.13.0, without changing dependency pins.

**Primary Dependencies**: Existing AVM modules, committed Terraform provider
lock, Azure CLI and azd. Host payloads retain `2025-07-01-preview`.

**Storage**: No new application data, cloud state store or credentials.

**Testing**: Python pytest suites, compiled Bicep resource contracts,
Terraform native mocked plans and PowerShell/shell hook contracts.

**Target Platform**: Azure foundation provisioning from Windows and Linux.

**Project Type**: Infrastructure and deployment configuration, not runtime code.

**Performance Goals**: No runtime overhead. Syntax and mode validation are
offline. Creation-intent discovery is read-only and scoped to verified parents.

**Constraints**: Same-name idempotence, no host rename, no second host, no
service-owned networking changes, no weakened schema validation, no additional
root output slots, and no new provider or module versions.

**Scale/Scope**: One active account host per account and one project host per
project. Two optional inputs, not a general naming framework or migration tool.

## Constitution Check

| Principle | Before research | After design |
| --- | --- | --- |
| I. Provisioning boundaries | Foundation/configuration only | No runtime changes or Python resource creation |
| II. Explicit compatible contracts | Additive optional inputs | Shared semantics, unchanged output contracts |
| III. Identity and confidentiality | No new grants or secrets | Read-only scoped inventory, no guessed targets |
| IV. Observable failures | No ignored override | Actionable validation and inventory failures |
| V. Verifiable evidence | Acceptance matrix required | Offline and live evidence separated |
| VI. Provider parity | Both providers in scope | Same mode matrix and lifecycle protection |

No ownership, topology or networking change is proposed. No new ADR is needed
for this bounded additive design. Taking over the automatic host, adding
persistent protection resources or changing parent lifecycle behavior requires
a separate architectural review first.

## Project Structure

### Documentation (this feature)

The feature directory contains `spec.md`, `checklists/requirements.md`,
`plan.md`, `research.md`, `data-model.md`, `contracts/naming-inputs.md`,
`quickstart.md` and the subsequent `speckit-tasks` output `tasks.md`.

### Source Code (repository root)

| Boundary | Anticipated implementation files |
| --- | --- |
| Public inputs | `main.parameters.json`, `config/deployment/input_types.py` |
| Shared resolution and preflight | `config/deployment/resolution.py`, focused new `config/deployment/capability_hosts.py` |
| Hooks | `scripts/preProvision.ps1`, `scripts/preProvision.sh` |
| Bicep | `infra/bicep/main.bicep`, tracked seed contract, typed `modules/ai-foundry/foundry/main.bicep`, `modules/project/main.bicep` |
| Terraform | `infra/terraform/variables.tf`, `main.foundry.tf`, `tests/services.tftest.hcl` |
| Regressions | Root `tests/`, `infra/tests/contracts/` and affected hook tests |

**Structure Decision**: Reuse the current roots and parameter pipeline. Keep
validation focused. Do not introduce a naming engine, deploymentScript,
external state store or replacement host.

## Design and Integration Order

1. Establish the proposed [input contract](contracts/naming-inputs.md) and
   acceptance matrix. Parameter identifiers are proposals for review, not
   previously approved user choices.
2. Resolve null/empty to no override. Reject malformed nonempty values, unused
   overrides and overrides on the automatic account-host path in both native
   IaC roots and shared adaptation.
3. Thread names through Bicep's typed Foundry configuration into the existing
   project module. Select overrides only at the two host resources. Preserve
   fallback expressions, conditions, payloads and dependencies.
4. Mirror effective-name selection at the existing Terraform resources.
   Preserve addresses, connection payloads, account locks, retries and actual
   resource-ID references used by downstream grants.
5. Add creation-only checks using read-only host inventory and verified parent
   IDs. Reuse shared preflight invocation in both hook variants. Inventory
   errors, unresolved targets and in-progress state fail closed. Do not copy
   CAF algorithms or treat an unverified environment alias as a parent binding.
6. Preserve native Terraform safety, not just azd safety. Inventory
   preconditions must reject a different existing name before a replacement
   destroys the host. Use the accepted ADR-0043 resource-free plan-time
   barrier to reject unknown inventory before an applicable plan exists.
   Check every enabled managed host's effective name, including generated
   defaults, so clearing an override cannot bypass protection.
   The maintainer explicitly approved the resulting native no-override
   inventory reads. Do not propagate create-before-destroy to parents.
   Do not use silent `ignore_changes` or break teardown with `prevent_destroy`.
7. Retain native Bicep incremental ownership and singleton rejection as the
   final race boundary. Direct callers must run the documented creation-intent
   preflight. Never delete an old host to make a new name succeed, or claim
   offline parameter validation discovers live hosts.
8. Add focused behavioral tests before implementation and update central
   documentation with the eventual shipped behavior.

## Compatibility, Recovery and Delivery

The approved implementation resolution is recorded in ADR-0043. It replaces
the provisional propagated-lifecycle policy with a pure plan-time barrier,
without new managed resources or a separate state store. Native Terraform
checks generated names too. The shared Python no-override fast path and native
Bicep incremental behavior remain unchanged. After a rejected Terraform
change, restore the last successful host and parent inputs before teardown.

- Omitted overrides preserve exact existing names and IDs. No parent, private
  endpoint, identity, output schema or component-version change is intended.
- A new requested name on an occupied scope is an error, not import, rename or
  migration. Retain the current name rather than deleting the host to recover.
- Same-name reprovision requires compatible configuration. The service does
  not support general host configuration updates.
- Azure validation requires a separately selected and authorized disposable
  environment. Planning does not authorize paid tests or Azure mutations.
- User documentation belongs in `Azure/AI-Landing-Zones`, coordinated with the
  eventual implementation. Do not publish unshipped input guidance now.
- This delivery contains specification documents only, no implementation,
  commit, PR or merge.

## Acceptance Evidence

| Criteria | Required evidence |
| --- | --- |
| FR-001..005, SC-001..002 | Bicep graph and Terraform plans for independent, combined and absent overrides |
| FR-006..008, SC-003..004 | Native and shared-adapter boundary/mode rejection cases |
| FR-009, FR-013 | Connection, subnet, identity, ordering, ID-consumer and default regression assertions |
| FR-010..011, SC-005 | Cited research, no explicit account host under injection, rejected override |
| FR-012, SC-006 | Reviewed central input and lifecycle documentation |
| FR-014 | Explicit distinction between mocks, saved plans and live observations |
| FR-015 | No runtime, data-store or component-combination change |
| FR-016, SC-007 | Occupied-scope mismatch rejects without delete/create, same-name reprovision succeeds |

## Complexity Tracking

No constitution exceptions are requested. Native replacement ordering and
verified-target resolution are mandatory fitness checks, not permission to
weaken the creation-only requirement if implementation proves difficult.
