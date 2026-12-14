# ADR-0045: Add projects without changing the primary Foundry binding

**Status:** Accepted<br>
**Date:** 2026-12-12<br>
**Owners:** Agent Landing Zone maintainers

## Context

Issue #966 asks one Agent Landing Zone deployment to create multiple Foundry projects under one Foundry resource. The current primary project must remain compatible with existing application components. The user approved an additive project collection, shared Storage/Search/Cosmos resources, project-level hosts when Agent Service is enabled, platform-required identity grants only, and no customer user/group RBAC. Additional projects remain infrastructure resources and do not become runtime targets.

The user also approved retaining projects omitted from later configuration. Bicep incremental deployments leave omitted children in Azure. Terraform normally destroys instances absent from configuration, so safe Terraform behavior requires a complete inventory and a stable ownership rule. The current Bicep template has 64 outputs, the ARM limit. Project details must extend the existing deployment metadata contract.

The user selected the existing `azd` preprovision path as the only supported Bicep path for non-empty additional-project collections. Direct Bicep deployments with additional projects are unsupported, and `PREFLIGHT_SKIP` must not bypass ownership checks for these deployments. The existing single-project preflight bypass remains unchanged.

Shared services mean this feature provides project-level access and visibility, not full data, capability, or cost isolation. Some Foundry capabilities are limited to the default project. Agent Service standard setup also provisions Cosmos containers per project and scales the throughput requirement with project count.

Priorities, in order:

| Characteristic | Fitness measure |
|---|---|
| No accidental deletion | An omitted project remains in Azure after successful Bicep and Terraform updates |
| Fail-closed inventory | Failed or incomplete Terraform inventory cannot yield a destructive plan |
| Stable primary binding | Existing project identity, endpoint, outputs, and runtime configuration remain unchanged |
| Least privilege | Each project identity receives only platform-required grants at the required scopes |
| Provider parity | Both providers expose the same supported input, host, identity, retention, and output behavior |
| Honest isolation claims | Operator documentation explains shared-resource limits and project capability differences |

## Alternatives considered

### Option A: Add a typed collection and retain owned projects through inventory

Create additional project resources from the input collection. Tag them with a stable accelerator ownership marker. In Terraform, list project children and include tagged existing projects in the effective managed set. In Bicep, rely on incremental deployment's non-deleting behavior. Keep the primary project path intact.

- Benefits: Satisfies additive configuration and retain-on-omission behavior. Does not adopt unowned projects or create a new state service.
- Costs and risks: Terraform requires an Azure inventory read at plan time. The list must be complete and stable, and the ownership marker must be preserved. Incomplete results must fail closed.
- Security and identity: Reuse the current project identity and scoped platform-grant patterns. No customer grants are added.
- Operational consequences: Omitted projects remain in Azure but are not repeated in the current configuration's output list. Explicit decommission is a separate process.
- Component compatibility: Runtime components remain bound to the existing primary project.
- Reversibility: Remove the new input to stop declaring a project, but do not delete the child resource. Project retirement requires a separately authorized operation.

### Option B: Fail closed when a project is omitted

Reject a plan that omits an existing project and require the project definition to remain in configuration until a separately approved decommission process.

- Benefits: Avoids discovery and keeps Terraform's instance keys configuration-derived.
- Costs and risks: The omission does not satisfy the user's requested successful update behavior. It blocks other valid infrastructure changes until the project definition is restored.
- Security and identity: No additional inventory permissions.
- Operational consequences: Operators must preserve every project entry in their configuration.
- Component compatibility: Runtime behavior remains unchanged.
- Reversibility: Straightforward but does not meet the approved lifecycle.

### Option C: Delete a project when omitted

Treat the collection as the complete desired set and let Terraform destroy an omitted child.

- Benefits: The Terraform state follows a conventional desired-state list.
- Costs and risks: Foundry project deletion is destructive and can remove project-owned assets. It contradicts the user's explicit retention decision.
- Security and identity: Project identities and grants would be removed with the project.
- Operational consequences: An ordinary configuration edit becomes a decommission operation.
- Component compatibility: The primary project could remain stable, but extra projects can be lost.
- Reversibility: Project deletion is not reliably reversible.

### Do not change

- Benefits: No new inputs, identities, outputs, or inventory reads.
- Costs and risks: Does not meet the issue's multi-project requirement.

## Decision

**Accepted: adopt Option A**, approved by the maintainer on 2026-12-12. Use a schema-validated `additionalAiFoundryProjects` list. Keep the existing primary project and output contract. Create a project-specific host and the required platform grants for each project when Agent Service is enabled. Add project details to `DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects` without adding a root Bicep output.

The Terraform implementation must read the Foundry child-project inventory, select only accelerator-tagged additional projects for retention, and fail closed on read errors, unowned name collisions, or incomplete list results. Do not silently truncate the list or use an empty fallback. If this contract cannot be proven with the pinned AzAPI provider, return to maintainers for a revised decision before implementation.

Terraform accepts the collection as `any` and validates its complete schema
explicitly. A Terraform `list(object(...))` would discard unknown fields and
coerce values before validation, making the approved strict input contract
unenforceable for native Terraform. This trades static object typing for strict
plan-time validation of the original input. The Terraform project resource
also uses `prevent_destroy` as a defense against missing prior inventory.
Consequently, explicit teardown or retirement can be blocked and requires a
separately reviewed procedure.

Bicep uses incremental deployments so omission does not delete the child resource. Multi-project Bicep deployments are supported only through `azd` preprovision, where the read-only ownership check runs before dependent changes. If `PREFLIGHT_SKIP` is set while the additional-project collection is non-empty, preprovision must fail with an actionable error. Direct Bicep deployments with additional projects are unsupported. Preserve the current skip behavior for single-project deployments. The spec-only PR must merge to `develop` before implementation begins. The output list represents the current input collection in both providers. Omitted retained projects remain discoverable as Azure child resources but are not repeated in the current deployment output.

The feature does not create per-project backing services, claim isolated data or costs for shared resources, or raise Cosmos throughput automatically. Existing account host behavior, including the agent subnet injection path, remains unchanged. Do not apply the existing primary-project capability-host name override to additional project hosts.

## Consequences

### Positive

- Operators can create separate project identities and visibility boundaries while preserving the deployed primary project.
- Agent Service receives explicit project-level resource connections and identity grants.
- Omitted projects are retained and cannot be accidentally destroyed by a normal Terraform update if inventory validation passes.
- Existing runtime outputs remain compatible, and the Bicep output count remains within the ARM limit.

### Negative or accepted

- Terraform adds a plan-time read of child projects and a reserved ownership tag. It must not import or mutate unowned projects.
- If the Azure list is incomplete or paginated beyond the verified capability, deployment must stop rather than guess. The implementation must not introduce an undocumented maximum.
- Outputs describe the current configuration list, not every retained historical child.
- Projects share resource-level file access, capacity, and cost. Some features remain default-project-only.
- Each project host and its connections add Foundry operations that must preserve account serialization and 409 retry behavior.

## Adoption and migration

1. Keep the existing primary project name, identity, runtime output, and App Configuration binding unchanged.
2. Add the empty-by-default project collection to both providers. New additional projects receive the same stable ownership marker in both.
3. For each additional project, create its project child resource, connections, host when enabled, and platform-only grants. Preserve account-level host rules and network-injection behavior.
4. In Terraform, verify the existing account before listing child projects. Merge the configured set with the complete tagged inventory. An untagged existing name is a conflict, not an adoption.
5. In Bicep, use incremental deployment. Add read-only preflight checks for invalid input and unowned name conflicts to the existing `azd` preprovision path. Reject `PREFLIGHT_SKIP` when additional projects are configured and keep direct Bicep deployments with additional projects unsupported.
6. Removing a collection entry does not delete the project. Removing the ownership marker is unsupported. Do not add project deletion to normal provisioning.
7. Rollback by removing the new collection entry and returning to the existing primary-project configuration. Retained additional projects remain in Azure. Do not remove identities or backing resources as an implicit rollback.

No live Azure migration or deployment has occurred. Provider-state transfer and adoption by switching from Bicep to Terraform or vice versa are outside this decision.

## Compliance verification

- Verify project names and case-insensitive uniqueness in both provider inputs.
- Verify both preprovision wrappers reject `PREFLIGHT_SKIP` for a non-empty Bicep additional-project collection and preserve the existing single-project bypass behavior.
- Verify new project tags and unowned-name rejection.
- In Terraform tests, prove complete inventory produces stable `for_each` keys after an input omission, no deletion is planned, and read errors or invalid inventory fail closed. Verify provider-managed pagination separately from Terraform mocks.
- In Bicep contracts, prove incremental resource omission, per-project modules, host connection wiring, account-host network modes, and unchanged primary outputs.
- Prove exact scoped grants for each project identity and absence of customer user/group grants.
- Confirm `DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects` parity and exactly 64 Bicep root outputs.
- Run the repository Bicep build/lint, Terraform fmt/init/validate/test, offline infrastructure contracts, and shared test suite.
- State clearly that mocks, compilation, and plans do not establish live Azure parity. No live deployment is authorized by this decision.

### Offline implementation evidence

- Bicep build and lint succeeded. Compiled contracts verify the project
  collection, host wiring, grants, metadata shape, and 64 root outputs.
- Terraform format and validation succeeded. The full mocked Terraform suite
  passed 224 cases, with additional focused cases for strict input validation,
  scoped grants, and network modes.
- A mocked prior-state test confirms that omitting an owned project produces a
  successful plan that retains its resource key. An incomplete response fails
  validation. A separate negative plan for a missing parent was blocked by
  `prevent_destroy`; Terraform's test framework cannot declare that lifecycle
  diagnostic as an expected check failure.
- The full Python suite initially reported 2,345 passed, 36 skipped, and five
  failures because the CI-pinned UI presentation reader was absent locally.
  The five failed tests passed after restoring that exact reader revision.
- The preprovision bypass regression passed across both wrappers and providers.
  One Windows Bash case exceeded the previous 120-second test timeout while
  making progress and passed in 158 seconds with a 300-second timeout.
- Historical external-gateway, capability-host, and resource-group contracts
  passed after their expected graph projections were updated for the reviewed
  additional-project changes. Their historical baselines remain unchanged.
- `infra/tests/Invoke-OfflineContracts.ps1` completed with those three
  historical contracts failing before their projections were updated. Every
  other contract passed, including all 12 bypass regression cases and 243
  graph mutation checks. The three corrected contracts passed individually;
  the complete runner was not repeated after those corrections.
- These checks do not prove live ARM deployment, provider pagination, Azure
  inventory consistency, service availability, or access propagation.

## Documentation impact

Update the relevant pages in the central `Azure/AI-Landing-Zones` documentation repository through a feature branch. Search for project inputs, Foundry project limitations, Agent Service capability hosts, shared Storage/Search/Cosmos configuration, network isolation, and project lifecycle. Explain the empty default, append-and-retain behavior, explicit retirement boundary, primary runtime binding, shared-service data/cost scope, Cosmos capacity implications, and the `azd`-only Bicep multi-project path with its non-bypassable preflight. Do not add product documentation to this repository.

## Review trigger

Reassess if Microsoft changes project listing or capability-host APIs, the pinned AzAPI provider changes list behavior, the complete inventory cannot be proven, a supported project-count limit is published, customers require independent resource-level data/cost boundaries, or application components need additional projects as runtime targets.

### Pagination decision

The pinned AzAPI provider is 2.13.0. Its
[`azapi_resource_list` implementation](https://github.com/Azure/terraform-provider-azapi/blob/v2.13.0/internal/services/azapi_resource_list_data_source.go)
calls the provider's
[`List` method](https://github.com/Azure/terraform-provider-azapi/blob/v2.13.0/internal/clients/resource_client.go),
which follows non-empty `nextLink` values, aggregates conforming pages and
returns a new object containing `value` without `nextLink`. Its
[unit tests](https://github.com/Azure/terraform-provider-azapi/blob/v2.13.0/internal/clients/resource_client_list_test.go)
cover aggregation of two pages and an error reading a later page. The
[Foundry project-list API documentation](https://learn.microsoft.com/en-us/rest/api/microsoftfoundry/accountmanagement/projects/list?view=rest-microsoftfoundry-accountmanagement-2025-06-01)
describes `nextLink` as the link to the next page. The
[`2025-07-01-preview` API definition](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/preview/2025-07-01-preview/cognitiveservices.json)
also marks the project list operation as pageable with `nextLink`.

Consequently, a Terraform check of the data source's `output.nextLink` cannot
establish that no continuation link was present. A Terraform mock that returns
`nextLink` also does not exercise the provider's pagination. The provider
returns a nonconforming response as-is instead of the accumulated pages, so
any future implementation must validate the returned shape and entries
fail-closed rather than assume that any successful response is an inventory.

On 2026-12-14, the maintainer approved provider-managed pagination instead of
rejecting a continuation link. Inventory reads, paging failures and invalid
results must fail closed with an actionable diagnostic. A failure must never
be treated as an empty inventory or a successful update. The implementation
must preserve retained projects and fail before dependent resource changes.
Provider behavior and the preview API contract are evidence for conforming
responses, not proof of live Foundry inventory consistency. No live Foundry
pagination or inventory consistency has been validated.
