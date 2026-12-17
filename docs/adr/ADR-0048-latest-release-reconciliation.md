# ADR-0048: Reconcile the latest branch after validated releases

**Status:** Proposed<br>
**Date:** 2026-12-17<br>
**Owners:** Agent Landing Zone maintainers

## Context

Release validation marks a release Latest and updates the deployment branch
`latest` in separate GitHub operations. A failure between them can leave the
release and branch pointing at different commits. The platform repository is
the only affected repository; Azure resources, component pins, and runtime
identities are unchanged.

Priorities are validated-release integrity, no forced branch rollback,
detectable partial failure, and recoverability. GitHub does not expose a
transaction covering both operations.

## Alternatives considered

### Verify and reconcile after paired validation

After promotion and successful paired revalidation, check the current Latest
release and synchronize its branch using only fast-forward updates. Verify both
afterward and fail with an actionable diagnostic on conflict or uncertainty.
This needs existing repository contents write permission, adds API calls, and
cannot eliminate every race with external writers.

### Detect and repair manually

Report divergence and require a maintainer to reconcile it. This avoids
automatic branch changes but allows divergence to remain until someone acts.

### Do not change

Keep the current promotion steps. This avoids changes but does not repair
divergence during later revalidation and permits forced branch updates.

## Decision

Use the existing release-validation workflow for checked synchronization after
promotion and after successful, recorded Bicep and Terraform revalidation.
Only the release that is currently Latest may be synchronized. Never force a
branch update, blindly retry an uncertain write, promote a release during
revalidation, or infer evidence from a missing provider. If the branch is
divergent, the release changes, or authorization fails, fail and ask an
operator to inspect both resources. The GitHub operations remain non-atomic.

## Consequences

Successful revalidation can recover a missing or stale fast-forwardable branch.
Divergent history and concurrent or external release changes may require
manual investigation; a failed check cannot guarantee that no transient
divergence occurred. GitHub authorization and branch rules remain in force.
No new Azure identity, networking, data migration, or component contract is
introduced.

## Adoption and migration

Deliver the helper, workflow and tests together through the normal release
process. Existing releases and tags remain unchanged. To roll back, revert
the workflow and helper without rewriting the branch or release history.

## Compliance verification

Test aligned, absent and stale branches; rejected non-fast-forward updates;
changed Latest releases; unauthorized reads; ambiguous writes; and paired
validation job conditions. A real controlled GitHub run must separately
confirm repository permissions and branch protection behavior. Unit tests do
not demonstrate atomicity or deployed Azure validation.

## Documentation impact

Update the release validation operator README with recovery behavior and
limitations. Coordinate any affected central documentation with rollout.

## Review trigger

Review if GitHub adds an atomic multi-resource update, branch protection
changes, repeated divergences require manual intervention, or the release
validation evidence contract changes.
