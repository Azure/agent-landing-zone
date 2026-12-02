# Research: Custom Foundry capability-host names

## Preserve generated defaults and separate the overrides

**Decision**: Add independent optional names. Preserve
`chagent${replace(parentName, '-', '')}` for explicitly created hosts when
no override is supplied. Do not change parent naming or private endpoints.

**Rationale and repository evidence**: Both host resources in Bicep's
`modules/ai-foundry/foundry/modules/project/main.bicep` and Terraform's
`main.foundry.tf` use that pattern. Bicep's typed Foundry module and Terraform's
`foundry_agent_network_injection` gate suppress explicit account-host creation
when the agent subnet is injected. Terraform's `services.tftest.hcl` already
tests injection, isolation without injection and disabled projects.

**Alternatives considered**: Parent-name or private-endpoint overrides were
rejected because they name different resources and do not provide independence.

## Use documented constraints for explicit operator names

**Decision**: Nonempty explicit names must match
`^[a-zA-Z0-9][a-zA-Z0-9_-]{0,254}$`. Preserve supplied case and punctuation.
Null and empty string mean no override. Whitespace is not an unset value.

**Rationale**: The pinned references specify that pattern, or 1..255
characters. A parent project's unrelated length limit must not be copied.

**Sources**:

- [Account host, 2025-07-01-preview](https://learn.microsoft.com/en-us/azure/templates/microsoft.cognitiveservices/2025-07-01-preview/accounts/capabilityhosts)
- [Project host, 2025-07-01-preview](https://learn.microsoft.com/en-us/azure/templates/microsoft.cognitiveservices/2025-07-01-preview/accounts/projects/capabilityhosts)

Microsoft's sample uses an `@` convention for automatic account hosts. Those
are not operator overrides. Do not rename or reject a live service-owned
name by applying this explicit-input regex to inventory.

**Alternatives considered**: Sanitization, lowercasing and truncation were
rejected because they can silently defeat an organizational naming policy.

## Preserve the automatic injected account host

**Decision**: Reject a nonempty account-host override with agent-subnet
injection and preserve automatic creation.

**Rationale**: No supported public naming selector was found for that path.
A general host PUT accepting a resource name does not authorize renaming the
singleton or creating a second host.

**Evidence**:

- The [account reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.cognitiveservices/2025-06-01/accounts)
  documents `networkInjections` scenario, subnet and managed-network fields,
  not a capability-host name selector.
- The [capability-host concept](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/capability-hosts)
  states that each account and project can have only one active host. A
  different name at the occupied scope conflicts.
- Microsoft's [private-network standard-agent sample](https://github.com/microsoft-foundry/foundry-samples/blob/main/infrastructure/infrastructure-setup-bicep/15-private-network-standard-agent-setup/README.md)
  describes the implicit `{accountName}@aml_aiagentservice` account host from
  `networkInjections.scenario='agent'` and avoids a second explicit host.
- Existing Terraform source records a subnet-mismatch failure when an explicit
  account-host PUT does not preserve the service-managed binding.

**Conclusion**: Supported safe custom naming for the automatic path is not
established. Reject that combination. This is a conservative support boundary,
not proof of impossibility in every service version. No API upgrade is proposed.

**Alternatives considered**: Racing automatic creation, blind adoption, subnet
changes and deletion/recreation violate the issue's safety boundaries.

## Enforce creation-only naming

**Decision**: Reject a different requested name when a host already occupies
the selected scope. Permit repeated same-name provisioning only with
compatible configuration.

**Rationale**: The user explicitly chose creation-only naming during
`speckit-clarify`. The concept page documents unsupported configuration updates:
same name and same configuration returns the existing resource, changed
configuration is rejected, and a different name at an occupied scope conflicts.

The concept page documents read-only inventory:

```text
GET {accountResourceId}/capabilityHosts?api-version=2025-06-01
GET {projectResourceId}/capabilityHosts?api-version=2025-06-01
```

Verify response shape, pagination and provisioning state. Unreadable,
incomplete or transient results are not absence. Pin chosen read contracts
in tests rather than assuming every API version behaves identically.

**Alternatives considered**: A service 409 alone is too late for Terraform
destroy-before-create. Ignoring name changes hides input. Permanent destroy
protection breaks teardown. Use scoped inventory plus native ordering safety.

## Reuse focused shared validation and both hook variants

**Decision**: Use a focused deployment validation/preflight module and the
existing resolver, input-type registry and both preProvision hooks. Keep Azure
resource creation in IaC.

**Rationale**: `config/deployment/postgresql.py` separates offline validation
from Azure-aware creation-intent checks. Existing hook calls demonstrate
failure propagation. Verified deployment metadata already has Foundry parent
slots. Reuse mechanisms, not PostgreSQL locks or service-specific bindings.

## Clarification coverage

One question was asked and answered: overrides are for initial creation,
and changing an existing host's name is rejected.

| Category | Status |
| --- | --- |
| Functional scope and behavior | Resolved |
| Domain and lifecycle | Resolved |
| Operator interaction and errors | Clear |
| Nonfunctional quality attributes | Clear |
| Integrations and dependencies | Clear |
| Edge cases and failures | Clear |
| Constraints and tradeoffs | Clear |
| Terminology | Clear |
| Completion signals | Clear |
| Placeholders | Clear |

The requirements checklist moved from 12/16 to 16/16 after that answer.
Input identifiers and internal mechanics remain design proposals for review.

## Evidence limitations

Research used repository source, public Microsoft documentation and
Microsoft-maintained samples. No live Azure resource was queried or changed.
This does not prove deployed equivalence, boundary-length acceptance,
native replacement ordering or concurrency safety. Those remain explicit
implementation fitness checks, not unresolved permission to weaken scope.
