"""Decide whether a complete region's validation can be retried elsewhere."""

from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path

from classify import ANSI, classify_provider, failed_step, step_output

LOGGER = logging.getLogger(__name__)
CAPACITY = "ManagedEnvironmentCapacityHeavyUsageError"
CAPACITY_CODE = re.compile(
    r'(?:"[Cc]ode"\s*:\s*"' + CAPACITY + r'"|'
    r'\b(?:ERROR CODE|Code)\s*[:=]\s*"?'
    + CAPACITY + r'(?![A-Za-z0-9_])"?|'
    r'\(' + CAPACITY + r'\)|\b' + CAPACITY + r':)'
)
CODE_FIELD = re.compile(r'(?i)\bcode["\']?\s*[:=]\s*["\']?([A-Za-z][A-Za-z0-9_]*)')
AZURE_WRAPPERS = {CAPACITY, "DeploymentFailed", "ResourceDeploymentFailure"}
REGIONS = ("swedencentral", "westus3", "eastus")


def next_region(result: str, current: str, providers: list[str], allow_fallback: bool) -> str:
    if result != "capacity" or not allow_fallback or providers != ["bicep", "terraform"]:
        return ""
    if current not in REGIONS:
        return ""
    index = REGIONS.index(current)
    return REGIONS[index + 1] if index + 1 < len(REGIONS) else "exhausted"


def region_result(root: Path, tag: str, providers: list[str], region: str, run_id: str) -> str:
    """Return passed, capacity or failed without mixing evidence across regions."""
    outcomes = []
    for provider in providers:
        directory = root / f"release-validation-{tag}-{provider}-{run_id}-{region}"
        status_path = directory / "status.json"
        transcript_path = directory / "transcript.log"
        execution_path = directory / "execution.json"
        if not status_path.is_file() or not execution_path.is_file():
            return "failed"
        if json.loads(execution_path.read_text(encoding="utf-8")).get("status") != "success":
            return "failed"
        status = json.loads(status_path.read_text(encoding="utf-8"))
        if (status.get("state") != "completed" or status.get("provider") != provider
                or status.get("release") != tag or status.get("source_ref") != tag
                or status.get("location") != region):
            return "failed"
        result = classify_provider(directory, provider, tag)
        if result["category"] == "passed":
            outcomes.append("passed")
            continue
        step = failed_step(status)
        if not step or step.get("kind") != "user" or not transcript_path.is_file():
            return "failed"
        output = step_output(
            transcript_path.read_text(encoding="utf-8", errors="replace"),
            int(step["exit"]), status["steps"].index(step),
        )
        output = ANSI.sub("", output)
        codes = set(CODE_FIELD.findall(output))
        if (result["category"] != "environment"
                or result.get("azure_codes") != [CAPACITY]
                or not CAPACITY_CODE.search(output) or codes - AZURE_WRAPPERS):
            return "failed"
        outcomes.append("capacity")
    return "capacity" if "capacity" in outcomes else "passed"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--providers", required=True, help="JSON array of providers")
    parser.add_argument("--region", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--next-for", choices=("passed", "capacity", "failed"))
    parser.add_argument("--allow-fallback", choices=("true", "false"), default="false")
    args = parser.parse_args()
    providers = json.loads(args.providers)
    if not providers or any(provider not in ("bicep", "terraform") for provider in providers):
        raise ValueError("Invalid providers")
    if args.next_for:
        print(next_region(args.next_for, args.region, providers, args.allow_fallback == "true"))
        return 0
    result = region_result(args.artifacts, args.tag, providers, args.region, args.run_id)
    LOGGER.info("Region %s: %s", args.region, result)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
