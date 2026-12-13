# Quickstart: Private Endpoint Naming Validation

This guide is for the separate implementation change after the specification
and ADR have been reviewed and merged. It uses contract checks and does not
claim live Azure parity.

## Prerequisites

- Python dependencies from the repository's existing test setup.
- Terraform 1.13.0 and the committed provider lock file.
- Azure CLI with the repository-pinned Bicep 0.42.1 component installed.
- Bicep module dependencies restored.

## Input Scenarios

Set one or more stable logical keys to Azure Private Endpoint names:

```powershell
azd env set AZURE_PRIVATE_ENDPOINT_NAMES '{"storage":"pe-data-storage","foundry":"pe-ai-account"}'
```

For each provider and supported endpoint:

1. Omit `AZURE_PRIVATE_ENDPOINT_NAMES`. Confirm the generated endpoint name
   stays identical to the current behavior.
2. Supply one valid logical key and name. Confirm the effective endpoint name
   and any existing derived NIC name use the configured name, while the
   connected service and its endpoint behavior remain unchanged.
3. Supply invalid syntax, an unknown key, and duplicate effective names.
   Confirm each is rejected before provisioning.
4. Supply a valid key for a disabled endpoint. Confirm the endpoint remains
   disabled and no other endpoint behavior changes.
5. Confirm any existing `customNetworkInterfaceName` derivation remains valid
   and unique when the endpoint name is overridden.
6. Confirm that documentation marks custom-name changes for an already
   provisioned endpoint as unsupported.

The map only applies when endpoints are created. Do not change the configured
name of an endpoint that already exists. Terraform can replace that endpoint,
while Bicep incremental deployment can create a second endpoint and leave the
old one in place.

## Python Contract Tests

From the repository root:

```powershell
python -m pytest tests\test_deployment_inputs.py tests\test_private_network.py tests\test_private_network_hooks.py tests\test_terraform_interface.py --quiet
```

Expected result: input resolution, provider parity, and hook contracts pass.

## Terraform Contracts

From the repository root:

```powershell
terraform -chdir=infra\terraform fmt -check -recursive
terraform -chdir=infra\terraform init -backend=false -lockfile=readonly
terraform -chdir=infra\terraform validate
terraform -chdir=infra\terraform test
```

Expected result: names resolve to defaults or overrides in the plan, the
effective endpoint name and existing derived NIC name are visible, invalid
inputs fail validation, and no provider lock change is required. Mocked plans
are not live Azure evidence.

## Bicep Contracts

From the repository root, after restoring the pinned Bicep version and module
dependencies:

```powershell
az bicep build --file infra\bicep\main.bicep --outfile $env:TEMP\main.json
az bicep lint --file infra\bicep\main.bicep
pwsh -File .\infra\tests\Invoke-OfflineContracts.ps1
```

Expected result: the root template compiles and lint/offline contracts
confirm current defaults and custom names without changing unrelated endpoint
properties or output contracts.

## Live Azure Evidence

When an authorized isolated environment is available, review Bicep what-if or
the Terraform plan before applying. Confirm previews show the effective
endpoint names, output contracts remain unchanged, and derived NIC names
remain valid and unique. Verify the created endpoint target, subnet,
private-link connection and DNS behavior. Do not change the name of an
endpoint already present in an existing deployment. Plans, what-if output,
compilation and mocks are not evidence of deployed parity.
