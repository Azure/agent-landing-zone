# ADR-0047: Publish qualified release merges as pre-releases

**Status:** Proposed<br>
**Date:** 2026-12-15<br>
**Owners:** Agent Landing Zone maintainers

## Context

Maintainers merge a qualified `release/X.Y.Z` pull request into `main`, then
manually create the matching tag and pre-release. The same quality checks run
again on the merge even when the tested and merged trees are identical. Release
notes also need traceable references to the pull requests and issues delivered.

The priorities are correct release identity, trustworthy validation evidence,
least-privilege publication, accurate traceability and recoverable operation.
This decision applies to the Agent Landing Zone repository and its pinned
component repositories. It does not change application identity, networking,
data, or infrastructure.

## Alternatives considered

### Publish automatically after a qualified merge

A trusted workflow verifies the merged pull request, candidate evidence,
version metadata and commit before creating a tag and pre-release. It records
verified references and leaves live Azure validation and promotion to the
existing release-validation workflow. The release pull request merge is the
maintainer's authorization for this publication.

This removes a manual step but grants the workflow permission to create
releases and tags. Publication must fail closed on missing or conflicting
evidence. The workflow must never promote a release or overwrite a tag.

### Keep manual publication

An operator prepares and verifies each release. This retains a separate human
checkpoint, but makes publication and traceability dependent on manual work.

### Do not change

Keep the current process and repeated CI runs. This avoids changing automation
permissions, but retains the delay and inconsistent release references.

## Decision

Adopt automatic pre-release publication only after its implementation and
fitness functions are reviewed and merged. The publisher uses the merged
release commit and the version from the release branch, manifest, changelog
and VERSION. It must not publish when those disagree or when required evidence
is missing. Repeated execution must not alter an existing release or tag.

The push quality gate may reuse a release PR's checks only when it can prove
the merged commit and tested candidate have the same tree, the candidate
contains the merge base, and the required checks succeeded for that candidate.
Otherwise it runs the full checks. Direct pushes, merge queues and other
unverified events keep their existing validation.

GitHub's workflow run metadata for the v7.6.0 PR reports the PR head SHA but
does not identify the tested synthetic merge tree or its base. Head SHA and
merge-tree equality alone are therefore insufficient evidence of what the PR
jobs checked out. The implementation must record and bind the actual tested
tree and PR identity to the successful workflow run, and verify that
provenance before reusing its result. Missing provenance requires full checks.

## Consequences

Publication becomes faster and release evidence is easier to find. A GitHub
Actions identity needs repository content write permission in the publisher
job. The workflow must treat PR text and API responses as untrusted data and
must not execute code from them. Release notes must not contain private
validation environment names.

Automated publication and deduplication do not imply live Azure validation.
Both Bicep and Terraform remain required before the existing workflow may
promote a pre-release to Latest. There is no change to component APIs or pins,
and no network or data migration.

## Adoption and migration

Land the workflow and tests on `develop`, then deliver them through the normal
release process. Earlier releases remain unchanged except for separately
verified traceability updates. Disable the publisher workflow to roll back
automatic publication and use the existing manual procedure. Restore the
unconditional push checks to roll back evidence reuse. Never move or overwrite
an existing release tag.

## Compliance verification

Test valid and invalid branches, version mismatches, missing or failed checks,
different trees, unavailable evidence, repeat runs, and direct pushes. Verify
the release is a pre-release at the exact merged commit and that notes include
the manifest component table and verified references. Check the existing
promotion workflow remains the only path to Latest.

## Documentation impact

Update the repository's release procedure and maintainer guidance. The
published product documentation does not describe this internal publication
workflow.

## Review trigger

Review when required checks, branch rules, GitHub token permissions, release
versioning, or release-validation promotion behavior changes.
