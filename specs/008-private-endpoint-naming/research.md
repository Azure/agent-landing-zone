# Research: Private Endpoint Naming

## Decisions

### Input contract

- Decision: Use optional `privateEndpointNames` values keyed by stable logical
  endpoint identifiers, with `AZURE_PRIVATE_ENDPOINT_NAMES` as the azd-facing
  JSON setting.
- Rationale: One map is easier to maintain than a separate environment
  variable or parameter for every endpoint, and the same logical keys can be
  passed to both providers.
- Alternatives considered: A separate name parameter per endpoint; a map
  with keys derived from service resource names. Separate parameters expand
  the public contract for each new endpoint. Service-derived keys would
  couple operator configuration to resource names that the feature is meant
  to decouple.

### Scope and lifecycle

- Decision: Apply custom values when accelerator-owned endpoints are first
  created. Do not add migration, retained-endpoint, or cleanup inputs.
- Rationale: The maintainer chose to keep this change focused on naming new
  endpoints and explicitly excluded renaming existing endpoints.
- Alternatives considered: Staged dual-endpoint migration, direct replacement,
  or no custom naming. Staged migration adds provider-specific retention and
  cleanup complexity. Direct replacement does not preserve old connectivity.

### Existing endpoint behavior

- Decision: Document changing the name of an already-provisioned endpoint as
  unsupported. Keep existing generated names when the override is omitted.
- Rationale: Terraform's AzAPI resource destroys and recreates when its `name`
  changes. Bicep what-if predicts creation of the new resource, and an
  incremental deployment does not delete the old endpoint absent from the
  template. `create_before_destroy` does not provide delayed cleanup because
  it still removes the old endpoint in the same apply.
- Alternatives considered: Add staged retention and targeted cleanup, or
  accept those provider behaviors as supported. Both extend scope or leave
  operators exposed to inconsistent lifecycle outcomes.

### Azure naming rules

- Decision: Validate names against the Azure `Microsoft.Network/privateEndpoints`
  rules: 2–64 characters, alphanumeric first character, alphanumeric,
  underscore, period or hyphen characters, and alphanumeric or underscore last
  character.
- Rationale: The resource provider's published naming restrictions define
  the valid boundary, not the stricter conventions used by some ALZ resource
  names.
- Alternatives considered: Restrict names to lowercase alphanumeric and
  hyphen. That is stricter than Azure and blocks valid organizational names.
- Decision: Preserve existing custom network-interface name derivations and
  validate their effective names.
- Rationale: The central Bicep and Terraform declarations set
  `customNetworkInterfaceName` to `nic-` plus the endpoint name. Azure allows
  network-interface names of 1-80 characters with alphanumerics, underscores,
  periods and hyphens, beginning with an alphanumeric and ending with an
  alphanumeric or underscore. A valid endpoint name therefore produces a
  valid 6-68 character `nic-` name. Unique effective endpoint names with the
  same prefix also produce unique NIC names.
- Alternatives considered: Leave the derivation unchecked or change NIC
  naming as part of this feature. Neither is needed to support custom
  endpoint names, and changing the derivation expands scope.

### Provider and adapter implementation

- Decision: Keep one shared logical input contract, adapt the environment JSON
  once to native Bicep parameter values and Terraform map values, then select
  effective names at the existing resource declarations. Validate unknown
  keys, syntax and duplicate effective names before provisioning.
- Rationale: `scripts/preProvision.ps1` and `.sh` select the provider and
  compose deployment inputs. `config/deployment/composition.py` builds the
  Bicep parameter document, while `config/deployment/terraform_inputs.py`
  converts inputs into native Terraform values. Both adapters need equivalent
  handling and must reject malformed JSON rather than silently ignore it.
- Alternatives considered: Duplicate environment-variable parsing in
  Bicep/Terraform hooks, or use service names as the endpoint names. The
  former duplicates behavior across PowerShell and shell. The latter fails
  the feature goal.

### Outputs and previews

- Decision: Require Bicep what-if and Terraform plan previews to show effective
  private endpoint names without adding or changing deployment outputs.
- Rationale: The feature changes an infrastructure resource name, which is
  visible in provider previews. Existing deployment output contracts do not
  expose private endpoint names, and changing them is outside the requested
  naming scope.
- Alternatives considered: Add endpoint names to deployment metadata outputs.
  That expands an output contract without being needed to create or preview
  the endpoint.

### Endpoint inventory

- Decision: Derive the supported logical key set by reconciling all
  accelerator-owned Private Endpoint resource declarations in both providers,
  including optional endpoints and endpoints nested in service modules.
- Rationale: The current Terraform inventory is split between application
  and Foundry maps in `infra/terraform/main.networking.tf`; Bicep uses a mix
  of the central `privateEndpoints` aggregator, standalone modules, and
  service modules. Partial inventory would violate provider parity.
- Alternatives considered: Only expose centrally composed endpoints, or
  silently accept arbitrary keys. The first omits accelerator-owned
  endpoints; the second permits typos and makes unsupported configuration
  appear successful.

## Source evidence

- Azure resource naming rules:
  <https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/resource-name-rules>
- Azure Bicep what-if behavior:
  <https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deploy-what-if>
- AzAPI `azapi_resource` name replacement behavior:
  <https://registry.terraform.io/providers/Azure/azapi/latest/docs/resources/resource>
- Terraform lifecycle replacement ordering:
  <https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle>
- Existing provider inventory:
  `infra/terraform/main.networking.tf`,
  `infra/bicep/main.bicep`,
  `infra/bicep/modules/networking/private-endpoints.bicep`,
  `infra/bicep/modules/ai-foundry/`.
- Existing adapter boundaries:
  `main.parameters.json`,
  `config/deployment/composition.py`,
  `config/deployment/terraform_inputs.py`,
  `config/deployment/input_types.py`,
  `scripts/preProvision.ps1`,
  `scripts/preProvision.sh`.

## Risks to resolve during implementation

- Confirm the exact endpoint inventory and stable logical keys against the
  pinned AVM module interfaces and the compiled Bicep template before
  implementing. The Bicep source includes service-module-owned endpoints
  whose effective resource names must not be missed.
- The creation-only limitation cannot be enforced merely by a plan or
  template parameter. A custom name added to an existing deployment remains
  unsupported and may have the provider-specific behavior stated above.
- Local plans, compilation and contract tests do not establish live DNS or
  deployed Azure parity. Report live checks not run.
