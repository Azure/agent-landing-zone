# Proposed gateway contract

This document defines acceptance boundaries, not shipped configuration keys or
an approved wire schema. The implementation must resolve and version its exact
parameter, output, metadata and consumer shapes before use.

## Selection matrix

| Type | Mode | Required outcome |
|---|---|---|
| `none` | `new` or `existing` | No gateway resource or route. Preserve existing behavior. Mode is ignored. |
| `aiGateway` | `new` | Create an authorized workload-specific standalone gateway and verified supported routes. |
| `aiGateway` | `existing` | Validate supplied endpoint and resource ID and administrator-configured routes without mutation. |
| `apim` | `new` | Create an authorized workload-specific instance and verified supported routes. Standard v2 is the initial private reference path. |
| `apim` | `existing` | Validate supplied endpoint and resource ID and administrator-configured routes without mutation. |

All rows must be exercised in both Bicep and Terraform. Reject unknown
selections, inconsistent IDs/endpoints, unavailable permissions, unsupported
requested policies and unsafe runtime configuration. An unsupported or
unvalidated required route must not be presented as working.

## Runtime publication and identity

When enabled, consumers receive a verified gateway route and the associated
authentication information through the selected supported configuration
mode. Standard App Configuration publication uses label `agent-lz`. Preserve
existing direct settings when type is `none`. Gateway type is not a substitute
for `DEPLOY_MODEL_DEPLOYMENTS`.

The contract separates agent-to-gateway, gateway-to-model and gateway-to-MCP
credentials, token audiences and authorization. Gateway-side provider
credentials must not reach agent configuration. Never treat a claimed user
header or a service identity as proof of end-user authorization.

## Resource lifecycle and network

The deployer owns only the new workload gateway. Administrators retain
ownership of existing gateways and their routes. Selecting `none` retains a
previous workload gateway, or fails before any deletion if retention cannot
be guaranteed. No automatic re-delegation of reused or occupied subnets is
permitted. Private DNS, inbound private access and outbound integration must be
proven independently for each product.

## Observability and evidence

Calls and outcomes are required, subject to implemented fail-closed checks.
Optional dimensions are recorded when supported. No content or secret is
included by default. Offline contracts prove behavior of the declared shapes
and compiled graphs. Live evidence proves model call, MCP discovery and MCP
invocation from the deployed agent through private DNS with public ingress
disabled. A blocked or public-only result is not private validation.
