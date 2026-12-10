"""Regional fallback decisions use only complete, matching provider evidence."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "util" / "release-validation"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("release_validation_region", SCRIPTS / "region.py")
region = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(region)

TAG = "v1.2.3"
RUN = "123"
PROVIDERS = ["bicep", "terraform"]
CAPACITY = "ManagedEnvironmentCapacityHeavyUsageError"
FOUNDRY_CAPACITY_FIXTURE = ROOT / "tests" / "fixtures" / "release-validation-foundry-capacity.txt"


def write_evidence(root, provider, location="swedencentral", output=None, status_changes=None):
    directory = root / f"release-validation-{TAG}-{provider}-{RUN}-{location}"
    directory.mkdir(parents=True, exist_ok=True)
    failed = output is not None
    status = {
        "state": "completed", "result": "failed" if failed else "passed",
        "provider": provider, "location": location, "release": TAG, "source_ref": TAG,
        "steps": [{"name": "azd-provision", "kind": "user", "exit": int(failed), "seconds": 1}],
    }
    status.update(status_changes or {})
    (directory / "status.json").write_text(json.dumps(status), encoding="utf-8")
    (directory / "execution.json").write_text('{"status":"success"}', encoding="utf-8")
    (directory / "transcript.log").write_text(
        f"$ azd provision\n{output or 'ok'}\n[exit {int(failed)}, 1s]\n", encoding="utf-8",
    )
    return directory


def result(root, location="swedencentral"):
    return region.region_result(root, TAG, PROVIDERS, location, RUN)


@pytest.mark.parametrize("output", [
    f'{{"code": "{CAPACITY}"}}',
    f"ERROR CODE: {CAPACITY}",
    f'Code="{CAPACITY}"',
    f"ERROR: ({CAPACITY}) capacity unavailable",
    f"{CAPACITY}: capacity unavailable",
    f'{{"code": "DeploymentFailed", "details": [{{"code": "{CAPACITY}"}}]}}',
])
def test_exact_azure_capacity_code_triggers_fallback(tmp_path, output):
    write_evidence(tmp_path, "bicep", output=output)
    write_evidence(tmp_path, "terraform")
    assert result(tmp_path) == "capacity"


def test_foundry_wrapped_capacity_from_release_run_triggers_fallback(tmp_path):
    output = FOUNDRY_CAPACITY_FIXTURE.read_text(encoding="utf-8")
    write_evidence(tmp_path, "terraform", output=output)
    write_evidence(tmp_path, "bicep")
    assert result(tmp_path) == "capacity"


@pytest.mark.parametrize("output", [
    "ERROR: SkuNotAvailable",
    "ERROR: QuotaExceeded",
    "Error BCP035: missing property",
    f'{{"code": "{CAPACITY}Extra"}}',
    f'  + "{CAPACITY}",',
    f'{{"code": "{CAPACITY}"}}\nError BCP035: missing property',
    f'{{"code": "{CAPACITY}"}}\nERROR: SkuNotAvailable',
    f'{{"code": "{CAPACITY}"}}\n{{"code": "SomeOtherProductError"}}',
    f"ERROR: text merely mentions {CAPACITY} without an error code",
    (
        f'{{"code": "{CAPACITY}"}}\n'
        '{"code":"OperationError","details":[{"code":"ResourceProviderExtensionError",'
        '"message":"ExtendedErrorInfo:: Kind: AmlRp, Code: BadRequest, Message: '
        f'Foundry operation failed; Messages: ["Creating a new managed environment is unavailable at this time '
        'due to high demand in the current region."]"}]}'
    ),
])
def test_other_failures_and_non_code_mentions_do_not_trigger_fallback(tmp_path, output):
    write_evidence(tmp_path, "bicep", output=output)
    write_evidence(tmp_path, "terraform")
    assert result(tmp_path) == "failed"


def test_product_failure_in_other_provider_blocks_fallback(tmp_path):
    write_evidence(tmp_path, "bicep", output=f'{{"code": "{CAPACITY}"}}')
    write_evidence(tmp_path, "terraform", output="Error BCP035: invalid template")
    assert result(tmp_path) == "failed"


def test_previous_attempt_and_cleanup_are_not_fallback_evidence(tmp_path):
    path = write_evidence(tmp_path, "bicep", output="ERROR: unknown failure", status_changes={"steps": [
        {"name": "azd-provision", "kind": "user", "exit": 1, "seconds": 1},
        {"name": "azd-provision-retry-1", "kind": "user", "exit": 1, "seconds": 1},
        {"name": "disconnect-hub", "kind": "harness", "exit": 1, "seconds": 1},
    ]})
    (path / "transcript.log").write_text(
        f'$ provision\n{{"code": "{CAPACITY}"}}\n[exit 1, 1s]\n'
        f'$ provision retry\nERROR: unknown failure\n[exit 1, 1s]\n'
        f'$ cleanup\n{{"code": "{CAPACITY}"}}\n[exit 1, 1s]\n', encoding="utf-8",
    )
    write_evidence(tmp_path, "terraform")
    assert result(tmp_path) == "failed"


@pytest.mark.parametrize("change", [
    {"location": "eastus"}, {"release": "v1.2.4"}, {"source_ref": "feature/test"},
    {"provider": "terraform"}, {"state": "running"},
])
def test_mismatched_or_incomplete_evidence_never_passes(tmp_path, change):
    write_evidence(tmp_path, "bicep", status_changes=change)
    write_evidence(tmp_path, "terraform")
    assert result(tmp_path) == "failed"


def test_evidence_from_different_regions_cannot_be_combined(tmp_path):
    write_evidence(tmp_path, "bicep")
    write_evidence(tmp_path, "terraform", location="westus3")
    assert result(tmp_path) == "failed"
    assert result(tmp_path, "westus3") == "failed"


def test_harness_failure_blocks_capacity_retry(tmp_path):
    path = write_evidence(tmp_path, "bicep", output=f'{{"code": "{CAPACITY}"}}')
    (path / "execution.json").write_text('{"status":"failure"}', encoding="utf-8")
    write_evidence(tmp_path, "terraform")
    assert result(tmp_path) == "failed"


def test_missing_provider_or_harness_evidence_blocks_retry(tmp_path):
    path = write_evidence(tmp_path, "bicep", output=f'{{"code": "{CAPACITY}"}}')
    assert result(tmp_path) == "failed"
    write_evidence(tmp_path, "terraform")
    (path / "execution.json").unlink()
    assert result(tmp_path) == "failed"


def test_each_region_requires_a_fresh_pair(tmp_path):
    for location in ("swedencentral", "westus3", "eastus"):
        write_evidence(tmp_path, "bicep", location, output=f'{{"code": "{CAPACITY}"}}')
        write_evidence(tmp_path, "terraform", location)
        assert result(tmp_path, location) == "capacity"
    write_evidence(tmp_path, "bicep", "eastus")
    assert result(tmp_path, "eastus") == "passed"


def test_fallback_order_and_exhaustion():
    current = region.REGIONS[0]
    visited = [current]
    while True:
        current = region.next_region("capacity", current, PROVIDERS, True)
        if current == "exhausted":
            break
        visited.append(current)
    assert visited == ["westus3", "swedencentral", "eastus"]


def test_configured_region_order_is_validated_and_used():
    order = region.parse_region_order(" eastus, westus3, swedencentral ")
    assert order == ("eastus", "westus3", "swedencentral")
    assert region.next_region("capacity", "eastus", PROVIDERS, True, order) == "westus3"
    assert region.next_region("capacity", "swedencentral", PROVIDERS, True, order) == "exhausted"


@pytest.mark.parametrize("value", [
    "westus3,swedencentral", "westus3,westus3,eastus",
    "westus3,swedencentral,antarctica",
])
def test_invalid_region_orders_are_rejected(value):
    with pytest.raises(ValueError, match="exactly once"):
        region.parse_region_order(value)


@pytest.mark.parametrize("outcome", ["passed", "failed"])
def test_fallback_stops_on_pass_or_other_failure(outcome):
    for location in region.REGIONS:
        assert region.next_region(outcome, location, PROVIDERS, True) == ""


def test_single_provider_custom_location_and_comparison_do_not_fallback():
    assert region.next_region("capacity", "swedencentral", ["bicep"], True) == ""
    assert region.next_region("capacity", "francecentral", PROVIDERS, True) == ""
    assert region.next_region("capacity", "swedencentral", PROVIDERS, False) == ""
