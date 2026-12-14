"""Creation-only naming guards never mutate or adopt capability hosts."""

from unittest.mock import patch

import pytest

from config.deployment import capability_hosts as hosts

ACCOUNT = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-fixture/providers/Microsoft.CognitiveServices/accounts/account-fixture"
PROJECT = ACCOUNT + "/projects/project-fixture"
ACCOUNT_INPUT = "aiFoundryAccountCapabilityHostName"
PROJECT_INPUT = "aiFoundryProjectCapabilityHostName"


@pytest.mark.parametrize("value", [None, "", "A", "Mixed-Case_123", "a" * 255])
def test_optional_names_preserve_exact_valid_values(value):
    resolved = hosts.resolve_inputs({PROJECT_INPUT: value})
    assert resolved[PROJECT_INPUT] == (value or "")
    assert resolved[ACCOUNT_INPUT] == ""


@pytest.mark.parametrize("value", [" ", " leading", "trailing ", "-first", "_first", "a/b", "a.b", "a\n", "a" * 256, 123, False])
def test_names_reject_invalid_values_without_repair(value):
    with pytest.raises(ValueError, match=PROJECT_INPUT):
        hosts.resolve_inputs({PROJECT_INPUT: value})


@pytest.mark.parametrize("flag", ["deployAiFoundry", "deployAfProject", "deployAAfAgentSvc"])
@pytest.mark.parametrize("name", [ACCOUNT_INPUT, PROJECT_INPUT])
def test_disabled_host_capability_rejects_an_unused_override(flag, name):
    with pytest.raises(ValueError, match=name):
        hosts.resolve_inputs({name: "custom", flag: False})


def test_injection_rejects_only_the_account_override():
    mode = {"networkIsolation": True, "deployAiFoundrySubnet": True}
    with pytest.raises(ValueError, match="service-managed"):
        hosts.resolve_inputs({**mode, ACCOUNT_INPUT: "custom"})
    assert hosts.resolve_inputs({**mode, PROJECT_INPUT: "custom"})[PROJECT_INPUT] == "custom"
    assert hosts.resolve_inputs({
        **mode, "deployAiFoundrySubnet": False, ACCOUNT_INPUT: "custom",
    })[ACCOUNT_INPUT] == "custom"


def host(name, parent=PROJECT, state="Succeeded"):
    return {
        "id": parent + "/capabilityHosts/" + name, "name": name,
        "properties": {"provisioningState": state},
    }


def test_inventory_accepts_absent_and_same_name_but_rejects_rename():
    hosts.check_inventory(PROJECT, "Requested", [], PROJECT_INPUT)
    hosts.check_inventory(PROJECT, "Requested", [host("Requested")], PROJECT_INPUT)
    with pytest.raises(ValueError, match="existing host"):
        hosts.check_inventory(PROJECT, "Requested", [host("Other")], PROJECT_INPUT)
    with pytest.raises(ValueError, match="existing host"):
        hosts.check_inventory(ACCOUNT, "Requested", [host("account@aml_aiagentservice", ACCOUNT)], ACCOUNT_INPUT)


@pytest.mark.parametrize("inventory", [
    [host("Requested", state="Creating")],
    [host("Requested", parent=ACCOUNT)],
    [host("Requested"), host("Other")],
    [{"name": "Requested"}],
])
def test_incomplete_or_conflicting_inventory_fails_closed(inventory):
    with pytest.raises(ValueError, match="unverified"):
        hosts.check_inventory(PROJECT, "Requested", inventory, PROJECT_INPUT)


def test_no_override_adds_no_native_evaluation_or_azure_inventory_dependency():
    with (
        patch.object(hosts, "resolve_parent_names", side_effect=AssertionError("No compiler")),
        patch.object(hosts, "run_json", side_effect=AssertionError("No Azure")),
    ):
        hosts.preflight({}, {}, "bicep")


def test_paginated_inventory_rejects_cross_origin_and_partial_results():
    with pytest.raises(ValueError, match="pagination"):
        hosts.read_collection(
            PROJECT + "/capabilityHosts", "https://management.azure.com/",
            runner=lambda command: {"value": [], "nextLink": "https://untrusted.invalid/next"},
        )
    with pytest.raises(ValueError, match="unverified"):
        hosts.read_collection(
            PROJECT + "/capabilityHosts", "https://management.azure.com/",
            runner=lambda command: {"nextLink": None},
        )


ENVIRONMENT = {
    "AZURE_SUBSCRIPTION_ID": "00000000-0000-0000-0000-000000000001",
    "AZURE_TENANT_ID": "00000000-0000-0000-0000-000000000002",
    "AZURE_ENV_NAME": "fixture", "AZURE_RESOURCE_GROUP": "rg-fixture",
    "AZURE_LOCATION": "swedencentral",
}


@pytest.mark.parametrize("stage", ["new-group", "new-account", "new-project", "same-host", "different-host"])
@pytest.mark.parametrize("provider", ["bicep", "terraform"])
@pytest.mark.parametrize("tenant_context", ["explicit", "cli"])
@pytest.mark.parametrize("project_name", [
    "project-fixture", "account-fixture/project-fixture", "ACCOUNT-FIXTURE/project-fixture",
])
def test_preflight_distinguishes_verified_absence_from_existing_hosts(stage, provider, tenant_context, project_name):
    observed = []
    group_id = ACCOUNT.split("/providers/")[0]
    account_collection = ACCOUNT.rsplit("/", 1)[0]
    environment = {key: value for key, value in ENVIRONMENT.items()
                   if tenant_context == "explicit" or key != "AZURE_TENANT_ID"}

    def run(command):
        observed.append(command)
        if command[1:3] == ["account", "show"]:
            return {"id": ENVIRONMENT["AZURE_SUBSCRIPTION_ID"], "tenantId": ENVIRONMENT["AZURE_TENANT_ID"]}
        if command[1:3] == ["cloud", "show"]:
            return "https://management.azure.com/"
        if command[1:3] == ["group", "exists"]:
            return stage != "new-group"
        if command[1:3] == ["group", "show"]:
            return {"id": group_id, "properties": {"provisioningState": "Succeeded"}}
        assert command[1:4] == ["rest", "--method", "get"]
        url = command[command.index("--url") + 1]
        if url.split("?", 1)[0].endswith(account_collection):
            return {"value": [] if stage == "new-account" else [{
                "id": ACCOUNT, "name": "account-fixture", "properties": {"provisioningState": "Succeeded"},
            }]}
        if url.split("?", 1)[0].endswith(ACCOUNT + "/projects"):
            return {"value": [] if stage == "new-project" else [{
                "id": PROJECT, "name": project_name, "properties": {"provisioningState": "Succeeded"},
            }]}
        assert url.split("?", 1)[0].endswith(PROJECT + "/capabilityHosts")
        return {"value": [host("Other" if stage == "different-host" else "Requested")]}

    with (
        patch.object(hosts, "resolve_parent_names", return_value=("account-fixture", "project-fixture")),
        patch.object(hosts, "resolve_provider", return_value={
            "provider": provider, "entrypoint": str(hosts.Path(__file__).resolve().parents[1] / "infra" / provider / "main"),
        }),
    ):
        if stage == "different-host":
            with pytest.raises(ValueError, match="existing host"):
                hosts.preflight({PROJECT_INPUT: "Requested", "location": "swedencentral"}, environment, provider, runner=run)
        else:
            hosts.preflight({PROJECT_INPUT: "Requested", "location": "swedencentral"}, environment, provider, runner=run)
    assert not any(action in command for command in observed for action in ("put", "delete", "create", "update"))


@pytest.mark.parametrize("name", [
    "other-account/project-fixture",
    "account-fixture/other-project",
    "account-fixture/projects/project-fixture",
    "/project-fixture",
    "account-fixture/",
    "",
])
def test_parent_inventory_rejects_mismatched_or_malformed_qualified_project_names(name):
    with pytest.raises(ValueError, match="parent inventory is unverified"):
        hosts._parent([{
            "id": PROJECT, "name": name, "properties": {"provisioningState": "Succeeded"},
        }], PROJECT, ACCOUNT + "/projects")


def test_inaccessible_inventory_never_becomes_absence():
    def denied(command):
        raise RuntimeError("Read denied")

    with pytest.raises(RuntimeError, match="Read denied"):
        hosts.read_collection(PROJECT + "/capabilityHosts", "https://management.azure.com/", runner=denied)


def test_inventory_reads_every_verified_page():
    replies = iter([
        {"value": [], "nextLink": "https://management.azure.com" + PROJECT + "/capabilityHosts?api-version=2025-07-01-preview&skiptoken=fixture"},
        {"value": [host("Requested")]},
    ])
    assert hosts.read_collection(
        PROJECT + "/capabilityHosts", "https://management.azure.com/",
        runner=lambda command: next(replies),
    ) == [host("Requested")]


def test_composition_resolves_names_once_and_accepts_unset_isolation():
    from config.deployment.composition import compose_parameters
    from config.deployment.terraform_inputs import compose_inputs

    source = {"parameters": {
        "containerAppsList": {"value": []},
        "principalId": {"value": "${AZURE_PRINCIPAL_ID}"},
        ACCOUNT_INPUT: {"value": "${CUSTOM_ACCOUNT=}"},
        PROJECT_INPUT: {"value": "${CUSTOM_PROJECT=}"},
        "networkIsolation": {"value": "${NETWORK_ISOLATION}"},
    }}
    environment = {
        "CUSTOM_ACCOUNT": "Account_Host", "CUSTOM_PROJECT": "Project-Host",
        "ORCHESTRATION_HOST": "container_apps",
        "AZURE_PRINCIPAL_ID": "00000000-0000-0000-0000-000000000003",
    }
    composed = compose_parameters(source, environment)["parameters"]
    assert composed[ACCOUNT_INPUT]["value"] == "Account_Host"
    assert composed[PROJECT_INPUT]["value"] == "Project-Host"
    native = compose_inputs(
        {key: entry["value"] for key, entry in source["parameters"].items()},
        {**ENVIRONMENT, **environment},
        managed_resource_group_names=[],
    )
    assert native[ACCOUNT_INPUT] == "Account_Host"
    assert native[PROJECT_INPUT] == "Project-Host"
    with pytest.raises(ValueError, match=PROJECT_INPUT):
        compose_parameters(source, {**environment, "CUSTOM_PROJECT": "${SECOND}", "SECOND": "DoNotExpand"})


@pytest.mark.parametrize("provider", ["bicep", "terraform"])
def test_cli_preserves_native_host_values_and_provider_resolution(tmp_path, provider):
    import json

    path = tmp_path / "parameters.json"
    path.write_text(json.dumps({"parameters": {
        PROJECT_INPUT: {"value": "Native_Host"},
        "environmentName": {"value": "${AZURE_ENV_NAME}" if provider == "bicep" else "fixture"},
    }}), encoding="utf-8")
    with patch.object(hosts, "preflight") as preflight:
        with patch.dict(hosts.os.environ, ENVIRONMENT):
            assert hosts.main(["--input", str(path), "--provider", provider]) == 0
    assert preflight.call_args.args[0] == {
        PROJECT_INPUT: "Native_Host", "environmentName": "fixture",
    }
    assert preflight.call_args.args[2] == provider


@pytest.mark.parametrize("field", ["subscriptionId", "resourceGroupName"])
def test_malformed_native_context_fails_explicitly(field):
    with pytest.raises(ValueError, match="conflicts"):
        hosts.preflight({PROJECT_INPUT: "Requested", field: None}, ENVIRONMENT, "bicep")


def test_preflight_cannot_inventory_a_different_provider():
    with patch.object(hosts, "resolve_provider", return_value={"provider": "terraform"}):
        with pytest.raises(ValueError, match="provider conflicts"):
            hosts.preflight({PROJECT_INPUT: "Requested"}, ENVIRONMENT, "bicep")


@pytest.mark.parametrize("provider", ["bicep", "terraform"])
def test_native_group_location_default_is_not_replaced_by_environment(provider):
    def run(command):
        operation = command[1:3]
        if operation == ["account", "show"]:
            return {"id": ENVIRONMENT["AZURE_SUBSCRIPTION_ID"], "tenantId": ENVIRONMENT["AZURE_TENANT_ID"]}
        if operation == ["cloud", "show"]:
            return "https://management.azure.com/"
        if operation == ["group", "exists"]:
            return True
        if operation == ["group", "show"]:
            return {
                "id": ACCOUNT.split("/providers/")[0], "location": "eastus",
                "properties": {"provisioningState": "Succeeded"},
            }
        assert command[1:4] == ["rest", "--method", "get"]
        return {"value": []}

    with (
        patch.object(hosts, "resolve_provider", return_value={"provider": provider, "entrypoint": __file__}),
        patch.object(hosts, "resolve_parent_names", return_value=("account-fixture", "project-fixture")) as resolve,
    ):
        hosts.preflight({PROJECT_INPUT: "Requested"}, ENVIRONMENT, provider, runner=run)
    assert resolve.call_args.kwargs["location"] == "eastus"
