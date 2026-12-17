"""Reconcile Latest without force-updating or trusting a stale release."""

import importlib.util
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "sync_latest", ROOT / "util" / "release-validation" / "sync_latest.py",
)
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)

REPO = "Azure/agent-landing-zone"
TAG = "v7.6.1"
OLD = "a" * 40
NEW = "b" * 40


class GitHub:
    def __init__(self, branch=OLD):
        self.branch = branch
        self.latest = TAG
        self.target = NEW
        self.writes = []

    def api(self, path, *, method="GET", data=None):
        if path.endswith("/releases/latest"):
            return {"tag_name": self.latest, "draft": False, "prerelease": False}
        if path.endswith(f"/commits/{TAG}"):
            return {"sha": self.target}
        if path.endswith("/git/ref/heads/latest"):
            if self.branch is None:
                raise subprocess.CalledProcessError(1, ["gh"], stderr="HTTP 404")
            return {"ref": "refs/heads/latest", "object": {"sha": self.branch}}
        if method in {"PATCH", "POST"}:
            self.writes.append((method, path, data))
            self.branch = data["sha"]
            return {}
        raise AssertionError(f"Unexpected API call: {method} {path}")


@pytest.mark.parametrize("initial", [None, OLD, NEW])
def test_synchronizes_with_current_latest_without_force(initial):
    github = GitHub(initial)
    with patch.object(sync, "api", side_effect=github.api):
        assert sync.reconcile(REPO, TAG) == NEW
    assert github.branch == NEW
    if initial is None:
        assert github.writes == [("POST", f"repos/{REPO}/git/refs",
                                  {"ref": "refs/heads/latest", "sha": NEW})]
    elif initial == OLD:
        assert github.writes == [("PATCH", f"repos/{REPO}/git/refs/heads/latest",
                                  {"sha": NEW, "force": False})]
    else:
        assert not github.writes


def test_stale_release_never_updates_branch():
    github = GitHub()
    github.latest = "v7.6.2"
    with patch.object(sync, "api", side_effect=github.api), pytest.raises(ValueError, match="no longer"):
        sync.reconcile(REPO, TAG)
    assert not github.writes


def test_release_changing_before_write_never_updates_branch():
    github = GitHub()
    calls = 0

    def api(path, **kwargs):
        nonlocal calls
        if path.endswith("/releases/latest"):
            calls += 1
            if calls == 2:
                github.latest = "v7.6.2"
        return github.api(path, **kwargs)

    with patch.object(sync, "api", side_effect=api), pytest.raises(ValueError, match="no longer"):
        sync.reconcile(REPO, TAG)
    assert not github.writes


def test_release_tag_moving_before_write_never_updates_branch():
    github = GitHub()
    calls = 0

    def api(path, **kwargs):
        nonlocal calls
        if path.endswith(f"/commits/{TAG}"):
            calls += 1
            if calls == 2:
                github.target = "c" * 40
        return github.api(path, **kwargs)

    with patch.object(sync, "api", side_effect=api), pytest.raises(ValueError, match="tag moved"):
        sync.reconcile(REPO, TAG)
    assert not github.writes


def test_release_changing_after_write_is_reported():
    github = GitHub()

    def api(path, **kwargs):
        result = github.api(path, **kwargs)
        if kwargs.get("method") == "PATCH":
            github.latest = "v7.6.2"
        return result

    with patch.object(sync, "api", side_effect=api), pytest.raises(ValueError, match="no longer"):
        sync.reconcile(REPO, TAG)
    assert len(github.writes) == 1


def test_non_fast_forward_or_unconfirmed_update_fails_without_retry():
    github = GitHub()

    def api(path, **kwargs):
        if kwargs.get("method") == "PATCH":
            github.writes.append((kwargs["method"], path, kwargs["data"]))
            raise subprocess.CalledProcessError(1, ["gh"], stderr="HTTP 422")
        return github.api(path, **kwargs)

    with patch.object(sync, "api", side_effect=api), pytest.raises(subprocess.CalledProcessError):
        sync.reconcile(REPO, TAG)
    assert len(github.writes) == 1
    assert github.writes[0][2]["force"] is False


def test_unexpected_branch_read_error_does_not_create_branch():
    error = subprocess.CalledProcessError(1, ["gh"], stderr="HTTP 403")
    with patch.object(sync, "api", side_effect=error), pytest.raises(subprocess.CalledProcessError):
        sync.branch_target(REPO)


def test_api_sends_non_force_update_as_json():
    result = subprocess.CompletedProcess(args=["gh"], returncode=0, stdout="{}", stderr="")
    with patch.object(sync.subprocess, "run", return_value=result) as run:
        sync.api("repos/example/repo/git/refs/heads/latest", method="PATCH",
                 data={"sha": NEW, "force": False})
    assert "--input" in run.call_args.args[0]
    assert json.loads(run.call_args.kwargs["input"]) == {"sha": NEW, "force": False}


def test_invalid_release_response_is_rejected():
    with patch.object(sync, "api", return_value={"tag_name": TAG, "draft": False, "prerelease": True}):
        with pytest.raises(ValueError, match="no longer"):
            sync.latest_target(REPO, TAG)


def test_failures_are_reported_in_the_job_summary(tmp_path, monkeypatch):
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("RELEASE_TAG", TAG)
    with patch.object(sync, "reconcile", side_effect=ValueError("test divergence")):
        assert sync.main() == 1
    assert "test divergence" in summary.read_text(encoding="utf-8")


def test_workflow_runs_reconciliation_after_promotion_or_recorded_revalidation():
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "release-validation.yml").read_text(encoding="utf-8"),
    )
    for job, previous in (("promote", "Make the release Latest"),
                          ("record-revalidation", "Append revalidation history")):
        steps = workflow["jobs"][job]["steps"]
        names = [step.get("name") for step in steps]
        sync_steps = [i for i, step in enumerate(steps)
                      if step.get("run") == "python3 util/release-validation/sync_latest.py"]
        assert len(sync_steps) == 1
        assert names.index(previous) < sync_steps[0]
        assert 'needs.prepare.outputs.providers == \'["bicep","terraform"]\'' in workflow["jobs"][job]["if"]
