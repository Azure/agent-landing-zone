"""Offline contracts for provider selection and native Terraform input transport."""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from config.deployment.composition import DeploymentTopologyError, compose_parameters
from config.deployment.app_settings import substitute_values
from config.deployment.provider import resolve_provider
from config.deployment.resolution import resolve_parameters
from config.deployment.terraform_inputs import compose_inputs, render_template

ROOT = Path(__file__).resolve().parents[1]
SUBSCRIPTION = "11111111-1111-1111-1111-111111111111"
ENVIRONMENT = {
    "AZURE_ENV_NAME": "fixture",
    "AZURE_SUBSCRIPTION_ID": SUBSCRIPTION,
    "AZURE_TENANT_ID": "22222222-2222-2222-2222-222222222222",
    "AZURE_RESOURCE_GROUP": "rg-fixture",
    "AZURE_LOCATION": "swedencentral",
    "AZURE_COSMOS_LOCATION": "swedencentral",
    "AZURE_PRINCIPAL_ID": "33333333-3333-3333-3333-333333333333",
    "NETWORK_ISOLATION": "false",
    "USE_UAI": "true",
    "ENABLE_AGENTIC_RETRIEVAL": "false",
    "USE_EXISTING_VNET": "false",
    "SIDE_BY_SIDE": "true",
    "ORCHESTRATION_HOST": "container_apps",
    "APPLICATION_MODE": "conversational",
    "TF_STATE_RESOURCE_GROUP": "rg-independent-state",
    "TF_STATE_STORAGE_ACCOUNT": "fixturestate001",
    "TF_STATE_CONTAINER": "tfstate",
    "TF_STATE_SUBSCRIPTION_ID": SUBSCRIPTION,
    "ARM_ENVIRONMENT": "public",
}


def source() -> dict:
    return json.loads((ROOT / "main.parameters.json").read_text(encoding="utf-8"))


def values() -> dict:
    return {key: entry["value"] for key, entry in source()["parameters"].items()}


@pytest.mark.parametrize("selection", [None, "samples/custom-app/containerapp", "samples/custom-app/hosted"])
def test_selected_application_id_survives_both_strict_provider_inputs(selection):
    definition = ROOT / selection / "app-definition.json" if selection else ROOT / "app-definition.json"
    application_id = json.loads(definition.read_text(encoding="utf-8"))["id"]
    environment = {**ENVIRONMENT}
    if selection:
        environment.update(AGENTLZ_APP_DEFINITION=selection, AGENTLZ_APP_ID=application_id)
    terraform = compose_inputs(values(), environment)
    bicep = substitute_values(compose_parameters(source(), environment), environment)["parameters"]
    assert terraform["applicationId"] == bicep["applicationId"]["value"] == application_id
    assert terraform["appConfigLabel"] == "agent-lz", "Store label is not application identity."


def test_application_id_is_a_strict_string_input():
    with pytest.raises(ValueError):
        compose_inputs({"applicationId": 123}, ENVIRONMENT)


def test_additional_foundry_projects_survive_both_provider_input_adapters():
    projects = [
        {"name": "sales-ops", "displayName": "Sales Operations"},
        {"name": "research", "description": "Research project"},
    ]
    document = source()
    document["parameters"]["additionalAiFoundryProjects"] = {"value": projects}
    native_values = {key: entry["value"] for key, entry in document["parameters"].items()}

    assert compose_inputs(native_values, ENVIRONMENT)["additionalAiFoundryProjects"] == projects
    assert compose_parameters(document, ENVIRONMENT)["parameters"]["additionalAiFoundryProjects"]["value"] == projects


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, {}),
        ("", {}),
        ("  ", {}),
        ("{}", {}),
        ('{"storage":"pe-storage-custom","foundry":"pe-foundry-custom"}',
         {"storage": "pe-storage-custom", "foundry": "pe-foundry-custom"}),
    ],
)
def test_private_endpoint_names_survive_both_provider_input_adapters(raw, expected):
    environment = {**ENVIRONMENT}
    if raw is not None:
        environment["AZURE_PRIVATE_ENDPOINT_NAMES"] = raw

    terraform = compose_inputs(values(), environment)
    bicep = compose_parameters(source(), environment)["parameters"]

    assert terraform["privateEndpointNames"] == expected
    assert bicep["privateEndpointNames"]["value"] == expected
    for seed_path in (ROOT / "main.parameters.json", ROOT / "infra/bicep/main.parameters.json"):
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
        assert seed["parameters"]["privateEndpointNames"]["value"] == {}


@pytest.mark.parametrize(
    "raw,reason",
    [
        ("{", "valid JSON"),
        ("[]", "object"),
        ('{"unknown":"pe-custom"}', "unsupported endpoint key"),
        ('{"storage":1}', "string names"),
        ('{"storage":"x"}', "2-64 character"),
        ('{"storage":" pe-storage"}', "2-64 character"),
        ('{"storage":"pe/storage"}', "2-64 character"),
        ('{"storage":"pe-storage","foundry":"PE-STORAGE"}', "duplicates"),
        (json.dumps({"storage": "p" * 65}), "2-64 character"),
    ],
)
def test_private_endpoint_name_map_rejects_invalid_values_for_both_providers(raw, reason):
    environment = {**ENVIRONMENT, "AZURE_PRIVATE_ENDPOINT_NAMES": raw}

    with pytest.raises(ValueError, match=reason):
        compose_inputs(values(), environment)
    with pytest.raises(ValueError, match=reason):
        compose_parameters(source(), environment)


@pytest.mark.parametrize("name", ["ab", "p" * 64])
def test_private_endpoint_name_map_accepts_azure_name_length_boundaries(name):
    environment = {**ENVIRONMENT, "AZURE_PRIVATE_ENDPOINT_NAMES": json.dumps({"storage": name})}

    assert compose_inputs(values(), environment)["privateEndpointNames"] == {"storage": name}
    assert compose_parameters(source(), environment)["parameters"]["privateEndpointNames"]["value"] == {
        "storage": name,
    }


UNSET_WITHOUT_DEFAULT = {
    "useUAI": "USE_UAI",
    "enableAgenticRetrieval": "ENABLE_AGENTIC_RETRIEVAL",
    "useExistingVNet": "USE_EXISTING_VNET",
    "sideBySideDeploy": "SIDE_BY_SIDE",
}


def test_unset_inputs_without_default_are_omitted_for_terraform_defaults():
    environment = {
        key: value for key, value in ENVIRONMENT.items() if key not in UNSET_WITHOUT_DEFAULT.values()
    }
    terraform = compose_inputs(values(), environment)
    assert not UNSET_WITHOUT_DEFAULT.keys() & terraform.keys()


@pytest.mark.parametrize("param_name,env_name", UNSET_WITHOUT_DEFAULT.items())
def test_inputs_without_default_reject_explicit_empty_values(param_name, env_name):
    with pytest.raises(ValueError, match=param_name):
        compose_inputs(values(), {**ENVIRONMENT, env_name: ""})


@pytest.mark.parametrize("raw,expected", [(None, True), ("", True), ("true", True), ("false", False)])
def test_deploy_model_deployments_survives_both_provider_input_adapters(raw, expected):
    environment = {**ENVIRONMENT}
    if raw is not None:
        environment["DEPLOY_MODEL_DEPLOYMENTS"] = raw
    terraform = compose_inputs(values(), environment)
    bicep = substitute_values(compose_parameters(source(), environment), environment)["parameters"]
    assert terraform["deployModelDeployments"] is expected
    assert bicep["deployModelDeployments"]["value"] == str(expected).lower()
    seed = json.loads((ROOT / "infra/bicep/main.parameters.json").read_text(encoding="utf-8"))
    assert seed["parameters"]["deployModelDeployments"] == {"value": "${DEPLOY_MODEL_DEPLOYMENTS=true}"}


@pytest.mark.parametrize("invalid", ["yes", "1", "invalid"])
def test_deploy_model_deployments_rejects_non_boolean_values(invalid):
    with pytest.raises(ValueError, match="deployModelDeployments"):
        compose_inputs(values(), {**ENVIRONMENT, "DEPLOY_MODEL_DEPLOYMENTS": invalid})


@pytest.mark.parametrize(
    "param_name,env_name",
    [
        ("grantProjectTraceEvaluationReader", "GRANT_PROJECT_TRACE_EVALUATION_READER"),
        ("grantProjectProtectedTraceContentReader", "GRANT_PROJECT_PROTECTED_TRACE_CONTENT_READER"),
    ],
)
@pytest.mark.parametrize("raw,expected", [(None, False), ("", False), ("false", False), ("true", True)])
def test_trace_evaluation_rbac_flags_survive_both_provider_input_adapters(param_name, env_name, raw, expected):
    environment = {**ENVIRONMENT}
    if raw is not None:
        environment[env_name] = raw
    terraform = compose_inputs(values(), environment)
    bicep = substitute_values(compose_parameters(source(), environment), environment)["parameters"]
    assert terraform[param_name] is expected
    assert bicep[param_name]["value"] == str(expected).lower()
    seed = json.loads((ROOT / "infra/bicep/main.parameters.json").read_text(encoding="utf-8"))
    assert seed["parameters"][param_name] == {"value": f"${{{env_name}=false}}"}


@pytest.mark.parametrize(
    "param_name,env_name",
    [
        ("grantProjectTraceEvaluationReader", "GRANT_PROJECT_TRACE_EVALUATION_READER"),
        ("grantProjectProtectedTraceContentReader", "GRANT_PROJECT_PROTECTED_TRACE_CONTENT_READER"),
    ],
)
@pytest.mark.parametrize("invalid", ["yes", "1", "invalid"])
def test_trace_evaluation_rbac_flags_reject_non_boolean_values(param_name, env_name, invalid):
    with pytest.raises(ValueError, match=param_name):
        compose_inputs(values(), {**ENVIRONMENT, env_name: invalid})


@pytest.mark.parametrize(
    "selection,expected_allocation,expected_backend",
    [
        ("disabled", False, ""),
        ("public-new", False, ""),
        ("existing", False, ""),
        ("private-managed", True, ""),
        ("private-external", False, "/subscriptions/00000000-0000-0000-0000-000000000001/"
         "resourceGroups/rg-net/providers/Microsoft.Network/virtualNetworks/vnet/subnets/aigw"),
        ("private-retained", True, ""),
    ],
)
def test_ai_gateway_outbound_selection_matches_bicep_and_terraform(
    selection, expected_allocation, expected_backend,
):
    subnet_id = (
        "/subscriptions/00000000-0000-0000-0000-000000000001/"
        "resourceGroups/rg-net/providers/Microsoft.Network/virtualNetworks/vnet/subnets/aigw"
    )
    environment = {
        **ENVIRONMENT,
        "NETWORK_ISOLATION": "false",
        "AI_GATEWAY_ENABLED": "false",
    }
    if selection in {"public-new", "private-managed", "private-external", "private-retained"}:
        environment.update(AI_GATEWAY_ENABLED="true", AI_GATEWAY_MODE="new", AI_GATEWAY_NAME="gateway")
    if selection in {"private-managed", "private-external", "private-retained", "disabled"}:
        environment["NETWORK_ISOLATION"] = "true"
    if selection == "existing":
        environment.update(
            AI_GATEWAY_ENABLED="true",
            AI_GATEWAY_MODE="existing",
            AI_GATEWAY_RESOURCE_ID=(
                "/subscriptions/11111111-1111-1111-1111-111111111111/"
                "resourceGroups/rg-gateway/providers/Microsoft.ApiManagement/aigateways/gateway"
            ),
            AI_GATEWAY_ENDPOINT="https://gateway.eastus2-01.ai.gateway.azure.com",
        )
    if selection == "private-external":
        environment["AI_GATEWAY_BACKEND_SUBNET_ID"] = subnet_id
    if selection == "private-retained":
        environment["AI_GATEWAY_MANAGED_SUBNET_ID"] = subnet_id

    terraform = compose_inputs(values(), environment)
    bicep = substitute_values(compose_parameters(source(), environment), environment)["parameters"]

    assert terraform["deployAiGatewaySubnet"] is expected_allocation
    assert bicep["deployAiGatewaySubnet"]["value"] is expected_allocation
    assert terraform["aiGatewayBackendSubnetId"] == expected_backend
    assert bicep["aiGatewayBackendSubnetId"]["value"] == expected_backend


def test_private_new_gateway_rejects_hosted_before_provisioning():
    environment = {
        **ENVIRONMENT,
        "ORCHESTRATION_HOST": "hosted",
        "NETWORK_ISOLATION": "true",
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "new",
        "AI_GATEWAY_NAME": "gateway",
    }

    with pytest.raises(DeploymentTopologyError, match="Hosted.*private AI Gateway"):
        compose_parameters(source(), environment)


def test_private_new_gateway_remains_supported_for_container_apps():
    environment = {
        **ENVIRONMENT,
        "ORCHESTRATION_HOST": "container_apps",
        "NETWORK_ISOLATION": "true",
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "new",
        "AI_GATEWAY_NAME": "gateway",
    }

    result = compose_parameters(source(), environment)

    assert result["parameters"]["aiGatewayEnabled"]["value"] is True
    assert result["parameters"]["deployAiGatewaySubnet"]["value"] is True


def test_empty_terraform_outputs_persisted_by_azd_do_not_override_defaulted_inputs():
    # azd persists Terraform outputs into the environment; disabled features
    # emit "" for keys that are also defaulted input placeholders.
    terraform = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "infra/terraform").glob("*.tf"))
    outputs = set(re.findall(r'^output\s+"([A-Z0-9_]+)"', terraform, re.M))
    emits_empty = set(re.findall(r'^\s*(?:output\s+"|)([A-Z0-9_]+)"?\s*(?:\{\s*value\s*)?=[^\n]*:\s*""\s*$', terraform, re.M))
    defaulted = dict(re.findall(r"\$\{([A-Z_][A-Z0-9_]*)=([^}]+)\}", json.dumps(source())))
    collisions = outputs & emits_empty & defaulted.keys()
    assert {"POSTGRESQL_DATABASE_NAME", "KNOWLEDGE_BASE_NAME"} <= collisions
    provisioned = {**ENVIRONMENT, **{key: "" for key in collisions}}
    assert compose_inputs(values(), provisioned) == compose_inputs(values(), ENVIRONMENT)
    assert substitute_values(compose_parameters(source(), provisioned), provisioned) == substitute_values(
        compose_parameters(source(), ENVIRONMENT), ENVIRONMENT
    )


def test_embedding_defaults_match_tracked_bicep_seed():
    seed = json.loads(
        (ROOT / "infra/bicep/main.parameters.json").read_text(encoding="utf-8")
    )
    models = values()["modelDeploymentList"]
    assert models == seed["parameters"]["modelDeploymentList"]["value"]
    assert models[1] == {
        "name": "text-embedding",
        "model": {"format": "OpenAI", "name": "text-embedding-3-large", "version": "1"},
        "sku": {"name": "GlobalStandard", "capacity": 100},
        "canonical_name": "EMBEDDING_DEPLOYMENT_NAME",
        "apiVersion": "2025-01-01-preview",
    }


@pytest.mark.parametrize("selection", ["default", "standard", "empty"])
def test_embedding_sku_survives_both_provider_input_adapters(selection):
    template = source()
    models = template["parameters"]["modelDeploymentList"]["value"]
    if selection == "standard":
        models[1]["sku"]["name"] = "Standard"
    elif selection == "empty":
        models.clear()
    before = copy.deepcopy(template)
    terraform = compose_inputs(
        {key: entry["value"] for key, entry in template["parameters"].items()},
        ENVIRONMENT,
    )
    bicep = compose_parameters(template, ENVIRONMENT)["parameters"]
    assert terraform["modelDeploymentList"] == models
    assert bicep["modelDeploymentList"]["value"] == models
    assert template == before
    if selection == "default":
        assert terraform["modelDeploymentList"][1]["sku"] == {
            "name": "GlobalStandard", "capacity": 100,
        }


@pytest.mark.parametrize("host", ["hosted", "container_apps"])
@pytest.mark.parametrize("mode", ["conversational", "workflow", "both"])
def test_common_resolution_preserves_bicep_composition(host, mode):
    environment = {
        **ENVIRONMENT, "ORCHESTRATION_HOST": host, "APPLICATION_MODE": mode,
        "HOSTED_AGENT_RESOURCE_SCOPE": "api://fixture/.default",
    }
    original = values()
    # This boundary receives data, not deployment expressions. The adapters
    # resolve explicit settings placeholders exactly once before the merge.
    for key in (
        "additionalAppConfigurationSettings",
        "aiFoundryAccountCapabilityHostName",
        "aiFoundryProjectCapabilityHostName",
    ):
        original[key] = substitute_values(original[key], environment)
    before = copy.deepcopy(original)
    resolved = resolve_parameters(original, environment)
    expected = compose_parameters(source(), environment)["parameters"]
    assert resolved == {key: entry["value"] for key, entry in expected.items()}
    assert original == before


@pytest.mark.parametrize("mode,enabled", [
    ("conversational", False), ("workflow", True), ("both", True),
])
@pytest.mark.parametrize("host", ["hosted", "container_apps"])
@pytest.mark.parametrize("ingestion", ["true", "false"])
def test_cosmos_is_selected_by_consumers_in_both_providers(host, mode, enabled, ingestion):
    environment = {
        **ENVIRONMENT, "ORCHESTRATION_HOST": host, "APPLICATION_MODE": mode,
        "DEPLOY_INGESTION_CONTAINER_APP": ingestion,
        "HOSTED_AGENT_RESOURCE_SCOPE": "api://fixture/.default",
    }
    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)
    assert bicep["deployCosmosDb"]["value"] is enabled
    assert terraform["deployCosmosDb"] is enabled
    assert terraform["databaseContainersList"] == bicep["databaseContainersList"]["value"]
    assert bool(terraform["databaseContainersList"]) is enabled
    assert bicep["deployAAfAgentSvc"]["value"] == "${DEPLOY_AAF_AGENT_SVC=true}"
    assert terraform["deployAAfAgentSvc"] is True
    assert terraform["aiFoundryCosmosDBAccountResourceId"] is None


@pytest.mark.parametrize("selection,enabled", [("true", True), ("false", False)])
def test_hosted_cosmos_explicit_opt_in_and_opt_out(selection, enabled):
    environment = {
        **ENVIRONMENT, "ORCHESTRATION_HOST": "hosted",
        "HOSTED_AGENT_RESOURCE_SCOPE": "api://fixture/.default",
        "DEPLOY_COSMOS_DB": selection,
    }
    assert compose_parameters(source(), environment)["parameters"]["deployCosmosDb"]["value"] is enabled
    assert compose_inputs(values(), environment)["deployCosmosDb"] is enabled


@pytest.mark.parametrize("host", ["hosted", "container_apps"])
@pytest.mark.parametrize("mode", ["workflow", "both"])
def test_required_cosmos_cannot_be_explicitly_disabled(host, mode):
    environment = {
        **ENVIRONMENT, "ORCHESTRATION_HOST": host, "APPLICATION_MODE": mode,
        "HOSTED_AGENT_RESOURCE_SCOPE": "api://fixture/.default",
        "DEPLOY_COSMOS_DB": "false",
    }
    with pytest.raises(ValueError, match="DEPLOY_COSMOS_DB=false conflicts"):
        compose_parameters(source(), environment)
    with pytest.raises(ValueError, match="DEPLOY_COSMOS_DB=false conflicts"):
        compose_inputs(values(), environment)


@pytest.mark.parametrize("selection", ["", "yes", "1", "invalid"])
def test_cosmos_selection_rejects_non_boolean_values(selection):
    environment = {**ENVIRONMENT, "DEPLOY_COSMOS_DB": selection}
    with pytest.raises(ValueError, match="DEPLOY_COSMOS_DB must be"):
        compose_parameters(source(), environment)
    with pytest.raises(ValueError, match="deployCosmosDb|DEPLOY_COSMOS_DB"):
        compose_inputs(values(), environment)


@pytest.mark.parametrize("kind", ["containerapp", "azure.ai.agent"])
@pytest.mark.parametrize("host", ["hosted", "container_apps"])
def test_custom_conversation_store_retains_its_containers(tmp_path, kind, host):
    definition = tmp_path / "app-definition.json"
    definition.write_text(json.dumps({
        "id": "custom-cosmos",
        "components": [{
            "name": "worker", "path": "worker", "kind": kind,
            "profiles": ["conversation-store"],
        }],
    }), encoding="utf-8")
    environment = {
        **ENVIRONMENT, "ORCHESTRATION_HOST": host,
        "HOSTED_AGENT_RESOURCE_SCOPE": "api://fixture/.default",
        "AGENTLZ_APP_DEFINITION": str(definition),
    }
    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)
    assert bicep["deployCosmosDb"]["value"] is True
    assert terraform["deployCosmosDb"] is True
    assert terraform["databaseContainersList"] == bicep["databaseContainersList"]["value"]
    expected_names = {container["name"] for container in values()["databaseContainersList"]}
    assert expected_names <= {container["name"] for container in terraform["databaseContainersList"]}
    environment["DEPLOY_COSMOS_DB"] = "false"
    with pytest.raises(ValueError, match="DEPLOY_COSMOS_DB=false conflicts"):
        compose_parameters(source(), environment)
    with pytest.raises(ValueError, match="DEPLOY_COSMOS_DB=false conflicts"):
        compose_inputs(values(), environment)


def test_custom_component_without_cosmos_capability_does_not_enable_storage():
    environment = {
        **ENVIRONMENT, "ORCHESTRATION_HOST": "hosted",
        "HOSTED_AGENT_RESOURCE_SCOPE": "api://fixture/.default",
        "AGENTLZ_APP_DEFINITION": "samples/custom-app/containerapp",
    }
    assert compose_parameters(source(), environment)["parameters"]["deployCosmosDb"]["value"] is False
    assert compose_inputs(values(), environment)["deployCosmosDb"] is False


def test_native_types_context_collections_and_no_arm_envelope():
    original = values()
    original["acrTaskAgentPoolCount"] = "3"
    original["dbDatabaseThroughput"] = "1200"
    original["deployBastion"] = "null"
    result = compose_inputs(original, ENVIRONMENT)
    assert result["networkIsolation"] is False
    assert result["useUAI"] is True
    assert result["acrTaskAgentPoolCount"] == 3
    assert type(result["acrTaskAgentPoolCount"]) is int
    assert result["dbDatabaseThroughput"] == 1200
    assert result["deployBastion"] is None
    assert result["modelDeploymentList"] == original["modelDeploymentList"]
    assert result["subscriptionId"] == SUBSCRIPTION
    assert result["tenantId"] == ENVIRONMENT["AZURE_TENANT_ID"]
    assert result["resourceGroupName"] == "rg-fixture"
    assert result["deploymentName"] == "fixture"
    assert result["vmAdminPassword"] is None  # root owns persistent generation
    assert "parameters" not in result
    assert "aiFoundryLocation" not in result  # not a declared infrastructure input
    assert result["createResourceGroup"] is False  # BYO by default, safe down
    assert result["createApplicationResourceGroup"] is False
    assert result["createNetworkResourceGroup"] is False


def test_all_declared_inputs_are_accepted_with_native_types():
    # Test the current executable interface, not a copied baseline inventory.
    declarations = re.findall(r"^param (\w+) ([\w.\[\]?]+)", (ROOT / "infra/bicep/main.bicep").read_text(), re.M)
    assert len(declarations) == 256
    original = values()
    for name, kind in declarations:
        if name in original:
            continue
        if kind.startswith("bool"):
            original[name] = None if kind.endswith("?") else True
        elif kind.startswith("int"):
            original[name] = 2
        elif kind == "object":
            original[name] = {}
        elif kind.endswith("[]") or kind == "array":
            original[name] = []
        else:
            original[name] = "fixture"
    result = compose_inputs(original, {**ENVIRONMENT, "EXISTING_VNET_RESOURCE_ID": ""})
    assert {name for name, _ in declarations} <= result.keys()


@pytest.mark.parametrize("isolated", [False, True])
def test_postgresql_enabled_inputs_match_both_provider_transports(isolated):
    environment = {
        **ENVIRONMENT, "DEPLOY_POSTGRESQL": "true", "NETWORK_ISOLATION": str(isolated).lower(),
        "POSTGRESQL_ADMINISTRATOR_OBJECT_ID": ENVIRONMENT["AZURE_PRINCIPAL_ID"],
        "POSTGRESQL_ADMINISTRATOR_PRINCIPAL_NAME": "fixture-admin",
        "POSTGRESQL_ADMINISTRATOR_PRINCIPAL_TYPE": "Group",
        "POSTGRESQL_STORAGE_SIZE_GB": "64",
    }
    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)
    from config.deployment.postgresql import DEFAULTS
    for name in DEFAULTS:
        assert bicep[name]["value"] == terraform[name]
    assert terraform["deployPostgreSql"] is True
    assert terraform["postgreSqlStorageSizeGb"] == 64
    assert terraform["postgreSqlServerName"].startswith("psql-")


@pytest.mark.parametrize("sku", ["Basic", "Standard"])
@pytest.mark.parametrize("isolation,local", [(False, True), (True, True), (True, False)])
def test_firewall_selection_is_identical_in_provider_transports(sku, isolation, local):
    environment = {
        **ENVIRONMENT,
        "NETWORK_ISOLATION": str(isolation).lower(),
        "DEPLOY_AZURE_FIREWALL": str(local).lower(),
        "AZURE_FIREWALL_SKU": sku,
        "DEPLOYMENT_MODE": "standalone" if local else "ailz-integrated",
    }
    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)
    expected = {
        "azureFirewallSku": sku,
        "deployAzureFirewallSubnet": isolation and local,
        "deployAzureFirewallManagementSubnet": isolation and local and sku == "Basic",
        "deployGatewaySubnet": False,
    }
    for name, value in expected.items():
        assert bicep[name]["value"] == value
        assert terraform[name] == value


def test_json_transport_round_trips_arbitrary_values_without_native_substitution():
    original = values()
    text = 'quotes " slash \\ newline\nUnicode: café; ${NOT_AN_ENV}; $HOME; $(x)'
    original["deploymentTags"] = {"literal": text}
    original["modelDeploymentList"][0]["extension"] = {"open": [True, None, 2.5, text]}
    environment = {**ENVIRONMENT, "HOSTED_AGENT_BASE_URL": text}
    result = compose_inputs(original, environment)
    template = render_template(result)
    assert "$" not in template  # native azd envsubst has nothing to substitute
    assert json.loads(template) == result
    assert result["deploymentTags"]["literal"] == text
    assert result["modelDeploymentList"][0]["extension"]["open"][-1] == text


def test_store_strings_are_not_recursively_substituted_and_json_arrays_are_typed():
    original = values()
    original["allowedIpRanges"] = "${TEST_IP_RANGES}"
    environment = {
        **ENVIRONMENT, "TEST_IP_RANGES": '["203.0.113.0/24"]',
        "FOUNDRY_IQ_BASE_FILTER": "${LITERAL_NOT_AN_ENV}",
        "HOSTED_AGENT_BASE_URL": "${LITERAL_NOT_AN_ENV}",
    }
    result = compose_inputs(original, environment)
    assert result["allowedIpRanges"] == ["203.0.113.0/24"]
    assert result["foundryIqBaseFilter"] == "${LITERAL_NOT_AN_ENV}"
    settings = {item["name"]: item["value"] for item in result["additionalAppConfigurationSettings"]}
    assert settings["HOSTED_AGENT_BASE_URL"] == "${LITERAL_NOT_AN_ENV}"
    assert "$" not in render_template(result)


def test_settings_preserve_labels_and_reject_reserved_or_duplicate_keys():
    original = values()
    original["additionalAppConfigurationSettings"] = [
        {"name": "CUSTOM", "value": "a", "label": "other", "contentType": "application/json"},
        {"name": "CUSTOM", "value": "b", "label": ""},
    ]
    settings = compose_inputs(original, ENVIRONMENT)["additionalAppConfigurationSettings"]
    assert original["additionalAppConfigurationSettings"][0] in settings
    assert {**original["additionalAppConfigurationSettings"][1], "contentType": "text/plain"} in settings
    for entry in (
        {"name": "COSMOS_DB_ENDPOINT", "value": "unsafe"},
        {"name": "ORCHESTRATOR_APP_APIKEY", "value": "unsafe"},
    ):
        original["additionalAppConfigurationSettings"] = [entry]
        with pytest.raises(ValueError, match="reserved"):
            compose_inputs(original, ENVIRONMENT)
    original["additionalAppConfigurationSettings"] = [
        {"name": "CUSTOM", "value": "a"},
        {"name": "CUSTOM", "value": "b", "label": "agent-lz"},
    ]
    with pytest.raises(ValueError, match="Duplicate"):
        compose_inputs(original, ENVIRONMENT)


@pytest.mark.parametrize("name,value,match", [
    ("networkIsolation", "yes", "networkIsolation"),
    ("acrTaskAgentPoolCount", "1.5", "acrTaskAgentPoolCount"),
    ("unexpectedInput", True, "Unknown"),
    ("aiFoundryLocation", "different-region", "aiFoundryLocation"),
])
def test_invalid_inputs_fail_explicitly(name, value, match):
    original = values()
    original[name] = value
    with pytest.raises(ValueError, match=match):
        compose_inputs(original, ENVIRONMENT)


def test_hosted_guards_and_custom_apps_and_images_remain_common():
    with pytest.raises(ValueError, match="HOSTED_AGENT_RESOURCE_SCOPE"):
        compose_inputs(values(), {**ENVIRONMENT, "ORCHESTRATION_HOST": "hosted"})
    existing = "example.azurecr.io/web@sha256:" + "a" * 64
    result = compose_inputs(values(), {
        **ENVIRONMENT, "AGENTLZ_APP_DEFINITION": "samples/custom-app/containerapp",
    }, existing_images={"web": existing})
    assert [app["image"] for app in result["containerAppsList"] if app["service_name"] == "web"] == [existing]


def test_group_ownership_is_explicit_and_bound_to_selected_destinations():
    environment = {
        **ENVIRONMENT, "CREATE_RESOURCE_GROUPS": "true",
        "AZURE_APP_RESOURCE_GROUP": "rg-fixture-app",
        "AZURE_NETWORK_RESOURCE_GROUP": "rg-fixture-network",
    }
    with pytest.raises(ValueError, match="ownership"):
        compose_inputs(values(), environment)
    result = compose_inputs(values(), environment, managed_resource_group_names=["rg-fixture", "rg-fixture-app"])
    assert result["createResourceGroup"] is True
    assert result["createApplicationResourceGroup"] is True
    assert result["createNetworkResourceGroup"] is False
    assert "managedResourceGroupNames" not in result  # local assertion, not a root variable
    assert result["applicationResourceGroupName"] == "rg-fixture-app"
    with pytest.raises(ValueError, match="destination"):
        compose_inputs(values(), environment, managed_resource_group_names=["rg-unrelated"])
    with pytest.raises(ValueError, match="CREATE_RESOURCE_GROUPS"):
        compose_inputs(values(), ENVIRONMENT, managed_resource_group_names=["rg-fixture"])


def test_aliased_groups_are_managed_exactly_once():
    environment = {
        **ENVIRONMENT, "CREATE_RESOURCE_GROUPS": "true",
        "AZURE_APP_RESOURCE_GROUP": "rg-shared",
        "AZURE_NETWORK_RESOURCE_GROUP": "rg-shared",
    }
    result = compose_inputs(values(), environment, managed_resource_group_names=["RG-SHARED"])
    # Root requires matching flags, and deduplicates the actual resource key.
    assert result["createApplicationResourceGroup"] is True
    assert result["createNetworkResourceGroup"] is True
    environment["AZURE_NETWORK_RESOURCE_GROUP"] = "RG-SHARED"
    result = compose_inputs(values(), environment, managed_resource_group_names=["rg-shared"])
    assert result["networkResourceGroupName"] == result["applicationResourceGroupName"] == "rg-shared"


def test_missing_principal_requires_explicit_materialization_not_os_fallback(monkeypatch):
    environment = {key: value for key, value in ENVIRONMENT.items() if key != "AZURE_PRINCIPAL_ID"}
    monkeypatch.setenv("AZURE_PRINCIPAL_ID", ENVIRONMENT["AZURE_PRINCIPAL_ID"])
    with pytest.raises(ValueError, match="AZURE_PRINCIPAL_ID"):
        compose_inputs(values(), environment)


def test_provider_defaults_and_native_custom_path(tmp_path):
    (tmp_path / "azure.yaml").write_text("name: fixture\n", encoding="utf-8")
    (tmp_path / "infra").mkdir()
    (tmp_path / "infra/main.bicep").touch()
    selected = resolve_provider(tmp_path)
    assert selected == {
        "provider": "bicep", "path": "infra", "module": "main",
        "entrypoint": str((tmp_path / "infra/main.bicep").resolve()),
    }
    (tmp_path / "azure.yaml").write_text('infra: {provider: terraform, path: "custom tf", module: foundation}\n', encoding="utf-8")
    (tmp_path / "custom tf").mkdir()
    (tmp_path / "custom tf/foundation.tf").touch()
    assert resolve_provider(tmp_path)["entrypoint"] == str((tmp_path / "custom tf/foundation.tf").resolve())
    (tmp_path / "azure.yaml").write_text(
        'infra: {provider: bicep, path: "custom bicep", module: platform}\n',
        encoding="utf-8",
    )
    (tmp_path / "custom bicep").mkdir()
    (tmp_path / "custom bicep/platform.bicep").touch()
    assert resolve_provider(tmp_path)["entrypoint"] == str((tmp_path / "custom bicep/platform.bicep").resolve())


def test_checked_in_project_selects_moved_bicep_entrypoint():
    selected = resolve_provider(ROOT)
    assert selected == {
        "provider": "bicep", "path": "infra/bicep", "module": "main",
        "entrypoint": str((ROOT / "infra/bicep/main.bicep").resolve()),
    }


@pytest.mark.parametrize("configuration", [
    "infra: {provider: arm}", "infra: {provider: terraform, path: missing}",
    "infra: {provider: ''}", "infra: {path: ../outside}", "infra: []",
    "infra: {module: ../outside}", "infra: {provider: '${PROVIDER}'}",
])
def test_provider_rejects_invalid_or_missing_selected_entrypoints(tmp_path, configuration):
    (tmp_path / "azure.yaml").write_text(configuration, encoding="utf-8")
    with pytest.raises(ValueError):
        resolve_provider(tmp_path)


def test_cli_uses_explicit_azd_store_snapshot_and_never_logs_values(tmp_path):
    # Native preparation now persists an environment-local backend binding.
    # Give the subprocess an isolated, valid project rather than the worktree.
    (tmp_path / "manifest.json").write_text("{}")
    (tmp_path / "azure.yaml").write_text("name: fixture\n")
    (tmp_path / "app-definition.json").write_bytes((ROOT / "app-definition.json").read_bytes())
    environment_dir = tmp_path / ".azure/fixture"
    environment_dir.mkdir(parents=True)
    (environment_dir / ".env").touch()
    environment = {**ENVIRONMENT, "AGENTLZ_REPO_ROOT": str(tmp_path)}
    snapshot = tmp_path / "environment.json"
    snapshot.write_text(json.dumps(environment), encoding="utf-8")
    output = tmp_path / "main.tfvars.json"
    diagnostic = tmp_path / "diagnostic.parameters.json"
    command = [
        sys.executable, "-m", "config.deployment.terraform_inputs",
        "--input", str(ROOT / "main.parameters.json"),
        "--environment", str(snapshot), "--output", str(output),
        "--diagnostic-output", str(diagnostic),
        "--no-preserve-images",
    ]
    # Explicit native process-auth mode plus an explicit principal requires no
    # CLI login or token to exercise offline preparation/rendering.
    process_environment = {**os.environ, "ARM_USE_OIDC": "true", "ARM_ENVIRONMENT": "public"}
    for key in ("ARM_ACCESS_KEY", "ARM_SAS_TOKEN"):
        process_environment.pop(key, None)
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, env=process_environment)
    assert completed.returncode == 0, completed.stderr
    assert json.loads(output.read_text())["networkIsolation"] is False
    native = json.loads(output.read_text())
    diagnostic_values = json.loads(diagnostic.read_text())["parameters"]
    assert diagnostic_values
    assert all(entry["value"] == native[name] for name, entry in diagnostic_values.items())
    assert "subscriptionId" not in diagnostic_values
    assert "33333333" not in completed.stdout + completed.stderr
    environment["NETWORK_ISOLATION"] = "sensitive-invalid-value"
    snapshot.write_text(json.dumps(environment), encoding="utf-8")
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, env=process_environment)
    assert completed.returncode != 0
    assert "networkIsolation" in completed.stderr
    assert "sensitive-invalid-value" not in completed.stderr


def test_provider_cli_parent_flag():
    completed = subprocess.run(
        [sys.executable, "-m", "config.deployment.provider", "--repo-root", str(ROOT)],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["provider"] in ("bicep", "terraform")


def test_catalogue_types_match_the_entire_current_interface():
    from config.deployment.input_types import INPUT_TYPES

    declarations = re.findall(r"^param (\w+) ([\w.\[\]?]+)", (ROOT / "infra/bicep/main.bicep").read_text(), re.M)
    expected = {}
    for name, kind in declarations:
        expected[name] = (
            "array" if kind == "array" or kind.endswith("[]")
            else "bool" if kind.startswith("bool")
            else "int" if kind.startswith("int")
            else "object" if kind in ("object", "hostedAgentConfigurationType", "publicIngressType")
            else "string"
        )
    assert INPUT_TYPES == expected


def test_existing_vnet_context_and_tenant_aliases():
    foreign = "44444444-4444-4444-4444-444444444444"
    environment = {**ENVIRONMENT, "EXISTING_VNET_RESOURCE_ID": (
        f"/subscriptions/{foreign}/resourceGroups/shared/providers/Microsoft.Network/virtualNetworks/shared"
    )}
    result = compose_inputs(values(), environment)
    assert result["existingVnetSubscriptionId"] == foreign
    environment["TENANT_ID"] = foreign
    with pytest.raises(ValueError, match="conflict"):
        compose_inputs(values(), environment)


@pytest.mark.parametrize("profiles,expected_profile", [
    (
        [
            {"name": "Consumption", "workloadProfileType": "Consumption"},
            {"workloadProfileType": "D4", "name": "main", "minimumCount": 0, "maximumCount": 1},
        ],
        "main",
    ),
    ([{"name": "Consumption", "workloadProfileType": "Consumption"}], "Consumption"),
    ([], "Consumption"),
    (
        [{"name": "dedicated", "workloadProfileType": "D4", "minimumCount": 1, "maximumCount": 3}],
        "dedicated",
    ),
])
@pytest.mark.parametrize("via_env", [False, True])
def test_bundled_workload_profile_resolution_matches_bicep_and_terraform(
    profiles, expected_profile, via_env,
):
    template = source()
    environment = {
        **ENVIRONMENT,
        "DEPLOY_INGESTION_CONTAINER_APP": "true",
        "DEPLOY_AGENT_APP_MCP": "true",
        "MCP_TOOLSETS": '["nl2sql"]',
    }
    if via_env:
        environment["WORKLOAD_PROFILES"] = json.dumps(profiles)
    else:
        template["parameters"]["workloadProfiles"]["value"] = profiles
    bicep = compose_parameters(template, environment)["parameters"]
    terraform = compose_inputs(
        {key: entry["value"] for key, entry in template["parameters"].items()},
        environment,
    )
    assert bicep["workloadProfiles"]["value"] == terraform["workloadProfiles"] == profiles
    assert bicep["containerAppsList"]["value"] == terraform["containerAppsList"]
    assert {app["service_name"] for app in terraform["containerAppsList"]} == {
        "orchestrator", "frontend", "dataingest", "mcp",
    }
    assert {app["profile_name"] for app in terraform["containerAppsList"]} == {expected_profile}


def test_explicit_per_app_workload_profiles_are_preserved_when_valid():
    template = source()
    template["parameters"]["workloadProfiles"]["value"] = [
        {"name": "dedicated-d4", "workloadProfileType": "D4", "minimumCount": 1, "maximumCount": 2},
        {"name": "dedicated-d8", "workloadProfileType": "D8", "minimumCount": 1, "maximumCount": 2},
    ]
    apps = template["parameters"]["containerAppsList"]["value"]
    for app in apps:
        app["profile_name"] = "dedicated-d8" if app["service_name"] == "orchestrator" else "dedicated-d4"
    bicep = compose_parameters(template, ENVIRONMENT)["parameters"]
    terraform = compose_inputs(
        {key: entry["value"] for key, entry in template["parameters"].items()},
        ENVIRONMENT,
    )
    assert bicep["containerAppsList"]["value"] == terraform["containerAppsList"]
    by_service = {app["service_name"]: app["profile_name"] for app in terraform["containerAppsList"]}
    assert by_service == {"orchestrator": "dedicated-d8", "frontend": "dedicated-d4"}


@pytest.mark.parametrize("profiles,app_override", [
    (
        [{"name": "Consumption", "workloadProfileType": "Consumption"}],
        {"service_name": "frontend", "profile_name": "nonexistent-profile"},
    ),
    (
        [],
        {"service_name": "orchestrator", "profile_name": "dedicated"},
    ),
    (
        [
            {"name": "dedicated-d4", "workloadProfileType": "D4", "minimumCount": 1, "maximumCount": 2},
            {"name": "dedicated-d8", "workloadProfileType": "D8", "minimumCount": 1, "maximumCount": 2},
        ],
        None,
    ),
    (
        [{"name": "Consumption", "workloadProfileType": "Consumption"}],
        {"service_name": "worker", "profile_name": "main", "extra": True},
    ),
])
def test_invalid_or_ambiguous_app_workload_profile_fails_early(profiles, app_override):
    template = source()
    template["parameters"]["workloadProfiles"]["value"] = profiles
    if app_override and app_override.get("extra"):
        template["parameters"]["containerAppsList"]["value"].append({
            "name": None, "external": False, "service_name": "worker",
            "profile_name": app_override["profile_name"], "min_replicas": 1, "max_replicas": 1,
            "canonical_name": "WORKER_APP", "roles": ["AcrPull"],
        })
    elif app_override:
        for app in template["parameters"]["containerAppsList"]["value"]:
            if app["service_name"] == app_override["service_name"]:
                app["profile_name"] = app_override["profile_name"]
    with pytest.raises(DeploymentTopologyError):
        compose_parameters(template, ENVIRONMENT)
    with pytest.raises(DeploymentTopologyError):
        compose_inputs(
            {key: entry["value"] for key, entry in template["parameters"].items()},
            ENVIRONMENT,
        )


@pytest.mark.parametrize("bad_env", [
    "",
    "not-json",
    "{}",
    "123",
    '["not-an-object"]',
    '[{"name": ""}]',
    '[{"name": "main"}]',
    '[{"name": " main ", "workloadProfileType": "D4"}]',
    '[{"name": "main", "workloadProfileType": "D4"}, {"name": "MAIN", "workloadProfileType": "D8"}]',
    '[{"name": "main", "workloadProfileType": "D4", "minimumCount": true}]',
    '[{"name": "main", "workloadProfileType": "D4", "minimumCount": -1}]',
    '[{"name": "main", "workloadProfileType": "D4", "minimumCount": 3, "maximumCount": 1}]',
])
def test_malformed_workload_profiles_fail_with_topology_error(bad_env):
    environment = {**ENVIRONMENT, "WORKLOAD_PROFILES": bad_env}
    with pytest.raises(DeploymentTopologyError):
        compose_parameters(source(), environment)
    with pytest.raises(DeploymentTopologyError):
        compose_inputs(values(), environment)


@pytest.mark.parametrize("enabled", [None, "false"])
def test_native_gateway_defaults_off_for_both_providers(enabled):
    environment = dict(ENVIRONMENT)
    if enabled is not None:
        environment["AI_GATEWAY_ENABLED"] = enabled

    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)

    assert bicep["aiGatewayEnabled"]["value"] is False
    assert terraform["aiGatewayEnabled"] is False
    assert bicep["aiGatewayMode"]["value"] == terraform["aiGatewayMode"] == "new"


def test_native_gateway_rejects_legacy_provider_selector_for_both_providers():
    environment = {**ENVIRONMENT, "AI_GATEWAY_TYPE": "apim"}

    with pytest.raises(ValueError, match="AI_GATEWAY_TYPE is no longer supported"):
        compose_parameters(source(), environment)
    with pytest.raises(ValueError, match="AI_GATEWAY_TYPE is no longer supported"):
        compose_inputs(values(), environment)


def test_native_gateway_existing_mode_requires_matching_resource_contract():
    environment = {
        **ENVIRONMENT,
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "existing",
        "AI_GATEWAY_RESOURCE_ID": (
            "/subscriptions/11111111-1111-1111-1111-111111111111/"
            "resourceGroups/rg-gateway/providers/Microsoft.ApiManagement/aigateways/gateway"
        ),
        "AI_GATEWAY_ENDPOINT": "https://gateway.eastus2-01.ai.gateway.azure.com",
    }

    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)

    assert bicep["aiGatewayEnabled"]["value"] is True
    assert terraform["aiGatewayEnabled"] is True
    assert bicep["existingAiGatewayResourceId"]["value"] == terraform["existingAiGatewayResourceId"] == environment["AI_GATEWAY_RESOURCE_ID"]
    assert bicep["existingAiGatewayEndpoint"]["value"] == terraform["existingAiGatewayEndpoint"] == environment["AI_GATEWAY_ENDPOINT"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"AI_GATEWAY_RESOURCE_ID": "/subscriptions/x/resourceGroups/g/providers/Microsoft.ApiManagement/service/apim"},
        {"AI_GATEWAY_ENDPOINT": "http://gateway.example.com"},
        {"AI_GATEWAY_ENDPOINT": "https://user:password@gateway.example.com"},
        {"AI_GATEWAY_ENDPOINT": "https://gateway.example.com/path"},
    ],
)
def test_native_gateway_rejects_invalid_existing_resource_identity(overrides):
    environment = {
        **ENVIRONMENT,
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "existing",
        "AI_GATEWAY_RESOURCE_ID": (
            "/subscriptions/11111111-1111-1111-1111-111111111111/"
            "resourceGroups/rg-gateway/providers/Microsoft.ApiManagement/aigateways/gateway"
        ),
        "AI_GATEWAY_ENDPOINT": "https://gateway.eastus2-01.ai.gateway.azure.com",
        **overrides,
    }
    with pytest.raises(ValueError):
        compose_parameters(source(), environment)
    with pytest.raises(ValueError):
        compose_inputs(values(), environment)


def test_native_gateway_new_mode_requires_an_explicit_valid_name():
    environment = {**ENVIRONMENT, "AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_MODE": "new"}
    with pytest.raises(ValueError, match="AI_GATEWAY_NAME"):
        compose_parameters(source(), environment)
    with pytest.raises(ValueError, match="AI_GATEWAY_NAME"):
        compose_inputs(values(), environment)

    environment["AI_GATEWAY_NAME"] = "gateway-new"
    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)
    assert bicep["aiGatewayName"]["value"] == terraform["aiGatewayName"] == "gateway-new"
    assert bicep["existingAiGatewayResourceId"]["value"] == terraform["existingAiGatewayResourceId"] == ""


def test_native_gateway_policy_inputs_are_typed_and_shared_by_both_providers():
    environment = {
        **ENVIRONMENT,
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "new",
        "AI_GATEWAY_NAME": "gateway-new",
        "AI_GATEWAY_REQUEST_LIMIT_COUNT": "120",
        "AI_GATEWAY_REQUEST_LIMIT_PERIOD": "hour",
        "AI_GATEWAY_TOKEN_LIMIT_COUNT": "40000",
        "AI_GATEWAY_TOKEN_LIMIT_PERIOD": "day",
    }

    bicep = compose_parameters(source(), environment)["parameters"]
    terraform = compose_inputs(values(), environment)

    expected = {
        "requestLimitCount": 120,
        "requestLimitPeriod": "hour",
        "tokenLimitCount": 40000,
        "tokenLimitPeriod": "day",
    }
    assert bicep["aiGatewayPolicyLimits"]["value"] == terraform["aiGatewayPolicyLimits"] == expected


@pytest.mark.parametrize(
    "setting,value",
    [
        ("AI_GATEWAY_REQUEST_LIMIT_PERIOD", "week"),
        ("AI_GATEWAY_TOKEN_LIMIT_COUNT", "1.5"),
        ("AI_GATEWAY_TOKEN_LIMIT_PERIOD", "month"),
    ],
)
def test_native_gateway_policy_inputs_reject_unsupported_values(setting, value):
    environment = {
        **ENVIRONMENT,
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "new",
        "AI_GATEWAY_NAME": "gateway-new",
        setting: value,
    }

    with pytest.raises(ValueError):
        compose_parameters(source(), environment)
    with pytest.raises(ValueError):
        compose_inputs(values(), environment)


def test_existing_gateway_dns_zone_is_a_terraform_only_environment_input():
    zone = (
        "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-hub-dns/providers/"
        "Microsoft.Network/privateDnsZones/privatelink.eastus2-01.ai.gateway.azure.com"
    )

    private_gateway = {
        **ENVIRONMENT, "NETWORK_ISOLATION": "true", "AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_NAME": "gateway",
        "AI_GATEWAY_BACKEND_SUBNET_ID": (
            "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-net/providers/"
            "Microsoft.Network/virtualNetworks/vnet/subnets/aigw"
        ),
    }

    assert "existingPrivateDnsZoneAiGatewayResourceId" not in compose_inputs(values(), private_gateway)
    assert compose_inputs(values(), {
        **private_gateway, "EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID": zone,
    })["existingPrivateDnsZoneAiGatewayResourceId"] == zone
    with pytest.raises(ValueError, match="EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID"):
        compose_inputs(values(), {**ENVIRONMENT, "EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID": zone})


def test_gateway_telemetry_opt_out_reaches_terraform():
    assert "aiGatewayTelemetryEnabled" not in compose_inputs(values(), ENVIRONMENT)
    assert compose_inputs(values(), {
        **ENVIRONMENT, "AI_GATEWAY_TELEMETRY_ENABLED": "false",
    })["aiGatewayTelemetryEnabled"] is False
