import pytest

from config.deployment.ai_gateway import resolve_inputs


def _selection(**environment):
    return resolve_inputs(
        {
            "aiGatewayEnabled": True,
            "aiGatewayMode": "new",
            "aiGatewayName": "gateway",
        },
        environment,
        bundled=True,
        validate_deployment_prerequisites=False,
    )


def test_native_gateway_limits_are_absent_by_default():
    selection = _selection()

    assert selection["aiGatewayPolicyLimits"] == {
        "requestLimitCount": 0,
        "requestLimitPeriod": "minute",
        "tokenLimitCount": 0,
        "tokenLimitPeriod": "minute",
    }


def test_native_gateway_resolves_supported_per_alias_limits():
    selection = _selection(
        AI_GATEWAY_REQUEST_LIMIT_COUNT="120",
        AI_GATEWAY_REQUEST_LIMIT_PERIOD="hour",
        AI_GATEWAY_TOKEN_LIMIT_COUNT="40000",
        AI_GATEWAY_TOKEN_LIMIT_PERIOD="day",
    )

    assert selection["aiGatewayPolicyLimits"] == {
        "requestLimitCount": 120,
        "requestLimitPeriod": "hour",
        "tokenLimitCount": 40000,
        "tokenLimitPeriod": "day",
    }


def test_native_gateway_ignores_supported_periods_when_limit_is_zero():
    selection = _selection(
        AI_GATEWAY_REQUEST_LIMIT_PERIOD="hour",
        AI_GATEWAY_TOKEN_LIMIT_PERIOD="day",
    )

    assert selection["aiGatewayPolicyLimits"] == {
        "requestLimitCount": 0,
        "requestLimitPeriod": "hour",
        "tokenLimitCount": 0,
        "tokenLimitPeriod": "day",
    }


@pytest.mark.parametrize(
    "environment",
    [
        {"AI_GATEWAY_REQUEST_LIMIT_COUNT": "10"},
        {"AI_GATEWAY_TOKEN_LIMIT_COUNT": "10"},
    ],
)
def test_native_gateway_rejects_limits_when_disabled(environment):
    with pytest.raises(ValueError, match="require AI_GATEWAY_ENABLED=true and AI_GATEWAY_MODE=new"):
        resolve_inputs({}, environment, bundled=True)


@pytest.mark.parametrize(
    "environment",
    [
        {"AI_GATEWAY_REQUEST_LIMIT_COUNT": "10"},
        {"AI_GATEWAY_TOKEN_LIMIT_COUNT": "10"},
    ],
)
def test_native_gateway_existing_mode_rejects_limit_mutations(environment):
    existing = {
        "AI_GATEWAY_ENABLED": "true",
        "AI_GATEWAY_MODE": "existing",
        "AI_GATEWAY_RESOURCE_ID": (
            "/subscriptions/00000000-0000-0000-0000-000000000001/"
            "resourceGroups/rg-shared/providers/Microsoft.ApiManagement/aigateways/shared"
        ),
        "AI_GATEWAY_ENDPOINT": "https://shared.eastus2-01.ai.gateway.azure.com",
        **environment,
    }

    with pytest.raises(ValueError, match="require AI_GATEWAY_ENABLED=true and AI_GATEWAY_MODE=new"):
        resolve_inputs({}, existing, bundled=True)


@pytest.mark.parametrize(
    "environment",
    [
        {"AI_GATEWAY_REQUEST_LIMIT_COUNT": "-1"},
        {"AI_GATEWAY_REQUEST_LIMIT_COUNT": "1.5"},
        {"AI_GATEWAY_TOKEN_LIMIT_PERIOD": "week"},
        {"AI_GATEWAY_TOKEN_LIMIT_PERIOD": "month"},
    ],
)
def test_native_gateway_rejects_unsupported_or_invalid_limits(environment):
    with pytest.raises(ValueError):
        _selection(**environment)


def test_native_gateway_does_not_offer_unverified_cost_limits():
    selection = _selection(AI_GATEWAY_COST_LIMIT_USD="250")

    assert "costLimitUsd" not in selection["aiGatewayPolicyLimits"]