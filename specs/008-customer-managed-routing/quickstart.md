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
pwsh -NoProfile -File infra/tests/contracts/Test-CustomerManagedRoutingContract.ps1
pwsh -NoProfile -File infra/tests/contracts/Test-FirewallBasicContract.ps1
pwsh -NoProfile -File infra/tests/contracts/Test-SubnetConditionalReferencesContract.ps1
```

Run the Terraform networking plan tests with the committed lock file:

```powershell
terraform -chdir=infra/terraform fmt -check -recursive
terraform -chdir=infra/terraform init -backend=false -lockfile=readonly
terraform -chdir=infra/terraform validate
terraform -chdir=infra/terraform test '-filter=tests\customer_managed_routing.tftest.hcl' '-filter=tests\networking.tftest.hcl'
```

On Unix, replace the backslashes in the two filters with forward slashes.
Confirm Terraform runs both files and reports at least one test in each. A path
mismatch that runs zero tests is not a passing result.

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

1. Pause concurrent runs. From the original initialized Terraform root, verify
   the subscription, backend, state key, and workspace for this environment.
   Save a verified, access-controlled backup of the current state outside the
   checkout. State can contain secrets.
2. Use `terraform state list` and `terraform state show` to match the exact
   route-table resource inside the module and the default-route resource to
   their Azure IDs. The current addresses are
   `module.network_route_table[0].azurerm_route_table.this` and
   `azapi_resource.network_default_route[0]`. Verify, do not assume, those
   addresses. Record their current configuration and subnet associations.
3. Use `terraform state rm -dry-run` with the two verified instance addresses
   to confirm the selection. Run `terraform state rm` for those same addresses
   only, with state locking enabled, before removing the explicit next-hop
   input. Do not select a whole module, use wildcards, or remove subnet or
   firewall state. This changes ownership without deleting Azure resources.
4. Review the Terraform plan. Stop if it creates, updates, or destroys routing
   resources or changes a subnet routing association. This procedure does not
   transfer ownership of Terraform-managed VNet, subnet, or firewall resources.
5. After an authorized apply, verify the same Azure route table, route, and
   subnet associations remain unchanged. The customer is responsible for their
   ongoing configuration.

If the state handoff is not completed, Terraform may plan to delete resources
that are no longer represented in configuration. Do not apply a plan containing
such deletions. Bicep incremental deployment does not require this Terraform
state procedure. To abort a handoff before apply, restore the prior inputs
and recover the two state entries under an owner-reviewed plan. Restore the
backup only after verifying no intervening state writes and that it still
matches Azure. If state or Azure has changed, reconcile or re-import the two
resources instead of overwriting newer state. Review a fresh plan before any
apply.
