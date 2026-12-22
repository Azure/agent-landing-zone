"""Lifecycle of the native Azure AI Gateway (ADR-0050).

``prepare`` runs before provisioning for both providers. When a Gateway route
is currently published and the next provision may remove that Gateway, it
restores direct routing in App Configuration and waits for fresh Orchestrator
and MCP replicas before any Gateway resource is removed. It also validates an
optional backend subnet without changing it.

``reconcile`` runs after a Bicep provision. It owns a workload Gateway through
a Gateway-only Azure deployment stack: it creates or updates the stack and
deploys the Gateway role assignments outside it, or deletes the stack after
proving that the stack manages only Gateway resources. Role assignments are
never deleted; tags and names never prove ownership. Terraform owns its
Gateway through state, so ``reconcile`` is a no-op for Terraform.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Any, Callable, Mapping
from uuid import UUID

from config import find_repo_root
from config.appdefinition.roles import load_role_guids
from config.deployment.ai_gateway import (
    _boolean, _configured, existing_private_dns_zone, gateway_models, gateway_telemetry, resolve_inputs,
)
from config.deployment.composition import is_bundled_application
from config.deployment.context import bound_resource_id, parse_resource_id
from config.deployment.provider import resolve_provider
from config.deployment.resource_groups import resource_group_for
from util.azure_cli import resolve_az_command

LOGGER = logging.getLogger(__name__)

RunAz = Callable[..., str]

APP_CONFIG_LABEL = "agent-lz"
GATEWAY_TYPE = "microsoft.apimanagement/aigateways"
_PRIVATE_ENDPOINT_TYPE = "microsoft.network/privateendpoints"
_PRIVATE_DNS_ZONE_TYPE = "microsoft.network/privatednszones"
_GATEWAY_PRIVATE_DNS_ZONE = re.compile(r"^privatelink\.[a-z0-9-]+\.ai\.gateway\.azure\.com$")
_GATEWAY_API_VERSION = "2026-11-01"
DIRECT_ROUTE_CONFIRMED = "AI_GATEWAY_DIRECT_ROUTE_CONFIRMED"
_CALLER_SERVICES = ("orchestrator", "mcp")
_TEMPLATE_DIR = Path("infra") / "bicep" / "modules" / "ai-gateway"


class GatewayLifecycleError(RuntimeError):
    """Raised when routing, ownership or delete scope cannot be verified."""


def _run_az(
    arguments: list[str], *, required: bool = True, allow_failure: bool = False, timeout: int = 120,
) -> str:
    try:
        completed = subprocess.run(
            [resolve_az_command(), *arguments, "--only-show-errors"],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise GatewayLifecycleError(
            "Azure CLI Gateway lifecycle request could not complete; check CLI availability and connectivity."
        ) from None
    output = completed.stdout.strip()
    if completed.returncode != 0:
        if allow_failure:
            return ""
        detail = completed.stderr.strip().splitlines()[-1:] if completed.stderr else []
        raise GatewayLifecycleError(
            "Azure CLI Gateway lifecycle request failed"
            + (f": {detail[0]}" if detail else "; check destination, access and CLI diagnostics.")
        )
    if required and not output:
        raise GatewayLifecycleError("Azure CLI Gateway lifecycle request returned no data.")
    return output


def _json(output: str, what: str) -> Any:
    try:
        return json.loads(output)
    except (TypeError, ValueError):
        raise GatewayLifecycleError(f"Azure CLI returned invalid JSON for {what}.") from None


def _subscription(environment: Mapping[str, str]) -> str:
    aliases = [
        environment[key].strip()
        for key in ("AZURE_SUBSCRIPTION_ID", "SUBSCRIPTION_ID")
        if (environment.get(key) or "").strip()
    ]
    if not aliases or any(value.casefold() != aliases[0].casefold() for value in aliases[1:]):
        raise GatewayLifecycleError("A single AZURE_SUBSCRIPTION_ID is required for the AI Gateway lifecycle.")
    return aliases[0]


def stack_name(environment: Mapping[str, str]) -> str:
    name = (environment.get("AZURE_ENV_NAME") or "").strip()
    if not name:
        raise GatewayLifecycleError("AZURE_ENV_NAME is required for the AI Gateway lifecycle.")
    return f"agentlz-aigw-{name}"[:90]


def _selection(environment: Mapping[str, str]) -> dict[str, object]:
    try:
        return resolve_inputs(
            {}, environment, bundled=is_bundled_application(environment),
            validate_deployment_prerequisites=False,
        )
    except ValueError as error:
        raise GatewayLifecycleError(str(error)) from error


def _gateway_id(environment: Mapping[str, str], name: str) -> str:
    return (
        f"/subscriptions/{_subscription(environment)}/resourceGroups/"
        f"{resource_group_for(environment, 'application')}/providers/"
        f"Microsoft.ApiManagement/aigateways/{name}"
    )


def _hostname(endpoint: str) -> str:
    value = endpoint.strip().rstrip("/").casefold()
    return value.removeprefix("https://")


def private_endpoint_name(gateway_name: str) -> str:
    return f"pe-{gateway_name}"


def private_ingress(
    environment: Mapping[str, str], source: Mapping[str, object],
) -> dict[str, object] | None:
    """Return private ingress inputs for a new Gateway under network isolation."""
    try:
        isolated = _boolean(
            _configured(source, environment, parameter="networkIsolation",
                        setting="NETWORK_ISOLATION", default=False),
            "NETWORK_ISOLATION",
        )
        policy_dns = _boolean(
            _configured(source, environment, parameter="policyManagedPrivateDns",
                        setting="POLICY_MANAGED_PRIVATE_DNS", default=False),
            "POLICY_MANAGED_PRIVATE_DNS",
        )
    except ValueError as error:
        raise GatewayLifecycleError(str(error)) from error
    if not isolated:
        return None
    vnet_id = (environment.get("VNET_RESOURCE_ID") or "").strip()
    if not vnet_id:
        raise GatewayLifecycleError("A private AI Gateway requires VNET_RESOURCE_ID from the foundation outputs.")
    subnet_name = _configured(
        source, environment, parameter="peSubnetName", setting="AZURE_PE_SUBNET_NAME", default="pe-subnet",
    )
    if not isinstance(subnet_name, str) or not subnet_name or "/" in subnet_name:
        raise GatewayLifecycleError("peSubnetName must name the private-endpoint subnet.")
    return {
        "privateEndpointSubnetId": f"{vnet_id}/subnets/{subnet_name}",
        "privateDnsZoneVnetId": vnet_id,
        "manageDnsZoneGroup": not policy_dns,
    }


def require_private_endpoint_feature(environment: Mapping[str, str], run_az: RunAz) -> None:
    """Gateway private endpoints are a preview that needs an approved subscription feature."""
    state = _json(
        run_az([
            "rest", "--method", "get", "--url",
            f"/subscriptions/{_subscription(environment)}/providers/Microsoft.Features/featureProviders/"
            "Microsoft.Network/subscriptionFeatureRegistrations/AllowPrivateEndpoints?api-version=2021-07-01",
            "--query", "properties.state", "--output", "json",
        ], required=False, allow_failure=True) or "null",
        "AllowPrivateEndpoints feature state",
    )
    if state != "Registered":
        raise GatewayLifecycleError(
            "A private AI Gateway requires the Microsoft.Network/AllowPrivateEndpoints feature to be "
            f"Registered on the subscription (current state: {state or 'NotRegistered'}). Request AI Gateway "
            "private endpoint preview access; Agent LZ does not register it or fall back to public access."
        )


def validate_private_endpoint_subnet(subnet_id: str, run_az: RunAz) -> None:
    """Verify the existing private-endpoint subnet without creating or changing it."""
    output = run_az(
        ["network", "vnet", "subnet", "show", "--ids", subnet_id, "--query", "id", "--output", "json"],
        required=False, allow_failure=True,
    )
    found = _json(output, "private-endpoint subnet") if output else None
    if not isinstance(found, str) or found.casefold() != subnet_id.casefold():
        raise GatewayLifecycleError(
            f"The private-endpoint subnet {subnet_id} does not exist; Agent LZ never creates it for the Gateway."
        )


def gateway_private_dns_zone(environment: Mapping[str, str], name: str, run_az: RunAz) -> str:
    """Read the Gateway-required private DNS zone from its Private Link resource."""
    resources = _json(
        run_az([
            "rest", "--method", "get", "--url",
            f"{_gateway_id(environment, name)}/privateLinkResources?api-version={_GATEWAY_API_VERSION}",
            "--output", "json",
        ]),
        "Gateway Private Link resources",
    )
    zones: set[str] = set()
    for item in (resources.get("value") if isinstance(resources, dict) else None) or []:
        properties = item.get("properties") if isinstance(item, dict) else None
        if isinstance(properties, dict) and properties.get("groupId") == "Gateway":
            zones.update(
                str(zone).casefold() for zone in properties.get("requiredZoneNames") or []
                if _GATEWAY_PRIVATE_DNS_ZONE.fullmatch(str(zone).casefold())
            )
    if len(zones) != 1:
        raise GatewayLifecycleError("The AI Gateway did not return exactly one Gateway private DNS zone.")
    return zones.pop()

# --------------------------------------------------------------------------
# Backend subnet (read-only)
# --------------------------------------------------------------------------

def validate_backend_subnet(environment: Mapping[str, str], subnet_id: str, run_az: RunAz) -> None:
    """Verify an existing backend subnet without creating or changing it."""
    subnet = _json(run_az(["network", "vnet", "subnet", "show", "--ids", subnet_id, "--output", "json"]), "subnet")
    if not isinstance(subnet, dict) or str(subnet.get("id", "")).casefold() != subnet_id.casefold():
        raise GatewayLifecycleError("AI_GATEWAY_BACKEND_SUBNET_ID does not identify an existing subnet.")
    delegations = {
        str(item.get("serviceName", "")).casefold()
        for item in subnet.get("delegations") or [] if isinstance(item, dict)
    }
    if delegations != {"microsoft.app/environments"}:
        raise GatewayLifecycleError(
            "AI_GATEWAY_BACKEND_SUBNET_ID must be delegated only to Microsoft.App/environments; "
            "Agent LZ never changes subnet delegation."
        )
    vnet_id = subnet_id.rsplit("/subnets/", 1)[0]
    vnet = _json(run_az(["network", "vnet", "show", "--ids", vnet_id, "--output", "json"]), "virtual network")
    region = (environment.get("AZURE_LOCATION") or "").replace(" ", "").casefold()
    if not isinstance(vnet, dict) or not region or str(vnet.get("location", "")).casefold() != region:
        raise GatewayLifecycleError(
            "AI_GATEWAY_BACKEND_SUBNET_ID must be in the Gateway region (AZURE_LOCATION)."
        )


# --------------------------------------------------------------------------
# prepare: restore direct routing before a Gateway can be removed
# --------------------------------------------------------------------------

def _published(run_az: RunAz, endpoint: str, key: str) -> str | None:
    output = run_az(
        [
            "appconfig", "kv", "show", "--endpoint", endpoint, "--key", key,
            "--label", APP_CONFIG_LABEL, "--auth-mode", "login", "--output", "json",
        ],
        required=False, allow_failure=True,
    )
    if not output:
        return None
    value = _json(output, "App Configuration setting")
    return str(value.get("value", "")) if isinstance(value, dict) else None


def _route_survives(
    environment: Mapping[str, str], selection: Mapping[str, object], published_endpoint: str, run_az: RunAz,
) -> bool:
    """Return True when the next provision keeps serving the published Gateway."""
    if not selection["aiGatewayEnabled"] or not published_endpoint:
        return False
    if selection["aiGatewayMode"] == "existing":
        return _hostname(str(selection["existingAiGatewayEndpoint"])) == _hostname(published_endpoint)
    output = run_az(
        [
            "resource", "show", "--ids", _gateway_id(environment, str(selection["aiGatewayName"])),
            "--query", "properties.frontend.defaultHostname", "--output", "json",
        ],
        required=False, allow_failure=True,
    )
    hostname = _json(output, "Gateway hostname") if output else ""
    return isinstance(hostname, str) and bool(hostname) and hostname.casefold() == _hostname(published_endpoint)


def _caller_apps(environment: Mapping[str, str]) -> list[str]:
    try:
        rows = json.loads(environment.get("CONTAINER_APPS") or "[]")
    except ValueError:
        raise GatewayLifecycleError("CONTAINER_APPS must be a JSON array.") from None
    if not isinstance(rows, list):
        raise GatewayLifecycleError("CONTAINER_APPS must be a JSON array.")
    names = []
    for row in rows:
        if isinstance(row, dict) and row.get("service_name") in _CALLER_SERVICES:
            name = row.get("name")
            if not isinstance(name, str) or not name:
                raise GatewayLifecycleError("CONTAINER_APPS has an incomplete Gateway caller mapping.")
            names.append(name)
    return names


def _restart_and_wait(
    environment: Mapping[str, str],
    app: str,
    run_az: RunAz,
    *,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
    timeout_seconds: float,
) -> None:
    group = resource_group_for(environment, "application")
    scope = ["--name", app, "--resource-group", group, "--subscription", _subscription(environment)]
    revisions = _json(
        run_az(["containerapp", "revision", "list", *scope, "--output", "json"]), "Container App revisions",
    )
    active = [
        str(item["name"]) for item in revisions if isinstance(item, dict)
        and (item.get("properties") or {}).get("active") and isinstance(item.get("name"), str)
    ] if isinstance(revisions, list) else []
    if not active:
        raise GatewayLifecycleError(f"Cannot confirm direct routing for {app}: no active revision was found.")
    started = clock()
    for revision in active:
        run_az(["containerapp", "revision", "restart", *scope, "--revision", revision], required=False)
    deadline = started + timeout_seconds
    pending = set(active)
    while pending:
        for revision in sorted(pending):
            replicas = _json(
                run_az(
                    ["containerapp", "replica", "list", *scope, "--revision", revision, "--output", "json"],
                    required=False,
                ) or "[]",
                "Container App replicas",
            )
            if not isinstance(replicas, list):
                raise GatewayLifecycleError(f"Cannot read replicas for {app}.")
            # A revision scaled to zero starts its next replica with the restored setting.
            if all(_replica_is_fresh(replica, started) for replica in replicas):
                pending.discard(revision)
        if not pending:
            break
        if clock() >= deadline:
            raise GatewayLifecycleError(
                f"Timed out confirming fresh {app} replicas after restoring direct routing; "
                "no Gateway resource was removed."
            )
        sleep(15)
    LOGGER.info("Confirmed fresh replicas of %s on direct routing.", app)


def _replica_is_fresh(replica: object, started: float) -> bool:
    from datetime import datetime

    if not isinstance(replica, dict):
        return False
    properties = replica.get("properties") or {}
    created = str(properties.get("createdTime") or "")
    try:
        created_at = datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return False
    return created_at >= started and str(properties.get("runningState", "")).casefold() == "running"


def prepare(
    environment: Mapping[str, str],
    run_az: RunAz,
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
    timeout_seconds: float = 900,
) -> bool:
    """Restore direct routing when the published Gateway may be removed; return True when drained."""
    selection = _selection(environment)
    if selection["aiGatewayEnabled"] and selection["aiGatewayBackendSubnetId"]:
        validate_backend_subnet(environment, str(selection["aiGatewayBackendSubnetId"]), run_az)

    endpoint = (environment.get("APP_CONFIG_ENDPOINT") or "").strip()
    if not endpoint:
        LOGGER.info("No App Configuration store is provisioned yet; no Gateway route is published.")
        return False
    if (_published(run_az, endpoint, "AI_GATEWAY_ENABLED") or "").strip().lower() != "true":
        return False
    published_endpoint = _published(run_az, endpoint, "AI_GATEWAY_ENDPOINT") or ""
    if _route_survives(environment, selection, published_endpoint, run_az):
        LOGGER.info("The published AI Gateway route is retained by this provision.")
        return False

    LOGGER.info("Restoring direct model routing before the published AI Gateway can be removed.")
    for key in ("AI_GATEWAY_ENABLED", "AI_GATEWAY_ENDPOINT"):
        run_az(
            [
                "appconfig", "kv", "set", "--endpoint", endpoint, "--key", key,
                "--value", "false" if key == "AI_GATEWAY_ENABLED" else "",
                "--label", APP_CONFIG_LABEL, "--content-type", "text/plain",
                "--auth-mode", "login", "--yes", "--output", "none",
            ],
            required=False,
        )
    apps = _caller_apps(environment)
    if not apps:
        if (environment.get(DIRECT_ROUTE_CONFIRMED) or "").strip().lower() == "true":
            LOGGER.warning("%s=true: operator confirmed direct routing for non-Container Apps callers.", DIRECT_ROUTE_CONFIRMED)
            return True
        raise GatewayLifecycleError(
            "Direct routing was published, but no Orchestrator or MCP Container App can be restarted to "
            f"confirm it. Restart every Gateway caller, then set {DIRECT_ROUTE_CONFIRMED}=true and retry."
        )
    for app in apps:
        _restart_and_wait(environment, app, run_az, sleep=sleep, clock=clock, timeout_seconds=timeout_seconds)
    return True


# --------------------------------------------------------------------------
# reconcile (Bicep): Gateway-only deployment stack
# --------------------------------------------------------------------------

def _stack(environment: Mapping[str, str], run_az: RunAz) -> dict | None:
    stacks = _json(
        run_az(
            [
                "stack", "group", "list", "--resource-group", resource_group_for(environment, "application"),
                "--subscription", _subscription(environment), "--output", "json",
            ],
            required=False,
        ) or "[]",
        "deployment stacks",
    )
    if not isinstance(stacks, list):
        raise GatewayLifecycleError("Deployment stack discovery must return a JSON array.")
    name = stack_name(environment).casefold()
    if not any(isinstance(item, dict) and str(item.get("name", "")).casefold() == name for item in stacks):
        return None
    stack = _json(
        run_az(
            [
                "stack", "group", "show", "--name", stack_name(environment),
                "--resource-group", resource_group_for(environment, "application"),
                "--subscription", _subscription(environment), "--output", "json",
            ],
        ),
        "deployment stack",
    )
    if not isinstance(stack, dict):
        raise GatewayLifecycleError("Deployment stack metadata must be an object.")
    return stack


_TELEMETRY_COMPONENT_TYPE = "microsoft.insights/components"
_TELEMETRY_EXPORTER = "appinsights"
_MONITOR_INGESTION_AUDIENCE = "https://monitor.azure.com"
_MONITORING_METRICS_PUBLISHER = "3913510d-42f4-4e42-8a64-420c390055eb"
# Microsoft Entra caller claims recommended by AI Gateway for attribution: IDs, not content.
_TELEMETRY_CLAIMS = (
    ("tid", ("logs", "traces", "metrics")),
    ("oid", ("logs", "traces", "metrics")),
    ("appid", ("logs", "traces")),
    ("azp", ("logs", "traces")),
)


def telemetry_component_name(gateway_name: str) -> str:
    return f"{gateway_name}-insights"


def telemetry_workspace(environment: Mapping[str, str]) -> str:
    """Return the workload Log Analytics workspace that receives Gateway telemetry, or empty."""
    if not gateway_telemetry(environment):
        return ""
    workspace = (
        environment.get("LOG_ANALYTICS_RESOURCE_ID") or environment.get("LOG_ANALYTICS_WORKSPACE_RESOURCE_ID") or ""
    ).strip()
    if not workspace:
        LOGGER.warning(
            "No workload Log Analytics workspace is deployed; AI Gateway telemetry is not configured."
        )
    return workspace


def connect_telemetry(
    environment: Mapping[str, str],
    name: str,
    principal: str,
    run_az: RunAz,
    *,
    sleep: Callable[[float], None] | None = None,
    wait_seconds: float = 900,
) -> None:
    """Connect the Gateway OpenTelemetry exporter to its own OTLP-enabled component."""
    sleep = sleep or time.sleep
    subscription = _subscription(environment)
    group = resource_group_for(environment, "application")
    component = (
        f"/subscriptions/{subscription}/resourceGroups/{group}/providers/"
        f"Microsoft.Insights/components/{telemetry_component_name(name)}"
    )
    state = run_az(
        ["provider", "show", "--namespace", "Microsoft.Monitor", "--subscription", subscription,
         "--query", "registrationState", "--output", "json"],
    )
    if _json(state, "Microsoft.Monitor registration") != "Registered":
        # OTLP ingestion needs the managed Azure Monitor workspace provider.
        run_az(["provider", "register", "--namespace", "Microsoft.Monitor", "--subscription", subscription,
                "--wait"], required=False, timeout=900)
    query = (
        "{metrics: properties.OTLPMetricsEndpoint, logs: properties.OTLPLogsEndpoint, "
        "traces: properties.OTLPTracesEndpoint, rule: properties.DataCollectionRuleResourceId}"
    )
    waited = 0.0
    while True:
        endpoints = _json(
            run_az(["resource", "show", "--ids", component, "--api-version", "2020-02-02",
                    "--query", query, "--output", "json"]),
            "telemetry component",
        )
        if isinstance(endpoints, dict) and all(endpoints.get(key) for key in ("metrics", "logs", "traces", "rule")):
            break
        if waited >= wait_seconds:
            raise GatewayLifecycleError(
                f"{telemetry_component_name(name)} has no OTLP endpoints after {int(wait_seconds)} seconds. "
                "Azure creates them a few minutes after OTLP ingestion is enabled; run azd provision again."
            )
        sleep(15)
        waited += 15
    rule = str(endpoints["rule"])
    assigned = _json(
        run_az(["role", "assignment", "list", "--assignee", principal, "--scope", rule,
                "--role", _MONITORING_METRICS_PUBLISHER, "--query", "length(@)", "--output", "json"]),
        "telemetry role assignment",
    )
    if not assigned:
        # The rule sits in a managed resource group whose deny assignment blocks
        # template deployments, but not the role assignment API.
        run_az(["role", "assignment", "create", "--assignee-object-id", principal,
                "--assignee-principal-type", "ServicePrincipal", "--role", _MONITORING_METRICS_PUBLISHER,
                "--scope", rule, "--output", "none"], required=False)
    body = {"properties": {
        "telemetryExporterType": "OpenTelemetry",
        "payloadCapture": False,
        "openTelemetry": {
            "metricsEndpoint": {"url": endpoints["metrics"]},
            "logsEndpoint": {"url": endpoints["logs"]},
            "tracesEndpoint": {"url": endpoints["traces"]},
        },
        "authentication": {"managedIdentity": {"resource": _MONITOR_INGESTION_AUDIENCE}},
        "telemetry": {"attributes": [
            {"source": {"kind": "claims", "value": claim}, "signals": list(signals)}
            for claim, signals in _TELEMETRY_CLAIMS
        ]},
    }}
    url = (
        f"{_gateway_id(environment, name)}/workspaces/default/telemetryExporters/{_TELEMETRY_EXPORTER}"
        f"?api-version={_GATEWAY_API_VERSION}"
    )
    with tempfile.TemporaryDirectory() as folder:
        payload = Path(folder) / "exporter.json"
        payload.write_text(json.dumps(body), encoding="utf-8")
        for attempt in range(10):
            # The new role assignment can take minutes to propagate.
            if run_az(["rest", "--method", "put", "--url", url, "--body", f"@{payload}", "--output", "json"],
                      required=False, allow_failure=attempt < 9):
                break
            sleep(30)
    LOGGER.info("AI Gateway telemetry exports metrics, logs and traces to %s.", telemetry_component_name(name))


def _gateway_principal(environment: Mapping[str, str], name: str, run_az: RunAz) -> str | None:
    output = run_az(
        ["resource", "show", "--ids", _gateway_id(environment, name),
         "--query", "identity.principalId", "--output", "json"],
        required=False, allow_failure=True,
    )
    principal = _json(output, "Gateway identity") if output else None
    try:
        return str(UUID(str(principal))) if principal else None
    except ValueError:
        return None


def verify_stack_scope(environment: Mapping[str, str], stack: Mapping[str, object]) -> str | None:
    """Return the single Gateway managed by the stack; refuse any other managed resource."""
    group = resource_group_for(environment, "application")
    subscription = _subscription(environment)
    gateways: set[str] = set()
    endpoints: set[str] = set()
    components: set[str] = set()
    resources = stack.get("resources") or []
    if not isinstance(resources, list):
        raise GatewayLifecycleError("Deployment stack resources must be a list.")
    for resource in resources:
        resource_id = resource.get("id") if isinstance(resource, dict) else None
        if not isinstance(resource_id, str):
            raise GatewayLifecycleError("Deployment stack returned an incomplete managed resource.")
        try:
            context = parse_resource_id(resource_id)
        except ValueError:
            raise GatewayLifecycleError("Deployment stack manages a resource with an invalid ID.") from None
        segments = resource_id.split("/")
        kind = f"{segments[6]}/{segments[7]}".casefold() if len(segments) >= 9 else ""
        if (
            context.subscription.casefold() != subscription.casefold()
            or context.resource_group.casefold() != group.casefold()
            or kind not in (GATEWAY_TYPE, _PRIVATE_ENDPOINT_TYPE, _PRIVATE_DNS_ZONE_TYPE, _TELEMETRY_COMPONENT_TYPE)
            or (kind == _PRIVATE_DNS_ZONE_TYPE
                and not _GATEWAY_PRIVATE_DNS_ZONE.fullmatch(segments[8].casefold()))
        ):
            raise GatewayLifecycleError(
                f"Deployment stack {stack.get('name')} manages a non-Gateway resource; refusing deletion."
            )
        if kind == GATEWAY_TYPE:
            gateways.add("/".join(segments[:9]).casefold())
        elif kind == _PRIVATE_ENDPOINT_TYPE:
            endpoints.add(segments[8].casefold())
        elif kind == _TELEMETRY_COMPONENT_TYPE:
            components.add(segments[8].casefold())
    if len(gateways) > 1:
        raise GatewayLifecycleError("Deployment stack manages more than one Gateway; refusing deletion.")
    gateway = next(iter(gateways), None)
    # Private ingress resources are Gateway-owned only beside their own Gateway.
    allowed = {private_endpoint_name(gateway.rsplit("/", 1)[1])} if gateway else set()
    insights = {telemetry_component_name(gateway.rsplit("/", 1)[1])} if gateway else set()
    if not endpoints <= allowed or not components <= insights or (gateway is None and len(resources) > 0):
        raise GatewayLifecycleError(
            f"Deployment stack {stack.get('name')} manages private ingress or telemetry for another Gateway; "
            "refusing deletion."
        )
    return gateway


def _deploy_stack(
    environment: Mapping[str, str], parameters: Mapping[str, object], template: Path, run_az: RunAz,
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        parameter_file = Path(folder) / "gateway.parameters.json"
        parameter_file.write_text(json.dumps({
            "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
            "contentVersion": "1.0.0.0",
            "parameters": {key: {"value": value} for key, value in parameters.items()},
        }), encoding="utf-8")
        run_az(
            [
                "stack", "group", "create", "--name", stack_name(environment),
                "--resource-group", resource_group_for(environment, "application"),
                "--subscription", _subscription(environment),
                "--template-file", str(template), "--parameters", f"@{parameter_file}",
                "--action-on-unmanage", "deleteResources", "--deny-settings-mode", "none",
                "--yes", "--output", "none",
            ],
            required=False, timeout=1800,
        )


def _deploy_roles(
    environment: Mapping[str, str], parameters: Mapping[str, object], template: Path, run_az: RunAz,
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        parameter_file = Path(folder) / "roles.parameters.json"
        parameter_file.write_text(json.dumps({
            "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
            "contentVersion": "1.0.0.0",
            "parameters": {key: {"value": value} for key, value in parameters.items()},
        }), encoding="utf-8")
        run_az(
            [
                "deployment", "group", "create", "--name", f"{stack_name(environment)}-roles"[:64],
                "--resource-group", resource_group_for(environment, "application"),
                "--subscription", _subscription(environment),
                "--template-file", str(template), "--parameters", f"@{parameter_file}",
                "--output", "none",
            ],
            required=False, timeout=900,
        )


def _foundry_account(environment: Mapping[str, str], run_az: RunAz) -> tuple[str, str]:
    account_id = (environment.get("AI_FOUNDRY_ACCOUNT_RESOURCE_ID") or "").strip()
    if not account_id:
        project = (environment.get("AZURE_AI_PROJECT_RESOURCE_ID") or "").strip()
        account_id = project.split("/projects/", 1)[0] if "/projects/" in project else ""
    if not account_id:
        raise GatewayLifecycleError("A new AI Gateway requires the provisioned Foundry account resource ID.")
    try:
        bound_resource_id(account_id, environment, "Microsoft.CognitiveServices/accounts", area="foundry")
    except ValueError as error:
        raise GatewayLifecycleError(str(error)) from error
    endpoint = _json(
        run_az(["cognitiveservices", "account", "show", "--ids", account_id,
                "--query", "properties.endpoint", "--output", "json"]),
        "Foundry endpoint",
    )
    if not isinstance(endpoint, str) or not endpoint.startswith("https://"):
        raise GatewayLifecycleError("The Foundry account has no HTTPS endpoint.")
    return account_id, endpoint


def _caller_principals(environment: Mapping[str, str]) -> list[str]:
    try:
        rows = json.loads(environment.get("CONTAINER_APPS") or "[]")
    except ValueError:
        raise GatewayLifecycleError("CONTAINER_APPS must be a JSON array.") from None
    principals: list[str] = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get("service_name") in _CALLER_SERVICES:
            principal = str((row.get("identity") or {}).get("principalId") or "")
            try:
                principals.append(str(UUID(principal)))
            except ValueError:
                raise GatewayLifecycleError("CONTAINER_APPS has a Gateway caller without a valid identity.") from None
    if not principals:
        raise GatewayLifecycleError("A new AI Gateway requires the Orchestrator or MCP caller identity.")
    return sorted(set(principals))


def reconcile(
    environment: Mapping[str, str],
    source: Mapping[str, object],
    *,
    provider: str,
    run_az: RunAz,
    role_guids: Mapping[str, str],
    repo_root: Path,
) -> str:
    """Converge the Bicep Gateway-only stack; return applied, deleted or unchanged."""
    if provider != "bicep":
        LOGGER.info("Terraform owns the AI Gateway through state; no stack reconciliation is needed.")
        selection = _selection(environment)
        if selection["aiGatewayEnabled"] and selection["aiGatewayMode"] == "new" and telemetry_workspace(environment):
            name = str(selection["aiGatewayName"])
            principal = _gateway_principal(environment, name, run_az)
            if principal is None:
                raise GatewayLifecycleError("The Terraform-managed AI Gateway has no system-assigned identity.")
            connect_telemetry(environment, name, principal, run_az)
        return "unchanged"
    selection = _selection(environment)
    existing = _stack(environment, run_az)
    if existing is not None:
        verify_stack_scope(environment, existing)

    if not (selection["aiGatewayEnabled"] and selection["aiGatewayMode"] == "new"):
        if existing is None:
            LOGGER.info("No Agent LZ Gateway stack exists; nothing is removed.")
            return "unchanged"
        run_az(
            [
                "stack", "group", "delete", "--name", stack_name(environment),
                "--resource-group", resource_group_for(environment, "application"),
                "--subscription", _subscription(environment),
                "--action-on-unmanage", "deleteResources", "--yes",
            ],
            required=False, timeout=1800,
        )
        LOGGER.info("Deleted the Gateway-only stack. Gateway role assignments were not deleted.")
        return "deleted"

    try:
        selection = resolve_inputs(source, environment, bundled=is_bundled_application(environment))
        models = gateway_models(source)
    except ValueError as error:
        raise GatewayLifecycleError(str(error)) from error
    foundry_id, foundry_endpoint = _foundry_account(environment, run_az)
    templates = repo_root / _TEMPLATE_DIR
    name = str(selection["aiGatewayName"])
    stack_parameters: dict[str, object] = {
        "name": name,
        "location": (environment.get("AZURE_LOCATION") or "").strip(),
        "tags": {"azd-env-name": environment.get("AZURE_ENV_NAME", "")},
        "backendSubnetId": selection["aiGatewayBackendSubnetId"],
        "foundryAccountId": foundry_id,
        "foundryEndpoint": foundry_endpoint,
        **models,
        "policyLimits": selection["aiGatewayPolicyLimits"],
        "telemetryWorkspaceId": telemetry_workspace(environment),
    }
    if not stack_parameters["location"]:
        raise GatewayLifecycleError("AZURE_LOCATION is required for a new AI Gateway.")
    private = private_ingress(environment, source)
    if private is not None:
        require_private_endpoint_feature(environment, run_az)
        validate_private_endpoint_subnet(str(private["privateEndpointSubnetId"]), run_az)
        stack_parameters.update({
            **private,
            "privateEndpointName": private_endpoint_name(name),
            "existingPrivateDnsZoneResourceId": existing_private_dns_zone(environment),
        })
    principal = _gateway_principal(environment, name, run_az) if existing is not None else None
    if principal is None:
        # The first pass creates only the Gateway so its backend role exists
        # before the provider is registered. With an existing stack it replaces
        # a renamed Gateway; prepare already restored direct routing.
        # DNS waits for pass 2, after the cluster zone is read from the Gateway.
        _deploy_stack(
            environment,
            {**stack_parameters, "publishModels": False, "existingPrivateDnsZoneResourceId": ""}
            if private is not None else {**stack_parameters, "publishModels": False},
            templates / "gateway.bicep",
            run_az,
        )
        principal = _gateway_principal(environment, name, run_az)
    if principal is None:
        raise GatewayLifecycleError("The new AI Gateway has no system-assigned identity.")
    _deploy_roles(
        environment,
        {
            "gatewayName": name,
            "gatewayPrincipalId": principal,
            "foundryAccountId": foundry_id,
            "callerPrincipalIds": _caller_principals(environment),
            "foundryUserRoleGuid": role_guids["AzureAIUser"],
            "modelsUserRoleGuid": role_guids["AiGatewayModelsUser"],
        },
        templates / "role-assignments.bicep",
        run_az,
    )
    if private is not None and private["manageDnsZoneGroup"]:
        # The zone is cluster-specific; read it from the created Gateway.
        zone = gateway_private_dns_zone(environment, name, run_az)
        existing_zone = str(stack_parameters["existingPrivateDnsZoneResourceId"])
        if not existing_zone:
            stack_parameters["privateDnsZoneName"] = zone
        elif existing_zone.rsplit("/", 1)[-1].casefold() != zone.casefold():
            raise GatewayLifecycleError(
                f"EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID must be the {zone} zone required by the Gateway."
            )
    _deploy_stack(environment, {**stack_parameters, "publishModels": True}, templates / "gateway.bicep", run_az)
    applied = _stack(environment, run_az)
    if applied is None or verify_stack_scope(environment, applied) != _gateway_id(environment, name).casefold():
        raise GatewayLifecycleError("The Gateway-only stack does not manage exactly the selected Gateway.")
    if stack_parameters["telemetryWorkspaceId"]:
        connect_telemetry(environment, name, principal, run_az)
    LOGGER.info("Applied the Gateway-only stack %s.", stack_name(environment))
    return "applied"


def _declared_source(root: Path, environment: Mapping[str, str]) -> dict[str, object]:
    from config.deployment.appconfig_intent import resolve_declared_parameters

    return resolve_declared_parameters(root / "main.parameters.json", environment)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "reconcile"))
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        root = find_repo_root(args.repo_root)
        environment = dict(os.environ)
        if args.command == "prepare":
            prepare(environment, _run_az)
        else:
            provider = resolve_provider(root)["provider"]
            selection = _selection(environment)
            source = (
                _declared_source(root, environment)
                if provider == "bicep" and selection["aiGatewayEnabled"] and selection["aiGatewayMode"] == "new"
                else {}
            )
            reconcile(
                environment, source, provider=provider, run_az=_run_az,
                role_guids=load_role_guids(root), repo_root=root,
            )
    except (GatewayLifecycleError, OSError, ValueError, KeyError, RuntimeError) as error:
        LOGGER.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    raise SystemExit(main())
