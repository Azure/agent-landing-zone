# ADR-0043: Validate capability-host creation intent before Terraform changes

**Status:** Accepted<br>
**Date:** 2026-12-02<br>
**Owners:** Agent Landing Zone maintainers

## Context

Issue #969 adds independent optional names for Foundry account and project
capability hosts. Names are creation-only. Repeating the existing name is
allowed, but a different name must not delete or replace the existing host.
Service-managed injected account hosts remain outside explicit naming.

The approved [implementation plan](../../specs/007-foundry-capability-host-names/plan.md)
requires separate architectural review for parent lifecycle changes. The
provisional Terraform implementation uses `create_before_destroy` on the two
existing host resources. Native execution proves that this protects the host
from deferred validation, but propagates the policy to dependencies, even
without custom names. This is not an accepted implementation detail.

Affected repositories are `Azure/agent-landing-zone` and its coordinated
operator documentation in `Azure/AI-Landing-Zones`. Runtime components,
component pins, host ownership and network topology are not being changed.

Priorities, in order:

| Characteristic | Fitness measure |
| --- | --- |
| Host preservation | A rejected rename retains the original host ID and input |
| Stable parent lifecycle | No new parent `create_before_destroy` flags or naming-related replacements |
| Fail-closed validation | Unknown, failed, ambiguous or mismatched inventory cannot authorize host replacement |
| Compatible operations | Same-name saved plans work and deliberate teardown remains possible |
| Bounded provider parity | Same input/mode contract, no injected-account takeover, no extra managed guard resource or external state store |

## Alternatives considered

### Option A: Retain create-before-destroy and accept its propagation

Keep the provisional host lifecycle policy and inventory preconditions.
Terraform can save a replacement plan with deferred inventory. Apply checks
the proposed host before destroying the original host.

- Benefits: the original host survives deferred rejection. The fixture
  permits deliberate destroy even with the rejected naming inputs.
- Costs and risks: the lifecycle policy propagates through dependencies and
  is stored in Terraform state. Future replacements of affected parents may
  be reordered, including deployments without a naming override.
- Operational consequences: the fixture's parent changed before the deferred
  host rejection. This policy is not a transaction around the entire graph.
  Acceptance would explicitly relax the approved parent-lifecycle boundary.
- Identity, network and compatibility: no new grants, network resources or
  component pins, but parent replacement behavior needs a complete plan review.
- Reversibility: removing the policy and applying cleared the inherited parent
  flag in the built-in fixture. That is not proof of safe live AzAPI rollback.
  Inspect state and the complete plan before any deployed reversal.

This is technically viable for host preservation only if maintainers accept
the broader lifecycle consequences and update the approved plan.

### Option B: Require a known inventory decision during plan

Use a small resource-free local module as a plan-time barrier. Its `for_each`
instance key is derived from the inventory decision, rather than a static key
with an unknown value. Unknown inventory therefore makes the plan invalid.
Keep explicit host inventory preconditions for known invalid observations.
Both host resources must depend on the barrier, including targeted host plans.
Do not set `create_before_destroy` on the hosts or their parents.

- Benefits: deferred inventory is rejected before an applicable saved plan
  exists. The fixture preserves both the original host ID and parent input,
  with no inherited parent lifecycle flag.
- Costs and risks: a deployment whose required inventory is unknown must stop
  and be planned again with stable inputs and a verifiable parent scope.
  Terraform's generic unknown-key diagnostic needs clear operator guidance.
- Operational consequences: same-name saved plans work. After a rejected
  change, restore the last successful inputs before deliberate teardown.
  The prototype rejects destroy using inconsistent pending inputs, but destroy
  succeeds with the original inputs. Do not prescribe `-target` or state edits
  to bypass the barrier.
- Identity, network and compatibility: the module contains no Azure resources,
  backend or additional provider. It reuses existing read-only inventories and
  adds no public output, grant, network destination or component pin.
- Reversibility: the barrier owns no managed state or Azure resources. Removing
  it does not migrate host addresses, but removing the safety boundary is not
  a supported recovery action. Roll forward a guard defect instead.

Fresh parents with verified absence can produce a known valid decision.
Whether all production AzAPI scenarios retain that property must be checked
after selection. The prototype is not an integrated or deployed provider test.

An additional boundary probe shows that switching this barrier off whenever
overrides are empty is unsafe: clearing an established custom input requests
the generated name, and Terraform can then delete and recreate the host.
Checking only nonempty overrides cannot protect that transition.

To preserve creation-only behavior without parent lifecycle propagation,
Option B must validate the effective name of every enabled Terraform-managed
host, including generated names. That adds native Terraform inventory reads
without overrides, changing the original zero-inventory optimization.
The maintainer explicitly approved these additional native reads. Read failures
fail the plan. Shared Python preflight retains its
no-override fast path. Bicep incremental deployment does not delete the old
host on this transition and does not require the Terraform-specific change.

### Rejected: Resource preconditions or variable validation alone

Both reject a known mismatch during plan. Neither protects the original host
when the inventory read is deferred. The real local fixture destroys the
original before the deferred failure. Moving the check into a variable is
therefore not a safe replacement for either viable option.

### Do not change

Defer the feature and retain existing generated names. This preserves current
lifecycle behavior and adds no read permission, latency or operational rule,
but does not satisfy the requested custom-name capability. Shipping only hook
validation would leave native Terraform calls without the required protection
and is not an acceptable shortcut.

## Evidence

The bounded probe uses Terraform 1.13.0 and only built-in `terraform_data` and
`terraform_remote_state`. It initializes local fixtures, never an Azure
backend or external provider. All names and state are synthetic.

```powershell
python tests\probe_capability_host_lifecycle.py
python -m pytest tests\test_capability_host_lifecycle.py --quiet
```

| Policy | Original host survives deferred rejection | Parent policy propagates | Deferred plan rejected | Destroy after restoring original inputs |
| --- | --- | --- | --- | --- |
| Create-before-destroy | Yes | Yes | No, rejection occurs during apply | Yes |
| Resource precondition alone | No | No | No | Yes |
| Variable validation | No | No | No | Yes |
| Plan-time barrier | Yes | No | Yes | Yes |

All four preserve the ID for a compatible same-name saved plan and reject a
known mismatched name during plan. The barrier also rejects a targeted host
plan with deferred inventory. An incomplete saved plan, if emitted, must be
refused by apply without changing the original host or parent.

These are native Terraform core observations, not live AzAPI or Bicep parity.
The general feature's offline evidence and outstanding acceptance are tracked
in [quickstart.md](../../specs/007-foundry-capability-host-names/quickstart.md).

## Decision

**Adopt Option B, including native inventory checks without overrides.** The
maintainer explicitly selected the barrier and approved the additional reads.
This preserves the approved
parent-lifecycle boundary while failing closed earlier. Its tradeoff is stricter
planning and recovery inputs, rather than a broader replacement policy.

Activate the barrier for enabled Terraform-managed hosts, not merely nonempty
overrides. Compare inventories with each host's effective explicit or generated
name. The selected resource-free module returns typed account/project decisions
to the existing host preconditions. Both resources depend on its expansion.
No new `create_before_destroy`, managed guard resource, external provider or
separate state store is introduced.

The approved provider difference is native Terraform inventory reads without
overrides. The shared Python no-override path remains unchanged. Bicep's
incremental ownership does not delete the original host when a custom input
is cleared, so its native lifecycle and preflight contract remain unchanged.
No provisional lifecycle policy was applied in Azure.

## Adoption and migration

1. Retain the separately recorded selection of the barrier and approval of
   native no-override inventory reads in this decision.
2. Integrate the selected policy in the existing Terraform host resources.
   Keep managed resource addresses, generated names and consumers unchanged.
3. Preserve the mandatory Python preflight in both hooks, and native Bicep's
   documented preflight plus incremental deployment. No Terraform policy
   authorizes service-owned account-host management in either provider.
4. Run integrated provider tests, deferred/saved-plan regressions, normal
   teardown and no-override state checks. Verify the supported fresh explicit
   and injected mode matrix, not only the isolated prototype.
5. Update the coordinated central documentation branch before release.
   Azure acceptance still requires a separately selected and authorized target.

No live platform migration has occurred. Roll forward defects in the selected
guard. Do not delete hosts, edit state or change resource ownership to make a
name pass.

## Compliance verification

Before adoption, preserve these assertions in the existing lifecycle tests:
original ID/input retained after rejection, compatible same-name saved plan,
unknown inventory behavior, no bypass by targeting a host, selected-policy
parent state, and teardown using the documented inputs. Keep the two unsafe
policies as negative controls in the bounded probe.

Verify independent/both/null/empty inputs, complete inventories, injection
ownership, fail-closed read errors, unchanged connections and subnet bindings,
and preservation of generated names when no overrides are supplied. Native
Terraform no-override inventory reads are explicitly approved. Keep the shared
Python no-override fast path and prove that clearing a custom input rejects
before host destruction.
Retain explicit pins, the provider lock file and the 64-output Bicep contract.

## Documentation impact

Update the staged central `resource-naming.md`, `configuration.md`,
`deployment-operations.md` and `network-isolation.md`. Option A must explain
propagated replacement ordering. Option B must explain plan-time rejection,
stable-input recovery and teardown. Do not publish unshipped behavior.

Both policies require the same scoped ARM read access as the proposed feature,
without automatically adding permissions. Neither introduces a paid resource
or a separate inventory store. ARM reads and their latency remain explicit.
Inventory is not a lock, and neither policy eliminates drift after a saved
plan. Recheck before apply and retain service singleton enforcement.

## Review trigger

Reassess before adoption, when Terraform core or AzAPI changes, if a production
scenario defers inventory, or if state/plan evidence shows parent lifecycle
drift, destructive ordering, a targeted-plan bypass or teardown regression.
