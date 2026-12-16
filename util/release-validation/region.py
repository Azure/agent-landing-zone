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
SEARCH_CAPACITY = "ResourcesForSkuUnavailable"
CAPACITY_CODES = {CAPACITY, SEARCH_CAPACITY}
CAPACITY_PATTERN = "(?:" + "|".join(map(re.escape, sorted(CAPACITY_CODES))) + ")"
CAPACITY_CODE = re.compile(
    r'(?:"[Cc]ode"\s*:\s*"' + CAPACITY_PATTERN + r'"|'
    r'\b(?:ERROR CODE|Code)\s*[:=]\s*"?'
    + CAPACITY_PATTERN + r'(?![A-Za-z0-9_])"?|'
    r'\(' + CAPACITY_PATTERN + r'\)|\b' + CAPACITY_PATTERN + r':)'
)
CODE_FIELD = re.compile(r'(?i)\bcode["\']?\s*[:=]\s*["\']?([A-Za-z][A-Za-z0-9_]*)')
AZURE_WRAPPERS = CAPACITY_CODES | {"DeploymentFailed", "ResourceDeploymentFailure"}
FOUNDRY_WRAPPERS = {"OperationError", "ResourceProviderExtensionError", "BadRequest"}
FOUNDRY_CAPACITY_FAILURE = re.compile(
    r"ExtendedErrorInfo::\s*Kind:\s*AmlRp,\s*Code:\s*BadRequest,\s*Message:\s*"
    r"Capability host creation failed with agent messages:\s*"
    r".{0,5000}?\\?\"Messages\\?\"\s*:\s*\[\s*\\?\""
    r"Creating a new managed environment is unavailable at this time due to high demand in the current region\.",
    re.IGNORECASE | re.DOTALL,
)
REGIONS = ("westus3", "swedencentral", "eastus")


def parse_region_order(value: str | None) -> tuple[str, ...]:
    """Validate a configured permutation of every supported fallback region."""
    regions = tuple(part.strip().lower() for part in (value or "").split(",") if part.strip())
    if len(regions) != len(REGIONS) or set(regions) != set(REGIONS):
        raise ValueError("Region order must list westus3, swedencentral and eastus exactly once.")
    return regions


def next_region(
    result: str, current: str, providers: list[str], allow_fallback: bool,
    order: tuple[str, ...] = REGIONS,
) -> str:
    if result != "capacity" or not allow_fallback or providers != ["bicep", "terraform"]:
        return ""
    if current not in order:
        return ""
    index = order.index(current)
    return order[index + 1] if index + 1 < len(order) else "exhausted"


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
        if not step or not transcript_path.is_file():
            return "failed"
        output = step_output(
            transcript_path.read_text(encoding="utf-8", errors="replace"),
            int(step["exit"]), status["steps"].index(step),
        )
        if not output:
            return "failed"
        if step.get("kind") != "user":
            outcomes.append("failed")
            continue
        output = ANSI.sub("", output)
        codes = set(CODE_FIELD.findall(output))
        foundry_capacity = FOUNDRY_CAPACITY_FAILURE.search(output) is not None
        allowed_codes = AZURE_WRAPPERS | (FOUNDRY_WRAPPERS if foundry_capacity else set())
        azure_codes = set(result.get("azure_codes") or [])
        if (result["category"] == "environment" and azure_codes
                and azure_codes <= CAPACITY_CODES
                and CAPACITY_CODE.search(output) and not codes - allowed_codes):
            outcomes.append("capacity")
        else:
            outcomes.append("failed")
    if "capacity" in outcomes:
        return "capacity"
    return "failed" if "failed" in outcomes else "passed"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--tag")
    parser.add_argument("--providers", help="JSON array of providers")
    parser.add_argument("--region")
    parser.add_argument("--run-id")
    parser.add_argument("--region-order", default=",".join(REGIONS))
    parser.add_argument("--parse-order", metavar="ORDER", help="Validate and emit a configured region order as JSON")
    parser.add_argument("--next-for", choices=("passed", "capacity", "failed"))
    parser.add_argument("--allow-fallback", choices=("true", "false"), default="false")
    args = parser.parse_args()
    if args.parse_order is not None:
        print(json.dumps(parse_region_order(args.parse_order)))
        return 0
    missing = [name for name in ("artifacts", "tag", "providers", "region", "run_id") if getattr(args, name) is None]
    if missing:
        parser.error("the following arguments are required: " + ", ".join(f"--{name.replace('_', '-')}" for name in missing))
    order = parse_region_order(args.region_order)
    providers = json.loads(args.providers)
    if not providers or any(provider not in ("bicep", "terraform") for provider in providers):
        raise ValueError("Invalid providers")
    if args.next_for:
        print(next_region(args.next_for, args.region, providers, args.allow_fallback == "true", order))
        return 0
    result = region_result(args.artifacts, args.tag, providers, args.region, args.run_id)
    LOGGER.info("Region %s: %s", args.region, result)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
