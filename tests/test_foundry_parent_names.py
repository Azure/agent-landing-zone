"""Provider-native name evaluation uses only naming inputs and local files."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from config.deployment import foundation_names


@pytest.mark.parametrize("provider", ["bicep", "terraform"])
def test_parent_name_evaluation_uses_native_source_without_secret_inputs(provider, tmp_path):
    observed = {}

    def run(command, **kwargs):
        observed["command"] = command
        assert kwargs["timeout"] > 0
        if provider == "bicep":
            path = Path(command[command.index("--file") + 1])
            assert path.parent.parent == foundation_names.find_repo_root() / "infra" / "bicep"
            observed["scratch"] = path.parent
            values = json.loads(path.with_name("values.json").read_text(encoding="utf-8"))
            assert "sentinelPassword" not in json.dumps(values)
            assert values["options"]["cafWorkloadName"] == "MyWorkload"
            destination = Path(command[command.index("--outfile") + 1])
            destination.write_text(json.dumps({"parameters": {"names": {"value": {
                "aiFoundryAccountName": "Exact-Account",
                "aiFoundryProjectName": "Exact-Project",
            }}}}), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "", "")
        values_path = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("-var-file=")))
        values = json.loads(values_path.read_text(encoding="utf-8"))
        assert "sentinelPassword" not in json.dumps(values)
        assert values["context"]["nameOverrides"]["aiFoundryAccountName"] == "Exact-Account"
        assert kwargs["input"] == "jsonencode(local.resource_names)\n"
        assert any(arg.startswith("-state=") for arg in command)
        return subprocess.CompletedProcess(command, 0, json.dumps(json.dumps({
            "aiFoundryAccountName": "Exact-Account", "aiFoundryProjectName": "Exact-Project",
        })), "")

    with patch.object(foundation_names.subprocess, "run", side_effect=run):
        names = foundation_names.resolve_parent_names(
            {"cafWorkloadName": "MyWorkload", "aiFoundryAccountName": "Exact-Account",
             "vmAdminPassword": "sentinelPassword"},
            provider, subscription_id="00000000-0000-0000-0000-000000000001",
            environment_name="fixture", location="swedencentral",
        )
    assert names == ("Exact-Account", "Exact-Project")
    assert "deployment" not in observed["command"]
    assert not any(action in observed["command"] for action in ("apply", "init", "plan"))
    if provider == "bicep":
        assert not observed["scratch"].exists()


@pytest.mark.parametrize("provider", ["bicep", "terraform"])
def test_native_name_failure_is_explicit_and_does_not_expose_diagnostics(provider):
    with patch.object(foundation_names.subprocess, "run", return_value=subprocess.CompletedProcess(
        [], 1, "", "secret-sentinel",
    )):
        with pytest.raises(ValueError, match="native naming evaluation") as failure:
            foundation_names.resolve_parent_names(
                {}, provider, subscription_id="00000000-0000-0000-0000-000000000001",
                environment_name="fixture", location="swedencentral",
            )
    assert "secret-sentinel" not in str(failure.value)
