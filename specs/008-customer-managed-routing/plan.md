# Implementation Plan: Customer-managed routing for existing VNet deployments

- **Branch**: `feature/customer-managed-routing-spec`
- **Date**: 2026-12-11
- **Spec**: [spec.md](spec.md)
**Status**: Proposed for user approval. This is not authorization to implement.

**Input**: [Issue #967](https://github.com/Azure/agent-landing-zone/issues/967)

## Summary

Allow network-isolated deployments to use an existing VNet and customer-managed
subnets without requiring an external next-hop IP or route-table ID, but only
when `networkIsolation=true`, `useExistingVNet=true`, `deploySubnets=false`,
`deployAzureFirewall=false`, and both external routing inputs are absent.

For new deployments in this exact mode, both infrastructure providers must avoid
creating routing resources. Shared preflight must report an informational
customer-managed-routing result while continuing all unrelated network checks.
Explicit routing selections and all configurations outside this mode retain
their current validation and resource ownership.

The user selected preservation for existing deployments that previously
created a route table from a next-hop input. Bicep incremental deployment
preserves resources omitted from a later template. Terraform needs a one-time,
documented state handoff before applying the new configuration: back up state,
remove only the existing route-table and route entries from state, and transfer
their ongoing ownership to the customer. This provider-specific operational
difference is captured in proposed [ADR-0044](../../docs/adr/ADR-0044-customer-managed-routing.md)
and requires approval before implementation.

## Technical Context

**Language/Version**: Bicep compiled by Azure CLI Bicep 0.42.1, Terraform
1.13.0, PowerShell 7 for the shared preflight and offline contract tests.

**Primary Dependencies**: Existing Azure Verified Modules, Terraform providers,
PowerShell preflight and existing infrastructure contract runners. No new
provider, module, or component dependency is proposed.

**Storage**: No application data or cloud state store. Existing Terraform
deployment state is relevant only to the one-time ownership handoff.

**Testing**: Terraform native mocked plan tests, compiled Bicep contracts,
shared preflight tests, and the offline infrastructure contract runner.

**Target Platform**: Azure foundation deployments through the existing Bicep
and Terraform entry points.

**Project Type**: Infrastructure composition and deployment preflight.

**Performance Goals**: No runtime performance change. Preflight adds only a
local configuration classification and informational result.

**Constraints**: Exact four-flag mode and absent external routing inputs;
preserve explicit routing choices; do not weaken subnet or public-access
validation; do not add inputs or outputs; keep provider behavior aligned;
preserve existing route resources during the documented Terraform state
handoff; do not claim customer connectivity was verified.

**Scale/Scope**: One bounded deployment-mode exception. No runtime component,
application data, manifest pin, output contract, or public parameter change.

## Constitution Check

| Principle | Before design | After design |
| --- | --- | --- |
| I. Provisioning boundaries | In scope: foundation networking only | No runtime code or application deployment changes |
| II. Explicit compatible contracts | Existing configuration inputs define the mode | No new public input or output. Existing Terraform state needs a documented transition |
| III. Identity and confidentiality | No identity or secret changes | Preserve network isolation and existing subnet checks. No connectivity claim |
| IV. Observable failures | Existing invalid modes fail | Customer-managed mode gets an informational finding. Other invalid modes remain failures |
| V. Verifiable evidence | Both providers and shared preflight need regression coverage | Offline checks plus explicit residual risk for live Azure behavior |
| VI. Bidirectional infrastructure parity | Bicep, Terraform and shared checks are affected | Equivalent fresh-deployment outcome. Terraform needs an explicit state handoff that Bicep incremental deployment does not |

The provider-specific transition procedure is not a silent exception to parity.
It is a user-selected operational consequence, documented and tested as far as
offline evidence permits. Approval of this complete plan and ADR is required
before implementation.

## Architecture Decision

Use the exact customer-managed scenario from the specification. Do not waive
egress validation for other isolated deployments. In the exact scenario, no
external route declaration means the accelerator does not own customer subnet
routing. An informational preflight result must state the ownership boundary
and the remaining customer responsibility.

Compare these alternatives:

1. **Scoped customer-managed mode**: meets the issue while preserving current
   behavior outside the exact mode. A Terraform upgrade from an existing
   next-hop-created route table needs a backed-up state handoff.
2. **Require explicit egress everywhere**: preserves the current guard but
   continues to reject customers who deliberately manage all subnet routing.
3. **Allow missing egress for any firewall-off isolated deployment**: removes
   the error broadly, including deployments where the accelerator manages
   subnets. This could leave managed workloads without a declared egress owner.
4. **Do not change**: no compatibility risk, but the issue remains unresolved.

The selected design is option 1, subject to user approval of the provider
transition and the delivery plan. The detailed decision and fitness functions
are recorded in [ADR-0044](../../docs/adr/ADR-0044-customer-managed-routing.md).

## Design and Integration Order

1. Add one shared customer-managed-mode predicate with the exact four settings
   and absence of both external egress inputs. Do not change their defaults.
2. Use the predicate in Bicep and Terraform to bypass only the missing-egress
   validation and suppress route-table creation for new deployments in this
   mode. Leave firewall, external route-table, next-hop, and subnet creation
   logic unchanged outside this mode.
3. Use the same mode definition in shared preflight. Emit an informational
   finding that identifies customer-managed routing and customer responsibility.
   Keep the egress mutex, firewall conflict, and existing-subnet validations.
4. Add Terraform and compiled Bicep regression cases for the exact mode, each
   changed flag, explicit egress inputs, accelerator-managed networking, and
   existing route-resource behavior.
5. Update central operator guidance. Explain the exact mode, customer network
   responsibilities, no connectivity guarantee, and the Terraform state
   handoff for existing deployments. Do not duplicate product guidance in this
   repository's README.
6. Validate the Bicep, Terraform and shared preflight outcomes. Do not describe
   compilation, mocks, or plan previews as deployed Azure parity.

### Likely source and documentation surfaces

| Area | Expected files |
| --- | --- |
| Bicep routing validation and resource conditions | `infra/bicep/main.bicep` |
| Terraform routing locals, guard and resource counts | `infra/terraform/main.networking.tf` |
| Shared preflight result and condition | `scripts/infra/Invoke-PreflightChecks.ps1` |
| Terraform regression matrix | `infra/terraform/tests/networking.tftest.hcl` |
| Bicep compiled graph and shared preflight regressions | `infra/tests/contracts/` and `infra/tests/scripts/Invoke-PreflightChecks.Tests.ps1` |
| Central operator documentation | `Azure/AI-Landing-Zones`: `docs/agent-landing-zone/configuration.md`, `docs/bicep/parameterization.md`, `docs/bicep/how-to-deploy.md`, and `docs/bicep/deployed-resources.md` |

The documentation paths were found by searching for `deploySubnets`,
`networkIsolation`, `deployAzureFirewall`, and the two external routing inputs.
No new root deployment parameter, seed parameter, output, runtime component
version, or `main.parameters.json` binding is proposed.

## Compatibility, Migration and Delivery

- New deployments in the exact mode create no accelerator-owned firewall,
  route table, default route, or subnet routing association.
- Existing configurations with explicit route inputs retain their current
  handling. Existing firewall-managed configurations and all other isolated
  configurations retain the current egress guard.
- Existing Terraform environments that remove a previously used next-hop must
  back up state and hand off the existing route-table and route entries before
  applying the no-input configuration. The Azure resources remain in place and
  become customer-managed. A plan must be inspected to confirm that it contains
  no destroy for those resources. Do not use a generated wildcard to remove
  state.
- Bicep incremental deployments do not need a Terraform-style state handoff
  when the route resources are omitted. Verify that the implementation keeps
  the current incremental deployment behavior.
- No migration of application data, identity, component versions, or network
  resources is otherwise required. No live Azure validation is authorized by
  this plan.
- Issue #967 is currently `spec-driven`. Repository policy requires a
  specification-only PR to `develop`, containing `specs/008-customer-managed-routing/`
  and any required ADR, followed by merge before a separate implementation PR.
  No PR has been requested or opened here.
- This worktree was provisioned from `main`. It does not satisfy the required
  feature-branch-from-`develop` path for a specification PR. Do not implement
  code or open a PR from this branch. Create a compliant branch from `develop`
  after the user approves the spec-only delivery.

## Acceptance Evidence

| Criteria | Required evidence |
| --- | --- |
| FR-001, FR-002 | Bicep, Terraform and preflight accept only the exact mode with both external routing inputs absent |
| FR-003, FR-006 | Fresh Terraform and compiled Bicep graphs create no routing resources. Existing Terraform transition uses the approved state handoff and a plan without route-resource destroys |
| FR-004 | Existing subnet, private endpoint, public-access, delegation and service-endpoint regression checks still pass |
| FR-005, SC-005 | Shared preflight tests assert an informational customer-managed result and no egress-required failure |
| FR-007, FR-008 | Existing next-hop, existing route table, mutual-exclusion, local firewall and managed-subnet scenarios retain their current results in both providers |
| FR-009, FR-010 | Provider and preflight matrix covers the mode boundaries and existing deployment transition |
| FR-011, SC-007 | Central docs explain the ownership, connectivity limits, and Terraform state handoff |
| FR-012 | Diff confirms no runtime source, application data, component pin, or output contract change |

Offline checks do not prove live Azure route persistence, customer DNS, outbound
connectivity, or deployed provider parity. Any live validation requires a
separately approved environment and must be reported separately.

## Project Structure

### Documentation (this feature)

```text
specs/008-customer-managed-routing/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── routing-scenario-matrix.md
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
infra/
├── bicep/
│   └── main.bicep
├── terraform/
│   ├── main.networking.tf
│   └── tests/networking.tftest.hcl
└── tests/
    ├── contracts/
    └── scripts/Invoke-PreflightChecks.Tests.ps1

scripts/infra/Invoke-PreflightChecks.ps1
```

**Structure Decision**: Keep the behavior in the existing provider roots and
shared preflight. Add focused regressions in the existing infrastructure
contract suites. No new production module or root input contract is needed.

## Complexity Tracking

No constitution violation or additional production abstraction is proposed.
