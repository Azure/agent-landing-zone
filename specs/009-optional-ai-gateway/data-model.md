# Gateway configuration and lifecycle model

This is a conceptual cross-repository contract. Exact wire formats,
configuration publication details, and metadata schema changes require
coordinated implementation review.

## Gateway selection

| Field | Rule |
|---|---|
| `AI_GATEWAY_ENABLED` | Boolean; default `false`. False preserves direct model routing. True selects native Azure AI Gateway routing for supported model inference. |
| ownership mode | `new` or `existing` when enabled. Ignored when disabled. |
| endpoint and resource ID | Both required for `existing`; validate correspondence, access, and configured model routes without mutation. |
| model configuration | Native Gateway endpoint and supported model aliases are required when enabled. Verify each required chat/embedding operation before support is claimed. |
| backend network | `backend.subnet` is relevant only for private Gateway-to-backend connectivity. If supplied, it must be delegated to `Microsoft.App/environments` and be in the Gateway region. Do not infer a CIDR size. |
| runtime configuration mode | `appConfig`, `containerEnv`, or `none` per the existing platform contract. Support only a secure equivalent; fail explicitly if required settings cannot be provided securely. |
| legacy selector | Any supplied `AI_GATEWAY_TYPE` value is invalid and fails with an actionable migration message. It is not translated. |

Do not add sensitive values to selection or metadata. APIM service is not an
Agent LZ Gateway type. No subnet is created, redelegated, or altered.

## Model route

A route identifies the model operation, Gateway endpoint, model alias,
authentication, and verified capability. The enabled route covers Orchestrator
and MCP NL2SQL model inference only. An unsupported or unverified operation
fails without direct fallback.

Foundry IQ Search-to-model remains direct. MCP/Toolbox tool discovery and
invocation remain on their existing transport and authorization path.

## Policy and telemetry

A policy contains a requested model limit only when configured and supported.
An unsupported request fails; absence of a configured limit does not imply
unlimited service quota. A call record contains call outcome and available
caller, workload, agent, model, and token dimensions. Default records exclude
sensitive content.

## Lifecycle

| Transition | Required result |
|---|---|
| disabled to disabled | Preserve direct model behavior without creating or contacting a Gateway. |
| disabled to new | Provision only after prerequisites and ownership are established. |
| disabled to existing | Verify an administrator-configured Gateway without changing it. |
| enabled to disabled | Stop Gateway model calls and preserve a workload-created Gateway; cleanup is separate and explicit. |
| existing Gateway route update | Verify administrator-owned routes without changing the Gateway or its network. |
| retry or partial failure | Report actual progress and retry safely without adopting or changing an unowned Gateway. |

Provider state semantics must not relax ownership or retention requirements.

## Configuration migration

`AI_GATEWAY_ENABLED` is the canonical single enablement setting and defaults
to false. The proposed `AI_GATEWAY_TYPE` selector was not shipped on the
current `develop` baseline. Reject any supplied legacy value; do not map
`none`, `aiGateway`, or `apim`. APIM configuration belongs to the separate AI
Gateway Landing Zone.
