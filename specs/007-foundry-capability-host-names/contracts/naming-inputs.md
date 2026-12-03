# Proposed Contract: Foundry capability-host naming inputs

These are proposed identifiers for design review, not approved user choices
or currently shipped settings.

| Native Bicep / Terraform input | azd placeholder | Default |
| --- | --- | --- |
| `aiFoundryAccountCapabilityHostName` | `AI_FOUNDRY_ACCOUNT_CAPABILITY_HOST_NAME` | Unset |
| `aiFoundryProjectCapabilityHostName` | `AI_FOUNDRY_PROJECT_CAPABILITY_HOST_NAME` | Unset |

## Input normalization

- Both native inputs are optional strings. Null and empty string select the
  legacy generated/default path.
- Root `main.parameters.json` exposes explicit `${NAME=}` placeholders. Both
  adapters resolve once. Native Terraform uses camelCase variables without an
  ARM parameter envelope.
- Nonempty explicit names match `^[a-zA-Z0-9][a-zA-Z0-9_-]{0,254}$`.
- Whitespace is invalid, not silently trimmed. Preserve case, hyphens and
  underscores. Never truncate or repair a supplied name.
- Do not apply operator-input validation to the service's automatic host name.

## Mode contract

| Host | Explicit creation | Agent-subnet injection | Host disabled |
| --- | --- | --- | --- |
| Account | Override accepted for initial creation | Nonempty override rejected | Nonempty override rejected |
| Project | Override accepted for initial creation | Supported if project host is enabled | Nonempty override rejected |

Use the actual agent-subnet injection decision, not just `networkIsolation`.
Isolation without injection retains the explicit account-host option.
Backing-resource prerequisites and existing creation flags remain authoritative.

## Creation-only guard

Verify the selected parent and query its inventory before honoring an override.
An existing different name rejects the request. An existing same name permits
idempotent provisioning with compatible configuration. Do not import, rename,
delete, rebind or recreate a host.

Identify the affected input and safe recovery without dumping raw inventory,
credentials or private environment values. Authentication errors, 403,
unexpected 404, malformed responses, uncertain bindings and in-progress hosts
must not become success-shaped absence.

Both hook variants require shared preflight. Native Terraform additionally
needs inventory preconditions and safe replacement ordering. Direct Bicep
deployment requires the documented preflight and incremental mode. Singleton
rejection is a final race boundary, never permission to delete the old host.

ADR-0043 implements native Terraform safety with a resource-free plan-time
barrier, not a parent lifecycle policy. It checks every enabled managed host's
effective explicit or generated name, including when overrides are omitted.
Clearing an established custom input must reject, not delete and recreate the
host. The maintainer approved these additional native inventory reads.
Unknown inventory blocks an applicable plan. Restore the last successful host
and parent inputs before deliberate teardown after a rejected change.

## Unchanged contracts

- Root output names, schemas and count remain unchanged.
- Project-host ID consumers use the actual effective resource ID.
- No new App Configuration key or application runtime setting.
- No parent ID, private endpoint, connection, subnet, identity, lock or retry
  changes.
- Provider locks, module pins and component-version combination stay unchanged.

## Error categories

Invalid syntax, inactive host capability, service-managed ownership, occupied
scope with a different name and unverified inventory/binding are distinct
actionable errors. Reject before operations dependent on the rejected host.
