# Repository Development and Release Instructions

## Overview

This repository follows a structured workflow based on two primary branches:

- `develop` → ongoing development
- `main` → stable, released versions

All work must follow the branching, versioning, and changelog rules defined below.

---

## Issue references in Copilot-created pull requests

- Write pull request titles and descriptions in English.
- When creating or updating a pull request for work associated with existing
  issues, include a dedicated `Refs` line in the pull request description.
  Use `Refs #123` for an issue in the same repository and
  `Refs Azure/agent-landing-zone#123` for a central issue from a component
  repository. Use a separate line for each issue.
- Verify the issue exists and is actually addressed by the pull request.
  Preserve valid existing references when editing the description. A mention
  only in a comment, commit message or title does not replace the `Refs` line.
- Use `Refs`, not automatic closing keywords such as `Fixes`, `Closes` or
  `Resolves`. Board sync handles completion after validated release delivery.
- For release-bound work, confirm that the issue has a delivery comment linking
  the release and implementation PRs. Board sync may add a missing receipt to an
  already completed issue when it can prove delivery. It does not reopen the
  issue or change its Status or Publication. Report missing, ambiguous or
  conflicting evidence instead of guessing a release. Work without a release
  may still be closed manually.
- An implementation pull request to `develop` moves the issue to `In Review`
  when opened, including as a draft. Keep it there after the PR merges or
  closes, until the issue closes. Spec-only and ADR-only PRs keep the issue
  in `In progress` unless an implementation PR has already been opened.
- If no issue is associated with the work, do not invent one, require its
  creation or add an `Issue: none` declaration. Do not copy unrelated issue
  references from another pull request.
- Before submitting or handing off a pull request, read back its description
  and confirm the applicable references are present. This is agent guidance,
  not a merge-blocking requirement for external contributors.

## Branching Strategy

### Default Behavior

Unless explicitly instructed otherwise:

- All development work MUST start from `develop`
- All new work MUST be done in a feature branch
- Feature work MUST target `develop`
- Release preparation MUST target `main`

---

## Feature Development Workflow

### Branch Creation

- Always create feature branches from `develop`
- Naming convention:
  - `feature/<short-description>`

Examples:
- `feature/conversation-metadata`
- `feature/improve-chat-history`

---

### Feature Pull Requests

- Source branch: `feature/*`
- Target branch: `develop`
- Never target `main` from a feature branch

---

### Expected Flow

1. Start from `develop`
2. Create `feature/<name>`
3. Implement changes
4. Commit changes
5. Open pull request to `develop`

---

## Infrastructure Parity (Mandatory)

Bicep and Terraform are co-maintained implementations of the same Agent Landing
Zone capabilities. Every infrastructure change MUST check parity in both
directions, including bug fixes, defaults, feature flags, dependencies and shared
lifecycle behavior, not only new features or major/minor releases.

- Update both affected providers in the same coordinated change. A provider-only
  internal change MUST explain the counterpart's non-impact and include
  regression evidence.
- Compare inputs/defaults, resource ownership, outputs and consumers,
  identity/RBAC, networking, App Configuration and azd lifecycle behavior.
  Equivalent behavior does not require identical generated names or state
  mechanics.
- Run the relevant Bicep, Terraform, shared contract and PowerShell/shell checks.
  Preserve the provider lock file and explicit module pins.
- PRs MUST report counterpart changes or justified non-impact, checks for each
  provider, approved differences and unverified scenarios. Never silently omit
  an option or equate compilation/mocks with deployed Azure parity.

See [AGENTS.md](../AGENTS.md) and principle VI of the
[constitution](../.specify/memory/constitution.md) for the governing contract.

---

## Release policy

For release preparation, versioning, changelog, publication, and validation, load the `multi-repo-release` skill and follow its release policy.

---

## Documentation Consistency (Mandatory)

Documentation must always reflect the **current, shipped** implementation.
Whenever a change in this repository (or in a runtime component it pins via
`manifest.json`) has a user-visible effect — a new or renamed feature, a new
App Configuration key, a new/changed deployment parameter or default, a
changed deploy flow, a new component version, or a breaking change — the
matching documentation MUST be updated **in the same change set**, not
deferred.

- **User-facing docs live in the central AI Landing Zones documentation
  site** (ADR-0014). Update the relevant page in that site's source
  repository through a feature branch; the legacy `docs` branch is no longer
  the product documentation source.
- **Do not duplicate** product docs into this repo or into service-repo
  READMEs — keep READMEs short and link to the published site instead.
- **If unsure whether a doc page is affected, check**: search the docs source
  for the feature / config-key / parameter name you changed and update every
  page that references it.
- A change with a user-visible effect is **not complete** until its docs are
  updated or you have confirmed no page is affected. Treat drift between the
  published site and the implementation as a bug.