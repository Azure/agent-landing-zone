# Implementation Plan: Private Endpoint Naming

**Branch**: `placerda-support-custom-private-endpoint-names` | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/008-private-endpoint-naming/spec.md`

## Summary

Add a shared optional map from stable logical endpoint keys to custom names.
Apply it to every accelerator-owned Private Endpoint created in either
provider, including optional and service-module-owned endpoints. Preserve all
current generated names when values are absent or empty. Validate Azure's
2–64 character naming rules, supported keys and unique effective endpoint
names before provisioning. Custom names are creation-time configuration only.
Renaming an endpoint in an existing deployment is explicitly unsupported.

## Technical Context

**Language/Version**: Bicep, Terraform, Python 3, PowerShell and Bash, using
the versions pinned by the repository's existing quality gates.

**Primary Dependencies**: Azure Bicep modules already pinned in the
repository, Terraform providers from the committed lock file, AzAPI, and
existing deployment input adapters. No new dependency is planned.

**Storage**: No new application data or persistent store. Values are
deployment configuration handled by the existing azd and provider input
paths.

**Testing**: `python -m pytest` for deployment-input and networking contracts,
`terraform test` for provider contracts, Bicep build/lint, and offline
infrastructure contracts. Validate both lifecycle hook variants if their
behavior changes.

**Target Platform**: Azure Resource Manager deployments using Bicep or native
Terraform.

**Project Type**: Multi-provider infrastructure composition and deployment
configuration.

**Performance Goals**: No added runtime path or service request. Name
validation runs during configuration/preflight before provisioning.

**Constraints**: Preserve current generated names when no override is given.
Keep Bicep and Terraform feature parity, endpoint ownership, subnet placement,
DNS integration, private-link connection configuration, outputs, module pins
and Terraform lock file. Do not support renaming already-provisioned
endpoints. Preserve existing custom network-interface name derivations and
validate their Azure constraints and uniqueness. Change previews must show
effective endpoint names, with no change to deployment output contracts.
Product documentation belongs to `Azure/AI-Landing-Zones`.

**Scale/Scope**: All accelerator-owned private endpoints, including optional
endpoints and endpoints created inside AVM/service modules. No user-owned
endpoints or runtime application changes.

## Constitution Check

| Principle | Gate | Plan |
| --- | --- | --- |
| I. Repository and provisioning boundaries | Pass | Change only foundation configuration, adapters, tests and central operator documentation. No runtime application code. |
| II. Explicit compatible contracts | Pass | Add optional typed inputs, stable endpoint keys and strict validation. Absent/empty values retain the old generated names. No runtime setting or output contract change. |
| III. Identity, authorization and confidentiality | Pass | Preserve PE targets, subnet selection, permissions and DNS behavior. No credentials or private environment data are introduced. |
| IV. Observable failures | Pass | Reject malformed JSON, unknown keys, invalid names and duplicate effective names before provisioning with actionable errors. |
| V. Verifiable evidence | Pass | Add input/contract regression tests and run the existing Bicep, Terraform and lifecycle checks. Report unavailable Azure validation. |
| VI. Bidirectional infrastructure parity | Pass, gated | Reconcile the complete endpoint inventory and implement the same effective naming behavior in Bicep and Terraform. Provider behavior for unsupported existing-endpoint changes is documented rather than misrepresented as equivalent. |

No constitution violation is proposed. Do not begin implementation until the
specification and this ADR have been reviewed in the required specification
pull request and that pull request has merged.

## Architecture Decision

[ADR-0044](../../docs/adr/ADR-0044-custom-private-endpoint-names.md) records
the approved creation-time-only scope and explicitly rejects migration support
for already-provisioned endpoints. The ADR also records the real provider
difference: Terraform may replace an existing endpoint when its name changes,
while Bicep incremental deployment can leave the prior endpoint behind.
Neither behavior is a supported migration path.

## Project Structure

### Documentation (this feature)

```text
specs/008-private-endpoint-naming/
├── plan.md
├── research.md
├── data-model.md
├── contracts/
│   └── private-endpoint-names.md
├── quickstart.md
└── tasks.md                 # Created by /speckit-tasks
```

### Implementation (separate change after spec PR merge)

```text
main.parameters.json
config/deployment/
├── composition.py
├── input_types.py
└── terraform_inputs.py
infra/bicep/
├── main.bicep
└── modules/                 # Only modules that create accelerator-owned PEs
infra/terraform/
├── variables.tf
└── main.networking.tf
scripts/preProvision.ps1
scripts/preProvision.sh
tests/
├── test_deployment_inputs.py
├── test_private_network.py
├── test_private_network_hooks.py
└── test_terraform_interface.py
infra/terraform/tests/networking.tftest.hcl
infra/tests/Invoke-OfflineContracts.ps1
```

**Structure Decision**: Keep provider implementations in their current
infrastructure modules and reuse the root deployment adapters. Do not add a
new service, Azure resource, state store, lifecycle hook, or application
component. Confirm the full private endpoint inventory before modifying the
provider declarations.

## Phase 0: Research

1. Reconcile all Bicep and Terraform private endpoint resources, including
   standalone endpoints, the central endpoint aggregator, Foundry resources,
   optional services, and AVM-managed service endpoints.
2. Verify each pinned AVM interface accepts an explicit private endpoint name
   and identify its existing default expression. If a pinned module cannot
   accept the name, determine the smallest parity-preserving approach before
   implementation.
3. Confirm the root azd JSON input and type-conversion behavior for object
   maps in the Bicep composition and native Terraform adapters.
4. Verify private-endpoint and network-interface name syntax, existing custom
   NIC-name derivations, and unsupported existing-resource change behavior
   against Azure and AzAPI documentation.

**Output**: [research.md](research.md). Research has established the Azure
name constraints and provider lifecycle limitation. Pinned AVM endpoint
interfaces and the exact cross-provider inventory remain implementation
preflight gates.

## Phase 1: Design and Contracts

1. Define `privateEndpointNames` as an optional object/map keyed by a fixed,
   documented set of logical endpoint identifiers. The azd-facing setting is
   `AZURE_PRIVATE_ENDPOINT_NAMES`, parsed once as JSON.
2. Define effective-name selection as override when nonempty, otherwise the
   exact current generated name. Reject malformed map input, unsupported keys,
   invalid values, and duplicate effective names in the destination
   resource group.
3. Pass each effective endpoint name to the endpoint declaration and preserve
   any existing custom NIC-name derivation from it. Keep service resource
   names, private-link connection names, subnet bindings, DNS zone groups,
   dependencies, and output contracts unchanged.
4. For service-module-owned endpoints, pass the name through the pinned AVM
   parameter where supported. Do not create a second endpoint or change
   ownership to work around an unknown module interface.
5. Add contract tests for default-name parity, each override path, invalid and
   duplicate values, unsupported keys, optional endpoint gating, and the full
   endpoint inventory and derived NIC-name behavior in both providers.
6. Verify Bicep what-if and Terraform plan previews show effective endpoint
   names without changing deployment output contracts.
7. Update central operator documentation with the supported creation-time
   use, environment map example, Azure naming constraints, unchanged
   defaults, and explicit warning that renaming an endpoint in an existing
   deployment is unsupported.

**Outputs**: [data-model.md](data-model.md),
[contracts/private-endpoint-names.md](contracts/private-endpoint-names.md),
and [quickstart.md](quickstart.md).

## Phase 2: Implementation Gate

Implementation is not authorized by this specification-only phase. After the
specification pull request merges, a separate implementation change must
implement both providers, update the central docs repository and run the
validation commands in [quickstart.md](quickstart.md). Do not merge without
explicit authorization.

## Complexity Tracking

No complexity exception is proposed. The feature adds one optional map to
existing input boundaries, with no new infrastructure resource or
provider-specific lifecycle policy.
