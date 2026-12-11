# Data Model: Customer-managed routing for existing VNet deployments

This feature introduces no application data, persisted records, schemas, or
resource identifiers. `RoutingSelection` below is a conceptual grouping of
existing deployment configuration fields, not a stored entity.

The selected routing mode is derived from these `RoutingSelection` fields:

| Field | Required value for customer-managed routing |
| --- | --- |
| `RoutingSelection.networkIsolation` | `true` |
| `RoutingSelection.useExistingVNet` | `true` |
| `RoutingSelection.deploySubnets` | `false` |
| `RoutingSelection.deployAzureFirewall` | `false` |
| `RoutingSelection.hubIntegrationEgressNextHopIp` | Empty |
| `RoutingSelection.hubIntegrationExistingRouteTableResourceId` | Empty |

Existing Terraform state is not a new domain entity. For a deployment
transitioning from an explicit next-hop, the operator performs the approved
one-time state handoff so the existing Azure route table and route remain in
place and become customer-managed.
