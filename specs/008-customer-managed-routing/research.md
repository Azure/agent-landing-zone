# Research: Customer-managed routing for existing VNet deployments

- **Date**: 2026-12-11
- **Issue**: [#967](https://github.com/Azure/agent-landing-zone/issues/967)
**Status**: Proposed design. No infrastructure implementation has been changed.

## Existing routing behavior

The existing network-isolation check treats a disabled local firewall as
requiring either an external next-hop IP or an existing route-table ID:

- Bicep computes `_hasExternalEgress` and `_hasExistingRouteTable` in
  `infra/bicep/main.bicep`. Its `_validatedAzureFirewallSku` expression fails
  when isolation is on, the local firewall is off, and both routing inputs are
  empty (`main.bicep`, around lines 1273-1286).
- Bicep creates a local route table whenever network isolation is enabled and
  no existing route-table ID is supplied (`main.bicep`, around line 1289).
  The default route is separately gated on a local firewall or supplied
  next-hop. The subnet module is only invoked for subnet creation when
  `deploySubnets` is enabled (`main.bicep`, around lines 1498, 1647-1686, and
  1852).
- Terraform's `terraform_data.network_contract` has the equivalent explicit
  egress precondition (`infra/terraform/main.networking.tf`, around lines
  251-259). Its `network_route_table` local is enabled for isolation whenever
  no external route-table ID is supplied, even if subnets are not managed
  (`main.networking.tf`, around lines 20-21 and 407-435).
- Shared preflight raises `EXTERNAL_EGRESS_REQUIRED` for every isolated,
  firewall-off configuration without either external routing input
  (`scripts/infra/Invoke-PreflightChecks.ps1`, around lines 435-453).
- Existing regressions already cover the missing-egress failure and explicit
  routing mutex in `infra/tests/scripts/Invoke-PreflightChecks.Tests.ps1` and
  `infra/terraform/tests/networking.tftest.hcl`.

The issue's exact mode is the existing VNet plus customer-managed subnet case.
The deployment does not create subnet resources when `deploySubnets=false`.
The change must therefore bypass only the missing-egress requirement and avoid
creating the unused local route table in a new deployment. It must not bypass
other subnet, private endpoint, public-access, delegation, or service-endpoint
validation.

## Existing-deployment lifecycle

An existing Terraform deployment can have a local route table and default route
in state because it previously supplied a next-hop IP. When the input is
removed and the configured module/resource count becomes zero, Terraform plans
to destroy tracked resources that are no longer in configuration. The current
source has no automatic state-aware distinction between a new deployment and
such an existing state.

The user selected a one-time state handoff: back up Terraform state, remove only
the route-table and route entries from state before applying, preserve the
Azure resources, and transfer their management to the customer. This leaves no
Terraform-managed route resource in a new customer-managed deployment while
avoiding implicit deletion for an existing deployment. The exact addresses must
be verified from the affected environment's `terraform state list`. Never
execute this operation against an environment without explicit authorization.

Bicep uses incremental deployment behavior. Omitting the route-table module
from a later template does not by itself delete the deployed resource. Confirm
that behavior for the implementation and do not claim live route persistence
from compiled-template tests.

This transition has a provider-specific operational step. Its scope and impact
are disclosed in the issue, specification, proposed ADR, and central operator
guidance. It is not evidence that the two providers have identical state
mechanics.

## Alternatives considered

### Scoped customer-managed mode

Recognize only the four specified settings with both external routing inputs
absent. Permit provisioning, skip local routing-resource creation for new
deployments, and report customer-owned routing as informational. This meets
the issue without waiving safeguards in other modes. Existing Terraform
deployments use the approved state handoff.

### Keep explicit egress as a universal requirement

This retains the current validation and is safe for accelerator-managed
networking, but still rejects deployments where the customer owns all subnet
routing. It does not meet the issue.

### Permit missing egress for all firewall-off isolated modes

This is broader than requested and could allow deployments with accelerator-
managed subnets to proceed without a routing owner. It weakens the current
egress safeguard and is rejected.

### Do not change

No compatibility risk, but the requested customer-managed subnet deployment
remains blocked.

## Documentation and validation findings

Searches of `Azure/AI-Landing-Zones` identified these central user/operator
pages that describe relevant settings or behavior:

- `docs/agent-landing-zone/configuration.md`
- `docs/bicep/parameterization.md`
- `docs/bicep/how-to-deploy.md`
- `docs/bicep/deployed-resources.md`

`infra/tests/README.md` documents the current checks. The relevant commands are
the shared preflight Pester test, compiled firewall/networking Bicep contracts,
Terraform native networking tests, and the complete offline contract runner.
The repository pins Bicep 0.42.1 for compiled contracts and Terraform 1.13.0
for CI. These checks do not require Azure credentials, but they do not prove
deployed Azure connectivity or parity.

## Decisions and remaining limits

- No new public input or output is needed. The mode uses existing inputs only.
- Explicit next-hop and existing route-table selections retain existing
  behavior and mutual-exclusion validation.
- The customer-managed informational message belongs in shared preflight.
- No application runtime, data-storage, identity, or component-version change
  is in scope.
- Live validation is not part of this plan and requires separate environment
  selection and authorization.
