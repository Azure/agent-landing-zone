# Research and capability gates

Evidence checked on 2026-12-14. Product documentation describes Azure
capabilities, not proof that this repository or its pinned runtime combination
supports a route. An evidence gap is a blocker for the affected implementation
or support claim, not permission to weaken the specification.

## Gateway products and ownership

**Decision**: Support optional standalone Azure AI Gateway and APIM with `new`
or administrator-configured `existing` ownership. Default to `none`.

**Rationale**: Both products address different operator needs. Existing
gateway owners retain their configuration and network. Disabling a managed
gateway retains it or fails before deletion.

**Alternatives considered**: One product only reduces scope but excludes a
requested product. Direct calls only do not provide the requested governance.

**Evidence**: [Azure AI Gateway concepts](https://learn.microsoft.com/en-us/azure/ai-gateway/concepts)
describes `Microsoft.ApiManagement/aigateways`, separate management and
runtime access, model providers and aliases, and federated MCP servers.
Registration does not deploy a model.

**Gate**: Specify and demonstrate non-destructive ownership and retention in
both providers, including Terraform removal from configuration, retries,
rollbacks and collision with unowned resources. No solution or state store is
assumed. If retention cannot be proven, stop and request a revised design.

## Model paths and authentication

**Decision**: Separate agent-to-gateway from gateway-to-backend authentication.
Use Entra ID and managed identity where supported, and allow a protected
gateway-side backend credential only when the model provider requires it.

**Evidence**: [Foundry gateway connections](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/ai-gateway)
documents Foundry project managed identity for both gateway products, with
separate runtime permissions. Availability of Foundry's standalone gateway
integration is rolling out. Its model routing depends on endpoint protocol,
model, region and configuration. It states that bring-your-own-model is not
currently supported with the Microsoft Copilot harness.
[APIM unified model API](https://learn.microsoft.com/en-us/azure/api-management/unified-model-api)
documents a GA v2 Chat Completions entry point and managed-identity backend
authentication. This does not establish that the pinned orchestrator uses a
compatible protocol or that an APIM v2 Responses route is available.

**Gate**: Verify the exact deployed runtime, identity principal, token audience,
model protocol, endpoint path and region for each route. In particular, verify
non-Foundry agent identities against standalone gateway and the actual
Responses/Chat Completions requirements. Do not silently downgrade protocols,
use backend provider keys in agents or infer complete support from a sample.

## MCP and user authorization

**Decision**: Preserve user permissions where required, use managed identity
otherwise when supported, and block unsupported or unvalidated MCP paths.

**Evidence**: [APIM MCP security](https://learn.microsoft.com/en-us/azure/api-management/secure-mcp-servers)
documents Entra token validation, explicit authorization-header forwarding
and credential-manager-based outbound authentication. It does not by itself
prove a secure on-behalf-of exchange for this workload.
[Azure AI Gateway concepts](https://learn.microsoft.com/en-us/azure/ai-gateway/concepts)
states that callers of a shared backend connection use that connection's
permissions, so shared service access must not be represented as per-user
authorization.

The currently pinned `agent-app-mcp` commit
`2219436035d1eedb02c730dc7fdb1b1eaeed613e` validates Entra application tokens
and rejects an `scp` claim in `src/shared/auth.py`. The pinned orchestrator
commit `fee2993e67af1dd390c5f19e062e77362f39d7c4` separately acquires an MCP
managed-identity token and does not forward inbound `Authorization` in
`src/connectors/mcp_client.py`. Its native config binds managed Toolbox to
the configured Foundry project in `src/native/config.py`. These observations
do not establish downstream end-user access behavior or gateway compatibility.

**Gate**: For each MCP path, demonstrate actual principals, scopes, transport,
token audiences and the authorization boundary through gateway and backend.
Prove positive and negative access for two users with different source
permissions. Do not forward a token to the wrong audience or replace delegated
authorization with a shared connection. If evidence or support is missing,
the affected route remains blocked.

## Private networking

**Decision**: APIM Standard v2 is the initial private reference path.
Premium v2 requires a separately specified and validated mode. Standalone
private routing and inbound Private Link are included as preview.

**Evidence**: [APIM outbound integration](https://learn.microsoft.com/en-us/azure/api-management/integrate-vnet-outbound)
specifies `Microsoft.Web/serverFarms` for Standard v2 and
`Microsoft.ApiManagement/service` for Premium v2, with VNet injection a
different mode. [APIM inbound private endpoint](https://learn.microsoft.com/en-us/azure/api-management/private-endpoint)
documents combining Standard v2 outbound integration and inbound private
endpoint, and requires a private endpoint before public access is disabled.
[Standalone private networking lab](https://azure.github.io/aigateway/labs/18-private-networking/)
describes preview private routing via `Microsoft.App/environments` and inbound
Private Link requiring subscription access.

**Gate**: Validate subnet size, region, subscription, delegated and private
endpoint subnet separation, DNS, NSG, firewall, identity and actual private
paths. Correct ADR-0027's Premium v2 wording during implementation. Do not
change delegation of an occupied or reused subnet. Without preview enablement,
record standalone private validation as blocked.

## Limits, costs and telemetry

**Decision**: Reject unsupported requested limits, configure no new generic
limit by default, require call and outcome records, and expose available
attribution dimensions without sensitive content by default.

**Evidence**: [APIM token limit policy](https://learn.microsoft.com/en-us/azure/api-management/llm-token-limit-policy)
documents token rate and quota behavior, including estimation for streaming,
per-gateway counters and possible temporary overshoot under concurrency.
[Azure AI Gateway concepts](https://learn.microsoft.com/en-us/azure/ai-gateway/concepts)
describes estimated model spend and a required telemetry destination, but
does not establish the policy schema or a hard billing limit.

**Gate**: Verify actual request, token and cost enforcement and attribution
per product and version, including counting semantics and concurrent requests.
Do not equate estimates or reports with hard cost caps. Validate call/outcome
capture and explicitly list unavailable fields. Never log sensitive prompt,
tool content or credentials by default.

## Rollout and evidence

**Decision**: Prepare and review code with blocked tests disclosed, but do not
report private integration complete or validated until the deployed agent
passes a model call, MCP discovery and MCP invocation through private DNS with
public ingress disabled for each gateway.

**Alternatives considered**: Public smoke tests and offline contract tests
provide useful narrower signals, but cannot prove private DNS, routing, RBAC or
deployed gateway parity. A blocked private test is not a successful one.

**Gate**: Validate both providers, both ownership modes, non-isolated and
private paths, exact component versions, upgrade and rollback. Component
rollout order, compatible commits and the final manifest pin require actual
implementation evidence.
