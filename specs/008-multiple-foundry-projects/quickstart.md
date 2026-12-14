# Quickstart: Multiple Foundry projects

This guide describes the planned validation scenarios for the infrastructure change. It does not deploy Azure resources.

## Prerequisites

- Run commands from the repository root.
- Use PowerShell 7 and Azure CLI Bicep 0.42.1 for compiled Bicep contracts.
- Use Terraform 1.13.0 and the committed provider lock file.
- For offline checks, do not set Azure credentials or a remote Terraform backend.

## Configuration shape

The planned `additionalAiFoundryProjects` input is optional and defaults to an empty list. A two-project example is:

```json
[
  {
    "name": "sales-ops",
    "displayName": "Sales Operations",
    "description": "Sales operations team project"
  },
  {
    "name": "research"
  }
]
```

Each project name must follow [the input contract](contracts/foundry-projects.schema.json), be unique without case sensitivity, and differ from the primary project's name. When the collection is empty or omitted, the current single-project behavior and outputs remain unchanged.

## Offline validation

Build and lint the Bicep deployment:

```powershell
az bicep build --file infra/bicep/main.bicep --outfile "$env:TEMP\main.json"
az bicep lint --file infra/bicep/main.bicep --diagnostics-format sarif > "$env:TEMP\bicep-lint.sarif"
```

Run the compiled infrastructure contracts:

```powershell
pwsh -NoProfile -File infra/tests/Invoke-OfflineContracts.ps1
```

Validate Terraform without using Azure state:

```powershell
terraform -chdir=infra/terraform fmt -check -recursive
terraform -chdir=infra/terraform init -backend=false -lockfile=readonly
terraform -chdir=infra/terraform validate
terraform -chdir=infra/terraform test
```

Run the shared test suite:

```powershell
python -m pytest tests --quiet
```

The command set follows the repository's `quality-gate.yml` and `infra/tests/README.md`. These checks use offline contracts and Terraform mocks. They do not prove live Azure inventory consistency or deployed parity.

## Acceptance scenarios

1. With no additional projects, the current primary project name, endpoint, outputs, capability host behavior, and application binding remain unchanged.
2. With two valid additional projects, both providers create distinct child resources and identities under the same Foundry resource. The existing primary project remains the application/runtime target.
3. If Agent Service is enabled, each configured project has its own project-level host and explicit connections to the shared resources. The account host remains single and follows the existing agent-subnet injection behavior.
4. Duplicate names, names that differ only by case, invalid names, primary-project collisions, unowned existing-project name conflicts, or disabled project prerequisites fail before dependent resource changes.
5. In Terraform, a project created with the ownership marker and then omitted from the input remains in Azure and in the effective resource set on a later successful plan. Failed or incomplete inventory creates no delete action.
6. In Bicep, omission from an incremental deployment does not delete the existing project. The current input projects appear under `DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects`.
7. Existing `AZURE_AI_PROJECT_RESOURCE_ID` and `AZURE_AI_PROJECT_ENDPOINT` values remain unchanged. No additional project is published as the application runtime binding or as a new App Configuration key.
8. Operator guidance states that shared resource-level data, capability, capacity, and cost are not isolated per project. Throughput is not silently increased by this feature.
9. Bicep deployments with a non-empty additional-project collection run through `azd` preprovision. Setting `PREFLIGHT_SKIP` fails before deployment, and direct Bicep deployments with additional projects are unsupported. The existing single-project preflight bypass behavior remains unchanged.

## Live Azure validation

Any deployed validation requires a separately approved Foundry resource and explicit authorization to write Azure resources. A Terraform plan, Bicep build, mock, or `what-if` result must not be described as live provider parity. Record the exact provider, project count, network mode, resource scopes, inventory result, and residual risks if a live scenario is later approved.
