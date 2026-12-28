"""Resolve the native Azure AI Gateway deployment selection."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Callable
from uuid import UUID
from urllib.parse import urlsplit

from config.deployment.resource_groups import resource_group_for


_PLACEHOLDER = re.compile(r"^\$\{[A-Z0-9_]+(?:=([^}]*))?\}$")
_GATEWAY_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,22}[a-z0-9]$")
_SUBNET_RESOURCE_ID = re.compile(
    r"^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/"
    r"Microsoft\.Network/virtualNetworks/[^/]+/subnets/[^/]+$",
    re.IGNORECASE,
)
_GATEWAY_RESOURCE_ID = re.compile(
    r"^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/"
    r"Microsoft\.ApiManagement/aigateways/[^/]+$",
    re.IGNORECASE,
)
_GATEWAY_PRIVATE_DNS_ZONE_ID = re.compile(
    r"^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/"
    r"Microsoft\.Network/privateDnsZones/privatelink\.[a-z0-9-]+\.ai\.gateway\.azure\.com$",
    re.IGNORECASE,
)
# Environment-only input: main.bicep is at its parameter limit, and the Bicep
# Gateway stack is deployed by the lifecycle hook, which reads it directly.
# Terraform receives the same value through terraform_inputs.
PRIVATE_DNS_ZONE_SETTING = "EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID"


TELEMETRY_SETTING = "AI_GATEWAY_TELEMETRY_ENABLED"


def gateway_telemetry(environment: Mapping[str, str]) -> bool:
    """Return whether a new Gateway exports OpenTelemetry to workload monitoring (default true)."""
    value = (environment.get(TELEMETRY_SETTING) or "").strip()
    return True if not value else _boolean(value, TELEMETRY_SETTING)


def existing_private_dns_zone(environment: Mapping[str, str]) -> str:
    """Return a validated existing Gateway private DNS zone ID, or empty."""
    value = (environment.get(PRIVATE_DNS_ZONE_SETTING) or "").strip()
    if value and not _GATEWAY_PRIVATE_DNS_ZONE_ID.fullmatch(value):
        raise ValueError(
            f"{PRIVATE_DNS_ZONE_SETTING} must identify a "
            "privatelink.<cluster>.ai.gateway.azure.com private DNS zone."
        )
    return value

def _configured(
    source: Mapping[str, object],
    environment: Mapping[str, str],
    *,
    parameter: str,
    setting: str,
    default: object,
) -> object:
    if setting in environment:
        return environment[setting]
    value = source.get(parameter, default)
    if isinstance(value, str):
        match = _PLACEHOLDER.fullmatch(value)
        if match:
            return match.group(1) if match.group(1) is not None else default
    return value


def _boolean(value: object, name: str) -> bool:
    if type(value) is bool:
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    raise ValueError(f"{name} must be true or false.")


def _outbound_subnet_selection(
    source: Mapping[str, object],
    environment: Mapping[str, str],
    *,
    enabled: bool,
    mode: object,
    network_isolated: bool,
) -> tuple[str, bool]:
    external_subnet = _configured(
        source, environment, parameter="aiGatewayBackendSubnetId",
        setting="AI_GATEWAY_BACKEND_SUBNET_ID", default="",
    )
    if external_subnet and (
        not isinstance(external_subnet, str)
        or not _SUBNET_RESOURCE_ID.fullmatch(external_subnet)
    ):
        raise ValueError(
            "AI_GATEWAY_BACKEND_SUBNET_ID must identify an existing Microsoft.Network subnet."
        )

    managed_subnet = (environment.get("AI_GATEWAY_MANAGED_SUBNET_ID") or "").strip()
    if managed_subnet and not _SUBNET_RESOURCE_ID.fullmatch(managed_subnet):
        raise ValueError(
            "AI_GATEWAY_MANAGED_SUBNET_ID must identify the previously managed Microsoft.Network subnet."
        )

    deploy_subnets = _boolean(
        _configured(source, environment, parameter="deploySubnets", setting="DEPLOY_SUBNETS", default=True),
        "DEPLOY_SUBNETS",
    )
    allow_managed_subnet = _boolean(
        _configured(
            source, environment, parameter="deployAiGatewaySubnet",
            setting="DEPLOY_AI_GATEWAY_SUBNET", default=True,
        ),
        "DEPLOY_AI_GATEWAY_SUBNET",
    )

    if enabled and mode == "existing" and external_subnet:
        return str(external_subnet), False
    if managed_subnet:
        if not network_isolated:
            raise ValueError(
                "The retained AI Gateway subnet requires NETWORK_ISOLATION=true; "
                "Agent LZ will not silently release a managed allocation."
            )
        if not deploy_subnets:
            raise ValueError(
                "DEPLOY_SUBNETS=false conflicts with the retained AI Gateway subnet; "
                "keep subnet deployment enabled to preserve the managed allocation."
            )
        if enabled and mode == "new" and external_subnet:
            raise ValueError(
                "AI_GATEWAY_BACKEND_SUBNET_ID cannot be combined with AI_GATEWAY_MANAGED_SUBNET_ID."
            )
        return "", True

    if enabled and mode == "new" and network_isolated:
        if external_subnet:
            return str(external_subnet), False
        if not deploy_subnets or not allow_managed_subnet:
            raise ValueError(
                "A private new AI Gateway needs AI_GATEWAY_BACKEND_SUBNET_ID or both creation controls "
                "DEPLOY_SUBNETS=true and DEPLOY_AI_GATEWAY_SUBNET=true."
            )
        return "", True

    if enabled and mode == "new" and external_subnet:
        return str(external_subnet), False
    return "", False


def _gateway_host(value: object) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("AI_GATEWAY_ENDPOINT must be an HTTPS Gateway hostname URL.")
    try:
        parsed = urlsplit(value)
        hostname, port = parsed.hostname, parsed.port
    except ValueError:
        raise ValueError("AI_GATEWAY_ENDPOINT must be a valid HTTPS URL.") from None
    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
        or any(char.isspace() for char in value)
    ):
        raise ValueError(
            "AI_GATEWAY_ENDPOINT must be an HTTPS hostname URL without credentials, path, query, or fragment."
        )
    return value.rstrip("/")


def _model_deployments(source: Mapping[str, object]) -> tuple[dict, dict]:
    deployments = source.get("modelDeploymentList")
    if not isinstance(deployments, list):
        raise ValueError(
            "AI_GATEWAY_ENABLED requires modelDeploymentList with chat and embedding aliases, "
            "even when DEPLOY_MODEL_DEPLOYMENTS=false."
        )
    chat = [
        deployment for deployment in deployments
        if isinstance(deployment, dict)
        and deployment.get("canonical_name") in ("CHAT_DEPLOYMENT_NAME", "GPT_MODEL")
    ]
    embedding = [
        deployment for deployment in deployments
        if isinstance(deployment, dict)
        and deployment.get("canonical_name") in ("EMBEDDING_DEPLOYMENT_NAME", "EMBEDDING_MODEL")
    ]
    if len(chat) != 1 or len(embedding) != 1:
        raise ValueError(
            "AI_GATEWAY_ENABLED requires exactly one chat deployment "
            "(CHAT_DEPLOYMENT_NAME or GPT_MODEL) and one embedding deployment "
            "(EMBEDDING_DEPLOYMENT_NAME or EMBEDDING_MODEL) in modelDeploymentList, "
            "even when DEPLOY_MODEL_DEPLOYMENTS=false."
        )
    for deployment in (chat[0], embedding[0]):
        if not isinstance(deployment.get("name"), str) or not deployment["name"].strip():
            raise ValueError("AI_GATEWAY_ENABLED requires nonempty chat and embedding deployment names.")
    return chat[0], embedding[0]


def gateway_models(source: Mapping[str, object]) -> dict[str, dict[str, str]]:
    """Return the chat and embedding deployments published through a new Gateway."""
    chat, embedding = _model_deployments(source)
    models: dict[str, dict[str, str]] = {}
    for key, deployment in (("chatModel", chat), ("embeddingModel", embedding)):
        model = deployment.get("model")
        if (
            not isinstance(model, dict)
            or not isinstance(model.get("name"), str) or not model["name"]
            or not isinstance(model.get("version"), str) or not model["version"]
        ):
            raise ValueError(
                "AI_GATEWAY_MODE=new requires deployment names, model names, and model versions "
                "for both configured model deployments."
            )
        models[key] = {
            "name": str(deployment["name"]),
            "modelName": model["name"],
            "modelVersion": model["version"],
        }
    return models


def _gateway_policy_inputs(
    source: Mapping[str, object],
    environment: Mapping[str, str],
) -> dict[str, object]:
    definitions = (
        (
            "AI_GATEWAY_REQUEST_LIMIT_COUNT",
            "requestLimitCount",
            "AI_GATEWAY_REQUEST_LIMIT_PERIOD",
            "requestLimitPeriod",
            "minute",
            {"minute", "hour", "day"},
        ),
        (
            "AI_GATEWAY_TOKEN_LIMIT_COUNT",
            "tokenLimitCount",
            "AI_GATEWAY_TOKEN_LIMIT_PERIOD",
            "tokenLimitPeriod",
            "minute",
            {"minute", "hour", "day"},
        ),
    )
    source_policy = source.get("aiGatewayPolicyLimits", {})
    if not isinstance(source_policy, Mapping):
        raise ValueError("aiGatewayPolicyLimits must be an object.")
    limits: dict[str, object] = {}
    limit_requested = False
    for count_setting, count_property, period_setting, period_property, default_period, periods in definitions:
        raw_count = environment.get(count_setting, source_policy.get(count_property, 0))
        if type(raw_count) is int:
            count = raw_count
        elif isinstance(raw_count, str) and re.fullmatch(r"[0-9]+", raw_count.strip()):
            count = int(raw_count.strip())
        else:
            raise ValueError(f"{count_setting} must be a nonnegative whole number.")
        if count < 0:
            raise ValueError(f"{count_setting} must be a nonnegative whole number.")

        period = environment.get(period_setting, source_policy.get(period_property, default_period))
        if not isinstance(period, str) or period not in periods:
            allowed = ", ".join(sorted(periods))
            raise ValueError(f"{period_setting} must be one of: {allowed}.")
        limits[count_property] = count
        limits[period_property] = period
        limit_requested = limit_requested or count > 0

    return {
        "aiGatewayPolicyLimits": limits,
        "_aiGatewayLimitRequested": limit_requested,
    }


def resolve_inputs(
    source: Mapping[str, object],
    environment: Mapping[str, str],
    *,
    bundled: bool,
    validate_deployment_prerequisites: bool = True,
) -> dict[str, object]:
    """Return typed provider inputs; never provision or mutate an existing Gateway."""
    legacy_setting = "AI_GATEWAY_TYPE"
    if legacy_setting in environment or any(
        isinstance(setting, dict) and setting.get("name") == legacy_setting
        for setting in source.get("additionalAppConfigurationSettings", [])
    ):
        raise ValueError(
            "AI_GATEWAY_TYPE is no longer supported. Use AI_GATEWAY_ENABLED for the native Azure AI Gateway; "
            "APIM configuration belongs to the separate AI Gateway Landing Zone."
        )

    policy_inputs = _gateway_policy_inputs(source, environment)
    enabled = _boolean(
        _configured(
            source, environment, parameter="aiGatewayEnabled",
            setting="AI_GATEWAY_ENABLED", default=False,
        ),
        "AI_GATEWAY_ENABLED",
    )
    requested_mode = _configured(
        source, environment, parameter="aiGatewayMode",
        setting="AI_GATEWAY_MODE", default="new",
    )
    if policy_inputs["_aiGatewayLimitRequested"] and (
        not enabled or requested_mode != "new"
    ):
        raise ValueError(
            "Configured AI Gateway limits require AI_GATEWAY_ENABLED=true and AI_GATEWAY_MODE=new; "
            "existing Gateways remain read-only."
        )
    private_dns_zone = existing_private_dns_zone(environment)
    telemetry = gateway_telemetry(environment)
    if (environment.get(TELEMETRY_SETTING) or "").strip() and telemetry and (
        not enabled or requested_mode != "new"
    ):
        raise ValueError(
            f"{TELEMETRY_SETTING}=true requires AI_GATEWAY_ENABLED=true and AI_GATEWAY_MODE=new; "
            "existing Gateways keep their owner-managed telemetry."
        )
    network_unset = (
        "NETWORK_ISOLATION" not in environment
        and source.get("networkIsolation") in ("", "${NETWORK_ISOLATION}")
    )
    if network_unset:
        if enabled or (environment.get("AI_GATEWAY_MANAGED_SUBNET_ID") or "").strip():
            raise ValueError("NETWORK_ISOLATION must be true or false when AI Gateway networking is selected.")
        network_isolated = False
    else:
        network_isolated = _boolean(
            _configured(
                source, environment, parameter="networkIsolation",
                setting="NETWORK_ISOLATION", default=False,
            ),
            "NETWORK_ISOLATION",
        )
    backend_subnet, deploy_gateway_subnet = _outbound_subnet_selection(
        source, environment, enabled=enabled, mode=requested_mode,
        network_isolated=network_isolated,
    )
    if not enabled:
        if private_dns_zone:
            raise ValueError(
                f"{PRIVATE_DNS_ZONE_SETTING} applies only to a new Gateway with NETWORK_ISOLATION=true."
            )
        return {
            "aiGatewayEnabled": False,
            "aiGatewayMode": "new",
            "aiGatewayName": "",
            "aiGatewayBackendSubnetId": "",
            "deployAiGatewaySubnet": deploy_gateway_subnet,
            "existingAiGatewayResourceId": "",
            "existingAiGatewayEndpoint": "",
            **{
                key: value
                for key, value in policy_inputs.items()
                if key != "_aiGatewayLimitRequested"
            },
        }
    mode = requested_mode
    if not isinstance(mode, str) or mode not in ("new", "existing"):
        raise ValueError("AI_GATEWAY_MODE must be new or existing.")
    if not bundled:
        raise ValueError(
            "AI_GATEWAY_ENABLED is supported only for the bundled Orchestrator and MCP model paths."
        )
    runtime_mode = _configured(
        source, environment, parameter="appRuntimeConfigurationMode",
        setting="APP_RUNTIME_CONFIGURATION_MODE", default="appConfig",
    )
    if runtime_mode != "appConfig":
        raise ValueError(
            "AI_GATEWAY_ENABLED publishes the Gateway endpoint through App Configuration and requires "
            "APP_RUNTIME_CONFIGURATION_MODE=appConfig."
        )
    deployments = (
        _model_deployments(source) if validate_deployment_prerequisites else None
    )
    name = _configured(
        source, environment, parameter="aiGatewayName",
        setting="AI_GATEWAY_NAME", default="",
    )
    resource_id = _configured(
        source, environment, parameter="existingAiGatewayResourceId",
        setting="AI_GATEWAY_RESOURCE_ID", default="",
    )
    endpoint = _configured(
        source, environment, parameter="existingAiGatewayEndpoint",
        setting="AI_GATEWAY_ENDPOINT", default="",
    )
    if private_dns_zone:
        policy_dns = _boolean(
            _configured(
                source, environment, parameter="policyManagedPrivateDns",
                setting="POLICY_MANAGED_PRIVATE_DNS", default=False,
            ),
            "POLICY_MANAGED_PRIVATE_DNS",
        )
        if mode != "new" or not network_isolated:
            raise ValueError(
                f"{PRIVATE_DNS_ZONE_SETTING} applies only to a new Gateway with NETWORK_ISOLATION=true; "
                "existing Gateways keep their owner-managed private access."
            )
        if policy_dns:
            raise ValueError(
                f"{PRIVATE_DNS_ZONE_SETTING} cannot be combined with POLICY_MANAGED_PRIVATE_DNS=true; "
                "Azure Policy then owns the endpoint DNS zone group."
            )
    if mode == "new":
        if not isinstance(name, str) or not _GATEWAY_NAME.fullmatch(name):
            raise ValueError(
                "AI_GATEWAY_NAME is required for new mode and must be a 3-24 character lowercase "
                "Azure AI Gateway name."
            )
        if resource_id or endpoint:
            raise ValueError("Existing Gateway resource ID and endpoint must be empty in new mode.")
        if validate_deployment_prerequisites:
            deploy_foundry = _boolean(
                _configured(
                    source, environment, parameter="deployAiFoundry",
                    setting="DEPLOY_AI_FOUNDRY", default=True,
                ),
                "deployAiFoundry",
            )
            if not deploy_foundry:
                raise ValueError("AI_GATEWAY_MODE=new requires deployAiFoundry=true.")
            deploy_models = _boolean(
                _configured(
                    source, environment, parameter="deployModelDeployments",
                    setting="DEPLOY_MODEL_DEPLOYMENTS", default=True,
                ),
                "deployModelDeployments",
            )
            if not deploy_models:
                raise ValueError("AI_GATEWAY_MODE=new requires deployModelDeployments=true.")
            assert deployments is not None
            for deployment in deployments:
                model = deployment.get("model")
                if (
                    not isinstance(model, dict)
                    or not isinstance(model.get("name"), str)
                    or not model["name"]
                    or not isinstance(model.get("version"), str)
                    or not model["version"]
                ):
                    raise ValueError(
                        "AI_GATEWAY_MODE=new requires deployment names, model names, and model versions "
                        "for both configured model deployments."
                    )
        return {
            "aiGatewayEnabled": True,
            "aiGatewayMode": mode,
            "aiGatewayName": name,
            "aiGatewayBackendSubnetId": backend_subnet,
            "deployAiGatewaySubnet": deploy_gateway_subnet,
            "existingAiGatewayResourceId": "",
            "existingAiGatewayEndpoint": "",
            **{
                key: value
                for key, value in policy_inputs.items()
                if key != "_aiGatewayLimitRequested"
            },
        }

    if name:
        raise ValueError("AI_GATEWAY_NAME applies only to new mode.")
    if backend_subnet:
        raise ValueError(
            "AI_GATEWAY_BACKEND_SUBNET_ID applies only to new mode; existing Gateways remain read-only."
        )
    if not isinstance(resource_id, str) or not _GATEWAY_RESOURCE_ID.fullmatch(resource_id):
        raise ValueError(
            "AI_GATEWAY_RESOURCE_ID must identify a Microsoft.ApiManagement/aigateways resource."
        )
    return {
        "aiGatewayEnabled": True,
        "aiGatewayMode": mode,
        "aiGatewayName": "",
        "aiGatewayBackendSubnetId": "",
        "deployAiGatewaySubnet": deploy_gateway_subnet,
        "existingAiGatewayResourceId": resource_id,
        "existingAiGatewayEndpoint": _gateway_host(endpoint),
        **{
            key: value
            for key, value in policy_inputs.items()
            if key != "_aiGatewayLimitRequested"
        },
    }


def resolve_runtime_settings(
    environment: Mapping[str, str],
    run_az: Callable[..., str],
    *,
    bundled: bool,
) -> dict[str, str]:
    """Read and verify the selected Gateway without changing its configuration."""
    selection = resolve_inputs(
        {}, environment, bundled=bundled, validate_deployment_prerequisites=False,
    )
    if not selection["aiGatewayEnabled"]:
        return {"AI_GATEWAY_ENABLED": "false", "AI_GATEWAY_ENDPOINT": ""}

    mode = str(selection["aiGatewayMode"])
    if mode == "new":
        subscription = (
            environment.get("AZURE_SUBSCRIPTION_ID")
            or environment.get("SUBSCRIPTION_ID")
            or ""
        ).strip()
        if not subscription:
            raise ValueError("AI Gateway verification requires AZURE_SUBSCRIPTION_ID.")
        resource_id = (
            f"/subscriptions/{subscription}/resourceGroups/"
            f"{resource_group_for(environment, 'foundry')}/providers/"
            f"Microsoft.ApiManagement/aigateways/{selection['aiGatewayName']}"
        )
        declared_endpoint = ""
    else:
        resource_id = str(selection["existingAiGatewayResourceId"])
        declared_endpoint = str(selection["existingAiGatewayEndpoint"])

    query = "{id:id,type:type,hostname:properties.frontend.defaultHostname,principalId:identity.principalId}"
    output = run_az(
        [
            "resource", "show", "--ids", resource_id,
            "--query", query, "--output", "json",
        ],
        required=True,
    )
    try:
        resource = json.loads(output)
    except (TypeError, ValueError):
        raise ValueError("AI Gateway verification returned invalid resource metadata.") from None
    if (
        not isinstance(resource, dict)
        or str(resource.get("id", "")).casefold() != resource_id.casefold()
        or str(resource.get("type", "")).casefold()
        != "microsoft.apimanagement/aigateways"
    ):
        raise ValueError("AI Gateway verification returned a different resource identity.")
    hostname = resource.get("hostname")
    if not isinstance(hostname, str) or not hostname or any(char.isspace() for char in hostname):
        raise ValueError("AI Gateway has no verified frontend hostname.")
    endpoint = _gateway_host(f"https://{hostname}")
    if declared_endpoint and (
        urlsplit(endpoint).hostname.casefold()
        != urlsplit(declared_endpoint).hostname.casefold()
    ):
        raise ValueError("AI_GATEWAY_ENDPOINT does not match the selected Gateway frontend.")
    if mode == "new":
        try:
            UUID(str(resource.get("principalId", "")))
        except ValueError:
            raise ValueError("New AI Gateway has no valid system-assigned identity.") from None
    return {"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": endpoint}
