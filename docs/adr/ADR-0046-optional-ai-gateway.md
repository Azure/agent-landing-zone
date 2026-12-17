# ADR-0046: Optional workload AI gateway

**Status:** Proposed, not implemented or validated<br>
**Date:** 2026-12-14<br>
**Owners:** Agent Landing Zone maintainers<br>
**Related issue:** [#1023](https://github.com/Azure/agent-landing-zone/issues/1023)

## Context

Workloads need an optional gateway to govern access to models and MCP tools.
The gateway may be dedicated to the workload or an existing centralized
gateway. This decision covers the platform repository, the orchestrator and
MCP component repositories, and their coordinated documentation and releases.

The current platform can reserve an APIM outbound integration subnet and can
disable local model deployments. Neither establishes an end-to-end gateway
integration. Existing deployments must retain their behavior when no gateway
is selected.

Priorities are unchanged defaults, fail-closed authorization and routing,
private connectivity, Bicep and Terraform parity, and verifiable operations
without exposing sensitive content.

## Alternatives considered

### Optional Azure AI Gateway or API Management

Offer a workload-specific gateway or connect to an existing one. This supports
different platform needs without changing existing deployments by default.
It requires separate capability, authentication, networking, cost and
validation evidence for each gateway and coordinated component changes.

### Support only one gateway product

This reduces implementation and validation effort, but does not support both
new AI Gateway deployments and existing APIM investments. It is not selected.

### Do not change

Retain direct connections and existing external configuration. This avoids
gateway cost and new dependencies, but does not deliver the requested
end-to-end governance and gateway integration.

## Decision

Select the optional two-product approach, subject to the issue's specification
and validation. Use gateway type `none`, `aiGateway` or `apim`, with `none`
as the default. Support `new` workload-specific and `existing` centralized
gateway modes. Recommend Azure AI Gateway for new AI workloads when a gateway
is enabled, and APIM for workloads with existing APIM investments or required
APIM capabilities.

APIM Standard v2 is the initial private reference path. Include Premium v2
only after its networking mode is specified and validated. Azure AI Gateway is
also in scope, including its preview private networking. If its private test
cannot run, record it as blocked, never as passed.

Support both isolated and non-isolated deployments, with their own security
requirements and validation. Public connectivity is not evidence of private
connectivity.

### Identity and authorization

- Agent to gateway: use Microsoft Entra ID and managed identity where
  supported. Block an unsupported path until a safe alternative is decided.
- Gateway to model: prefer managed identity. Allow a protected provider
  credential when the provider requires it. Do not provide backend credentials
  to the agent.
- Gateway to MCP: preserve the user's identity where tool authorization
  depends on it. Otherwise use managed identity where supported. Block
  undecided authentication alternatives rather than weakening authorization.
- If a required MCP integration is unsupported or unvalidated, block that path
  with an actionable error. Do not silently route directly to the MCP server.

These are desired security contracts, not claims that a particular product,
provider or MCP transport already supports them. Confirm the exact token
audiences, delegation, credentials, roles and behavior for each path.

### Ownership and configuration

The workload deployer configures a new workload-specific gateway. An existing
gateway is configured by its administrator. Deployment verifies the supplied
integration and reports missing prerequisites without automatically changing
that gateway or its network. The exact permissions and verification mechanism
remain to be specified.

Publish runtime configuration through App Configuration in the standard mode.
Define equivalent safe configuration for the other supported runtime
configuration modes. If a mode cannot provide the required configuration
securely, block it explicitly rather than silently reverting to direct access.
No gateway-specific runtime keys, credential formats or output shapes are
selected by this ADR.

### Limits and observability

Expose request, token and cost limits where the selected gateway supports
them. Reject an explicitly requested unsupported limit. Do not impose new
generic limit values by default. Operators remain responsible for configuring
the limits their workload needs, in addition to existing organizational or
service limits.

Require call and outcome records. Capture workload, agent, model, tool and
token dimensions where supported and document unavailable dimensions. Do not
log sensitive content by default. A cost report is not an enforced cost limit.

## Networking constraints and evidence

The existing `ai-gateway-subnet` reservation is for APIM Standard v2 outbound
integration and must not be automatically re-delegated when reused or
occupied. Microsoft documents `Microsoft.Web/serverFarms` for Standard v2
and `Microsoft.ApiManagement/service` for Premium v2 outbound integration.
Premium v2 VNet injection is a separate mode. The Premium v2 wording in
[ADR-0027](ADR-0027-architecture-subnet-layout.md) must be reconciled in the
coordinated specification and implementation. It is not evidence that Premium
v2 currently works with the existing reservation.

For a new standalone Azure AI Gateway with private routing, use a dedicated,
configurable subnet delegated to `Microsoft.App/environments`, or an
explicitly supplied compatible subnet. Use a separate subnet for the inbound
private endpoint. Private routing and inbound Private Link are preview
capabilities. Inbound Private Link requires subscription enablement.
Verify DNS, region, subnet, NSG, firewall and identity prerequisites for the
selected product and actual deployment.

Sources: [APIM outbound integration](https://learn.microsoft.com/en-us/azure/api-management/integrate-vnet-outbound),
[APIM inbound private endpoint](https://learn.microsoft.com/en-us/azure/api-management/private-endpoint),
and [Azure AI Gateway private networking lab](https://azure.github.io/aigateway/labs/18-private-networking/).
The sources describe service capabilities, not validation of this repository.

## Consequences

The default has no gateway cost or routing change. Enabling a gateway adds
service cost, operational ownership, identities, configuration and networking.
Gateway features, regional availability and preview requirements differ.
Neither existing-gateway mode nor disabling local model deployments alone
proves that model or MCP traffic is governed by a gateway.

Preserving user authorization takes precedence over service-identity
fallback. Unknown support for identity forwarding or telemetry is a validation
gap, not permission to weaken the contract.

## Adoption and migration

Complete the issue's Spec Kit workflow before implementation, including the
remaining capability and contract questions. Coordinate Bicep and Terraform,
deployment hooks, runtime components and documentation. Identify compatible
component commits or tags and validate the combination before updating the
release manifest.

For existing deployments, keep `none` as the default. Enable a gateway only
after its backend registrations, authorization, network paths and runtime
configuration are ready. Changing the selection to `none` stops gateway
use but retains a workload-created gateway for separate explicit removal.
If safe retention cannot be guaranteed, block the change without deleting the
gateway. Rollback must restore the prior coordinated runtime
configuration and compatible components without deleting shared gateways or
changing their network. Review private endpoint and managed resource ownership
before reversing a new-gateway deployment. Detailed migration and recovery
steps remain part of the specification.

## Compliance verification

- Offline contracts cover both providers and all gateway type and mode
  combinations, including unchanged `none` behavior, invalid inputs and
  unsupported requested limits.
- Authorization tests cover denied callers, credential isolation and
  preservation of user-specific MCP permissions, including failure paths.
- For each gateway, validate from the deployed agent a model call, MCP tool
  discovery and an MCP tool call using private DNS with public ingress disabled.
  The private integration is not complete or validated until all three pass.
  Code may be prepared and reviewed while private validation is blocked.
- Validate the supported non-isolated scenario separately. A public smoke
  test, compilation, mocked tests or a successful deployment does not establish
  private end-to-end parity.
- Verify telemetry fields and redaction, applicable limits, migration and
  rollback, and the exact cross-repository component versions.

## Documentation impact

Update the central `Azure/AI-Landing-Zones` documentation with product
selection, setup, identity, network prerequisites, preview status, limits,
telemetry, costs, migration and verified limitations. This ADR records a
proposed decision, not shipped behavior.

## Review trigger

Review before implementation and again when preview networking, gateway
authentication, MCP support, supported APIM networking modes, cost controls
or regional availability change.
