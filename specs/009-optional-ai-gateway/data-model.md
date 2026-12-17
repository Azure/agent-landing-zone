# Gateway configuration and lifecycle model

This is a conceptual contract. Exact wire names, formats, API versions and
metadata schema changes require coordinated implementation review.

## Gateway selection

| Field | Rule |
|---|---|
| type | `none`, `aiGateway` or `apim`. Default `none`. |
| mode | `new` or `existing` for enabled gateways. Ignored for `none`. |
| endpoint and resource ID | Both required for `existing`. Validate syntax, correspondence, access, routing and ownership without mutation. |
| network | Isolated or non-isolated. Validate product-specific prerequisites. |
| runtime configuration mode | `appConfig`, `containerEnv` or `none` per existing platform contract. Support only when a secure equivalent can be established. |

`none` does not imply that disabling local model deployment creates a gateway.
Do not add sensitive values to selection or metadata.

## Gateway route

A route identifies the product, backend kind (model or MCP), backend identity,
gateway endpoint, required authentication and capability status. MCP routes
also identify tool authorization and whether user delegation is required.
Treat absent or unverified required capability as blocked, not supported.

## Policy and telemetry

A policy includes a requested limit kind and value only when configured.
Each product and policy combination must be checked for real enforcement.
An unsupported request fails, and absence does not mean an unlimited Azure
service quota. A call record contains call and outcome and available caller,
workload, agent, model, tool and token dimensions. Default records exclude
sensitive content.

## Lifecycle

| Transition | Required result |
|---|---|
| `none` to `none` | Preserve existing behavior without gateway resources. |
| `none` to `new` | Provision only after valid prerequisites and ownership are established. |
| `none` to `existing` | Verify an administrator-configured gateway without modifying it. |
| `new` to `none` | Stop using the gateway and retain it. If retention cannot be proven, fail before deletion. Removal is a separate explicit operation. |
| `existing` to `none` | Stop using it without modifying or deleting it. |
| Product or ownership-mode change | Require a documented, non-destructive migration and a verified target before cutover. Do not assume the previous gateway can be deleted. |
| Retry or partial failure | Report actual progress and retry safely without adopting or changing an unowned gateway. |

State retention, simultaneous cutover and recovery mechanisms are design
questions. Provider-specific state semantics must not relax the invariant.
