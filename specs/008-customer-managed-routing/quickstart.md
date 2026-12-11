# Validation Quickstart: Customer-managed routing

This guide is for implementation validation. The commands below are offline
checks. They do not deploy to Azure or prove customer DNS or egress connectivity.

## Prerequisites

- PowerShell 7
- Azure CLI with Bicep 0.42.1 and the required offline Bicep modules available
- Terraform 1.13.0 and the committed provider lock file
- Python and repository dependencies for the interface checks, if those checks
  are run

## Checks

From the repository root, run the focused shared preflight and compiled graph
contracts:

```powershell
pwsh -NoProfile -File infra/tests/scripts/Invoke-PreflightChecks.Tests.ps1
pwsh -NoProfile -File infra/tests/contracts/Test-FirewallBasicContract.ps1
pwsh -NoProfile -File infra/tests/contracts/Test-SubnetConditionalReferencesContract.ps1
```

Run the Terraform networking plan tests with the committed lock file:

```powershell
terraform -chdir=infra/terraform fmt -check
terraform -chdir=infra/terraform init -backend=false -lockfile=readonly
terraform -chdir=infra/terraform validate
terraform -chdir=infra/terraform test -filter='tests\networking.tftest.hcl'
```

Confirm Terraform reports at least one executed test. A path mismatch that runs
zero tests is not a passing result.

Run the complete offline infrastructure suite after focused checks pass:

```powershell
pwsh -NoProfile -File infra/tests/Invoke-OfflineContracts.ps1
```

## Expected outcomes

- The exact customer-managed scenario passes preflight and produces an
  informational result, not `EXTERNAL_EGRESS_REQUIRED`.
- New Bicep and Terraform graphs contain no accelerator-owned route table,
  default route, firewall, or subnet routing association in that mode.
- Changing any one of the four required settings out of the selected mode
  restores existing validation behavior.
- Explicit next-hop and route-table options retain their current outcomes.
- Required subnet and public-access checks remain enforced.

## Existing Terraform deployment handoff

This procedure applies only to an existing Terraform environment that has
route-table and route resources in state from an earlier explicit next-hop
configuration. Do not run it against an environment without verifying its
resources and obtaining the appropriate operator approval.

1. Save a secure backup of the current Terraform state.
2. Inspect `terraform state list` and identify only the route-table module and
   default-route resource addresses that belong to this deployment. Do not
   guess addresses or remove related subnet, firewall, or unrelated resources.
3. Remove the verified route-table and default-route addresses from Terraform
   state before applying the customer-managed configuration. This transfers
   ownership only. It must not delete the Azure resources.
4. Review the Terraform plan. Confirm it will not destroy the preserved route
   table or route and will not create new routing resources for the selected
   mode.
5. After an authorized apply, verify the existing Azure route table and route
   remain present. The customer is responsible for their ongoing configuration.

If the state handoff is not completed, Terraform may plan to delete resources
that are no longer represented in configuration. Do not apply a plan containing
such deletions. Bicep incremental deployment does not require this Terraform
state procedure.
