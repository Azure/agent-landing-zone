# ADR-0044: Configure custom private endpoint names

**Status:** Accepted<br>
**Date:** 2026-12-12<br>
**Owners:** Agent Landing Zone maintainers

## Context

Issue #968 asks operators to name accelerator-owned private endpoints
independently of their connected services. The same capability must work in
Bicep and Terraform, preserve existing names when not configured, and cover
both centrally composed and service-module-created endpoints. The operator
explicitly selected custom names at first creation and excluded migration of
already provisioned endpoints to avoid adding migration and cleanup behavior.

An Azure private endpoint resource name is 2–64 characters, starts with an
alphanumeric, and may contain alphanumerics, underscores, periods and
hyphens. It must end with an alphanumeric or underscore. Azure identifies a
resource by its resource ID, which includes its name, so a different name
creates a different endpoint rather than renaming the existing endpoint in
place.

Terraform's AzAPI resource documentation says changing `name` destroys and
recreates the resource. Bicep what-if predicts the newly named endpoint as a
create, and an incremental deployment does not delete the old resource when
it is absent from the template. This feature does not implement migration or
cleanup for an already provisioned endpoint. Operators must not change its
configured name in an existing deployment. Complete mode is not an acceptable
cleanup mechanism because it can remove other resources outside this feature's
scope.

Affected repositories are `Azure/agent-landing-zone` and its coordinated
operator documentation in `Azure/AI-Landing-Zones`. No runtime component,
App Configuration setting, identity grant, service resource name, subnet,
network topology, or output contract should change.

Priorities, in order:

| Characteristic | Fitness measure |
| --- | --- |
| Compatibility | Omitted or empty overrides preserve every current generated endpoint name |
| Creation-time naming | Each new endpoint can receive its own name before first creation |
| Compatibility | Existing generated names remain unchanged when overrides are omitted |
| Provider parity | Bicep and Terraform accept equivalent logical overrides |
| Safe configuration | Invalid, unsupported, or duplicate effective names are rejected before endpoint changes |
| Network integrity | Existing target, subnet, permissions, connection settings and DNS integration remain unchanged |

The central Bicep and Terraform declarations currently derive custom network
interface names using `nic-` plus the private endpoint name. The feature must
preserve the existing derivation and validate its resulting Azure name and
resource-group uniqueness. The 2-64 character endpoint name rules combined
with the current four-character prefix produce a 6-68 character NIC name,
within the Azure network-interface 1-80 character limit.

## Alternatives considered

### Option A: Optional logical-name map for initial creation

Provide one optional map from stable logical endpoint identifiers to desired
names. Treat names as creation-time configuration. Renaming or migrating an
already provisioned endpoint is unsupported and out of scope.

- Benefits: Separates service and endpoint names, retains backward-compatible
  defaults, and avoids migration-specific inputs and cleanup workflows.
- Costs and risks: Operators cannot use the feature to rename an existing
  endpoint. Adding an override to an existing deployment is unsupported and
  can replace a Terraform endpoint or leave the old endpoint alongside the
  new one with Bicep incremental deployment.
- Security and identity: No new identity, permission or trust boundary is
  required. Existing private-link target authorization and network policies
  remain authoritative.
- Operational consequences: Operators set overrides before first endpoint
  creation. Existing deployments leave the override unset. Terraform plans
  and Bicep what-if must be reviewed, but this feature does not detect or
  prevent unsupported changes to an existing deployment.
- Component compatibility: The root input contract is adapted to Bicep
  parameters and native Terraform inputs; no runtime component changes.
- Reversibility: New deployments can be recreated with a different name.
  Changing the name in an existing deployment remains unsupported because
  provider replacement and cleanup behavior differ.

### Option B: Support staged endpoint migration

Add temporary retained-endpoint inputs and explicit provider-specific cleanup
to allow old and new endpoint resources to coexist.

- Benefits: Allows operators to migrate an existing deployment without
  immediate cleanup of the prior endpoint.
- Costs and risks: Adds configuration, provider-specific lifecycle handling,
  DNS coexistence checks, extra IP consumption and cleanup procedures.
- Security and identity: No new identity boundary.
- Operational consequences: Requires additional new behavior beyond the
  operator's stated request.
- Component compatibility: Increases cross-provider lifecycle complexity.
- Reversibility: Restoring prior state requires provider-specific cleanup.

### Do not change

Keep the current generated names.

- Benefits: No new configuration, replacement risk, temporary endpoint cost,
  or migration procedure.
- Costs and risks: Does not meet organizational naming needs and leaves
  operators dependent on source forks or service renames.

## Decision

**Adopt Option A.** The operator approved an optional map keyed by stable
logical endpoint identifiers, covering every accelerator-owned endpoint,
including optional and service-module-created endpoints. Overrides apply when
the endpoint is first created. Absent or empty values preserve current
generated names. Invalid names, unknown endpoint keys and duplicate effective
names in the destination resource group fail validation before endpoint
creation.

Renaming or migrating an already provisioned endpoint is not supported. Do not
add retained-name inputs, migration automation, or cleanup behavior. Operators
must leave overrides unset for existing deployments that use generated names.
Adding or changing an override in an existing deployment can cause Terraform
to replace the endpoint in one apply or Bicep incremental deployment to create
a second endpoint while leaving the old one behind. Document this difference
as an unsupported operation, not a safe migration path.

Preserve generated names, resource ownership, module pins, output contracts,
provider locks, and service-related network settings. Do not use Bicep Complete
mode to attempt cleanup.

## Consequences

### Positive

- Operators can follow endpoint naming standards without renaming services.
- Existing configurations retain their endpoint names.
- Custom endpoint names do not add lifecycle migration behavior.

### Negative or accepted

- Existing deployments cannot safely change endpoint names through this
  feature.
- Applying overrides to an existing deployment is unsupported and can result
  in provider-specific replacement or leftover-resource behavior.

## Adoption

1. Approve this ADR and complete the feature specification and implementation
   tasks before code changes. The spec-driven issue requires a specification
   pull request containing only `specs/008-private-endpoint-naming/` and this
   ADR, targeted to `develop`.
2. In a separate implementation change after that specification is merged,
   add and validate the shared inputs, complete logical endpoint inventory,
   and effective-name selection in Bicep, Terraform, and the azd adapters.
3. Keep the existing generated name when no override is supplied. Apply custom
   values when endpoints are first created, without changing endpoint targets,
   subnets, connection names, DNS configuration, or outputs.
4. Document that existing deployments must leave overrides unset if their
   endpoints were created with generated names. Changing an existing
   endpoint's configured name is unsupported and can result in provider-
   specific replacement or leftover-resource behavior.

## Compliance verification

- Compare the complete Bicep and Terraform endpoint inventory, including
  endpoints created inside AVMs/service modules and conditionally enabled
  endpoints.
- Verify existing custom network-interface name derivations remain valid and
  unique after applying each effective private endpoint name.
- Test omitted and empty overrides, every effective custom name, invalid
  names, unknown keys, duplicate names within the target resource group, and
  network-interface name validity.
- Verify new-deployment Terraform plans and Bicep what-if use the chosen
  effective names while leaving targets, subnets, connections, DNS settings,
  and outputs unchanged.
- Test/document that changing a configured endpoint name in an existing
  deployment is not supported. Do not claim that plans or what-if alone
  enforce this restriction.
- Run provider formatting, validation and contract tests, Bicep build/lint,
  shared deployment-input tests, and affected lifecycle hook tests.
- Preserve lock files and explicit module pins. Mocks, compilation and plans
  are not evidence of live Azure parity. Report live scenarios not exercised.

## Documentation impact

Update the relevant pages in the central `Azure/AI-Landing-Zones` documentation
source in the implementation change. Explain the override map, logical endpoint
keys, Azure name rules, unchanged defaults, and the creation-time-only scope.
State that renaming an endpoint in an existing deployment is unsupported, and
describe the Terraform replacement and Bicep leftover-resource risks. Do not
add product documentation to this repository.

## Review trigger

Reassess if Azure changes Private Endpoint naming constraints, Terraform or
AzAPI changes replacement behavior, operators require support for existing
endpoint migration, or a provider test shows differing behavior for newly
created endpoints.
