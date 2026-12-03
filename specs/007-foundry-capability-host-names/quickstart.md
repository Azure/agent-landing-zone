# Validation Guide: Custom Foundry capability-host names

Implementation evidence and remaining live acceptance. Offline compilation,
mocks and local Terraform fixtures are not deployed Azure parity.

**Implementation decision**:
[ADR-0043](../../docs/adr/ADR-0043-capability-host-creation-intent.md) records
the accepted resource-free Terraform plan-time barrier. The maintainer also
approved native inventory reads without overrides so clearing a custom input
cannot silently replace a host with its generated name. No parent
`create_before_destroy` policy is added. Shared Python preflight retains its
no-override fast path and Bicep retains incremental ownership.
The maintainer subsequently authorized the implementation PR to `develop`
and a separate minimal Azure provisioning check. Paulo later authorized
merging implementation PR #1026 into `develop` after resolving the required
checks. Documentation publication, production deployment and full-stack
provisioning remain outside this task.

## Implementation baseline

Specification PR #1024 merged into `develop` at
`18c77d7`. Implementation starts from that commit on
`feature/implement-foundry-host-names`, explicitly authorized through
`/speckit-implement`. The later authorization covers commit, push and a PR to
`develop`, plus only the disposable scoped check described below.

Both providers currently use `chagent` followed by the parent account or
project name with hyphens removed. Bicep's project module creates the account
host only when `createAccountCapabilityHostInternal` is true. Terraform's
`account_capability_host` has the equivalent gate, including
`!local.foundry_agent_network_injection`. Injection is selected by
`networkIsolation && deployAiFoundrySubnet` in Terraform and by the effective
agent-service subnet ID in Bicep.

The explicit account host depends on the project's Cosmos DB, Storage and
Search connections. The project host depends on the explicit account host
when present, and retains those connection names in its storage/vector-store
properties. Terraform's `foundry_capability_host_id` references the actual
project-host resource. Bicep's project-module outputs describe the parent
project, not a capability-host ID. No new root outputs or connection/subnet
ownership changes are planned.

### Baseline evidence

- Bicep `Test-SubnetConditionalReferencesContract.ps1`: 98 assertions passed.
- Terraform `tests\services.tftest.hcl`: 33 runs passed after restoring the
  pinned modules and locked providers with `init -backend=false -lockfile=readonly`.
  The committed lock file is unchanged. Quote the Windows test filter as shown
  below. An unquoted filter returned zero tests, which is not passing evidence.
- Python interface, preparation and hook baseline: 114 passed, two failed.
  Both failures are 120-second timeouts in the unchanged full Bash hook test
  for Terraform (`failure=none` and `failure=inputs`). No feature behavior code
  had been changed. The cause of those timeouts is not yet established and
  this baseline is not recorded as passing.

Fresh-parent resolution must evaluate the provider's actual generated names,
not reproduce CAF rules in Python or trust an old environment alias. A local
probe of the unchanged root with Azure CLI's pinned Bicep 0.42.1 snapshot
evaluator failed because a role assignment's `principalId` is unknown before
provisioning. Snapshotting the whole root is therefore not a proven general
solution for this preflight. The standalone Bicep executable on this machine
is a different version and was not used as evidence for the pinned compiler.

Paulo approved extracting and reusing the existing native naming calculation.
That implementation is now shared with the deployment roots:

- Bicep imports pure functions from `infra/bicep/constants/naming.bicep`.
  The preflight evaluates those functions with `using none` and local
  `az bicep build-params`, not a whole-root deployment snapshot.
- Terraform consumes the resource-free local `modules/naming` module.
  The preflight evaluates that same module with local `terraform console`,
  without init, a backend, provider configuration or existing state.
- The selected `azure.yaml` provider and entrypoint directory are verified.
  Only naming inputs enter temporary evaluator files. Existing-group location
  defaults come from the verified group, not a conflicting environment value.
  The selected subscription's CLI metadata supplies a missing tenant binding.
- Shared Python preflight returns before compiler evaluation, Azure inventory
  or provider selection when overrides are omitted. Native Terraform verifies
  effective names separately, as approved in ADR-0043. Fresh deployments still
  support generated parent names.

The original parent-name corpus was captured before extraction.
`Test-FoundryParentNamesContract.ps1` verifies 145 native assertions, including
all 19 root names across seven original configurations.

### Local implementation evidence

| Area | Command or evidence | Result |
| --- | --- | --- |
| Shared inputs, Python preflight, interfaces and hook blocks | Focused pytest command below | 158 passed, 38 complete-hook cases deselected |
| Custom application composition | `python -m pytest tests\test_custom_app_composition.py --quiet` | 35 passed |
| Terraform root and services | Quoted native test command below | 80 passed, including clearing either custom input and retaining existing generated names |
| Native Terraform configuration | `terraform '-chdir=infra\terraform' validate -no-color` | Valid |
| Bicep parent naming | `Test-FoundryParentNamesContract.ps1` | 145 assertions passed |
| Bicep host naming and project graph | `Test-FoundryCapabilityHostNamesContract.ps1` | 17 native/compiled checks passed |
| Bicep subnet references | `Test-SubnetConditionalReferencesContract.ps1` | 98 assertions passed, historical expectations unchanged |
| Full PowerShell preprovision | Existing complete-hook tests | 18 passed initially, one timeout passed on its targeted rerun |
| Full Bash preprovision | Terraform success path | Passed on a targeted rerun of an original baseline timeout |
| Full Bash preprovision | Bicep custom-foundation rejection | Initial 120-second timeout, exact rerun passed in 74.79 seconds without changing the limit |
| Complete offline Bicep runner | `pwsh -NoProfile -File infra\tests\Invoke-OfflineContracts.ps1` | Final complete rerun after the gate assertion correction: all 26 scripts passed, zero failures, 1,830.6 seconds |

Intermittent full-hook timeouts were not silently treated as success, and
their 120-second limit was not relaxed. Passing reruns do not establish the
cause of those timeouts.

The first implementation CI run exposed outdated full-suite input fixtures
and a missing Terraform executable in the Python jobs. The fixtures now
resolve the two new placeholders before the plain-value boundary and expect
247 native Bicep inputs. The Python jobs install the same pinned Terraform
used by the native contracts. Windows CI also exposed a cross-drive relative
import when TEMP and the checkout are on different drives. Bicep naming now
uses an automatically cleaned temporary directory under its foundation
directory, keeping the import on the same drive without copying naming logic.
The host graph contract also uses portable fingerprints derived independently
from the original `18c77d7` source. Original fingerprints remain recorded.
Portable serialization sorts keys ordinally, normalizes CRLF strings and
omits only nested compiler `metadata._generator` fields, whose hashes differ
between Windows and Linux source line endings. All deploying fields remain
protected, with only the two approved host name expressions masked.

The approved minimal live check has not provisioned resources. Its private
wrapper compiles and passes ARM validation using the production Foundry and
LRS Storage modules. Expanded what-if fails on a null `principalId` in nested
role assignments for a managed identity that does not exist yet, including
with Template-level validation. An earlier short-circuited preview is not
counted as complete validation. Both disposable groups remain absent.
The live phase is blocked, not passed, and full-stack/injected-network
acceptance remains reserved for release revalidation.

The complete Bicep run found one model-free contract expecting the old
unconditional Foundry module gate. Its assertion now requires the exact new
host-validation gate while still excluding `deployModelDeployments`.
The targeted contract passes all 31 assertions. The entire runner was then
repeated before the implementation commit and passed all 26 scripts with zero
failures. No historical fingerprint was changed.

The strict `capability-host-names-normalization.json` records the exact
compiled before/after delta against `18c77d7`. It covers the approved shared
naming extraction, the two new inputs, the Foundry configuration/name
passthrough and compiler-internal type references. Existing historical
fingerprints are unchanged. Mutation cases reject widened name limits,
bypassed validation, ignored overrides and changed parent naming.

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
python -m pytest tests\test_foundry_parent_names.py tests\test_capability_host_names.py tests\test_capability_host_lifecycle.py tests\test_terraform_interface.py tests\test_terraform_preparation.py tests\test_infra_provider_hooks.py -k 'not complete_hook' --quiet
az bicep build --file infra\bicep\main.bicep --outfile "$env:TEMP\capability-host-names-main.json"
az bicep lint --file infra\bicep\main.bicep
terraform '-chdir=infra\terraform' fmt -check -recursive
terraform '-chdir=infra\terraform' init -backend=false -lockfile=readonly
terraform '-chdir=infra\terraform' validate -no-color
terraform '-chdir=infra\terraform' test '-filter=tests\root.tftest.hcl' '-filter=tests\services.tftest.hcl'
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
| No overrides on existing environment | Shared Python preflight adds no naming/inventory dependency. Native Terraform verifies effective generated names too |

Also assert connections, subnet binding, identities, permissions, lock/retry
behavior, private-endpoint names, dependency edges and output shapes.

## Native lifecycle fitness

`test_capability_host_lifecycle.py` copies the production resource-free
validation module into a real local Terraform fixture using only built-in
`terraform_data` and `terraform_remote_state`. It verifies compatible same-name
saved plans, known mismatch rejection, unknown-inventory rejection during
plan, refusal of incomplete plans and rejection of targeted host plans.
The original host ID/input and parent input remain unchanged. No inherited
`create_before_destroy` flag or managed guard resource is added.

Deliberate destroy succeeds after restoring the last successful name and
parent inputs. This is native Terraform core evidence, not deployed AzAPI
behavior. Production host addresses, existing dependencies and consumers
remain intact, with an explicit read-only validation dependency added.

The bounded four-policy probe retains the unsafe resource-precondition and
variable-validation controls, the rejected propagated-lifecycle approach and
the selected plan-time alternative. It also reproduces destructive override
removal with an override-only guard and rejection with an always-active guard:

```powershell
python tests\probe_capability_host_lifecycle.py
```

Native Terraform checks effective names for every enabled managed host,
including defaults. A known mismatch is rejected by the existing host
preconditions. An unknown decision cannot become an instance key for the pure
module, so Terraform refuses an applicable plan before replacement.
Account-host inventory remains disabled under service-owned subnet injection.

Native parent reads use exact IDs from the shared native names, not managed
resource outputs. AzAPI 2.13.0's `ignore_not_found` parent reads distinguish
404 absence from failed reads. Existing parents require succeeded state and
complete host inventories. Unsupported pagination, malformed inventories,
multiple hosts, in-progress state or a different existing name fail closed.

For Bicep, the mandatory supported preflight precedes incremental provisioning.
Native callers must run it too, against their final parameter envelope and
selected environment, before preview/apply. The compiled project graph is
compared with its original baseline with only the two host-name expressions
normalized. Payloads, connections, dependencies and outputs remain exact.
Offline template validation is not a host-inventory check.

No preflight is a transaction lock. Use one writer, recheck before applying
saved plans and retain service singleton enforcement as the final race
boundary. Keep established custom inputs on subsequent runs. Do not remove
them to request generated names, and never delete a host to satisfy naming.

Check both hooks on Windows and Linux. Generic preflight skip options or
missing PowerShell must not bypass creation-only validation for an override.

## Live checks, with separate authorization

Use verified parent IDs and read-only inventory operations from
[research.md](research.md). For both providers verify fresh explicit hosts,
fresh injection, same-name reprovision and different-name rejection. Compare
before/after IDs, host count, subnet and connections. Do not delete/recreate a
host to test naming. This guide authorizes no Azure mutations.

**Scoped live evidence**: Bicep provisioning with generated and custom names
passed using the production Foundry modules. Identical reprovision retained
account, project, host and connection IDs, exactly one Succeeded host at each
scope and three service connections per project. The shared preflight accepted
the same custom names and rejected account and project renames separately.
Both project identities have the five expected resource-scoped ARM roles and
the Cosmos native database-scoped contributor role, including the Storage
owner workspace condition.

The real project-list API returns `account/project` as its name. Shared
preflight accepts that form only with the verified owning account and matching
resource ID. Focused regressions cover both providers and reject malformed
or mismatched qualified names.

Per maintainer direction, Terraform live, fresh injected acceptance and
full-stack coverage belong to release validation. No production or full-stack
deployment was performed in this disposable check.

## Documentation and reporting

Search `Azure/AI-Landing-Zones` for final input names and host terminology.
Update affected `resource-naming.md`, `configuration.md` and lifecycle guidance,
plus network guidance where automatic ownership needs explanation. Publish
only with shipped behavior.

Map every criterion to a test or separately identified live observation.
Report missing prerequisites and unverified scenarios. Compilation, mocks,
saved plans and this guide are not deployed provider-parity evidence.

The coordinated documentation is staged, not published, in
`Azure/AI-Landing-Zones`, branch `feature/foundry-capability-host-names`,
commit [`3f57b49`](https://github.com/Azure/AI-Landing-Zones/commit/3f57b495e5c6c90657ed47045436c0c24699dbe2).
The four changed pages are `resource-naming.md`, `configuration.md`,
`deployment-operations.md` and `network-isolation.md`. No documentation PR
was opened and published `main` remains unchanged.

### Requirement-to-evidence mapping

| Requirement | Local evidence and remaining boundary |
| --- | --- |
| FR-001, FR-002, FR-004, FR-006 | Python syntax/boundary tests, native Bicep host-name cases and 80 Terraform root/services runs cover independent and combined exact overrides, case, punctuation, null/empty, minimum/maximum length and invalid inputs |
| FR-003, FR-005 | Seven original native parent-name fixtures, 145 naming assertions, project graph baseline and exact root graph projection preserve generated names and parent/private-endpoint naming |
| FR-007 | Shared/native disabled-mode and injection rejection, mandatory hook blocks for both shells/providers. Full Bash custom-foundation rejection passed on its exact rerun |
| FR-008 | Shared input registry, both parameter seeds, composition/preparation/interface tests and native provider mode matrices. Live equivalence remains unverified |
| FR-009 | Original project graph retains payloads, connections, subnet bindings, identities, output shapes and dependency edges. Terraform adds a pure validation dependency, without parent lifecycle propagation, as accepted in ADR-0043 |
| FR-010, FR-011 | Cited service constraints in `research.md`, native injection gating and Python mode tests preserve service-owned names, reject explicit injected account names and do not create an extra account host |
| FR-012 | Four coordinated central documentation pages, staged at the linked commit. Publication waits for shipped behavior |
| FR-013 | Focused Python, native Bicep, Terraform, interface and hook cases cover the agreed input/mode matrix. The final complete Bicep rerun passed all 26 scripts after the assertion correction |
| FR-014 | This evidence separates compilation, mocks, built-in Terraform execution and unverified live Azure scenarios |
| FR-015 | No runtime implementation, runtime keys, App Configuration keys, component pins, outputs, data stores, RBAC or network ownership additions. `manifest.json` and the provider lock file are unchanged |
| FR-016 | Exact scoped inventories reject mismatched/in-progress/ambiguous observations, same-name cases pass, and the production-module fixture retains the original ID and parent input after deferred-plan rejection |
| SC-001 | Offline cases cover both providers. Bicep live generated/custom hosts have the exact expected names and one host per parent |
| SC-002 | Bicep identical live reprovision retained parent/host/connection IDs. No-override naming/graph regressions and Python zero-inventory tests pass. Terraform live remains part of release validation |
| SC-003 | Invalid syntax, boundaries and unsupported modes reject locally. The complete Bash custom-foundation rejection passed on its exact rerun, without relaxing the timeout |
| SC-004 | Equivalent supported native/adaptation cases pass offline. This is not a deployed parity claim |
| SC-005 | Supported-service feasibility is cited and both native implementations retain automatic injected account ownership. Fresh injected Azure acceptance is unverified |
| SC-006 | Operators' configuration and recovery guidance is staged in the central documentation branch. It is not published or a claim that the feature has shipped |
| SC-007 | Bicep live same-name preflight/reprovision passed and account/project rename attempts were rejected without inventory changes. Native Terraform fixture cases cover unknown-inventory plan rejection and incomplete-plan refusal |

`.specify/extensions.yml` contains `hooks: {}`. No before/after implementation
hook is registered.
