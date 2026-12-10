"""Report confirmed release regressions, or compare ambiguous failures to Latest."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import subprocess

from classify import classify_provider

LOGGER = logging.getLogger(__name__)


def gh(*args: str) -> str:
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode:
        LOGGER.error("GitHub CLI failed: %s", result.stderr.strip())
        raise subprocess.CalledProcessError(result.returncode, result.args, result.stdout, result.stderr)
    return result.stdout.strip()


LEGACY_TITLE = "Scheduled release validation failed for {tag}"
NEXT_STEPS = {
    "regression": "Product errors were found. Fix on a feature branch from develop, validate the fix and cut a "
                  "patch release.",
    "ambiguous": "The cause is not proven. Compare this run with the last good run and the Latest baseline "
                 "before choosing a fix. Do not patch only because of this failure.",
    "environment": "Azure or the validation harness failed, not the product. Revalidate later. A product patch "
                   "is only needed if the same signature repeats.",
}
RUN_LINK = re.compile(r"\((https://github\.com/[^)\s]+/actions/runs/\d+)\)")


def marker(tag: str) -> str:
    return f"<!-- release-validation-regression:{tag} -->"


def signature_marker(signature: str) -> str:
    return f"<!-- release-validation-signature:{signature} -->"


def last_good_runs(repo: str, tag: str) -> dict[str, str]:
    """Latest passing run per provider, read from the release notes evidence."""
    try:
        body = gh("release", "view", tag, "--repo", repo, "--json", "body", "-q", ".body")
    except (subprocess.CalledProcessError, OSError):
        return {}
    found: dict[str, str] = {}
    for line in body.replace("\r\n", "\n").split("\n"):
        link = RUN_LINK.search(line)
        if not link:
            continue
        for provider in ("bicep", "terraform"):
            if f"<!-- release-validation:{provider} -->" in line:
                found.setdefault(provider, link.group(1))
            elif "release-validation:history" in line and provider in line.lower() and "passed" in line:
                date = re.search(r"Revalidated on (\S+):", line)
                found[provider] = f"{link.group(1)} ({date.group(1)})" if date else link.group(1)
    return found


def uncertainties(result: dict) -> list[str]:
    notes = []
    if result["category"] != "regression" and not result.get("azure_codes") and not result.get("product_codes"):
        notes.append("No known Azure or product error code was found in the failed step.")
    excerpt = result.get("error_excerpt") or ""
    if "inspect local CLI diagnostics securely" in excerpt:
        notes.append("This release hides the failed CLI command and its output, so the root cause is not visible. "
                     "Releases with the improved deploy diagnostics show the command, exit code and redacted output.")
    if "succeeded without the expected image" in excerpt:
        notes.append("ACR can report a run as Succeeded before its output images are listed. The image may exist, "
                     "so this can be a transient race and not a product defect.")
    if not result.get("diagnostics") and result["category"] != "passed":
        notes.append("No pre-teardown diagnostics were captured.")
    if result.get("teardown"):
        notes.append(f"Teardown state: {result['teardown']}. The temporary environment is no longer available.")
    return notes


def diagnosis(result: dict, last_good: dict[str, str]) -> str:
    """Markdown diagnosis for one provider, built only from sanitized evidence."""
    lines = [f"### {result['provider']}: {result['category']}",
             f"- Step: `{result.get('step')}` ({result.get('command_kind') or 'unknown'} command, "
             f"exit {result.get('exit', 'unknown')})",
             f"- Cause: {result.get('cause', 'unknown')}. {' '.join(result.get('reasons') or [])}"]
    if result.get("signature"):
        lines.append(f"- Signature: `{result['signature']}`")
    if result.get("recovered"):
        lines.append(f"- Recovered by retry: {', '.join(result['recovered'])}")
    lines.append(f"- Last good run: {last_good.get(result['provider'], 'not found in the release notes')}")
    if result.get("error_excerpt"):
        lines += ["", "Relevant error output (sanitized):", "", "```text", result["error_excerpt"], "```"]
    if result.get("diagnostics"):
        lines += ["", "<details><summary>Diagnostics captured before teardown</summary>", "", "```text",
                  result["diagnostics"], "```", "", "</details>"]
    notes = uncertainties(result)
    if notes:
        lines += ["", "Uncertainties:"] + [f"- {note}" for note in notes]
    if result["category"] in NEXT_STEPS:
        lines += ["", f"Next step: {NEXT_STEPS[result['category']]}"]
    return "\n".join(lines)


def combined_signature(results: list[dict]) -> str:
    return "-".join(sorted(result["signature"] for result in results if result.get("signature"))) or "unknown"


def provider_evidence_dir(
    artifacts: Path, tag: str, provider: str, run_id: str, region: str, provider_count: int,
) -> Path:
    """Resolve the named artifact folder or actions/download-artifact's single-artifact root layout."""
    expected = artifacts / f"release-validation-{tag}-{provider}-{run_id}-{region}"
    if expected.is_dir():
        return expected
    status_path = artifacts / "status.json"
    if provider_count == 1 and status_path.is_file():
        status = json.loads(status_path.read_text(encoding="utf-8"))
        if any(status.get(key) != value for key, value in {
            "provider": provider, "release": tag, "source_ref": tag, "location": region,
        }.items()):
            raise FileNotFoundError(f"Downloaded evidence does not match {provider} in {region}.")
        return artifacts
    if provider_count == 1 and any((artifacts / name).is_file()
                                   for name in ("transcript.log", "execution.json", "commands.sh", "report.md")):
        return artifacts
    raise FileNotFoundError(f"Downloaded evidence directory is missing for {provider} in {region}.")


def issues(repo: str, tag: str, legacy: bool = False) -> list[dict]:
    title = LEGACY_TITLE.format(tag=tag) if legacy else f"Release validation regression in {tag}"
    found = json.loads(gh("issue", "list", "--repo", repo, "--state", "open",
                          "--search", f'"{title}" in:title', "--limit", "100", "--json", "number,title,body"))
    return [issue for issue in found if issue["title"] == title and (legacy or marker(tag) in issue["body"])]


def open_issue(repo: str, tag: str, body: str, signature: str = "", run_url: str = "") -> None:
    """Create one issue per tag. Same cause adds a short comment, a new cause updates the body."""
    body = f"{marker(tag)}\n{signature_marker(signature)}\n\n{body}" if signature else f"{marker(tag)}\n\n{body}"
    existing = issues(repo, tag)
    if not existing:
        gh("issue", "create", "--repo", repo, "--title", f"Release validation regression in {tag}", "--body", body)
        return
    number, previous = str(existing[0]["number"]), existing[0]["body"]
    if previous == body:
        return
    if signature and signature_marker(signature) in previous:
        gh("issue", "comment", number, "--repo", repo, "--body",
           f"Failed again with the same cause (signature `{signature}`): {run_url}")
        return
    gh("issue", "comment", number, "--repo", repo, "--body",
       f"The failure cause changed. The issue body now shows the new diagnosis. Previous diagnosis:\n\n"
       f"<details><summary>Previous body</summary>\n\n{previous}\n\n</details>")
    gh("issue", "edit", number, "--repo", repo, "--body", body)


def close_issues(repo: str, tag: str, run_url: str) -> None:
    for issue in issues(repo, tag) + issues(repo, tag, legacy=True):
        gh("issue", "close", str(issue["number"]), "--repo", repo, "--comment",
           f"{tag} passed validation with Bicep and Terraform: {run_url}")


def report(
    results: list[dict], *, repo: str, tag: str, latest: str, run_url: str,
    ref: str, location: str, scope: str, validate_result: str,
    compare_for: str = "", compare_run: str = "",
) -> list[str]:
    """Return summary lines. Only confirmed regressions create/update issues."""
    lines = [f"## Failure classification: {tag}", f"Run: {run_url}"]
    for result in results:
        lines.append(f"- {result['provider']}: **{result['category']}**. {' '.join(result['reasons'])}")
    failed = [result for result in results if result["category"] != "passed"]
    last_good = last_good_runs(repo, tag) if failed or any(r.get("recovered") for r in results) else {}
    for result in results:
        if result["category"] != "passed" or result.get("recovered"):
            lines += ["", diagnosis(result, last_good)]
    lines.append("")
    regressions = [result for result in results if result["category"] == "regression"]
    ambiguous = [result["provider"] for result in results if result["category"] == "ambiguous"]
    if regressions:
        details = "\n\n".join(diagnosis(result, last_good) for result in failed)
        open_issue(repo, tag, f"Validation found product errors in {tag}.\n\n{details}\n\n"
                   f"Evidence: [workflow run and artifacts]({run_url}).",
                   signature=combined_signature(regressions), run_url=run_url)

    all_passed = all(result["category"] == "passed" for result in results) and validate_result == "success"
    if compare_for:
        if all_passed:
            providers = ", ".join(result["provider"] for result in results)
            open_issue(repo, compare_for,
                       f"Ambiguous validation of {compare_for} failed: {compare_run}\n\n"
                       f"Latest baseline {tag} passed with the same providers ({providers}), region "
                       f"({location}) and hosted-agent resource scope: {run_url}\n\n"
                       "The baseline comparison identifies a candidate regression. "
                       "Review both runs before choosing the fix.")
            lines.append(f"Baseline passed: reported a regression in {compare_for}.")
        else:
            lines.append("Baseline failed: the original failure is inconclusive, not automatically an Azure outage.")
    elif all_passed:
        if {result["provider"] for result in results} == {"bicep", "terraform"}:
            close_issues(repo, tag, run_url)
            lines.append("Closed regression issues for this exact tag after both providers passed.")
    elif ambiguous and tag != latest:
        providers = "both" if len(ambiguous) == 2 else ambiguous[0]
        gh("workflow", "run", "release-validation.yml", "--repo", repo, "--ref", ref,
           "-f", f"release_tag={latest}", "-f", f"providers={providers}",
           "-f", f"location={location}", "-f", f"hosted_agent_resource_scope={scope}",
           "-f", "promote=false", "-f", "keep_environment=false",
           "-f", f"compare_for={tag}", "-f", f"compare_run={run_url}")
        lines.append(f"Requested a Latest baseline comparison ({latest}, {providers}) without promotion.")
    elif ambiguous:
        lines.append("Latest has no independent baseline: no issue opened. Use the diagnosis above before acting.")

    if not all_passed and not regressions:
        LOGGER.warning("::warning::%s", lines[-1] if ambiguous or compare_for else
                       "Environment/executor failure: no regression issue opened. See the evidence.")
    return lines


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    repo, tag, latest = (os.environ[name] for name in ("GITHUB_REPOSITORY", "RELEASE_TAG", "LATEST_TAG"))
    run_url, compare_for, compare_run = (os.environ.get(name, "") for name in ("RUN_URL", "COMPARE_FOR", "COMPARE_RUN"))
    providers = json.loads(os.environ["PROVIDERS"])
    if (not re.fullmatch(r"v\d+\.\d+\.\d+", tag) or not re.fullmatch(r"v\d+\.\d+\.\d+", latest)
            or not providers or any(provider not in ("bicep", "terraform") for provider in providers)):
        raise ValueError("Invalid release/provider inputs")
    url_pattern = re.escape(f"{os.environ['GITHUB_SERVER_URL']}/{repo}/actions/runs/") + r"\d+"
    if not re.fullmatch(url_pattern, run_url):
        raise ValueError("Invalid workflow run URL")
    if compare_for and (not re.fullmatch(r"v\d+\.\d+\.\d+", compare_for) or compare_for == tag
                        or not re.fullmatch(url_pattern, compare_run)):
        raise ValueError("Invalid comparison inputs")
    results = [
        classify_provider(
            provider_evidence_dir(
                Path("artifacts"), tag, provider, os.environ["GITHUB_RUN_ID"],
                os.environ["AZ_LOCATION"], len(providers),
            ),
            provider, tag,
        )
        for provider in providers
    ]
    Path("classification.json").write_text(json.dumps({"providers": results}, indent=2), encoding="utf-8")
    lines = report(results, repo=repo, tag=tag, latest=latest, run_url=run_url,
                   ref=os.environ["GITHUB_REF_NAME"], location=os.environ["AZ_LOCATION"],
                   scope=os.environ["HOSTED_SCOPE"], validate_result=os.environ["VALIDATE_RESULT"],
                   compare_for=compare_for, compare_run=compare_run)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
