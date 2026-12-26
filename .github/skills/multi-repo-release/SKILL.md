---
name: multi-repo-release
description: Prepares and validates Agent Landing Zone umbrella and multi-repository releases. Use whenever work involves release preparation, semantic versions, release branches, manifest or component pins, changelog release entries, tags, GitHub Release notes, or AI Landing Zone release alignment.
---

# Agent Landing Zone multi-repository release

For an `Azure/agent-landing-zone` umbrella release, the exact candidate must pass its required CI and applicable unit, integration, quality, security, contract, and compatibility checks before the pre-release is published. The standard live Azure validation is not a pre-release publication gate. After publication, dispatch `.github/workflows/release-validation.yml` with both providers and promotion enabled. Only that workflow may promote the release to Latest, after both Bicep and Terraform pass. Component-specific publication, validation, compatibility, rollback, and human approval requirements remain in force.


Read `.github/copilot-instructions.md` before changing a release artifact.
Follow the release policy below and the repository's general branching,
issue-reference and documentation rules.

1. Determine the intended semantic version. Once the preparation workflow is
   available on `main`, dispatch `.github/workflows/prepare-release.yml` from
   `main` with `version=X.Y.Z` only. It prepares `release/X.Y.Z` from
   `develop`, checks release metadata and stops on conflicts or insufficient
   evidence. Review its run summary, branch commit, candidate body and references;
   the workflow does not create a PR. With explicit user authorization, an
   agent or human with an authorized GitHub identity may run the provided
   `gh pr create` command. Confirm the PR head commit, saved description and required
   checks. Do not execute it with `GITHUB_TOKEN`, bypass guards, or assume
   GitHub permissions or event delivery. Before the workflow is available on
   `main`, follow the approved manual preparation procedure.
   If a run fails or is interrupted, inspect the run, branch and any existing
   PR before recovery; never overwrite or automatically delete them.
2. Update `manifest.json` `tag` to `vX.Y.Z` and verify it matches the release
   branch version, changelog heading, Git tag, and GitHub Release title.
3. Read every runtime component tag from `manifest.json` `components[]`;
   never copy a previous version table. Do not add an
   `infra / AI Landing Zone` row: `infra/` is versioned by the release tag.
   Align the bundled `app-definition.json` source commits and the exact
   component-pin review in
   `infra/tests/contracts/fixtures/incorporated-foundation-normalization.json`
   in the same change. Run the release gate against the real loaded application
   definition, not just the manifest values.
4. `infra/` is repository-owned source (no submodule) with no separate source
   pin (ADR-0042). Validate the exact `infra/` tree being released.
5. Verify the exact candidate passes required CI and applicable unit,
   integration, quality, security, contract, and compatibility checks.
   Record the evidence without private environment or resource group names.
   The live Azure standard scenario is validated after pre-release
   publication, before promotion to Latest.
6. Replace `[Unreleased]` with `## [vX.Y.Z] - YYYY-MM-DD` for the release.
7. Keep `CHANGELOG.md` and GitHub Release notes consistent, including the full
   required component version table.
8. Use exactly `vX.Y.Z` for both the tag and GitHub Release title.
9. Target the release pull request to `main`.
10. Re-fetch published release notes and verify headings, lists, tables, and the
    absence of private `gptrag-*` and `rg-gptrag-*` validation names.
11. A maintainer's merge of a qualified `release/X.Y.Z` PR authorizes
    `.github/workflows/publish-release.yml` to create the tag and pre-release
    after the merged commit's Quality gate succeeds. Check that the release
    notes identify the verified included PRs and issues. Issues referenced
    only by spec-only or ADR-only PRs are planned, not delivered, and are
    omitted. If the workflow fails,
    inspect the run and existing tag and release before any explicitly
    approved manual recovery. Never publish directly as Latest.
12. Dispatch `.github/workflows/release-validation.yml` with `release_tag=vX.Y.Z`
    (`providers=both`, `promote=true`) and follow it. It validates the standard
    scenario in `util/release-validation/scenario.env` with Bicep and Terraform,
    one after the other. When both pass it attaches the evidence, adds one
    evidence line per provider under `## Validation` and promotes the release to
    Latest. The `promote` job then synchronizes the `latest` branch used by
    deployment docs to the promoted tag's commit. These operations are not
    atomic; synchronization fails rather than force-moving a divergent branch.
    A successful paired revalidation can reconcile a fast-forwardable branch.
    Board sync can also recognize qualifying recorded revalidation of Latest.
    Preserve workflow evidence, run links and
    release-note markers when editing a release. Never invent missing evidence.
13. If either provider fails, keep the release as a pre-release, analyze the
    evidence artifact, fix on a feature branch from `develop` and cut the next
    patch release the same way. Never promote a release by hand without passing
    evidence for both providers.
14. After a release becomes Latest, find open documentation PRs in
    `Azure/AI-Landing-Zones` whose `Release: Azure/agent-landing-zone@vX.Y.Z`
    line is satisfied by the new Latest. Re-run their **Release gate** check,
    replace any reference to a version that never became Latest (for example
    in What's new) with the promoted version, and merge them. After a MINOR
    or MAJOR release becomes Latest, also update the documentation
    site (`Azure/AI-Landing-Zones`, branch `main`) through a feature branch:
    add the release to `docs/agent-landing-zone/whats-new.md` under its month,
    and add or update a one-line milestone for that month in the site-wide
    `docs/whatisnew.md`, linking to the Agent Landing Zone What's new.
15. After Board sync runs, check that release-bound issues have a delivery
    receipt linking the release and implementation PRs. Review reported
    blockers, missing `Refs` and incomplete or conflicting evidence. For an
    already completed issue, the sync may add a missing receipt if it can prove
    delivery without changing the issue's state or board fields. Do not guess
    a version or claim the standard validation covered feature-specific tests.

Do not publish a tag, release, package, image, or production deployment without
explicit human approval. Merging the qualified release PR is approval only for
its automatic pre-release. Report incompatible pins, missing validation, or
documentation drift as blockers rather than filling gaps by assumption.

## Detailed release policy

## Release Workflow

### Release Branch Creation

- Release branches MUST be created from `develop`
- Naming convention:
  - `release/x.y.z` (no `v` prefix)

Examples:
- `release/1.2.3`
- `release/2.4.2`

---

### Release Responsibilities

For an `Azure/agent-landing-zone` umbrella release, the exact candidate must pass its required CI and applicable unit, integration, quality, security, contract, and compatibility checks before the pre-release is published. The standard live Azure validation is not a pre-release publication gate. After publication, dispatch `.github/workflows/release-validation.yml` with both providers and promotion enabled. Only that workflow may promote the release to Latest, after both Bicep and Terraform pass. Component-specific publication, validation, compatibility, rollback, and human approval requirements remain in force.


When preparing a release branch:

- Update version references where applicable
- Update `CHANGELOG.md`
- Ensure the repository reflects a releasable state
- Do NOT introduce new feature work
- **GitHub Release titles MUST be exactly the tag name** (for example,
  `v2.8.0`). Never prefix release titles with the product or service name (for
  example, do not use `Agent Landing Zone v2.8.0`, `Agent Landing Zone Orchestrator v2.8.0`, or
  `agent-app-ui v2.8.0`).
- Merging a qualified `release/X.Y.Z` PR into `main` authorizes
  `.github/workflows/publish-release.yml` to create the `vX.Y.Z` tag and
  pre-release after the merged commit's Quality gate succeeds. It verifies
  branch, release metadata, component pins, required checks and traceable PR
  and issue references. Never publish directly as Latest or overwrite a tag.
  If publication fails, investigate its workflow and existing tag and release
  before using an explicitly approved manual recovery. Then dispatch `.github/workflows/release-validation.yml`
  for the tag. The release stays a pre-release until the workflow passes the
  standard scenario (`util/release-validation/scenario.env`) with both Bicep and
  Terraform. The workflow then attaches the evidence, adds one evidence line per
  provider under `## Validation` and promotes the release to Latest. Board sync
  recognizes qualifying recorded revalidation of Latest as well as promotion
  evidence. Preserve the workflow's notes, run links and evidence assets when
  editing releases, and investigate missing evidence rather than fabricating it.
  If validation fails, fix on a feature branch
  and cut a new patch release the same way. Never promote a release by hand
  without passing evidence for both providers.
- **MANDATORY for EVERY Agent Landing Zone umbrella release — no exceptions.** The
  published GitHub Release notes (the `gh release create` / `gh release edit`
  body, NOT just the `CHANGELOG.md`) MUST include a `## Component versions`
  section with a Markdown table listing every validated runtime component
  from `manifest.json` `components[]`. The infrastructure ships from this
  repository and is versioned by the release tag, so do not add an
  `infra / AI Landing Zone` row. This is required even for a patch release where
  the runtime component versions are
  unchanged — always restate the full validated combination so operators see
  the exact set without cross-referencing other releases.
- Read the versions directly from `manifest.json` at release time (`tag` for
  each entry in `components[]`). Do not
  hand-copy from a previous release.
- Place the `## Component versions` table immediately after the `## Changed`
  section and before `## Validation`, matching the existing published
  releases (e.g. `v2.8.0`, `v2.8.1`).
- The same table is ALSO added to `CHANGELOG.md` under the release heading
  (as the `### Validation` component table). The GitHub Release notes and the
  changelog must agree.

Required GitHub Release notes skeleton:

```md
## Changed
- <what changed in this release>

## Component versions

| Component | Version |
| --- | --- |
| agent-app-mcp | vX.Y.Z |
| agent-app-ui | vX.Y.Z |
| agent-app-orchestrator | vX.Y.Z |
| agent-app-ingestion | vX.Y.Z |

## Validation
- <commands / Azure env used to validate>

## Included pull requests and issues
- <verified pull requests and associated issues>
```

- **MANDATORY — never leak personal Azure environment or resource group names
  in published GitHub Release notes.** The `## Validation` section (and any
  other prose) MUST NOT contain the maintainer's `azd` environment names
  (`gptrag-MMDDYYHHMM`, e.g. `gptrag-0601261130`) or resource group names
  (`rg-gptrag-MMDDYYHHMM`). These are private, throwaway validation
  environments and are noise to operators. Use generic phrasing instead:
  "a validation environment", "a fresh Basic deployment", or "the validation
  resource group". Region names (`swedencentral`, `francecentral`) and
  feature flags (`NETWORK_ISOLATION=false`, `BUILD_MODE=acr-task`) are fine to
  keep — only the `gptrag-*` / `rg-gptrag-*` tokens must be stripped. Before
  publishing or editing any release, grep the body for `gptrag-\d{10}` and
  remove every match.

- **Preserve markdown formatting when editing release notes via the API.**
  `gh release view <tag> --json body -q .body` returns the body as a
  PowerShell **array of lines**; passing that array straight into
  `[regex]::Replace` coerces it to a single string joined with spaces and
  **flattens the whole release** (headings, bullets, and table rows collapse
  into one paragraph). Always rejoin the array on newlines first (e.g.
  `[string]::Join([char]10, $arr)`), edit with `Get-Content -Raw`, write back
  with `Set-Content -NoNewline`, and republish with `gh release edit <tag> --notes-file <file>`. After editing, re-fetch and
  confirm the body still has the expected line count and that `## ` headings
  start at the beginning of a line.

---

### Release Pull Requests

- Source branch: `release/x.y.z`
- Target branch: `main`

---

### Expected Flow

1. Start from `develop`
2. Create `release/x.y.z`
3. Update version and changelog
4. Open pull request to `main`

---

## Versioning Rules

- Follow semantic versioning: `MAJOR.MINOR.PATCH`
- Version numbers MUST use the `v` prefix in:
  - tags
  - changelog entries

Examples:
- `v1.2.3`
- `v2.4.2`

---

### Important Distinction

- Branch name:
  - `release/1.2.3`
- Tag and changelog:
  - `v1.2.3`

---

### Version Increment Guidelines

- PATCH → bug fixes and minor improvements
- MINOR → backward-compatible features
- MAJOR → breaking changes

---

## Changelog Rules

### Format

- Follow **Keep a Changelog**
- Follow **Semantic Versioning**
- Every release MUST update `CHANGELOG.md`

### IMPORTANT: No `[Unreleased]` Section on `main`

- The `main` branch MUST NEVER contain an `[Unreleased]` section in `CHANGELOG.md`.
- When creating a release branch, the `[Unreleased]` header MUST be replaced with the versioned header `## [vX.Y.Z] - YYYY-MM-DD`.
- The `develop` branch MAY use `[Unreleased]` as a staging area for upcoming changes, but it MUST be converted before merging into `main`.

---

### Version Header Format

```md
## [vX.Y.Z] - YYYY-MM-DD
```
