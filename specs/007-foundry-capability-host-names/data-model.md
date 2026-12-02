# Data Model: Capability-host naming decisions

This feature adds deployment configuration, not application records.

## NamingRequest

| Field | Type and constraint |
| --- | --- |
| `NamingRequest.accountOverride` | Optional string. Null/empty is absent. Otherwise matches `^[a-zA-Z0-9][a-zA-Z0-9_-]{0,254}$` without repair. |
| `NamingRequest.projectOverride` | Optional string with the same independent constraint as `NamingRequest.accountOverride`. |
| `NamingRequest.effectiveName` | Existing generated default, exact valid explicit name, or service-owned name. |
| `NamingRequest.mode` | Derived enum: explicit, service-managed or disabled. |

## ParentIdentity

| Field | Type and constraint |
| --- | --- |
| `ParentIdentity.accountId` | Verified selected account ARM ID, including subscription and resource group. |
| `ParentIdentity.projectId` | Verified project ARM ID under that account when a project is selected. |

Names do not authorize adoption or select another environment. Resolve actual
provider targets or verified deployment metadata, not arbitrary aliases.

## HostInventory

| Field | Type and constraint |
| --- | --- |
| `HostInventory.parentId` | One verified `ParentIdentity` account or project scope. |
| `HostInventory.entries` | Complete paginated read-only observations with resource ID, returned name and provisioning state. More than one active host is an error. |
| `HostInventory.status` | Derived enum: absent, present or unverified. Unreadable, malformed, conflicting or in-progress observations are unverified, never absent. |

No persistent inventory store, credentials or application setting is added.

## Decision transitions

| Mode and observation | Override | Result |
| --- | --- | --- |
| Explicit, no existing host | Absent | Existing generated default |
| Explicit, no existing host | Valid | Create with exact name |
| Explicit, compatible existing host | Same name | Reprovision without rename |
| Explicit, occupied scope | Different name | Reject, no replacement |
| Service-managed account host | Absent | Preserve service management |
| Service-managed account host | Nonempty | Reject unsupported input |
| Disabled host path | Nonempty | Reject unused input |
| Any path | Invalid nonempty name | Reject input |
| Required inventory cannot be verified | Supplied override | Reject uncertainty |

Same-name acceptance does not permit service-unsupported configuration updates.
Inventory and provisioning are separate operations. Native ordering must
protect an existing host if inventory becomes stale between those steps.
