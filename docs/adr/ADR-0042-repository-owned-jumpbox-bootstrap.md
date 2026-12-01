# ADR-0042: Release the jumpbox bootstrap with Agent Landing Zone

**Status:** Accepted<br>
**Date:** 2026-12-01<br>
**Owners:** Agent Landing Zone maintainers

## Context

Issue #970 completes ADR-0015's source ownership for the optional Windows
jumpbox. Both providers still download an installer from the retired foundation
repository and initialize its checkout. Priorities are reproducible source
selection, provider parity and bounded installation time.

## Alternatives considered

### Use the umbrella release tag

Use the existing root `manifest.json.tag` for both the installer download and
the VM checkout. This requires no new configuration or release bookkeeping.
Installer fixes require an umbrella release. Identity, RBAC, network
destinations, component pins and Azure resource costs remain unchanged.

### Add a separate installer pin

A new manifest field could release the installer independently, but would need
a second compatibility and publication contract without a current consumer
requirement. Its identity, networking and runtime costs would be equivalent.
Either pinning choice is reversible through a coordinated provider change.

### Do not change

Retaining the foundation pin avoids a source move, but keeps a runtime
availability dependency on the retired repository and initializes the wrong
azd project. `infra.source` would continue mixing provenance and runtime pins.

## Decision

Own `scripts/infra/install.ps1` here, starting from the incorporated foundation
installer at `v2.7.3`. Both providers download it from this repository at
`manifest.json.tag` and pass that same tag as `-release`. The installer clones
this repository into the existing `C:\github\ai-lz` location and reads its
manifest. Preserve timeouts, retry limits, optional-step budgets and fatal core
failures. Preserve local component overrides without cloning exact duplicates.

Remove `infra.source` from the active `manifest.json`. The infrastructure ships
from `Azure/agent-landing-zone` and is versioned by the umbrella release tag,
so it no longer has a separate source pin. Future release notes and changelog
component tables list only the runtime components in `manifest.json`
`components[]`, without an `infra / AI Landing Zone` row. Published release
notes and existing changelog entries stay unchanged.

The historical incorporation provenance that `infra.source` recorded is
preserved here:

| Field | Value |
| --- | --- |
| Repository | `https://github.com/Azure/bicep-ptn-aiml-landing-zone.git` |
| Tag | `v2.7.3` |
| Commit | `97e2375b89dcda4900d75aac9e7ffb7b20cce165` |

## Consequences

Installer changes now ship in the umbrella release. Existing paths, tooling
and access requirements stay the same. Historical foundation fixtures remain
test-only and are not rewritten to disguise the change. ADR-0015's requirement
to record provenance in `manifest.json` `infra.source` is superseded by this
ADR. Re-synchronizing from the retired repository is no longer expected.

## Adoption and migration

Merge the provider, script and test changes together, then publish them through
the normal umbrella release process. The first release containing the script
must use its own manifest tag before deployment. An unreleased development
checkout does not make the new file available at an older published tag.
No data migration is needed. Roll forward installer fixes in a patch release.
Rollback selects the preceding reviewed release, which restores its historical
bootstrap dependency and therefore still requires that repository to exist.

## Compliance verification

Compiled Bicep and Terraform mock contracts assert the same release-pinned
URL and checkout argument. The offline source guard rejects retired runtime
references while allowing historical test fixtures. Mocked installer checks
exercise checkout, azd initialization, component clones and core failures.
Existing graph fingerprints are preserved through an exact bounded projection.
Live CSE completion and firewall connectivity for both providers require
separate Azure validation and are not established by offline checks.

## Documentation impact

Update the central `Azure/AI-Landing-Zones` jumpbox access instructions and the
local offline-contract guide. No additional egress FQDN is needed because both
repositories use the already allowed GitHub content hosts.

## Review trigger

Revisit if installers must release independently, the repository source
location changes, or the Windows CSE time budget changes.
