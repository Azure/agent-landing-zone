"""Multi-project preflight cannot be bypassed by lifecycle hooks."""

import pytest

from config.deployment.foundry_projects import check_project_inventory, require_preflight
from config.deployment import capability_hosts, foundry_projects


@pytest.mark.parametrize("skip", ["true", "TRUE", "1", "t", "T"])
def test_nonempty_projects_reject_preflight_bypass(skip):
    with pytest.raises(ValueError, match="PREFLIGHT_SKIP"):
        require_preflight([{"name": "sales"}], skip, preflight_available=True)


def test_nonempty_projects_require_preflight_tooling():
    with pytest.raises(ValueError, match="PowerShell"):
        require_preflight([{"name": "sales"}], "", preflight_available=False)


def test_existing_single_project_bypass_remains_supported():
    require_preflight([], "true", preflight_available=False)


def test_nonempty_projects_allow_available_preflight():
    require_preflight([{"name": "sales"}], "", preflight_available=True)


@pytest.mark.parametrize("projects", [None, "[]", {}, True])
def test_malformed_project_collection_fails_closed(projects):
    with pytest.raises(ValueError, match="array"):
        require_preflight(projects, "", preflight_available=True)


ACCOUNT = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-fixture/providers/Microsoft.CognitiveServices/accounts/account"


def project(name, *, owned=True):
    return {
        "id": f"{ACCOUNT}/projects/{name}",
        "name": name,
        "properties": {"provisioningState": "Succeeded"},
        "tags": {"agent-lz-managed": "additional-foundry-project"} if owned else {},
    }


def test_project_inventory_rejects_unowned_collision_ignoring_case():
    with pytest.raises(ValueError, match="ownership"):
        check_project_inventory([{"name": "SALES"}], "primary", ACCOUNT, [project("sales", owned=False)])


def test_project_inventory_accepts_owned_collision():
    check_project_inventory([{"name": "SALES"}], "primary", ACCOUNT, [project("sales")])


@pytest.mark.parametrize("entries", [
    [{"name": "sales"}],
    [project("sales"), project("SALES")],
    [{**project("sales"), "id": "/incorrect"}],
    [{**project("sales"), "properties": {"provisioningState": "Creating"}}],
])
def test_project_inventory_rejects_incomplete_or_ambiguous_entries(entries):
    with pytest.raises(ValueError, match="inventory"):
        check_project_inventory([{"name": "new-project"}], "primary", ACCOUNT, entries)


def test_project_inventory_rejects_primary_collision_before_account_exists():
    with pytest.raises(ValueError, match="primary"):
        check_project_inventory([{"name": "PRIMARY"}], "primary", ACCOUNT, None)


@pytest.mark.parametrize("projects", [
    [{"name": "x"}],
    [{"name": "valid", "unexpected": True}],
    [{"name": "valid", "displayName": None}],
    [{"name": "Sales"}, {"name": "sales"}],
])
def test_invalid_project_definitions_fail_before_inventory(projects):
    with pytest.raises(ValueError):
        check_project_inventory(projects, "primary", ACCOUNT, None)


def test_guard_only_rejects_skip_without_azure_queries(tmp_path, monkeypatch):
    import json

    path = tmp_path / "parameters.json"
    path.write_text(json.dumps({"parameters": {"additionalAiFoundryProjects": {"value": [{"name": "sales"}]}}}))
    monkeypatch.setenv("PREFLIGHT_SKIP", "true")
    monkeypatch.setattr(foundry_projects.shutil, "which", lambda command: "pwsh")
    monkeypatch.setattr(capability_hosts, "preflight", lambda *args, **kwargs: pytest.fail("unexpected Azure lookup"))
    assert foundry_projects.main(["--input", str(path), "--guard-only"]) == 1


@pytest.mark.parametrize("projects,expected", [([], 0), ([{"name": "sales"}], 1)])
@pytest.mark.parametrize("mode", ["switch", "environment"])
def test_standalone_powershell_preflight_bypass_checks_projects(tmp_path, projects, expected, mode):
    import json
    import os
    import subprocess
    from pathlib import Path

    path = tmp_path / "parameters.json"
    path.write_text(json.dumps({"parameters": {"additionalAiFoundryProjects": {"value": projects}}}))
    script = Path(__file__).resolve().parents[1] / "scripts" / "infra" / "Invoke-PreflightChecks.ps1"
    command = ["pwsh", "-NoProfile", "-File", str(script), "-ParametersFile", str(path)]
    environment = {**os.environ}
    if mode == "switch":
        command.append("-Skip")
        environment.pop("PREFLIGHT_SKIP", None)
    else:
        environment["PREFLIGHT_SKIP"] = "true"
    result = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
    assert result.returncode == expected, result.stdout + result.stderr


@pytest.mark.parametrize("owned", [True, False])
def test_preflight_reads_project_inventory_and_never_adopts_unowned(monkeypatch, owned):
    subscription = "00000000-0000-0000-0000-000000000001"
    tenant = "00000000-0000-0000-0000-000000000002"
    environment = {
        "AZURE_SUBSCRIPTION_ID": subscription, "AZURE_TENANT_ID": tenant,
        "AZURE_ENV_NAME": "fixture", "AZURE_RESOURCE_GROUP": "rg-fixture",
        "AZURE_LOCATION": "swedencentral",
    }
    group_id = ACCOUNT.split("/providers/")[0]
    monkeypatch.setattr(capability_hosts, "resolve_parent_names", lambda *args, **kwargs: ("account", "primary"))
    monkeypatch.setattr(capability_hosts, "resolve_provider", lambda root: {
        "provider": "bicep", "entrypoint": str(root / "infra" / "bicep" / "main.bicep"),
    })
    calls = []

    def runner(command):
        calls.append(command)
        if command[1:3] == ["account", "show"]:
            return {"id": subscription, "tenantId": tenant}
        if command[1:3] == ["cloud", "show"]:
            return "https://management.azure.com/"
        if command[1:3] == ["group", "exists"]:
            return True
        if command[1:3] == ["group", "show"]:
            return {"id": group_id, "location": "swedencentral", "properties": {"provisioningState": "Succeeded"}}
        url = command[command.index("--url") + 1]
        if url.split("?", 1)[0].endswith("/accounts"):
            return {"value": [{
                "id": ACCOUNT, "name": "account", "properties": {"provisioningState": "Succeeded"},
            }]}
        return {"value": [project("sales", owned=owned)]}

    def verify(primary, account, entries):
        check_project_inventory([{"name": "Sales"}], primary, account, entries)

    if owned:
        capability_hosts.preflight({}, environment, "bicep", runner=runner, project_inventory_verifier=verify)
    else:
        with pytest.raises(ValueError, match="ownership"):
            capability_hosts.preflight({}, environment, "bicep", runner=runner, project_inventory_verifier=verify)
    assert any("/projects?" in " ".join(call) for call in calls)
    assert not any(action in call for call in calls for action in ("put", "delete", "create", "update"))
