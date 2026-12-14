# Research: Multiple Foundry projects per deployment

## Decision 1: Keep the existing primary project and add projects under the same resource

**Decision**: The current single-project input remains the primary/default project. A new typed collection adds zero or more projects under the same accelerator-managed Foundry resource. Additional projects do not become application runtime targets.

**Rationale**: This preserves the existing runtime and deployment contract while meeting the request for project-level access and visibility. Microsoft Foundry supports multiple projects under one resource, but the project's exact name and resource ID are children of the Foundry account.

**Alternatives considered**:

- Replace the single project with a complete project list. Rejected because existing users would have to migrate inputs and outputs.
- Bind application components to the new projects. Rejected by the user clarification and would change runtime component contracts.

**Evidence**:

- [Create a project](https://learn.microsoft.com/en-us/azure/foundry/how-to/create-projects)
- [Foundry project ARM resource](https://learn.microsoft.com/en-us/azure/templates/microsoft.cognitiveservices/accounts/projects)

## Decision 2: Give each project an explicit project-level capability host

**Decision**: When Agent Service is enabled, create one project-level capability host for the primary and each additional project. Each host references its project's explicit connections to the shared Cosmos, Storage, and Search resources. Preserve the existing account-level host behavior and its agent subnet injection exception.

**Rationale**: Microsoft documents that project hosts do not inherit their resource connections from an account host. It also documents one host per scope, an account host prerequisite for project hosts, and that host updates are unsupported. The repository already serializes account operations and creates shared-resource connections for the primary project.

**Alternatives considered**:

- Create only the account host and rely on inheritance. Rejected because project runtime behavior requires explicit project-host connections.
- Create separate backing resources for every project. Rejected by the user's shared-resource decision and would expand cost and configuration scope.

**Evidence**:

- [Capability hosts](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/capability-hosts)
- [Use your own resources](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/use-your-own-resources)
- Existing account lock/retry and host dependencies in `infra/terraform/main.foundry.tf`
- Existing connection and host dependency ordering in `infra/bicep/modules/ai-foundry/foundry/modules/project/main.bicep`

**Implementation constraint**: Keep account-level host behavior single and unchanged. Do not apply the primary project's optional capability-host name override to every additional project. Additional host names need deterministic project-derived defaults.

## Decision 3: Preserve omitted projects with a managed-project inventory

**Decision**: Bicep incremental deployments leave omitted project child resources in Azure. Terraform must read the Foundry child-project inventory and keep previously created, accelerator-tagged projects in its effective resource set. New additional projects receive a stable ownership tag. Inventory errors, unowned name collisions, or an incomplete list must fail closed before dependent changes. Projects created outside this feature must not be adopted.

**Rationale**: Terraform normally destroys resource instances removed from configuration. The user explicitly requires that omission retain a project and allow subsequent updates. The AzAPI provider exposes `azapi_resource_list` for resources under a parent, and Terraform supports `for_each` only when its keys are known before remote operations. A read-only inventory can make the retained project keys known during planning.

**Alternatives considered**:

- Use `prevent_destroy` only. Rejected because Terraform documents that removing a resource block from configuration also removes that protection.
- Fail every update after omission until the input is restored. Rejected by the user's decision that later deployments should continue.
- Delete the project when omitted. Rejected because project deletion is destructive and was explicitly deferred to a separate process.

**Evidence**:

- [AzAPI resource list quickstart](https://learn.microsoft.com/en-us/azure/developer/terraform/get-started-azapi-resource-list)
- [Terraform `for_each`](https://developer.hashicorp.com/terraform/language/meta-arguments/for_each)
- [Terraform lifecycle and configuration removal](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle)
- Existing fail-closed list inventory pattern in `infra/terraform/main.capability-hosts.tf`

**Verification gate**: Terraform tests must prove that a tagged project omitted from the input remains managed and produces no delete action in a subsequent successful plan. Inventory read failures and invalid results must fail the plan with an actionable diagnostic. The pinned AzAPI provider follows continuation links internally, so verify its pagination separately rather than checking for a link in its output. If the pinned provider cannot reliably produce the complete project list, stop and revise ADR-0045 before implementation. Do not silently cap the list or use incomplete results.

## Decision 4: Expose configured projects through existing deployment metadata

**Decision**: Add the current additional-project collection as an additive field under `DEPLOYMENT_METADATA.resources.foundryProject`. Keep `AZURE_AI_PROJECT_RESOURCE_ID`, `AZURE_AI_PROJECT_ENDPOINT`, and the existing primary project metadata unchanged. The metadata collection reflects the current input list. Omitted projects remain Azure resources and can be found as Foundry child resources, but are not emitted in the current configuration's output list.

**Rationale**: The Bicep template already has 64 root outputs, the ARM maximum. Adding another root output would exceed the limit. The current deployment metadata structure has the natural extension point, and no in-repository runtime consumer of this metadata was found.

**Alternatives considered**:

- Add one root Bicep output. Rejected because the current output count is already at the 64-output ARM limit.
- Change existing primary-project output values to encode a list. Rejected because that would break existing consumers.

**Evidence**:

- `infra/tests/contracts/DeploymentMetadataNormalization.ps1` asserts exactly 64 Bicep outputs.
- `infra/bicep/main.bicep` and `infra/terraform/outputs.tf` both publish `DEPLOYMENT_METADATA.resources.foundryProject`.

## Decision 5: Keep projects logically separated, not fully resource- or cost-isolated

**Decision**: Keep shared Storage, Search, and Cosmos resources. Do not promise per-project data or cost isolation for those shared services. Do not automatically raise throughput or create per-project resources. The documentation must describe resource-scoped capability limitations and the increased service-managed Cosmos capacity and cost as projects are added.

**Rationale**: The user selected shared backing resources. Microsoft documents that some features are default-project-only, resource-scoped file access can cross project boundaries, and Agent Service standard setup provisions Cosmos containers per project. Its guidance requires 3,000 RU/s minimum capacity for one project and says to multiply the requirement by project count.

**Alternatives considered**:

- Automatically increase throughput with project count. Rejected because that can increase customer cost without an explicit decision.
- Claim full data and cost isolation. Rejected because the backing resources remain shared.
- Require separate Foundry resources. Reserved for workloads that need independent resource-level controls or file access.

**Evidence**:

- [Foundry planning and project capability matrix](https://learn.microsoft.com/en-us/azure/foundry/concepts/planning)
- [Standard Agent Service setup and Cosmos capacity](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/standard-agent-setup)
- [Capability host project and account scopes](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/capability-hosts)

## Decision 6: Validate project names and provider parity

**Decision**: Apply the Foundry project ARM name constraints in both provider inputs: 2-64 characters, first character alphanumeric, remaining characters alphanumeric, period, underscore, or hyphen. Reject case-insensitive duplicates and collisions with the primary project. Compare the supported inputs, identities, connections, grants, network modes, retention, and outputs across Bicep and Terraform.

**Rationale**: Azure resource names are case-insensitive. Provider validation should reject invalid local definitions before resource operations rather than relying on a late Azure error.

**Evidence**:

- [Foundry project ARM resource constraints](https://learn.microsoft.com/en-us/azure/templates/microsoft.cognitiveservices/accounts/projects)
- [Azure resource naming rules](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/resource-name-rules)
- Repository principle VI and `.specify/memory/constitution.md`

## Decision 7: Require the Bicep preflight for multi-project deployments

**Decision**: Support Bicep multi-project deployments only through the existing `azd` preprovision path. Reject `PREFLIGHT_SKIP` when the additional-project collection is non-empty. Direct Bicep deployments with additional projects are unsupported. Preserve the existing preflight bypass behavior for single-project deployments.

**Rationale**: The unowned-name check is performed by the read-only preflight. The existing preflight and both lifecycle wrappers expose a skip path, so allowing that bypass for multi-project deployments would undermine the fail-before-change requirement. Limiting the supported Bicep path keeps the check in the established lifecycle without claiming that a direct ARM deployment can perform the same ownership check.

**Verification gate**: Test that both PowerShell and shell preprovision paths reject a non-empty collection when `PREFLIGHT_SKIP` is set, and still permit the existing single-project bypass. Document the supported path and direct-deployment limitation.
