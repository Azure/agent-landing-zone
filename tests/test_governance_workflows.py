import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]


def workflow(name):
    return yaml.load(
        (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )


def test_quality_gate_runs_unconditionally_without_cloud_authentication():
    gate = workflow("quality-gate.yml")
    assert set(gate["on"]) == {"pull_request", "push", "merge_group", "workflow_dispatch"}
    assert gate["on"]["push"]["branches"] == ["main", "develop"]
    for event in gate["on"].values():
        assert not isinstance(event, dict) or not {"paths", "paths-ignore"} & event.keys()
    jobs = gate["jobs"]
    final = jobs["quality-gate"]
    assert final["if"] == "always()"
    assert set(final["needs"]) == set(jobs) - {"quality-gate"}
    assert gate["permissions"] == {
        "contents": "read", "actions": "read", "checks": "read", "pull-requests": "read",
    }
    text = json.dumps(jobs)
    for prohibited in ("azure/login", "id-token", "secrets.", "az deployment", "azd up"):
        assert prohibited not in text


def test_quality_gate_routes_only_infrastructure_jobs():
    jobs = workflow("quality-gate.yml")["jobs"]
    for name in ("terraform-contracts", "deployment-contracts", "build-and-lint"):
        assert jobs[name]["needs"] == "changes"
        assert jobs[name]["if"] == "needs.changes.outputs.infrastructure == 'true'"
    assert "needs" not in jobs["changes"]
    assert "if" not in jobs["changes"]
    assert jobs["agentic-assets"]["needs"] == "changes"
    assert jobs["agentic-assets"]["if"] == "needs.changes.outputs.reused != 'true'"
    for name in ("terraform-contracts", "deployment-contracts"):
        assert jobs[name]["strategy"]["matrix"]["os"] == ["ubuntu-latest", "windows-latest"]
    assert jobs["changes"]["outputs"]["infrastructure"] == "${{ steps.classify.outputs.infrastructure }}"
    assert jobs["changes"]["outputs"]["reused"] == "${{ steps.classify.outputs.reused }}"


@pytest.mark.parametrize("infrastructure", ["true", "false"])
@pytest.mark.parametrize("reused", ["true", "false"])
@pytest.mark.parametrize("name", [
    "changes", "agentic-assets", "terraform-contracts", "deployment-contracts", "build-and-lint",
])
@pytest.mark.parametrize("result", ["success", "failure", "cancelled", "skipped", None])
def test_quality_gate_fails_closed(infrastructure, reused, name, result):
    if reused == "true" and infrastructure == "true":
        pytest.skip("Reused evidence cannot require infrastructure jobs")
    final = workflow("quality-gate.yml")["jobs"]["quality-gate"]
    needs = {
        job: {
            "result": "skipped"
            if (infrastructure == "false" and job not in {"changes", "agentic-assets"})
            or (reused == "true" and job == "agentic-assets")
            else "success",
        }
        for job in final["needs"]
    }
    needs["changes"]["outputs"] = {"infrastructure": infrastructure, "reused": reused}
    expected = needs[name]["result"]
    if result is None:
        del needs[name]
    else:
        needs[name]["result"] = result
    step = next(step for step in final["steps"] if "NEEDS_JSON" in step.get("env", {}))
    command = shlex.split(step["run"])
    assert command[0] == "python"
    completed = subprocess.run(
        [sys.executable, *command[1:]],
        cwd=ROOT,
        env={**os.environ, "NEEDS_JSON": json.dumps(needs)},
        capture_output=True,
        text=True,
    )
    assert (completed.returncode == 0) == (result == expected), completed.stdout + completed.stderr


@pytest.mark.parametrize(
    ("branch", "head_repo", "allowed"),
    [
        ("release/1.2.3", "Azure/agent-landing-zone", True),
        ("release/01.2.3", "Azure/agent-landing-zone", True),
        ("release/1.2.3", "fork/agent-landing-zone", False),
        ("feature/example", "Azure/agent-landing-zone", False),
        ("release/1.2.3-extra", "Azure/agent-landing-zone", False),
        ("release/1.2.3/nested", "Azure/agent-landing-zone", False),
        ("release/1x2x3", "Azure/agent-landing-zone", False),
        ("release/1.2.3\n", "Azure/agent-landing-zone", False),
        ("release/$(echo injected).2.3", "Azure/agent-landing-zone", False),
    ],
)
def test_release_guard_accepts_only_same_repository_exact_release_branches(branch, head_repo, allowed):
    guard = workflow("release-branch-guard.yml")
    assert guard["permissions"] == {"contents": "read"}
    assert set(guard["on"]) == {"pull_request_target"}
    assert guard["on"]["pull_request_target"]["branches"] == ["main"]
    steps = guard["jobs"]["release-branch-required"]["steps"]
    assert all("uses" not in step for step in steps)
    bash = shutil.which("bash")
    assert bash, "Bash is required to exercise the actual release guard"
    completed = subprocess.run(
        [bash, "-c", steps[0]["run"]],
        env={**os.environ, "HEAD_REF": branch, "HEAD_REPO": head_repo, "BASE_REPO": "Azure/agent-landing-zone"},
        capture_output=True,
        text=True,
    )
    assert (completed.returncode == 0) == allowed, completed.stdout + completed.stderr
