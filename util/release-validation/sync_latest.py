"""Reconcile the latest branch with the currently validated Latest release."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys

LOGGER = logging.getLogger(__name__)
TAG = re.compile(r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\Z")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")


def api(path: str, *, method: str = "GET", data: dict | None = None) -> dict:
    command = ["gh", "api", "--method", method, path]
    if data is not None:
        command.extend(["--input", "-"])
    result = subprocess.run(
        command, input=json.dumps(data) if data is not None else None,
        text=True, encoding="utf-8", stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=True,
    )
    return json.loads(result.stdout)


def latest_target(repository: str, expected_tag: str) -> str:
    release = api(f"repos/{repository}/releases/latest")
    if (release.get("tag_name") != expected_tag or release.get("draft") is not False
            or release.get("prerelease") is not False):
        raise ValueError(f"{expected_tag} is no longer the published Latest release; inspect before recovery")
    sha = api(f"repos/{repository}/commits/{expected_tag}").get("sha", "")
    if not SHA.fullmatch(sha):
        raise ValueError(f"Cannot resolve {expected_tag} to an exact commit")
    return sha


def branch_target(repository: str) -> str | None:
    try:
        ref = api(f"repos/{repository}/git/ref/heads/latest")
    except subprocess.CalledProcessError as exc:
        if "HTTP 404" in (exc.stderr or ""):
            return None
        raise
    sha = ref.get("object", {}).get("sha", "")
    if ref.get("ref") != "refs/heads/latest" or not SHA.fullmatch(sha):
        raise ValueError("The latest branch response is invalid")
    return sha


def reconcile(repository: str, expected_tag: str) -> str:
    if not REPOSITORY.fullmatch(repository) or not TAG.fullmatch(expected_tag):
        raise ValueError("Invalid repository or release tag")
    sha = latest_target(repository, expected_tag)
    current = branch_target(repository)
    if current != sha:
        if latest_target(repository, expected_tag) != sha:
            raise ValueError("Release tag moved while reconciling; inspect before recovery")
        if current is None:
            api(f"repos/{repository}/git/refs", method="POST",
                data={"ref": "refs/heads/latest", "sha": sha})
        else:
            api(f"repos/{repository}/git/refs/heads/latest", method="PATCH",
                data={"sha": sha, "force": False})
    actual = branch_target(repository)
    final_sha = latest_target(repository, expected_tag)
    if actual != sha or final_sha != sha:
        raise ValueError("Latest release or branch changed during reconciliation; inspect before recovery")
    return sha


def main() -> int:
    tag = os.environ["RELEASE_TAG"]
    try:
        sha = reconcile(os.environ["GITHUB_REPOSITORY"], tag)
    except (ValueError, KeyError, json.JSONDecodeError, subprocess.CalledProcessError) as exc:
        detail = " ".join((exc.stderr or "").split()) if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        message = (
            f"Latest release and branch could not be reconciled for {tag}: {detail or exc}. "
            "Inspect both before any retry; no force update is attempted."
        )
        LOGGER.error("::error::%s", message)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write(f"### Latest synchronization failed\n\n{message}\n")
        return 1
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
        output.write(f"### Latest synchronized\n\nRelease {tag} and branch `latest` point to `{sha}`.\n")
    LOGGER.info("Release %s and latest branch point to %s", tag, sha)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sys.exit(main())
