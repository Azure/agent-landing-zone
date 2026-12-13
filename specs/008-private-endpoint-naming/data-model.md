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

Terraform sets the custom NIC name to `nic-` followed by the effective
endpoint name for both endpoint collections. Bicep's standalone and central
endpoint modules derive the same name for application endpoints, PostgreSQL,
AMPLS and Foundry Search. Bicep's AVM-owned Foundry account, storage, Cosmos
and Key Vault endpoints do not set a custom NIC name, so preserve the AVM/Azure
default for those endpoints.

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

The 16 stable keys below reconcile the Terraform endpoint collections with
every accelerator-owned Bicep endpoint, including service-module-owned
endpoints. Bicep calls its dedicated Foundry Search endpoint `aiFoundrySearch`
internally; the public key remains `foundrySearch` in both providers.

| Key | Bicep owner and current name source | Terraform owner |
| --- | --- | --- |
| `postgresql` | Standalone endpoint module; `pe-<PostgreSQL name>` | `network_application_endpoint_specs` |
| `durableTask` | Central endpoint aggregator; `pe-dts-<resource token>` | `network_application_endpoint_specs` |
| `storage` | Central endpoint aggregator; `pe-<storage name>` | `network_application_endpoint_specs` |
| `cosmos` | Central endpoint aggregator; `pe-<Cosmos name>` | `network_application_endpoint_specs` |
| `search` | Central endpoint aggregator; `pe-<application Search name>` | `network_application_endpoint_specs` |
| `keyVault` | Central endpoint aggregator; `pe-<Key Vault name>` | `network_application_endpoint_specs` |
| `appConfig` | Central endpoint aggregator; `pe-<App Configuration name>` | `network_application_endpoint_specs` |
| `containerApps` | Central endpoint aggregator; `pe-<Container Apps environment name>` | `network_application_endpoint_specs` |
| `acr` | Central endpoint aggregator; `pe-<registry name>` | `network_application_endpoint_specs` |
| `speech` | Central endpoint aggregator; `pe-<Speech name>` | `network_application_endpoint_specs` |
| `ampls` | Standalone endpoint module; `pe-<AMPLS abbreviation><resource token>` | `network_application_endpoint_specs` |
| `foundrySearch` | Central endpoint aggregator for `searchServiceAIFoundry`; `pe-<Foundry Search name>` | `network_foundry_endpoint_specs` |
| `foundryStorage` | Storage helper AVM input explicitly names `pe-<storage name>-blob` | `network_foundry_endpoint_specs` |
| `foundry` | Foundry account AVM endpoint; `pep-<account name>-account` | `network_foundry_endpoint_specs` |
| `foundryCosmos` | Cosmos AVM endpoint default `pep-<account name>-Sql-0` | `network_foundry_endpoint_specs` |
| `foundryKeyVault` | Key Vault AVM endpoint default `pep-<vault name>-vault-0` | `network_foundry_endpoint_specs` |

The pinned Bicep AVM interfaces accept an explicit `privateEndpoints[].name`
for the Foundry Cosmos and Key Vault endpoints. The Foundry Search service and
Foundry storage helper are created through their existing central/helper
paths, so no duplicate endpoint is introduced. Foundry Cosmos and Key Vault
retain their AVM-generated names when an override is absent or empty.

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
