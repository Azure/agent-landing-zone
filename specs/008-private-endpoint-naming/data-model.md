# Data Model: Private Endpoint Naming

## Private Endpoint

An accelerator-owned network resource linking a service to a private network.

| Field | Meaning |
| --- | --- |
| `logicalKey` | Stable configuration identifier independent of service resource names |
| `currentGeneratedName` | Existing provider-generated default, unchanged by this feature |
| `effectiveName` | Nonempty configured override, otherwise the exact existing generated name |
| `derivedNicName` | Existing provider-derived custom NIC name, where configured; its prefix and derivation remain unchanged |
| Service target | Existing private-link target resource ID; unchanged |
| Subnet | Existing selected subnet; unchanged |
| Connection | Existing private-link connection name and group IDs; unchanged |
| DNS integration | Existing zone-group and private DNS configuration; unchanged |
| Deployment scope | Existing provider-specific target resource group and subscription |

## Private Endpoint Name Override

An optional mapping of stable logical endpoint keys to custom Azure Private
Endpoint names. Each entry has a `logicalKey` and a `name`. The map is
deployment configuration and is not persisted as application data.

| Field | Constraint |
| --- | --- |
| `logicalKey` | Must match one supported stable key in the inventory below |
| `name` | Optional string; empty uses the current generated name. A nonempty value is 2-64 characters, starts with an ASCII alphanumeric, contains only ASCII alphanumerics/underscores/periods/hyphens, and ends with an ASCII alphanumeric or underscore |

## Effective Name

| Field | Constraint |
| --- | --- |
| `effectiveName` | Use the nonempty override for the endpoint's `logicalKey`, or the exact existing generated name when omitted or empty |

## Derived Network Interface Name

The current central Bicep and Terraform endpoint declarations set the custom
NIC name to `nic-` followed by the effective endpoint name. Preserve existing
provider-specific derivations for other endpoints after reconciling the pinned
AVM interfaces.

| Field | Constraint |
| --- | --- |
| `derivedNicName` | Where explicitly derived, the resulting name must satisfy the `Microsoft.Network/networkInterfaces` rules and be unique in the endpoint resource group's scope |

Azure permits network-interface names of 1-80 characters, using alphanumerics,
underscores, periods and hyphens, starting with an alphanumeric and ending
with an alphanumeric or underscore. With the current `nic-` prefix and a valid
private endpoint name, the derived name is 6-68 characters and uses only
permitted characters. Unique endpoint names also yield unique NIC names when
the same prefix is used.

### Logical key inventory

These are the current Terraform logical keys. The implementation phase must
reconcile every key against Bicep resources and the pinned AVM interfaces
before accepting this inventory as complete.

| Key | Current logical endpoint |
| --- | --- |
| `postgresql` | Application PostgreSQL |
| `durableTask` | Durable Task Scheduler |
| `storage` | Application storage blob |
| `cosmos` | Application Cosmos DB |
| `search` | Application AI Search |
| `keyVault` | Application Key Vault |
| `appConfig` | App Configuration |
| `containerApps` | Container Apps environment |
| `acr` | Application Container Registry |
| `speech` | Speech service |
| `ampls` | Azure Monitor Private Link Scope |
| `foundrySearch` | Foundry Search |
| `foundryStorage` | Foundry storage blob |
| `foundry` | Foundry account |
| `foundryCosmos` | Foundry Cosmos DB |
| `foundryKeyVault` | Foundry Key Vault |

## Validation Rules

- An omitted or empty value uses the exact current generated name.
- A nonempty name is 2-64 characters, begins with an ASCII letter or digit,
  contains only ASCII letters, digits, underscores, periods or hyphens, and
  ends with an ASCII letter, digit or underscore.
- Logical keys not in the supported inventory are rejected.
- Effective names for enabled endpoints in the same target resource group
  must be unique.
- Preserve existing custom NIC-name derivations. Validate any explicitly
  derived NIC name against Azure's network-interface rules and ensure
  uniqueness in the target resource group.
- A valid key for a disabled endpoint does not enable or create that endpoint.
- An override does not alter service names, endpoint targets, private-link
  connection names, subnet assignments, DNS group names or outputs.
- Bicep and Terraform change previews show effective endpoint names. Existing
  deployment output contracts remain unchanged.
- Custom values are supported at endpoint creation. Renaming an endpoint in
  an existing deployment is unsupported and has provider-specific risks.

## Relationships

- One endpoint-name map can contain overrides for zero or more logical keys.
- Each enabled logical endpoint resolves to one effective name.
- Each endpoint retains its existing target service, subnet, private-link
  connection and DNS configuration.
