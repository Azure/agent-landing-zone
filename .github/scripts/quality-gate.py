#!/usr/bin/env python3
"""Classify documentation-only PRs and verify their required quality checks."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile

from release_evidence import reusable


INFRASTRUCTURE_JOBS = {
    "terraform-contracts", "deployment-contracts", "build-and-lint",
}
EXPECTED_JOBS = INFRASTRUCTURE_JOBS | {"changes", "agentic-assets"}
ROOT_DOCUMENTS = {"README.md", "CHANGELOG.md", "CONTRIBUTING.md"}


def documentation_only(paths: list[str]) -> bool:
    if not paths:
        return False
    for path in paths:
        parts = PurePosixPath(path).parts
        if ".." in parts or not path.endswith(".md"):
            return False
        if path not in ROOT_DOCUMENTS and not path.startswith(("specs/", "docs/")):
            return False
    return True


def infrastructure_required(event: str, base: str, head: str) -> bool:
    if event != "pull_request":
        return True
    if not all(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha) for sha in (base, head)):
        raise ValueError("Pull request base and head must be full commit SHAs")
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}", "--"],
        check=True, stdout=subprocess.PIPE,
    )
    paths = [os.fsdecode(path) for path in result.stdout.split(b"\0") if path]
    return not documentation_only(paths)


def verify(needs: dict) -> None:
    if set(needs) != EXPECTED_JOBS:
        raise ValueError(f"Unexpected prerequisite jobs: {sorted(needs)}")
    if needs["changes"].get("result") != "success":
        raise ValueError("changes must succeed")
    reused = needs["changes"].get("outputs", {}).get("reused")
    if reused not in {"true", "false"}:
        raise ValueError("Missing or invalid release evidence classification")
    expected_assets = "skipped" if reused == "true" else "success"
    if needs["agentic-assets"].get("result") != expected_assets:
        raise ValueError(f"agentic-assets must be {expected_assets}")
    required = needs["changes"].get("outputs", {}).get("infrastructure")
    if required not in {"true", "false"}:
        raise ValueError("Missing or invalid infrastructure classification")
    if reused == "true" and required != "false":
        raise ValueError("Reused release evidence must skip infrastructure jobs")
    expected = "success" if required == "true" else "skipped"
    failed = sorted(
        name for name in INFRASTRUCTURE_JOBS if needs[name].get("result") != expected
    )
    if failed:
        raise ValueError(f"Expected infrastructure jobs to be {expected}: {failed}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("classify", "verify"))
    args = parser.parse_args()
    if args.command == "classify":
        event = os.environ["EVENT_NAME"]
        reused = False
        if event == "push" and os.environ.get("GITHUB_REF") == "refs/heads/main":
            try:
                reused = reusable(
                    os.environ.get("GITHUB_REPOSITORY", ""),
                    os.environ.get("GITHUB_SHA", ""),
                )
            except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError,
                    zipfile.BadZipFile) as exc:
                logging.warning("Release evidence unavailable, running full checks: %s", exc)
        required = not reused and infrastructure_required(
            event, os.environ.get("BASE_SHA", ""), os.environ.get("HEAD_SHA", ""),
        )
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            output.write(f"infrastructure={str(required).lower()}\n")
            output.write(f"reused={str(reused).lower()}\n")
        logging.info("Infrastructure checks required: %s", required)
        logging.info("Release PR evidence reused: %s", reused)
    else:
        verify(json.loads(os.environ["NEEDS_JSON"]))
        logging.info("All required checks passed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        logging.error("%s", exc)
        raise SystemExit(1) from exc
