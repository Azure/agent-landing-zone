---
applyTo: "manifest.json,CHANGELOG.md,.gitmodules,scripts/preDeploy.ps1,scripts/preDeploy.sh"
---

# Multi-repository release surfaces

- Follow `.github/copilot-instructions.md` and load `multi-repo-release`.
- `manifest.json` is the authoritative list of runtime components and tags.
- Keep the umbrella `manifest.json` `tag` equal to the release branch,
  changelog, Git tag, and GitHub Release version.
- `infra/` is versioned by the umbrella `manifest.json` `tag` and has no
  separate source pin (ADR-0042). Do not add an `infra / AI Landing Zone` row
  to future component version tables.
- Require Bicep-to-Terraform and Terraform-to-Bicep parity assessment for every
  infrastructure change, including patches. Record counterpart changes or
  justified non-impact and evidence for each provider; never infer deployed
  parity from compilation, mocked tests or release numbering.
- Keep PowerShell and shell deployment behavior aligned with the same manifest
  contract.
- Validate the exact component and infrastructure combination before changing
  the platform release pin.
- Keep changelog, release notes, documentation, and manifest versions
  consistent.
- Never infer a version from stale prose or a previous release table.
