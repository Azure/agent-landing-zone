# Validation Guide: Custom Foundry capability-host names

Future implementation guide, not a claim that the feature exists or passes.

## Prerequisites

Approved and merged specification, a separately authorized implementation,
existing repository test dependencies, and the compiler versions from
`.github/workflows/quality-gate.yml`. Keep provider locks and module pins.

Live checks additionally require an explicitly authorized disposable Azure
target, verified parent bindings, permissions and private-network access.

## Existing validation runners

From the repository root on Windows:

```powershell
python -m pytest tests\test_terraform_interface.py tests\test_terraform_preparation.py tests\test_infra_provider_hooks.py --quiet
az bicep build --file infra\bicep\main.bicep --outfile "$env:TEMP\capability-host-names-main.json"
az bicep lint --file infra\bicep\main.bicep
terraform -chdir=infra\terraform fmt -check -recursive
terraform -chdir=infra\terraform init -backend=false -lockfile=readonly
terraform -chdir=infra\terraform validate
terraform -chdir=infra\terraform test -filter=tests\services.tftest.hcl
pwsh -NoProfile -File infra\tests\Invoke-OfflineContracts.ps1
```

Add focused naming/preflight cases to existing runners and record their exact
commands. Check the native test count. A zero-test run is not passing evidence.
On Linux use native path separators. Remove only the named temporary compiler
output after inspection. Do not update historical fingerprints to hide drift.

## Acceptance matrix

| Case | Expected outcome |
| --- | --- |
| No overrides, both parent naming modes | Exact legacy effective names and IDs |
| Project override only | Exact project-host name, account and parents unchanged |
| Explicit account override only | Exact account-host name, project and parents unchanged |
| Both overrides | Independent names and actual ID references |
| Length 1 and 255 | Accepted explicit-input syntax |
| Length 256, slash, dot, spaces or invalid first character | Actionable rejection |
| Null or empty input | Legacy fallback |
| Whitespace-only input | Rejection, not fallback |
| Injection plus project override | Project name honored, account remains service-managed |
| Injection plus account override | Reject |
| Isolation without injection | Explicit account override supported |
| Host disabled plus override | Reject unused input |
| Existing host plus same explicit name | No replacement with compatible configuration |
| Existing host plus different name | Reject without delete, destroy or second-host creation |
| Inventory 403, malformed or incomplete response | Fail closed |
| Transient or ambiguous parent/host state | Actionable verification failure |
| No overrides on existing environment | No new naming or inventory dependency |

Also assert connections, subnet binding, identities, permissions, lock/retry
behavior, private-endpoint names, dependency edges and output shapes.

## Native lifecycle fitness

Inspect a saved Terraform plan for an attempted host-name change. Verify the
guard rejects before a destroy can execute, including values deferred until
apply. Check normal teardown and any propagated create-before-destroy effect.

For Bicep, exercise supported preflight and incremental deployment. An occupied
scope must not be deleted to allow a differently named host. Offline template
validation is not a host-inventory check.

Check both hooks on Windows and Linux. Generic preflight skip options or
missing PowerShell must not bypass creation-only validation for an override.

## Live checks, with separate authorization

Use verified parent IDs and read-only inventory operations from
[research.md](research.md). For both providers verify fresh explicit hosts,
fresh injection, same-name reprovision and different-name rejection. Compare
before/after IDs, host count, subnet and connections. Do not delete/recreate a
host to test naming. This guide authorizes no Azure mutations.

## Documentation and reporting

Search `Azure/AI-Landing-Zones` for final input names and host terminology.
Update affected `resource-naming.md`, `configuration.md` and lifecycle guidance,
plus network guidance where automatic ownership needs explanation. Publish
only with shipped behavior.

Map every criterion to a test or separately identified live observation.
Report missing prerequisites and unverified scenarios. Compilation, mocks,
saved plans and this guide are not deployed provider-parity evidence.
