# ADR-0044: Permit customer-managed routing for reused VNet subnets

**Status:** Proposed<br>
**Date:** 2026-12-11<br>
**Owners:** Agent Landing Zone maintainers

## Context

Issue #967 asks to deploy into an existing VNet and customer-managed subnets
without requiring an external next-hop IP or an existing route-table ID when
network isolation is enabled, subnet creation and the local firewall are
disabled. Today both infrastructure providers and shared preflight require one
of those routing inputs for every isolated, firewall-off deployment.

The change affects only routing validation and routing-resource ownership for
that exact mode. It must not weaken safeguards for accelerator-managed
networking or imply that successful configuration validation proves customer
connectivity.

Affected repositories are `Azure/agent-landing-zone` and the coordinated
operator documentation in `Azure/AI-Landing-Zones`. Runtime components,
component pins, identity, application data, and output contracts are out of
scope.

Priorities, in order:

| Characteristic | Fitness measure |
| --- | --- |
| Customer network ownership | A new deployment in the exact mode creates no accelerator-owned firewall, route table, route, or subnet routing association |
| Egress safety | Every isolated mode outside the exact customer-managed case retains its existing routing guard |
| Provider parity | Bicep, Terraform, and shared preflight agree on the accepted mode and explicit-routing behavior |
| Upgrade safety | Existing routes remain in Azure during the documented Terraform state handoff and are not destroyed by the reviewed plan |
| Operator clarity | Preflight and central documentation state customer responsibility and do not claim connectivity verification |

## Alternatives considered

### Option A: Exact customer-managed mode

Accept only when network isolation and existing VNet are enabled, subnet
creation and the local firewall are disabled, and both external routing inputs
are absent. Do not create routing resources for a new deployment. Report the
mode as informational. Preserve explicit routing behavior and the existing
egress guard elsewhere.

- Benefits: supports the requested BYO network topology without inventing an
  accelerator-owned route or weakening other modes.
- Costs and risks: the customer owns routing, DNS, egress, and applicable
  security controls. Deployment success cannot validate those systems.
- Security and identity: no identity changes. Existing private networking and
  subnet validation remain. An absent declaration is not treated as missing
  routing in this one mode.
- Operational consequences: the preflight message and central docs must
  describe the responsibility boundary.
- Component compatibility: no runtime component, output, or manifest pin
  changes.
- Reversibility: mode detection is limited to existing inputs and can be
  removed without a public parameter migration.

For existing Terraform deployments that previously created a local route table
from a next-hop, the user selected a one-time state handoff. Back up state,
remove only the verified route-table and route entries before apply, keep the
Azure resources, and transfer ongoing ownership to the customer. New
deployments need no handoff. The exact addresses must be read from state, not
guessed. Bicep incremental deployments preserve resources omitted from a later
template without a state operation.

### Option B: Keep the explicit-egress requirement

- Benefits: retains current failure behavior for every isolated deployment.
- Costs and risks: continues to block customers who manage all subnet routing
  themselves and does not meet issue #967.
- Security and identity: preserves current safeguards without change.
- Operational consequences: operators must provide an input the accelerator
  does not use to manage their subnets.
- Component compatibility: no changes.
- Reversibility: no migration required.

### Option C: Waive egress requirements for all firewall-off isolated modes

- Benefits: fewer required inputs for a broad range of deployments.
- Costs and risks: permits missing egress ownership even when the accelerator
  creates or manages subnets, exceeding the issue scope and weakening the
  current safeguard.
- Security and identity: can leave accelerator-managed workloads without an
  explicitly selected egress owner.
- Operational consequences: users could mistake successful deployment for
  working connectivity.
- Component compatibility: requires broad changes to provider and preflight
  validation.
- Reversibility: narrowing the accepted matrix later could break deployments.

### Do not change

- Benefits: no deployment, state, documentation, or compatibility impact.
- Costs and risks: the requested customer-managed subnet deployment remains
  blocked.

## Decision

**Proposed**: choose Option A. The exact customer-managed scenario bypasses only
the missing-egress validation and does not create routing resources for new
deployments. Existing subnet, public-access, delegation, service-endpoint,
firewall-conflict, and explicit-route validations remain in force.

The user selected preservation for existing Terraform deployments. The approved
transition requires a state backup and a one-time state handoff before applying
the no-input configuration. The route table and route remain in Azure and
become customer-managed. The handoff is not automatic and must be documented
with a plan review step. This provider-specific operational difference must be
approved as part of this ADR before implementation.

## Consequences

### Positive

- Customers with existing VNet and customer-managed subnets are not forced to
  declare an egress mechanism that the accelerator will not manage.
- New deployments do not create an unused local route table in this mode.
- Existing egress safeguards and explicit routing selections remain intact.
- Operators receive a clear statement about customer routing responsibility.

### Negative or accepted

- The accelerator does not verify customer routing, DNS, or outbound
  connectivity in this mode.
- Existing Terraform deployments require a careful state handoff before the
  input is removed. If an operator skips it, Terraform may plan to delete
  tracked routing resources.
- After state handoff, the customer owns ongoing configuration and lifecycle
  of the preserved route table and route.
- Bicep and Terraform have different state mechanics. The externally visible
  preservation outcome must still be equivalent and tested to the extent
  possible offline.

## Adoption and migration

Update Bicep, Terraform, shared preflight, regressions, and central operator
documentation in the coordinated change. No runtime component coordination,
manifest update, or data migration is required.

For existing Terraform environments only, back up state, inspect the
environment's actual state addresses, remove only the route-table module and
default-route entries before applying, and review the plan for unexpected
deletes. Do not run a state command against a live environment without explicit
authorization. Bicep incremental deployments do not need this step.

Rollback by restoring the prior configuration and its verified state backup
before any deliberate Azure cleanup. Do not restore or edit state blindly.

## Compliance verification

- Terraform tests assert the exact accepted mode, absent route-resource graph
  for new deployments, explicit-routing behavior, and guard behavior outside
  the mode.
- Compiled Bicep contracts assert the equivalent resource conditions and
  preserve relevant subnet checks.
- Shared preflight tests assert the informational result, no missing-egress
  error in the exact mode, and unchanged failures elsewhere.
- The Terraform transition procedure requires a state backup and a reviewed
  plan without route-resource destruction.
- Offline checks are not live Azure connectivity or deployed parity evidence.

## Documentation impact

Update relevant current-behavior pages in `Azure/AI-Landing-Zones`, including
the configuration, parameterization, deployment, and deployed-resources pages
identified by the documentation search. Explain the exact input combination,
customer responsibilities, no connectivity guarantee, and Terraform state
handoff for existing environments. Do not add a release-comparison block or
duplicate product documentation in this repository.

## Review trigger

Revisit this ADR if operators require the accelerator to retain ongoing
ownership of the legacy route table, if state handoff proves unsafe or
unworkable, if another mode needs missing-egress acceptance, or if provider
behavior changes from incremental Bicep deployment or Terraform state handling.
