"""Classify a failed live release validation as environment, regression or ambiguous.

Used by .github/workflows/release-validation.yml to distinguish availability
failures from regressions, without relying on consecutive failed runs.

- environment: the failure comes from Azure or from the validation harness.
  Evidence: the run never produced a status, a harness step failed, Azure
  Service Health reported an overlapping issue for a service mentioned in the
  failed command, or the output has only Azure availability error codes.
- regression: the failed step output has only product error codes (template,
  Terraform configuration, Python hook or smoke test failures).
- ambiguous: both kinds of codes, or neither. The workflow then validates the
  Latest release with the same provider and settings. A passing baseline
  confirms a candidate regression. A failing baseline is not proof of an
  outage: unresolved failures remain visible for maintainer investigation.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOGGER = logging.getLogger(__name__)

AZURE_CODES = re.compile(
    r"SkuNotAvailable|\w*QuotaExceeded|InsufficientQuota|exceed\w* (the )?(\w+ )?quota"
    r"|\w*AllocationFailed|OverconstrainedAllocationRequest|CapacityNotAvailable"
    r"|insufficient capacity|out of capacity|ServiceUnavailable|InternalServerError"
    r"|ManagedEnvironmentOperationFailed|TooManyRequests|RequestTimeout|GatewayTimeout"
    r"|ServerBusy|AnotherOperationInProgress|RetryableError"
    r"|RegionDoesNotAllowProvisioning|LocationNotAvailableForResourceType",
    re.IGNORECASE,
)
PRODUCT_CODES = re.compile(
    r"\bInvalidTemplate\b|\bError\s+BCP\d{3}\b|InvalidResourceReference|LinkedInvalidPropertyId"
    r"|InvalidRequestContent|Error: (Unsupported (argument|attribute)|Reference to undeclared"
    r"|Invalid reference|Missing required argument|Invalid function argument"
    r"|Incorrect attribute value type)|ModuleNotFoundError|SyntaxError",
)
# Terraform plans list Azure codes in retry settings, for example "InternalServerError",
PLAN_LIST_ITEM = re.compile(r'^\s*[-+~]?\s*"[A-Za-z]+",?\s*$')
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\r")
DEFAULT_WINDOW = timedelta(hours=6)
TEARDOWN_STEPS = {
    "disconnect-hub", "release-search-services", "azd-down", "azd-down-retry",
    "verify-removed", "force-delete-groups",
}


def _norm_region(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def run_window(status: dict, now: datetime) -> tuple[datetime, datetime]:
    end = _time(status.get("updated")) or now
    start = _time(status.get("started")) or end - DEFAULT_WINDOW
    return start, end


def service_issues(events: dict, location: str, start: datetime, end: datetime) -> list[dict]:
    """Return the Service Health service issues that hit the region during the run."""
    region = _norm_region(location)
    found = []
    for event in events.get("value") or []:
        props = event.get("properties") or {}
        if props.get("eventType") != "ServiceIssue":
            continue
        regions = {
            _norm_region(item.get("impactedRegion"))
            for impact in props.get("impact") or []
            for item in impact.get("impactedRegions") or []
        }
        if not regions & {region, "global", "nonregional"}:
            continue
        began = _time(props.get("impactStartTime")) or _time(props.get("lastUpdateTime"))
        mitigated = _time(props.get("impactMitigationTime"))
        if began is None or began > end or (mitigated and mitigated < start):
            continue
        found.append({
            "trackingId": event.get("name"),
            "status": props.get("status"),
            "services": sorted({impact.get("impactedService") for impact in props.get("impact") or []} - {None}),
            "impactStartTime": props.get("impactStartTime"),
            "impactMitigationTime": props.get("impactMitigationTime"),
        })
    return found


def failed_step(status: dict) -> dict | None:
    steps = status.get("steps") or []
    cleanup = next((i for i, step in enumerate(steps) if step.get("name") in TEARDOWN_STEPS), len(steps))
    failed = [step for step in steps[:cleanup] if step.get("exit") not in (0, None)]
    return failed[-1] if failed else None


def step_output(transcript: str, exit_code: int, index: int) -> str:
    """Match the completed command by step position, not a cleanup exit code."""
    blocks = re.split(r"(?m)^\$ ", ANSI.sub("", transcript))
    completed = [block for block in blocks if re.search(r"(?m)^\[exit \d+, \d+s\]$", block)]
    if index < len(completed) and re.search(rf"(?m)^\[exit {exit_code}, \d+s\]$", completed[index]):
        return completed[index]
    return ""


def _codes(pattern: re.Pattern, text: str) -> list[str]:
    hits = []
    for line in text.splitlines():
        if PLAN_LIST_ITEM.match(line):
            continue
        hits.extend(match.group(0) for match in pattern.finditer(line))
    return sorted(set(hits))


def classify_provider(evidence: Path, provider: str | None = None, release: str | None = None) -> dict:
    status_path = evidence / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.is_file() else {}
    result = {"provider": provider or status.get("provider") or evidence.name, "step": status.get("step")}
    if status and ((provider and status.get("provider") != provider) or (release and status.get("release") != release)):
        return {**result, "category": "ambiguous", "reasons": ["Evidence does not match the requested release/provider."]}
    if status.get("result") == "passed" and status.get("state") == "completed":
        return {**result, "category": "passed", "reasons": []}
    if not status:
        return {**result, "category": "environment",
                "reasons": ["The validation never reported a status: the executor VM or Run Command failed."]}
    health_path = evidence / "service-health.json"
    issues = (json.loads(health_path.read_text(encoding="utf-8")).get("issues") or []) if health_path.is_file() else []
    result["service_issues"] = issues
    step = failed_step(status)
    if step is None:
        return {**result, "category": "ambiguous",
                "reasons": [f"No command failed, the validation stopped at step {status.get('step')} (timeout)."]}
    result["step"] = step.get("name")
    if step.get("kind") == "harness":
        return {**result, "category": "environment",
                "reasons": [f"Harness step {step.get('name')} failed: it is not part of the product."]}
    transcript = (evidence / "transcript.log").read_text(encoding="utf-8", errors="replace") \
        if (evidence / "transcript.log").is_file() else ""
    output = step_output(transcript, int(step.get("exit")), status["steps"].index(step))
    azure, product = _codes(AZURE_CODES, output), _codes(PRODUCT_CODES, output)
    result.update(azure_codes=azure, product_codes=product)
    if product and not azure:
        return {**result, "category": "regression",
                "reasons": [f"Step {step.get('name')} failed with product errors: {', '.join(product)}."]}
    if azure and not product:
        return {**result, "category": "environment",
                "reasons": [f"Step {step.get('name')} failed with Azure availability errors: {', '.join(azure)}."]}
    related = [
        issue for issue in issues
        if any(service and _norm_region(service) in _norm_region(output) for service in issue.get("services") or [])
    ]
    if not azure and not product and related:
        return {**result, "category": "environment",
                "reasons": ["Azure Service Health reports an overlapping issue for a service in the failed command."]}
    detail = f"Azure {', '.join(azure)} and product {', '.join(product)}" if azure else "no known error code"
    return {**result, "category": "ambiguous", "reasons": [f"Step {step.get('name')} failed with {detail}."]}


def overall(results: list[dict]) -> str:
    categories = {result["category"] for result in results if result["category"] != "passed"}
    for category in ("regression", "ambiguous", "environment"):
        if category in categories:
            return category
    return "passed"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    health = sub.add_parser("service-health", help="Keep only the relevant Service Health issues")
    health.add_argument("--events", type=Path, required=True, help="Microsoft.ResourceHealth/events response")
    health.add_argument("--evidence-dir", type=Path, required=True)
    health.add_argument("--location", required=True)
    classify = sub.add_parser("classify")
    classify.add_argument("--evidence-dir", type=Path, action="append", required=True)
    classify.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.command == "service-health":
        status_path = args.evidence_dir / "status.json"
        status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.is_file() else {}
        start, end = run_window(status, datetime.now(timezone.utc))
        issues = service_issues(json.loads(args.events.read_text(encoding="utf-8")), args.location, start, end)
        args.evidence_dir.mkdir(parents=True, exist_ok=True)
        (args.evidence_dir / "service-health.json").write_text(
            json.dumps({"issues": issues}, indent=2), encoding="utf-8")
        LOGGER.info("Service Health issues in %s during the run: %d", args.location, len(issues))
        return 0
    results = [classify_provider(path) for path in args.evidence_dir]
    report = {"category": overall(results), "providers": results}
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    LOGGER.info("Classification: %s", report["category"])
    for result in results:
        LOGGER.info("- %s: %s. %s", result["provider"], result["category"], " ".join(result["reasons"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
