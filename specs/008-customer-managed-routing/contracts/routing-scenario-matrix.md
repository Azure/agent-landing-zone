# Routing Scenario Contract

This matrix describes the supported configuration behavior. It adds no input
or output parameter.

| Network isolation | Existing VNet | Accelerator creates subnets | Local firewall | External next hop | Existing route table | Expected result |
| --- | --- | --- | --- | --- | --- | --- |
| On | Yes | No | Off | Absent | Absent | Accept customer-managed routing. New deployments create no firewall, route table, default route, or subnet route association. Preflight reports INFO |
| On | Yes | No | Off | Present | Absent | Preserve the current explicit-next-hop behavior |
| On | Yes | No | Off | Absent | Present | Preserve the current existing-route-table behavior |
| On | Any | Any | Off | Present | Present | Reject the conflicting routing inputs |
| On | No | Any | Off | Absent | Absent | Preserve the current missing-egress failure |
| On | Yes | Yes | Off | Absent | Absent | Preserve the current missing-egress failure |
| On | Any | Any | On | Absent | Absent | Preserve the current local-firewall behavior |
| Off | Any | Any | Any | Absent | Absent | Preserve current non-isolated behavior |

## Existing Terraform deployment transition

When an existing Terraform deployment has an accelerator-created route table and
route from a previously supplied next-hop input, the operator must back up
state and remove the verified route-table and route entries from state before
applying the no-input customer-managed configuration. The Azure resources are
not deleted and become customer-managed. The operator must review the plan and
confirm it contains no destroy for these resources. This one-time state step is
not required for a new deployment.

## Invariants

- The customer-managed exception requires all four Boolean settings and both
  absent external routing inputs.
- Explicit routing input keeps the current behavior, including the mutual
  exclusion check.
- Existing subnet validations and public-access restrictions remain active.
- The informational result does not prove that customer routing, DNS, or
  outbound connectivity works.
