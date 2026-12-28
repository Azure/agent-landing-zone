import json

import pytest

from config.deployment.ai_gateway import resolve_inputs, resolve_runtime_settings


SUBSCRIPTION = "11111111-1111-1111-1111-111111111111"
PRINCIPAL = "22222222-2222-2222-2222-222222222222"
RESOURCE_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-gateway/"
    "providers/Microsoft.ApiManagement/aigateways/gateway"
)
ENDPOINT = "https://gateway.eastus2-01.ai.gateway.azure.com"


def test_disabled_gateway_settings_do_not_call_azure():
    def run_az(*args, **kwargs):
        pytest.fail("disabled Gateway routing must not contact Azure")

    assert resolve_runtime_settings({}, run_az, bundled=True) == {
        "AI_GATEWAY_ENABLED": "false",
        "AI_GATEWAY_ENDPOINT": "",
    }


@pytest.mark.parametrize("network_value", ["", "${NETWORK_ISOLATION}"])
def test_unset_network_isolation_does_not_break_disabled_gateway_inputs(network_value):
    selection = resolve_inputs(
        {"networkIsolation": network_value}, {}, bundled=True,
        validate_deployment_prerequisites=False,
    )
    assert selection["aiGatewayEnabled"] is False
    assert selection["deployAiGatewaySubnet"] is False


@pytest.mark.parametrize("environment", [
    {"NETWORK_ISOLATION": "invalid"},
    {"AI_GATEWAY_ENABLED": "true"},
    {"AI_GATEWAY_MANAGED_SUBNET_ID": "/subscriptions/s/resourceGroups/r/providers/Microsoft.Network/virtualNetworks/v/subnets/g"},
])
@pytest.mark.parametrize("network_value", ["", "${NETWORK_ISOLATION}"])
def test_unknown_network_isolation_remains_invalid_when_required(environment, network_value):
    with pytest.raises(ValueError, match="NETWORK_ISOLATION"):
        resolve_inputs(
            {"networkIsolation": network_value}, environment, bundled=True,
            validate_deployment_prerequisites=False,
        )


def test_existing_gateway_is_read_only_verified():
    environment = {
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "existing",
        "AI_GATEWAY_RESOURCE_ID": RESOURCE_ID,
        "AI_GATEWAY_ENDPOINT": ENDPOINT,
    }
    calls = []

    def run_az(arguments, *, required):
        calls.append(arguments)
        return json.dumps({
            "id": RESOURCE_ID,
            "type": "Microsoft.ApiManagement/aigateways",
            "hostname": ENDPOINT.removeprefix("https://"),
            "principalId": PRINCIPAL,
        })

    assert resolve_runtime_settings(environment, run_az, bundled=True) == {
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_ENDPOINT": ENDPOINT,
    }
    assert len(calls) == 1
    assert calls[0][:3] == ["resource", "show", "--ids"]
    assert calls[0][3] == RESOURCE_ID


def test_existing_gateway_endpoint_mismatch_fails_without_mutation():
    environment = {
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "existing",
        "AI_GATEWAY_RESOURCE_ID": RESOURCE_ID,
        "AI_GATEWAY_ENDPOINT": "https://wrong.example.com",
    }

    with pytest.raises(ValueError, match="does not match"):
        resolve_runtime_settings(
            environment,
            lambda *args, **kwargs: json.dumps({
                "id": RESOURCE_ID,
                "type": "Microsoft.ApiManagement/aigateways",
                "hostname": ENDPOINT.removeprefix("https://"),
            }),
            bundled=True,
        )


def test_new_gateway_resource_and_identity_are_verified():
    foundry_resource_id = (
        f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-foundry/"
        "providers/Microsoft.ApiManagement/aigateways/gateway"
    )
    environment = {
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "new",
        "AI_GATEWAY_NAME": "gateway",
        "AZURE_SUBSCRIPTION_ID": SUBSCRIPTION,
        "AZURE_RESOURCE_GROUP": "rg-foundry",
        "AZURE_APP_RESOURCE_GROUP": "rg-application",
    }
    calls = []

    def run_az(arguments, *, required):
        calls.append(arguments)
        return json.dumps({
            "id": foundry_resource_id,
            "type": "Microsoft.ApiManagement/aigateways",
            "hostname": ENDPOINT.removeprefix("https://"),
            "principalId": PRINCIPAL,
        })

    assert resolve_runtime_settings(environment, run_az, bundled=True) == {
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_ENDPOINT": ENDPOINT,
    }
    assert calls[0][3] == foundry_resource_id


def test_private_new_gateway_requests_managed_backend_subnet_on_first_use():
    selection = _new_selection(NETWORK_ISOLATION="true")

    assert selection["deployAiGatewaySubnet"] is True
    assert selection["aiGatewayBackendSubnetId"] == ""


@pytest.mark.parametrize("control", ["DEPLOY_SUBNETS", "DEPLOY_AI_GATEWAY_SUBNET"])
def test_private_new_gateway_fails_when_managed_subnet_creation_is_disabled(control):
    with pytest.raises(ValueError, match="creation controls|AI_GATEWAY_BACKEND_SUBNET_ID"):
        _new_selection(NETWORK_ISOLATION="true", **{control: "false"})


def test_external_backend_subnet_is_read_only_and_suppresses_managed_allocation():
    selection = _new_selection(
        NETWORK_ISOLATION="true",
        AI_GATEWAY_BACKEND_SUBNET_ID=SUBNET_ID,
        DEPLOY_AI_GATEWAY_SUBNET="false",
    )

    assert selection["aiGatewayBackendSubnetId"] == SUBNET_ID
    assert selection["deployAiGatewaySubnet"] is False


def test_retained_managed_subnet_is_reused_without_becoming_an_external_input():
    selection = _new_selection(
        NETWORK_ISOLATION="true",
        AI_GATEWAY_MANAGED_SUBNET_ID=SUBNET_ID,
    )

    assert selection["deployAiGatewaySubnet"] is True
    assert selection["aiGatewayBackendSubnetId"] == ""


def test_disabled_gateway_retains_a_managed_backend_subnet():
    selection = resolve_inputs(
        {},
        {
            "AI_GATEWAY_ENABLED": "false",
            "NETWORK_ISOLATION": "true",
            "AI_GATEWAY_MANAGED_SUBNET_ID": SUBNET_ID,
        },
        bundled=True,
        validate_deployment_prerequisites=False,
    )

    assert selection["aiGatewayEnabled"] is False
    assert selection["deployAiGatewaySubnet"] is True


def test_retained_managed_subnet_cannot_be_dropped_by_disabling_network_isolation():
    with pytest.raises(ValueError, match="requires NETWORK_ISOLATION=true"):
        resolve_inputs(
            {},
            {"AI_GATEWAY_ENABLED": "false", "AI_GATEWAY_MANAGED_SUBNET_ID": SUBNET_ID},
            bundled=True,
            validate_deployment_prerequisites=False,
        )


def test_managed_and_external_backend_subnet_selections_conflict():
    with pytest.raises(ValueError, match="cannot be combined|conflict"):
        _new_selection(
            NETWORK_ISOLATION="true",
            AI_GATEWAY_BACKEND_SUBNET_ID=SUBNET_ID,
            AI_GATEWAY_MANAGED_SUBNET_ID=SUBNET_ID,
        )


def test_managed_backend_subnet_must_be_a_subnet_id():
    with pytest.raises(ValueError, match="AI_GATEWAY_MANAGED_SUBNET_ID"):
        _new_selection(AI_GATEWAY_MANAGED_SUBNET_ID=SUBNET_ID.rsplit("/subnets/", 1)[0])


@pytest.mark.parametrize(
    "source,expected",
    [
        (
            {
                "deployAiFoundry": False,
                "deployModelDeployments": True,
                "modelDeploymentList": [
                    {"name": "chat", "canonical_name": "CHAT_DEPLOYMENT_NAME"},
                    {"name": "text-embedding", "canonical_name": "EMBEDDING_DEPLOYMENT_NAME"},
                ],
            },
            "deployAiFoundry",
        ),
        (
            {
                "deployAiFoundry": True,
                "deployModelDeployments": False,
                "modelDeploymentList": [
                    {"name": "chat", "canonical_name": "CHAT_DEPLOYMENT_NAME"},
                    {"name": "text-embedding", "canonical_name": "EMBEDDING_DEPLOYMENT_NAME"},
                ],
            },
            "deployModelDeployments",
        ),
        (
            {
                "deployAiFoundry": True,
                "deployModelDeployments": True,
                "modelDeploymentList": [
                    {"name": "chat", "canonical_name": "CHAT_DEPLOYMENT_NAME"},
                ],
            },
            "exactly one chat deployment",
        ),
    ],
)
def test_new_gateway_requires_foundry_and_both_runtime_model_deployments(source, expected):
    environment = {
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "new",
        "AI_GATEWAY_NAME": "gateway",
        "NETWORK_ISOLATION": "false",
    }

    with pytest.raises(ValueError, match=expected):
        resolve_inputs(source, environment, bundled=True)


def test_existing_gateway_remains_read_only_without_local_model_deployments():
    assert resolve_inputs(
        {"modelDeploymentList": [
            {"name": "chat", "canonical_name": "CHAT_DEPLOYMENT_NAME"},
            {"name": "text-embedding", "canonical_name": "EMBEDDING_DEPLOYMENT_NAME"},
        ]},
        {
            "AI_GATEWAY_ENABLED": "true",
            "AI_GATEWAY_MODE": "existing",
            "AI_GATEWAY_RESOURCE_ID": RESOURCE_ID,
            "AI_GATEWAY_ENDPOINT": ENDPOINT,
            "NETWORK_ISOLATION": "true",
        },
        bundled=True,
    ) == {
        "aiGatewayEnabled": True,
        "aiGatewayMode": "existing",
        "aiGatewayName": "",
        "aiGatewayBackendSubnetId": "",
        "deployAiGatewaySubnet": False,
        "existingAiGatewayResourceId": RESOURCE_ID,
        "existingAiGatewayEndpoint": ENDPOINT,
        "aiGatewayPolicyLimits": {
            "requestLimitCount": 0,
            "requestLimitPeriod": "minute",
            "tokenLimitCount": 0,
            "tokenLimitPeriod": "minute",
        },
    }


def test_existing_gateway_requires_declared_runtime_aliases():
    with pytest.raises(ValueError, match="even when DEPLOY_MODEL_DEPLOYMENTS=false"):
        resolve_inputs(
            {},
            {
                "AI_GATEWAY_ENABLED": "true",
                "AI_GATEWAY_MODE": "existing",
                "AI_GATEWAY_RESOURCE_ID": RESOURCE_ID,
                "AI_GATEWAY_ENDPOINT": ENDPOINT,
            },
            bundled=True,
        )


SUBNET_ID = (
    "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-net/providers/"
    "Microsoft.Network/virtualNetworks/vnet/subnets/aigw"
)


def _new_selection(**environment):
    return resolve_inputs(
        {}, {"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_MODE": "new", "AI_GATEWAY_NAME": "gateway", **environment},
        bundled=True, validate_deployment_prerequisites=False,
    )


def test_new_gateway_references_an_existing_backend_subnet():
    assert _new_selection(AI_GATEWAY_BACKEND_SUBNET_ID=SUBNET_ID)["aiGatewayBackendSubnetId"] == SUBNET_ID


def test_backend_subnet_must_be_a_subnet_id():
    with pytest.raises(ValueError, match="AI_GATEWAY_BACKEND_SUBNET_ID"):
        _new_selection(AI_GATEWAY_BACKEND_SUBNET_ID=SUBNET_ID.rsplit("/subnets/", 1)[0])


def test_existing_gateway_rejects_backend_subnet():
    with pytest.raises(ValueError, match="applies only to new mode"):
        resolve_inputs({}, {
            "AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_MODE": "existing",
            "AI_GATEWAY_RESOURCE_ID": RESOURCE_ID, "AI_GATEWAY_ENDPOINT": ENDPOINT,
            "AI_GATEWAY_BACKEND_SUBNET_ID": SUBNET_ID,
        }, bundled=True, validate_deployment_prerequisites=False)


def test_gateway_requires_app_configuration_runtime():
    with pytest.raises(ValueError, match="APP_RUNTIME_CONFIGURATION_MODE=appConfig"):
        _new_selection(APP_RUNTIME_CONFIGURATION_MODE="containerEnv")


def test_gateway_mode_defaults_to_new():
    assert resolve_inputs(
        {}, {"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_NAME": "gateway"},
        bundled=True, validate_deployment_prerequisites=False,
    )["aiGatewayMode"] == "new"



def test_private_new_gateway_accepts_an_existing_backend_subnet():
    selection = _new_selection(NETWORK_ISOLATION="true", AI_GATEWAY_BACKEND_SUBNET_ID=SUBNET_ID)

    assert selection["aiGatewayBackendSubnetId"] == SUBNET_ID


EXISTING_ZONE = (
    "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-hub-dns/providers/"
    "Microsoft.Network/privateDnsZones/privatelink.eastus2-01.ai.gateway.azure.com"
)


def test_private_new_gateway_accepts_an_existing_dns_zone_without_a_bicep_parameter():
    selection = _new_selection(
        NETWORK_ISOLATION="true", AI_GATEWAY_BACKEND_SUBNET_ID=SUBNET_ID,
        EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID=EXISTING_ZONE,
    )

    assert EXISTING_ZONE not in selection.values()


@pytest.mark.parametrize(("environment", "message"), [
    ({"NETWORK_ISOLATION": "true", "AI_GATEWAY_BACKEND_SUBNET_ID": SUBNET_ID,
      "EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID": EXISTING_ZONE.replace("ai.gateway", "openai")},
     "must identify a privatelink"),
    ({"EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID": EXISTING_ZONE}, "NETWORK_ISOLATION=true"),
    ({"NETWORK_ISOLATION": "true", "AI_GATEWAY_BACKEND_SUBNET_ID": SUBNET_ID, "POLICY_MANAGED_PRIVATE_DNS": "true",
      "EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID": EXISTING_ZONE}, "POLICY_MANAGED_PRIVATE_DNS"),
])
def test_existing_dns_zone_is_rejected_outside_a_private_new_gateway(environment, message):
    with pytest.raises(ValueError, match=message):
        _new_selection(**environment)


def test_disabled_gateway_rejects_an_existing_dns_zone():
    with pytest.raises(ValueError, match="EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID"):
        resolve_inputs(
            {}, {"AI_GATEWAY_ENABLED": "false", "EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID": EXISTING_ZONE},
            bundled=True, validate_deployment_prerequisites=False,
        )


@pytest.mark.parametrize("environment", [
    {"AI_GATEWAY_ENABLED": "false", "AI_GATEWAY_TELEMETRY_ENABLED": "true"},
    {"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_MODE": "existing", "AI_GATEWAY_RESOURCE_ID": RESOURCE_ID,
     "AI_GATEWAY_ENDPOINT": ENDPOINT, "AI_GATEWAY_TELEMETRY_ENABLED": "true"},
])
def test_explicit_telemetry_requires_a_new_gateway(environment):
    with pytest.raises(ValueError, match="AI_GATEWAY_TELEMETRY_ENABLED=true requires"):
        resolve_inputs({}, environment, bundled=True, validate_deployment_prerequisites=False)


def test_telemetry_setting_must_be_boolean():
    with pytest.raises(ValueError, match="AI_GATEWAY_TELEMETRY_ENABLED"):
        _new_selection(AI_GATEWAY_TELEMETRY_ENABLED="sometimes")
