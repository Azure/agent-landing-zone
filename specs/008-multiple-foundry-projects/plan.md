# Implementation Plan: Multiple Foundry projects per deployment

**Branch**: `feature/issue-966-multiple-foundry-projects` | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: Azure/agent-landing-zone#966

## Summary

Add a typed, additive collection of Foundry projects to the existing single-project deployment. Keep the current project as the only runtime binding and preserve its inputs and outputs. Provision a project identity and, when Agent Service is enabled, a project-level capability host with explicit connections to the existing shared Storage, Search, and Cosmos resources. Retain omitted projects and reject incomplete inventory rather than planning deletion.

The proposed Terraform retention mechanism reads child projects from the Foundry resource and includes only projects bearing an accelerator ownership tag in the effective resource set. New projects receive that tag. Bicep incremental deployments already retain omitted child resources. Both providers expose the projects in the current input collection under the existing deployment metadata output. The primary project outputs remain unchanged.

## Technical Context

**Language/Version**: Bicep compiled with the repository's CI version, 0.42.1; Terraform CLI 1.13.0 and the versions in `infra/terraform/.terraform.lock.hcl`.

**Primary Dependencies**: Azure Resource Manager Foundry project and capability-host APIs, existing Bicep modules, Terraform AzAPI and AzureRM providers, and repository shared naming, role, and lifecycle helpers.

**Storage**: Existing Foundry account and shared Storage, Azure AI Search, and Cosmos DB resources. This feature adds no application data store and does not change Cosmos throughput automatically.

**Testing**: Bicep build/lint and compiled contracts; Terraform fmt, offline init, validate, and native tests; PowerShell offline infrastructure contracts; shared `tests` suite for configuration and lifecycle contracts.

**Target Platform**: Azure AI Foundry. Bicep deployments with additional projects are supported only through the existing `azd` preprovision path. Direct Bicep deployments with a non-empty additional-project collection are unsupported. Terraform continues through its supported infrastructure-provider path.

**Project Type**: Multi-provider infrastructure composition and lifecycle.

**Performance Goals**: No arbitrary project-count cap is introduced. Serialize Foundry writes using the existing account lock/retry and Bicep dependency patterns. Inventory reads must be complete, and incomplete or failed reads must fail before dependent resource changes.

**Constraints**: Keep one primary/default project and current runtime configuration. Add no customer user/group RBAC. Preserve account capability-host behavior, including agent subnet injection. One project host is created per project when Agent Service is enabled. Project hosts explicitly reference shared-resource connections. Shared data-service capacity and costs remain shared. Foundry project names follow the ARM contract in [contracts/foundry-projects.schema.json](contracts/foundry-projects.schema.json). Terraform must discover previously managed, omitted projects without adopting unowned projects. The Bicep template currently has exactly 64 outputs, so extend the existing `DEPLOYMENT_METADATA.resources.foundryProject` object rather than adding a root output.

**Scale/Scope**: One accelerator-managed Foundry resource with its existing primary project and zero or more additional projects. No runtime-component, App Configuration, manifest, or release-pin changes are in scope. Omitted projects remain Azure resources. Outputs represent the current configuration list.

## Constitution Check

*Gate before Phase 0: passed. Rechecked after Phase 1: passed, subject to the approval gate below.*

| Principle | Assessment |
|---|---|
| I. Repository and provisioning boundaries | Pass. Project configuration stays in `infra/`. Runtime components remain bound to the existing primary project. |
| II. Explicit compatible contracts | Pass. Use typed Bicep and Terraform inputs and an additive deployment-metadata shape. Existing single-project inputs and outputs remain stable. |
| III. Identity and authorization | Pass with implementation tests required. Reuse managed project identities and existing platform grant patterns per project. Do not add customer user/group grants. |
| IV. Observable failures | Pass. Invalid definitions, unowned name conflicts, failed inventory, and incomplete inventory must stop with actionable errors. |
| V. Verifiable evidence | Pass. Add offline resource-graph, state-retention, and output-contract tests. Local mocks and plans will not be described as live Azure parity. |
| VI. Bidirectional provider parity | Pass subject to maintainer approval of the provider-specific deployment boundary. Bicep multi-project deployments require `azd` preprovision for the ownership preflight. Terraform uses its provider-native inventory. Both must reject unowned collisions and preserve the same project, identity, host, retention, and output behavior on supported paths. |
| Documentation | Pass as a planned dependency. Update affected central AI Landing Zones operator pages in the coordinated implementation. |
| Architectural decision | ADR-0045 is accepted because the feature changes project topology, identity grants, resource lifecycle, and the supported Bicep deployment path. Do not implement until the spec-only PR merges to `develop`. |

**Approval gate**: ADR-0045 is accepted. Before implementation, the spec-only PR must merge to `develop`. If the provider cannot prove a complete inventory, stop and request a revised decision rather than falling back to delete-on-omission.

## Project Structure

### Documentation (this feature)

```text
specs/008-multiple-foundry-projects/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── foundry-projects.schema.json
├── checklists/
│   └── requirements.md
└── tasks.md
docs/adr/
└── ADR-0045-multiple-foundry-projects.md
```

### Source and validation areas

```text
infra/bicep/main.bicep
infra/bicep/modules/ai-foundry/foundry/main.bicep
infra/bicep/modules/ai-foundry/foundry/modules/project/main.bicep
infra/terraform/variables.tf
infra/terraform/main.foundry.tf
infra/terraform/main.identity.tf
infra/terraform/outputs.tf
infra/terraform/tests/
infra/tests/contracts/
scripts/infra/Invoke-PreflightChecks.ps1
scripts/preProvision.ps1
scripts/preProvision.sh
```

Central product documentation is maintained in `Azure/AI-Landing-Zones`, not in this checkout. The implementation task must search that repository's source and update every affected page on its feature branch.

**Structure Decision**: Extend existing Bicep and Terraform Foundry composition, identity grants, metadata outputs, and offline contract tests. Keep Terraform resource inventory in the Foundry infrastructure layer. For Bicep multi-project deployments, require the existing `azd` preprovision path and reject `PREFLIGHT_SKIP` when the additional-project collection is non-empty, so unowned-name checks cannot be bypassed. Do not support direct Bicep deployment with additional projects. Do not add a new runtime service, state store, component contract, or infrastructure provider.

## Complexity Tracking

No constitution violations are identified. The Azure inventory read and ownership marker are necessary to satisfy the explicitly approved retain-on-omission behavior in Terraform. They are not grounds to relax provider parity or fail-closed validation.
