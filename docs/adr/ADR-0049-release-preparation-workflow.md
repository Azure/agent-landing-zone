# ADR-0049: Prepare release pull requests with a shared workflow

**Status:** Proposed<br>
**Date:** 2026-12-17<br>
**Owners:** Agent Landing Zone maintainers

## Context

Preparing an umbrella release currently relies on people or agents following
several partially duplicated instructions. The release pull request must
preserve the released `main` history, start from `develop`, bind the exact
runtime components, and receive the required checks before publication.
Release preparation must not create a tag, publish a release, merge a pull
request, or deploy Azure resources.

Priorities are correctness and traceability, least-privilege authorization,
safe recovery from partial runs, and the same behavior for people and agents.
This decision affects the platform repository and its central documentation.

## Alternatives considered

### A shared manually dispatched workflow

Use one release-version input and deterministic validation and file updates.
The workflow operates on the same-repository `develop` and `main` refs,
creates a release branch, and stops on conflicts or missing evidence. It
provides a complete command for an authorized human or agent to create the PR
separately. It does not choose a version or invent changelog content. The
repository's scoped `GITHUB_TOKEN` needs contents write access to create the
branch and read access to pull requests and issues; it cannot bypass branch
protections. Actual repository policy and event delivery must be verified.
The workflow adds Actions runtime cost but changes no Azure identity,
networking, data or component pins.

### Create the PR using the workflow token

This would automate the last step, but a PR created with `GITHUB_TOKEN` does
not trigger the required `pull_request_target` guard. Using a GitHub App would
require an independently managed identity; the maintainer cannot use one.
Do not weaken the guard or introduce a credential as a workaround.

### Keep manual and agent procedures

People and agents may prepare branches using the existing instructions.
This avoids a new workflow but relies on repeated interpretation and makes it
harder to demonstrate that all release invariants were checked.

### Do not change

Leave both the procedure and duplicated guidance as they are. This has no
deployment risk but retains the existing drift and inconsistent-execution risk.

## Decision

Use the shared workflow and keep the release skill as the single detailed
agent procedure. Scoped instructions and general guidance direct agents to the
skill without duplicating release rules. The central engineering documentation
is the human entry point and links to the same procedure.

The workflow validates the version, exact source refs, release history and
component metadata before writing. It must not force-update or reuse an
existing branch, overwrite a tag, infer an issue association, or resolve merge
conflicts. If `main` and `develop` cannot be reconciled without conflicts, it
stops for human review. The workflow does not create the PR: its summary
provides a command with the candidate body and references for a separately
authorized identity. Human review remains responsible for confirming the
release content and authorizing the release PR merge and any publication.

## Consequences

The workflow reduces repeated manual steps but does not make an unreviewed
change safe. GitHub permissions, Actions approval settings, branch protection
and external component availability can block execution. A failure after a
branch is pushed can leave an unconfirmed branch or a missing summary; the
operator must inspect the branch and run log before recovery rather than
retrying or deleting it automatically. Running the suggested PR command
requires an authorized identity and a separate user authorization for agents.

Existing qualified pre-release publication on `develop`, when shipped to
`main`, is a separate workflow. Merging a qualified release PR may authorize
that workflow to publish a pre-release after its quality gate succeeds.

## Adoption and migration

Land the workflow, tests and consolidated guidance in the platform repository.
Update the central engineering documentation in a coordinated change when the
workflow is available on `main`. Existing release branches and published tags
are unchanged. To roll back, disable the preparation workflow and use an
explicitly approved manual procedure; do not change existing releases or refs.

## Compliance verification

Tests cover invalid and duplicate versions, unsafe or conflicting histories,
missing changelog content, component mismatches, concurrent ref changes and
partial publication failures. A controlled GitHub test must also verify branch
permissions and required checks on a PR created by the separately
authorized identity. Local or mocked tests do not establish GitHub policy or
event delivery.

## Documentation impact

Update the central AI Landing Zones engineering workflow and link the
authoritative release skill. Describe branch-write permissions, the separate PR
command and required checks without promising a feature that has not shipped.

## Review trigger

Revisit when GitHub Actions token or PR event behavior changes, release
publication ownership changes, or the workflow cannot reconcile a release
without frequent manual intervention.
