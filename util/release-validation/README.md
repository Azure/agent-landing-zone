# Release validation harness

Maintainer tooling that validates a published release with live Bicep and
Terraform deployments of the standard scenario with `NETWORK_ISOLATION=true`.
It is not part of the shipped product.

## Release policy

For an `Azure/agent-landing-zone` umbrella release, the exact candidate must pass its required CI and applicable unit, integration, quality, security, contract, and compatibility checks before the pre-release is published. The standard live Azure validation is not a pre-release publication gate. After publication, dispatch `.github/workflows/release-validation.yml` with both providers and promotion enabled. Only that workflow may promote the release to Latest, after both Bicep and Terraform pass. Component-specific publication, validation, compatibility, rollback, and human approval requirements remain in force.


A qualified release PR merge triggers automatic pre-release publication after
the merged commit's Quality gate passes. The publisher records verified PR and
issue references and never promotes the release. A release stays a pre-release
until `.github/workflows/release-validation.yml` passes the
standard scenario with both Bicep and Terraform. The workflow then attaches the
evidence, amends the release notes and makes the release Latest. "Validated"
means the Latest GitHub release.

## Standard scenario

`scenario.env` holds the `azd` settings of the standard scenario: hosted
orchestrator, conversational mode, `BUILD_MODE=acr-task` with the ACR Tasks
agent pool and `NETWORK_ISOLATION=true`. Every other parameter keeps its
`main.parameters.json` default. Both providers use exactly these settings, so
change the file only through a reviewed pull request.

## How it works

1. The workflow runs daily (see below) or manually (`workflow_dispatch`) with:
   - `release_tag`: the tag to validate. Empty means the Latest release.
   - `providers`: `both` (default), `bicep` or `terraform`.
   - Optional `location`, `hosted_agent_resource_scope` and `keep_environment`.
   - `promote` (default `true`): promote the release when both providers pass.
2. `RELEASE_VALIDATION_REGION_ORDER` is an optional GitHub Actions repository
   variable. It must list each supported region exactly once as a comma-separated
   value. When unset, the order is `westus3,swedencentral,eastus`. An invalid
   order fails before Azure resources are created. Setting the manual `location`
   input overrides this order and disables fallback for that run.
3. The regional workflow runs once per provider, one after the other
   (`max-parallel: 1`). Two spokes would create the same privatelink DNS zone
   names in the hub, and Terraform runs with `-lock=false` under `azd`.
   With both providers, it retries in the configured order only when the failed
   evidence proves `ManagedEnvironmentCapacityHeavyUsageError` or
   `ResourcesForSkuUnavailable` for at least one provider, even if the other
   provider has a different failure. The known Foundry capability-host wrapper
   counts only when its nested error contains the exact Container Apps
   high-demand message. Other Azure wrapper codes and unrelated `BadRequest`
   errors do not enable fallback. It stops at the first
   region where both providers pass, or reports exhausted regional capacity.
   Single-provider runs, baseline comparisons and a manual `location` override
   do not use regional fallback.
4. Each job signs in with OIDC (no stored secret), starts the executor VM in the
   validation hub and launches `run-validation.sh` on it with `launch.sh`
   through Azure Run Command. The VM has no public IP.
5. The VM clones the tag, creates a fresh spoke, peers it with the hub, selects
   the provider in `azure.yaml` (Terraform also gets a remote state backend),
   applies `scenario.env`, runs the documented operator commands
   (`azd provision`, `azd deploy`, smoke test), records the sanitized
   transcript, commands and step results, and always tears the spoke down
   unless `keep_environment` is set. The result depends on the deployment and
   smoke test only. Teardown is best effort and reported separately.
6. `vm-evidence.sh follow` pages the live transcript tail and
   `vm-evidence.sh collect` downloads the evidence, both through Run Command.
   The job summary starts with a concise per-provider result, failed step and
   sanitized cause, followed by the detailed report. The classification job
   also handles the direct-root layout used when GitHub downloads one matching
   artifact. The report is uploaded as the
   `release-validation-<tag>-<provider>-<run id>-<region>` artifact. The job
   deallocates the VM and waits, so the next provider can start it. Evidence
   from every attempted region remains available in its provider job summary
   and artifact. The paired gate summarizes each attempted region. Promotion
   and automatic issue reporting use only the final region.
7. The `promote` job runs only when `promote` is set, both providers were
   requested and both passed in the same region. It uploads `validation-<tag>-<provider>-<run id>.md`
   as release assets, adds one marked evidence line per provider under
   `## Validation` in the release notes (`evidence.py amend-notes`) and runs
   `gh release edit <tag> --prerelease=false --latest`. After promotion, the
   job synchronizes the `latest` branch to the tag's commit and verifies both
   the release and branch. These GitHub operations are not atomic. A failed
   synchronization fails the job and reports the divergence; inspect both
   before retrying. Updates are fast-forward only, never forced.
   Deployment docs use `azd init --template Azure/agent-landing-zone --branch latest`
   instead of pinning a version.

## Daily validation

The workflow is scheduled daily at 11:00 UTC (08:00 in Brasilia), after the
Saturday peering deletions observed around 10:00 UTC in the validation
subscription. It selects a target for both providers:

- When a pre-release with a higher `vX.Y.Z` than the Latest release exists, it
  validates the newest one and promotes it to Latest when both providers pass.
  A failure is classified before deciding whether to open an issue.
- Otherwise it revalidates the Latest release without promotion. A pass adds a
  compact line (date, providers, workflow run) under `## Validation` in the
  release notes (`evidence.py amend-history`), after the promotion evidence.
  The workflow then checks that the release is still Latest and reconciles the
  `latest` branch if a fast-forward is possible. It fails instead of moving a
  divergent branch or using stale release information.
  Only the last 30 lines are kept. Confirmed regressions open a GitHub issue,
  or update the existing automation-owned issue for the tag.

### Failure classification

`classify.py` examines the failed command, excluding teardown and previous
retries, for known Azure availability errors or product errors such as Bicep
compiler errors, invalid Terraform configuration and Python import/syntax
errors. Generic timeouts, smoke failures and mixed error types remain ambiguous.

After a failed validation, the executor queries Azure Service Health using
its existing subscription identity. The workflow filters that evidence. Only
service issues overlapping the run and matching the region (or global) are
retained. An incident can explain an otherwise unknown failure only when its
service is mentioned in that command. It never hides a known product error.
The OIDC identity retains its existing hub-scoped permissions. No role change
or credential is needed. An unavailable query emits a warning and is not
treated as evidence of an outage. Event descriptions and impacted subscription
or tenant identifiers are not included in the evidence.

`classify.py` also records, per provider, the failed step and exit code, a
cause (`product`, `azure`, `harness` or `unknown`), the most relevant error
lines with a second secret redaction, a short cause signature (provider, step
and the first error line without volatile values), steps recovered by a retry
and read-only diagnostics captured before teardown (`diagnostic` steps, such as
recent ACR runs). Diagnostic steps never become the failed step.

Terraform `init` failures are summarized by a safe category such as backend
authorization, connectivity, missing state, provider registry or lock-file
failure. Raw Terraform output is withheld because it can contain backend
identifiers or credentials.

`azd deploy` is retried once only when its output matches a known transient
signature (for example `InternalServerError`, `ServiceUnavailable`,
`TooManyRequests` or an ACR run that succeeded without listing its output
image). The failed attempt stays in the evidence and a recovered run lists it.

Post-provisioning can continue after a persistent transient Azure failure of
the custom RAI blocklist only, and logs `RAI_BLOCKLIST_DEGRADED` with
`state=preserved` (the policy kept the existing list) or `state=not-applied`
(the list was confirmed absent and the policy was applied without it). The
classifier and evidence report keep such a run `passed` and show a fixed
warning in the run summary, a `::warning::` annotation and the release-notes
evidence, so promotion proceeds. Raw hook output is never copied into the
release notes. Any other failed step still fails the run.

`report.py` writes that diagnosis, the last good run read from the release
notes evidence, the uncertainties and a next step for the category to the run
summary. Only regressions open or update a `Release validation regression in
<tag>` issue with the same diagnosis. A repeated signature adds a short
comment. A new signature replaces the body and keeps the previous body in a
comment. Availability, harness and ambiguous failures produce warnings without
issues, irrespective of consecutive days. Issues are identified by a hidden
marker, not just their title.

An ambiguous candidate failure remains in the run summary for investigation;
it does not automatically start another validation. A maintainer can manually
run a Latest baseline with the same ambiguous providers, region and
hosted-agent resource scope, setting `compare_for` to the candidate tag and
`compare_run` to its workflow run URL. Promotion is forcibly disabled. A
passing baseline reports the candidate regression; a failed baseline remains
inconclusive. An ambiguous failure of Latest has no independent baseline.

Both-provider success closes marked regression issues for that exact tag only,
and the legacy `Scheduled release validation failed for <tag>` issues. The
issue history is preserved.
An older issue is not automatically closed just because another version passes.
If a fix requires a new version, review the new evidence and close the older
issue explicitly. No release tag is moved.

Comparisons share the existing single-run concurrency group. GitHub may replace
a pending comparison with a newer queued validation or cleanup.

Each run creates and removes two spokes, so it costs about the hourly price of
one standard scenario for a few hours a day.

## Daily cleanup

`.github/workflows/release-validation-cleanup.yml` runs every day at 06:00 UTC
(and on demand, with `max_age_hours` and `dry_run` inputs). It starts the
executor VM and runs `cleanup.sh` on it through Run Command, because only the VM
identity can delete resource groups. The script removes, without waiting:

- the Search shared private links and Search services of `rg-relval-*` groups
  created more than `max_age_hours` (default 48) ago, then those groups, the
  network group last. A network group left alone after a teardown counts as
  old after 6 hours, because Azure can report a recent creation time for it
- every soft-deleted Foundry account of a `rg-relval-*` group (it otherwise
  holds the agent subnet and blocks the network group deletion)
- hub peerings `to-spoke-relval-*` whose spoke is gone or being removed

Groups with a management lock (for example a kept environment), the groups of a
validation running on the executor and the hub are never removed. Failed
actions show as a warning and are retried the next day.
The cleanup shares the validation concurrency group, so it never overlaps a
validation. GitHub keeps one pending run per group, so a cleanup queued behind
a running validation replaces an older pending run.

Some subscriptions run a governance automation (for example
`MCAPSGovernance-AutomationApp`) that deallocates VMs at night, at about
03:00-04:00 UTC. A run that overlaps that window loses the executor. The
`Follow validation` step detects a stopped executor and fails within minutes
with an explicit error instead of waiting for its timeout. Dispatch manual runs
outside that window and redispatch when this error appears.

## One-time setup

Run `bootstrap-hub.sh` once (`--name` sets the hub name prefix, default
`agentlz-relval`. Rerun an existing hub with the `--name` and
`--resource-group` it was created with) with an account that can create resources and role
assignments in the subscription. It creates the hub resource group, VNet, NAT
gateway, executor VM and identities, the private evidence storage account and
its private endpoint, and the GitHub OIDC federated credential. Then create the
`release-validation` GitHub environment with the `RELVAL_*` variables the
script prints.

## Operating notes

- Only one validation runs at a time (workflow concurrency group and
  `max-parallel: 1`). `launch.sh` also refuses to start while a run is active.
  It first stops units left by a cancelled or deleted workflow run, without
  teardown. Delete their resource groups by hand. Give manual runs a `RUN_KEY`
  whose first segment is not a number, such as `manual-1`, so they are never
  stopped.
- Run Command allows one command per VM and about 4 KB of output, so evidence
  is transferred in pages.
- The evidence storage account is private. The executor reaches it through the
  hub private endpoint and an `/etc/hosts` pin.
- The VM deallocates itself after the evidence is collected. The NAT gateway
  and private endpoint have a small permanent cost.
- To run manually, start the VM and invoke `launch.sh` through
  `az vm run-command invoke`, then use `vm-evidence.sh` with `HUB_RG`,
  `HUB_VM` and `RUN_KEY`.
- To check a fix before cutting a release, set `SOURCE_REF` to the candidate
  branch when calling `launch.sh`. It deploys that branch instead of the tag.
  Never publish the evidence of such a run for a release.
- Teardown first removes the Search shared private links and the Search
  services, then starts the resource group deletions and does not wait for
  them. The shared private link otherwise blocks the group deletion and leaks
  one unit of the standard Search quota per run.
  Set `WAIT_FOR_TEARDOWN=true` to run the full `azd down` with verification.
- If teardown leaves resources behind, the daily cleanup removes them after
  48 hours. To clean up by hand earlier, go in this order: delete the
  Search shared private links (`az search shared-private-link-resource
  delete`) and the Search service, delete the
  environment and app resource groups (`rg-relval-<env>` and
  `rg-relval-<env>-app`), purge the soft-deleted Foundry account
  (`az cognitiveservices account purge`, about 30 minutes), then delete the
  network resource group (`rg-relval-<env>-network`). The account holds the
  agent subnet until it is purged.
