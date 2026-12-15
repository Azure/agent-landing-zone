---
name: multi-repo-release
description: Prepares and validates Agent Landing Zone umbrella and multi-repository releases. Use whenever work involves release preparation, semantic versions, release branches, manifest or component pins, changelog release entries, tags, GitHub Release notes, or AI Landing Zone release alignment.
---

# Agent Landing Zone multi-repository release

For an `Azure/agent-landing-zone` umbrella release, the exact candidate must pass its required CI and applicable unit, integration, quality, security, contract, and compatibility checks before the pre-release is published. The standard live Azure validation is not a pre-release publication gate. After publication, dispatch `.github/workflows/release-validation.yml` with both providers and promotion enabled. Only that workflow may promote the release to Latest, after both Bicep and Terraform pass. Component-specific publication, validation, compatibility, rollback, and human approval requirements remain in force.


Read `.github/copilot-instructions.md` completely before changing a release
artifact. Its branching, versioning, changelog, and release-note requirements
are authoritative.

1. Determine the intended semantic version and create the release branch from
   `develop` using `release/x.y.z`.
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
    notes identify the verified included PRs and issues. If the workflow fails,
    inspect the run and existing tag and release before any explicitly
    approved manual recovery. Never publish directly as Latest.
12. Dispatch `.github/workflows/release-validation.yml` with `release_tag=vX.Y.Z`
    (`providers=both`, `promote=true`) and follow it. It validates the standard
    scenario in `util/release-validation/scenario.env` with Bicep and Terraform,
    one after the other. When both pass it attaches the evidence, adds one
    evidence line per provider under `## Validation` and promotes the release to
    Latest. The `promote` job then moves the `latest` branch used by deployment
    docs to the promoted tag's commit. Board sync can also recognize qualifying
    recorded revalidation of Latest. Preserve workflow evidence, run links and
    release-note markers when editing a release. Never invent missing evidence.
13. If either provider fails, keep the release as a pre-release, analyze the
    evidence artifact, fix on a feature branch from `develop` and cut the next
    patch release the same way. Never promote a release by hand without passing
    evidence for both providers.
14. After a MINOR or MAJOR release becomes Latest, update the documentation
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
