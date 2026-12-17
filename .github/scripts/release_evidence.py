"""Bind release PR quality checks to the tree checked out by GitHub Actions."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlparse
import zipfile


SHA = re.compile(r"[0-9a-f]{40}\Z")
RELEASE = re.compile(r"release/(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
REPOSITORY = "Azure/agent-landing-zone"
WORKFLOW = ".github/workflows/quality-gate.yml"
ACTIONS_APP = 15368
TRUSTED_FILES = (
    ".github/workflows/quality-gate.yml",
    ".github/scripts/quality-gate.py",
    ".github/scripts/release_evidence.py",
)


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding="utf-8",
    ).stdout.strip()


def api(path: str, *, paginate: bool = False):
    command = ["gh", "api", path]
    if paginate:
        command.extend(["--paginate", "--slurp"])
    result = subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return json.loads(result.stdout)


def record(event: dict, checkout_sha: str, run_id: str, attempt: str) -> dict:
    pr = event["pull_request"]
    head = pr["head"]["sha"]
    base = pr["base"]["sha"]
    if (
        event["repository"]["full_name"] != REPOSITORY
        or pr["head"]["repo"]["full_name"] != REPOSITORY
        or pr["base"]["repo"]["full_name"] != REPOSITORY
        or pr["base"]["ref"] != "main"
        or not RELEASE.fullmatch(pr["head"]["ref"])
        or not all(SHA.fullmatch(value) for value in (head, base, checkout_sha))
        or not run_id.isdecimal()
        or not attempt.isdecimal()
        or git("rev-parse", "HEAD") != checkout_sha
    ):
        raise ValueError("Invalid release pull request or checked-out commit")
    return {
        "pr": pr["number"],
        "head": head,
        "base": base,
        "checkout": checkout_sha,
        "tree": git("rev-parse", f"{checkout_sha}^{{tree}}"),
        "run_id": run_id,
        "attempt": attempt,
    }


def _read_artifact(repo: str, run: dict) -> dict:
    name = f"release-quality-evidence-{run['id']}-{run['run_attempt']}"
    pages = api(f"repos/{repo}/actions/runs/{run['id']}/artifacts?per_page=100", paginate=True)
    matching = [
        item for page in pages for item in page["artifacts"]
        if item["name"] == name and not item["expired"]
    ]
    if len(matching) != 1 or matching[0]["size_in_bytes"] > 65536:
        raise ValueError("Missing or ambiguous release quality evidence")
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/artifacts/{matching[0]['id']}/zip"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if len(result.stdout) > 65536:
        raise ValueError("Release evidence archive is too large")
    with zipfile.ZipFile(io.BytesIO(result.stdout)) as archive:
        files = archive.infolist()
        if len(files) != 1 or files[0].filename != "release-quality-evidence.json":
            raise ValueError("Unexpected release evidence archive")
        if files[0].file_size > 8192:
            raise ValueError("Release evidence is too large")
        return json.loads(archive.read(files[0]))


def check_run(repo: str, head: str, merged_at: str, name: str,
              path: str, event: str) -> dict:
    pages = api(f"repos/{repo}/commits/{head}/check-runs?per_page=100", paginate=True)
    matching = [
        item for page in pages for item in page["check_runs"]
        if item.get("name") == name
        and item.get("app", {}).get("id") == ACTIONS_APP
    ]
    if not matching:
        raise ValueError(f"Missing PR check: {name}")
    check = max(matching, key=lambda item: (item.get("started_at") or "", item["id"]))
    if (
        check["status"] != "completed"
        or check["conclusion"] != "success"
        or not check.get("completed_at")
        or check["completed_at"] > merged_at
    ):
        raise ValueError(f"PR check was not successful before merge: {name}")
    url = urlparse(check.get("details_url") or "")
    match = re.fullmatch(rf"/{re.escape(repo)}/actions/runs/(\d+)/job/\d+", url.path)
    if url.scheme != "https" or url.netloc != "github.com" or not match:
        raise ValueError(f"Invalid PR check URL: {name}")
    run = api(f"repos/{repo}/actions/runs/{match.group(1)}")
    if (
        run.get("path") != path
        or run.get("event") != event
        or run.get("head_sha") != head
        or run.get("status") != "completed"
        or run.get("conclusion") != "success"
    ):
        raise ValueError(f"PR check run is not trusted: {name}")
    return run


def _quality_run(repo: str, head: str, merged_at: str) -> dict:
    return check_run(repo, head, merged_at, "quality-gate", WORKFLOW, "pull_request")


def merged_release(repo: str, merged_sha: str) -> dict:
    if repo != REPOSITORY or not SHA.fullmatch(merged_sha):
        raise ValueError("Invalid repository or merged commit")
    pages = api(f"repos/{repo}/commits/{merged_sha}/pulls?per_page=100", paginate=True)
    matches = [
        pr for page in pages for pr in page
        if pr.get("merged_at") and pr.get("merge_commit_sha") == merged_sha
    ]
    if len(matches) != 1:
        raise ValueError("Commit is not the unique merge of a pull request")
    pr = matches[0]
    if (
        pr["head"]["repo"]["full_name"] != repo
        or pr["base"]["repo"]["full_name"] != repo
        or pr["base"]["ref"] != "main"
        or not RELEASE.fullmatch(pr["head"]["ref"])
        or not SHA.fullmatch(pr["head"]["sha"])
    ):
        raise ValueError("Not a same-repository release PR to main")
    return pr


def reusable(repo: str, merged_sha: str) -> bool:
    pr = merged_release(repo, merged_sha)
    parents = git("rev-list", "--parents", "-n", "1", merged_sha).split()
    if len(parents) < 2:
        raise ValueError("Merged release has no parent")
    subprocess.run(
        ["git", "diff", "--quiet", parents[1], merged_sha, "--", *TRUSTED_FILES],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    run = _quality_run(repo, pr["head"]["sha"], pr["merged_at"])
    evidence = _read_artifact(repo, run)
    expected = {
        "pr": pr["number"],
        "head": pr["head"]["sha"],
        "run_id": str(run["id"]),
        "attempt": str(run["run_attempt"]),
        "tree": git("rev-parse", f"{merged_sha}^{{tree}}"),
    }
    if any(evidence.get(key) != value for key, value in expected.items()):
        raise ValueError("PR evidence does not match the merged tree")
    if not all(SHA.fullmatch(evidence.get(key, "")) for key in ("base", "checkout", "tree")):
        raise ValueError("PR evidence contains invalid object IDs")
    return True


def main() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    evidence = record(event, os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"],
                      os.environ["GITHUB_RUN_ATTEMPT"])
    target = Path(os.environ["RUNNER_TEMP"]) / "release-quality-evidence.json"
    target.write_text(json.dumps(evidence), encoding="utf-8")


if __name__ == "__main__":
    main()
