# Contract: Private Endpoint Names

## Operator Input

The optional `privateEndpointNames` input is a JSON object mapping stable
logical endpoint keys to Azure Private Endpoint resource names. The azd
environment representation is `AZURE_PRIVATE_ENDPOINT_NAMES`.

Example:

```json
{
  "storage": "pe-data-storage",
  "search": "pe-private-search",
  "foundry": "pe-ai-account"
}
```

The example keys are independent of their connected service resource names.
This input does not provision endpoints by itself. Existing deployment feature
flags and prerequisites continue to determine which endpoints are created.

## Supported Keys

Use the 16-key inventory in [data-model.md](../data-model.md), which maps each
Terraform endpoint collection entry to its Bicep creation path. The stable
`foundrySearch` key also covers Bicep's internal `aiFoundrySearch` entry.
Pinned AVM interfaces support explicit names for the AVM-owned Foundry Cosmos
and Key Vault endpoints. Keep their existing AVM creation paths and defaults.
Unknown keys are errors, not silently ignored input.

## Resolution

1. Parse the optional operator map once at the provider adapter boundary.
2. Reject invalid JSON, a non-object value, unknown keys, non-string values,
   invalid Azure names, and duplicate effective names within the target
   resource group.
3. For each enabled endpoint, use a nonempty override if supplied. Otherwise
   use its exact current generated name.
4. Preserve all existing endpoint behavior other than its resource name.
5. Empty maps and omitted inputs preserve defaults. Valid overrides for
   disabled endpoints do not enable them.

## Azure Name Constraints

`Microsoft.Network/privateEndpoints` names are 2-64 characters. They must
start with an alphanumeric character, contain only alphanumerics, underscores,
periods or hyphens, and end with an alphanumeric character or underscore.
Source: [Azure resource naming rules](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/resource-name-rules).

## Derived Network Interface Names

Preserve the current provider-specific `customNetworkInterfaceName` behavior.
Terraform derives `nic-<effective endpoint name>` for both endpoint
collections. Bicep derives that name for application endpoints, PostgreSQL,
AMPLS and Foundry Search. Bicep's AVM-owned Foundry account, storage, Cosmos
and Key Vault endpoints do not set a custom NIC name and retain their AVM/Azure
default. Where a custom NIC name is explicitly derived, validate the resulting
`Microsoft.Network/networkInterfaces` name and uniqueness in the endpoint
resource group's scope. Azure allows 1-80 characters, the same alphanumeric,
underscore, period and hyphen character set, an alphanumeric first character,
and an alphanumeric or underscore last character. The current `nic-`
derivation is 6-68 characters for valid endpoint names.

## Outputs and Previews

Terraform plans and Bicep what-if previews must display the effective private
endpoint names. Do not add or change deployment outputs or output schemas.

## Compatibility and Lifecycle

- No override preserves existing generated names.
- Custom names are supported when an endpoint is first created.
- Renaming a previously provisioned endpoint is unsupported. Changing an
  existing Terraform endpoint name can destroy and recreate it. In Bicep
  incremental deployments, a new name can create another endpoint while the
  old one remains. Do not treat either behavior as a migration workflow.
- Do not use Bicep Complete mode as an endpoint cleanup mechanism.
- No output contract, service name, subnet, private-link connection, DNS
  integration, permissions, identity or runtime application setting changes.
