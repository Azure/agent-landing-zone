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


def marker(tag: str) -> str:
    return f"<!-- release-validation-regression:{tag} -->"


def issues(repo: str, tag: str) -> list[dict]:
    title = f"Release validation regression in {tag}"
    found = json.loads(gh("issue", "list", "--repo", repo, "--state", "open",
                          "--search", f'"{title}" in:title', "--limit", "100", "--json", "number,title,body"))
    return [issue for issue in found if issue["title"] == title and marker(tag) in issue["body"]]


def open_issue(repo: str, tag: str, body: str) -> None:
    body = f"{marker(tag)}\n\n{body}"
    existing = issues(repo, tag)
    if existing:
        if existing[0]["body"] != body:
            gh("issue", "comment", str(existing[0]["number"]), "--repo", repo, "--body", body)
    else:
        gh("issue", "create", "--repo", repo, "--title", f"Release validation regression in {tag}", "--body", body)


def close_issues(repo: str, tag: str, run_url: str) -> None:
    for issue in issues(repo, tag):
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
    regressions = [result for result in results if result["category"] == "regression"]
    ambiguous = [result["provider"] for result in results if result["category"] == "ambiguous"]
    if regressions:
        details = "\n".join(
            f"- {result['provider']}, step `{result.get('step')}`: {' '.join(result['reasons'])}"
            for result in regressions
        )
        open_issue(repo, tag, f"Validation found product errors in {tag}.\n\n{details}\n\n"
                   f"Evidence: {run_url}\n\nFix on a feature branch from develop and validate the fix.")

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
        lines.append("Latest has no independent baseline: cause unclear, maintainer investigation required.")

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
        classify_provider(Path("artifacts") / f"release-validation-{tag}-{provider}-{os.environ['GITHUB_RUN_ID']}",
                          provider, tag)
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
