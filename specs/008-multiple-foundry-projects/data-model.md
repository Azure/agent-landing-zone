# Data Model: Multiple Foundry projects per deployment

## Foundry resource

The existing accelerator-managed parent. It owns the account-level capability host and contains the existing primary project plus additional projects. All projects in this feature share its resource-level controls and backing services.

## `AdditionalProjectDefinition`

An operator input representing one additional project.

| Field | Type | Constraints and behavior |
|---|---|---|
| `name` | string | Required. 2-64 characters. First character must be alphanumeric. Remaining characters must be alphanumeric, `.`, `_`, or `-`. Names are case-insensitive and unique under the Foundry resource. Must not match the primary project name. |
| `displayName` | string | Optional. If omitted, use the project name. |
| `description` | string | Optional. If omitted, use the project name. |

The collection defaults to empty. Supplying an additional project requires the Foundry account and project deployment to be enabled. Duplicate and name conflicts must be rejected before project resources are changed.

## Foundry project resource

One Azure child resource under the Foundry resource. Each project has its own system-assigned identity and project endpoint. New additional projects carry an accelerator ownership tag used only to discover and retain resources during Terraform planning. The primary project's existing tags and identity contract remain unchanged.

| Field | Source | Behavior |
|---|---|---|
| `resourceId` | Azure resource ID | Stable identity of the project child resource. |
| `endpoint` | Foundry project endpoint | Project-scoped endpoint. Additional projects are not application runtime targets in this feature. |
| `principalId` | System-assigned identity | Used for platform-required resource grants only. |
| `ownershipTag` | Infrastructure | Stable marker on accelerator-created additional projects. Never use it to adopt unrelated projects. |

## `AdditionalProjectOutput`

The `DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects` entry for a project in the current input list.

| Field | Type | Constraints and behavior |
|---|---|---|
| `name` | string | Azure project name from `AdditionalProjectDefinition.name`. |
| `resourceId` | string | Full ARM resource ID for the child project. |
| `endpoint` | string | Project-scoped endpoint. |
| `principalId` | string | UUID of the system-assigned project identity. |

## Capability host

When Agent Service is enabled, each project has a project-level capability host referencing that project's Cosmos, Storage, and Search connection names. Those connections point to the existing shared resources. The account-level host remains a single resource and follows the current selected network mode. A project host is not inferred from or inherited from the account host.

Additional project host names are deterministic from their project names. Existing account and primary-project host name inputs retain their current meaning and apply only to their current scope.

## Project role assignments

Platform-only grants associated with a project identity and the shared backing resource scopes. Customer user/group RBAC is not part of this entity's lifecycle or this feature.

## Deployment metadata

The existing primary-project descriptor remains unchanged. Its `additionalProjects` list describes projects in the current configuration and includes `name`, `resourceId`, `endpoint`, and `principalId`. A project omitted later remains an Azure child resource and is retained by both providers, but is not part of the current output list.

## Project lifecycle

```text
Not configured -> Configured -> Created and accelerator-tagged
                                    |
                                    | omitted from later input
                                    v
                              Retained in Azure
                                    |
                                    | separate explicit decommission process
                                    v
                                  Deleted
```

Omission alone must not trigger the final transition. Decommissioning is outside this feature and must be explicit. Terraform must discover the complete set of tagged projects before it constructs resource instances. A failed or incomplete inventory is an error, never an empty set.
