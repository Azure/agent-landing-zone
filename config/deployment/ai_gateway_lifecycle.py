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
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

from config import find_repo_root
from config.appdefinition.roles import load_role_guids
from config.deployment import hosted_access
from config.deployment.ai_gateway import (
    _boolean,
    _configured,
    existing_private_dns_zone,
    gateway_models,
    gateway_telemetry,
    resolve_inputs,
)
from config.deployment.composition import (
    HOSTED_AGENT_NAME_DEFAULT,
    is_bundled_application,
    resolve_mode,
)
from config.deployment.context import bound_resource_id, parse_resource_id
from config.deployment.native import OrchestrationHost, resolve_application
from config.deployment.provider import resolve_provider
from config.deployment.resource_groups import resource_group_for
from util.azure_cli import resolve_az_command

LOGGER = logging.getLogger(__name__)

RunAz = Callable[..., str]

APP_CONFIG_LABEL = "agent-lz"
MANAGED_BACKEND_SUBNET_SETTING = "AI_GATEWAY_MANAGED_SUBNET_ID"
GATEWAY_TYPE = "microsoft.apimanagement/aigateways"
_PRIVATE_ENDPOINT_TYPE = "microsoft.network/privateendpoints"
_PRIVATE_DNS_ZONE_TYPE = "microsoft.network/privatednszones"
_GATEWAY_PRIVATE_DNS_ZONE = re.compile(r"^privatelink\.[a-z0-9-]+\.ai\.gateway\.azure\.com$")
_GATEWAY_API_VERSION = "2026-11-01"
_TELEMETRY_ROLE_PROPAGATION_TIMEOUT_SECONDS = 300
_TELEMETRY_POLL_SECONDS = 15
DIRECT_ROUTE_CONFIRMED = "AI_GATEWAY_DIRECT_ROUTE_CONFIRMED"
HOSTED_DRAIN_STATE = "AI_GATEWAY_DRAIN_STATE"
_CALLER_SERVICES = ("orchestrator", "mcp")
_HOSTED_SESSION_STATUSES = {"creating", "active", "idle", "updating", "failed", "deleting", "deleted", "expired"}
_HOSTED_STOPPED_STATUSES = {"idle", "failed", "deleted", "expired"}
_TEMPLATE_DIR = Path("infra") / "bicep" / "modules" / "ai-gateway"


class GatewayLifecycleError(RuntimeError):
    """Raised when routing, ownership or delete scope cannot be verified."""


def _run_az(
    arguments: list[str], *, required: bool = True, allow_failure: bool = False, timeout: float = 120,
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
        f"{resource_group_for(environment, 'foundry')}/providers/"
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
            (
                f"/subscriptions/{_subscription(environment)}/providers/Microsoft.Features/featureProviders/"
                "Microsoft.Network/subscriptionFeatureRegistrations/AllowPrivateEndpoints?api-version=2021-07-01"
            ),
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


def _persist_managed_backend_subnet(subnet_id: str) -> None:
    """Persist only a verified foundation-owned subnet ID in the selected azd environment."""
    try:
        completed = subprocess.run(
            ["azd", "env", "set", MANAGED_BACKEND_SUBNET_SETTING, subnet_id],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise GatewayLifecycleError(
            f"Could not persist {MANAGED_BACKEND_SUBNET_SETTING} in the selected azd environment."
        ) from None
    if completed.returncode != 0:
        raise GatewayLifecycleError(
            f"Could not persist {MANAGED_BACKEND_SUBNET_SETTING} in the selected azd environment."
        )


def _managed_backend_subnet_id(
    environment: Mapping[str, str],
    source: Mapping[str, object],
    selection: Mapping[str, object],
    run_az: RunAz,
) -> str:
    """Resolve and retain the actual subnet allocated by the foundation."""
    if not selection["deployAiGatewaySubnet"]:
        return ""
    vnet_id = (environment.get("VNET_RESOURCE_ID") or "").strip()
    if not vnet_id:
        raise GatewayLifecycleError(
            "A managed AI Gateway subnet requires VNET_RESOURCE_ID from the foundation outputs."
        )
    subnet_name = _configured(
        source, environment, parameter="aiGatewaySubnetName",
        setting="AZURE_AI_GATEWAY_SUBNET_NAME", default="ai-gateway-subnet",
    )
    if not isinstance(subnet_name, str) or not subnet_name or "/" in subnet_name:
        raise GatewayLifecycleError("aiGatewaySubnetName must name the managed outbound subnet.")
    subnet_id = f"{vnet_id}/subnets/{subnet_name}"
    if not re.fullmatch(
        r"(?i)^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/"
        r"Microsoft\.Network/virtualNetworks/[^/]+/subnets/[^/]+$",
        subnet_id,
    ):
        raise GatewayLifecycleError("VNET_RESOURCE_ID is not a valid virtual network resource ID.")
    retained_id = (environment.get(MANAGED_BACKEND_SUBNET_SETTING) or "").strip()
    if retained_id and retained_id.casefold() != subnet_id.casefold():
        raise GatewayLifecycleError(
            f"{MANAGED_BACKEND_SUBNET_SETTING} does not match the current VNet and subnet name; "
            "preserve the existing allocation and resolve the network change explicitly."
        )
    validate_backend_subnet(environment, subnet_id, run_az)
    if not retained_id:
        _persist_managed_backend_subnet(subnet_id)
    return subnet_id


# --------------------------------------------------------------------------
# prepare: restore direct routing before a Gateway can be removed
# --------------------------------------------------------------------------

def _published(run_az: RunAz, endpoint: str, key: str) -> str | None:
    output = run_az(
        [
            "appconfig", "kv", "list", "--endpoint", endpoint, "--key", key,
            "--label", APP_CONFIG_LABEL, "--auth-mode", "login", "--output", "json",
        ],
    )
    values = _json(output, "App Configuration setting")
    if values == []:
        return None
    if (
        not isinstance(values, list) or len(values) != 1
        or not isinstance(values[0], dict) or values[0].get("key") != key
        or values[0].get("label") != APP_CONFIG_LABEL
        or not isinstance(values[0].get("value"), str)
    ):
        raise GatewayLifecycleError(f"Could not verify the App Configuration setting {key}.")
    return values[0]["value"]


def _validate_hosted_gateway_network(
    environment: Mapping[str, str],
    selection: Mapping[str, object],
    run_az: RunAz,
) -> None:
    """Keep Hosted callers off private or unverified Gateway frontends."""
    if resolve_mode(environment).value != "hosted" or not selection["aiGatewayEnabled"]:
        return
    if selection["aiGatewayMode"] == "new":
        isolated = _boolean(
            _configured({}, environment, parameter="networkIsolation",
                        setting="NETWORK_ISOLATION", default=False),
            "NETWORK_ISOLATION",
        )
        if isolated:
            raise GatewayLifecycleError(
                "Hosted private AI Gateway access requires a verified public frontend; Hosted-to-Gateway "
                "reachability is blocked until Microsoft documents the path and an authorized inference smoke test succeeds."
            )
        return
    gateway_id = str(selection["existingAiGatewayResourceId"])
    output = run_az([
        "resource", "show", "--ids", gateway_id,
        "--query", "{id:id,type:type,publicNetworkAccess:properties.publicNetworkAccess}",
        "--output", "json",
    ], required=False, allow_failure=True)
    gateway = _json(output, "existing AI Gateway network status") if output else None
    if (
        not isinstance(gateway, dict)
        or str(gateway.get("id", "")).casefold() != gateway_id.casefold()
        or str(gateway.get("type", "")).casefold() != GATEWAY_TYPE
        or gateway.get("publicNetworkAccess") != "Enabled"
    ):
        raise GatewayLifecycleError(
            "Hosted orchestration requires a verified public AI Gateway; private or unknown "
            "publicNetworkAccess is blocked before route changes."
        )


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


def _reconcile_published_hosted_access(
    environment: Mapping[str, str],
    selection: Mapping[str, object],
    run_az: RunAz,
) -> None:
    """Reconcile existing Hosted publication grants before exposing a route."""
    if not selection["aiGatewayEnabled"]:
        return
    try:
        application = resolve_application(environment)
    except ValueError as error:
        raise GatewayLifecycleError(str(error)) from error
    if application.host is not OrchestrationHost.HOSTED:
        return

    base_name = (environment.get("HOSTED_AGENT_NAME") or HOSTED_AGENT_NAME_DEFAULT).strip()
    publications = []
    for mode in application.publications:
        if mode == "conversational":
            endpoint_key = "HOSTED_AGENT_BASE_URL"
            name = base_name
        else:
            endpoint_key = "HOSTED_WORKFLOW_BASE_URL"
            name = (environment.get("HOSTED_WORKFLOW_NAME") or f"{base_name}-workflow").strip()
        if (environment.get(endpoint_key) or "").strip():
            publications.append(name)

    def run(arguments: list[str]) -> object:
        if run_az is _run_az:
            return hosted_access.run_az(arguments)
        output = run_az(arguments)
        return _json(output, "Hosted publication access metadata") if isinstance(output, str) else output

    for name in publications:
        try:
            plan = hosted_access.discover(environment, name=name, run=run)
            hosted_access.apply(plan, run=run)
        except hosted_access.AccessError as error:
            raise GatewayLifecycleError(
                f"Hosted publication {name} access reconciliation failed: {error}"
            ) from error


def _restart_and_wait(
    environment: Mapping[str, str],
    app: str,
    run_az: RunAz,
    *,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
    timeout_seconds: float,
) -> None:
    started = clock()
    deadline = started + timeout_seconds

    def run_with_budget(arguments: list[str], **kwargs: Any) -> str:
        remaining = deadline - clock()
        if remaining <= 0:
            raise GatewayLifecycleError(
                f"Timed out confirming fresh {app} replicas after restoring direct routing; "
                "no Gateway resource was removed."
            )
        requested_timeout = float(kwargs.pop("timeout", remaining))
        return run_az(arguments, timeout=min(requested_timeout, remaining), **kwargs)

    group = resource_group_for(environment, "application")
    scope = ["--name", app, "--resource-group", group, "--subscription", _subscription(environment)]
    revisions = _json(
        run_with_budget(["containerapp", "revision", "list", *scope, "--output", "json"]),
        "Container App revisions",
    )
    active = [
        str(item["name"]) for item in revisions if isinstance(item, dict)
        and (item.get("properties") or {}).get("active") and isinstance(item.get("name"), str)
    ] if isinstance(revisions, list) else []
    if not active:
        raise GatewayLifecycleError(f"Cannot confirm direct routing for {app}: no active revision was found.")
    for revision in active:
        run_with_budget(
            ["containerapp", "revision", "restart", *scope, "--revision", revision],
            required=False,
        )
    pending = set(active)
    while pending:
        for revision in sorted(pending):
            replicas = _json(
                run_with_budget(
                    ["containerapp", "replica", "list", *scope, "--revision", revision, "--output", "json"],
                ),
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
        sleep(min(15, deadline - clock()))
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


def _hosted_publication_names(environment: Mapping[str, str]) -> list[str]:
    application = resolve_application(environment)
    base_name = (environment.get("HOSTED_AGENT_NAME") or HOSTED_AGENT_NAME_DEFAULT).strip()
    names = []
    for mode in application.publications:
        if mode == "conversational":
            names.append(base_name)
        else:
            names.append((environment.get("HOSTED_WORKFLOW_NAME") or f"{base_name}-workflow").strip())
    return names


def _hosted_project_endpoint(environment: Mapping[str, str]) -> str:
    for key in ("AZURE_AI_PROJECT_ENDPOINT", "FOUNDRY_PROJECT_ENDPOINT", "AI_FOUNDRY_PROJECT_ENDPOINT"):
        value = (environment.get(key) or "").strip().rstrip("/")
        if value:
            return value
    raise GatewayLifecycleError("Hosted session drain requires the configured Foundry project endpoint.")


def _hosted_sessions(
    environment: Mapping[str, str],
    agent_name: str,
    run_az: RunAz,
) -> list[dict[str, object]]:
    base = (
        f"{_hosted_project_endpoint(environment)}/agents/{quote(agent_name, safe='')}"
        "/endpoint/sessions"
    )
    sessions: list[dict[str, object]] = []
    cursor = ""
    seen_cursors: set[str] = set()
    while True:
        query = "api-version=v1&limit=100"
        if cursor:
            query += "&after=" + quote(cursor, safe="")
        output = run_az([
            "rest", "--method", "get", "--url", f"{base}?{query}",
            "--resource", hosted_access.FOUNDRY_TOKEN_AUDIENCE,
        ], required=False, allow_failure=True)
        payload = _json(output, f"Hosted sessions for {agent_name}") if output else None
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list) or type(payload.get("has_more")) is not bool:
            raise GatewayLifecycleError(f"Hosted session listing for {agent_name} is incomplete; Gateway cleanup is blocked.")
        for item in payload["data"]:
            if not isinstance(item, dict):
                raise GatewayLifecycleError(f"Hosted session listing for {agent_name} contains an invalid item.")
            session_id = item.get("id") or item.get("agent_session_id")
            status = str(item.get("status") or "").casefold()
            if not isinstance(session_id, str) or not session_id or status not in _HOSTED_SESSION_STATUSES:
                raise GatewayLifecycleError(f"Hosted session metadata for {agent_name} is incomplete; Gateway cleanup is blocked.")
            sessions.append({"id": session_id, "status": status})
        if not payload["has_more"]:
            return sessions
        next_cursor = payload.get("last_id")
        if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
            raise GatewayLifecycleError(f"Hosted session pagination for {agent_name} is incomplete; Gateway cleanup is blocked.")
        seen_cursors.add(next_cursor)
        cursor = next_cursor


def _drain_hosted_publications(
    environment: Mapping[str, str],
    agent_names: list[str],
    run_az: RunAz,
    *,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
    timeout_seconds: float,
) -> None:
    """Stop and verify all visible sessions before owned Gateway cleanup."""
    endpoint = _hosted_project_endpoint(environment)
    deadline = clock() + timeout_seconds

    def run_with_budget(arguments: list[str], **kwargs: Any) -> str:
        remaining = deadline - clock()
        if remaining <= 0:
            raise GatewayLifecycleError(
                "Could not verify stopped Hosted session before the drain deadline; "
                "AI Gateway cleanup is blocked."
            )
        requested_timeout = float(kwargs.pop("timeout", remaining))
        return run_az(arguments, timeout=min(requested_timeout, remaining), **kwargs)

    for agent_name in agent_names:
        base = f"{endpoint}/agents/{quote(agent_name, safe='')}/endpoint/sessions"
        for _ in range(3):
            sessions = _hosted_sessions(environment, agent_name, run_with_budget)
            active = [item for item in sessions if item["status"] not in _HOSTED_STOPPED_STATUSES]
            for item in active:
                session_id = str(item["id"])
                session_path = f"{base}/{quote(session_id, safe='')}"
                run_with_budget(
                    [
                        "rest", "--method", "post", "--url", f"{session_path}:stop?api-version=v1",
                        "--resource", hosted_access.FOUNDRY_TOKEN_AUDIENCE,
                    ],
                    required=False,
                    allow_failure=True,
                )
                while True:
                    output = run_with_budget(
                        [
                            "rest", "--method", "get", "--url", f"{session_path}?api-version=v1",
                            "--resource", hosted_access.FOUNDRY_TOKEN_AUDIENCE,
                        ],
                        required=False,
                        allow_failure=True,
                    )
                    session = _json(output, f"Hosted session {agent_name}") if output else None
                    status = str(session.get("status") or "").casefold() if isinstance(session, dict) else ""
                    if status in _HOSTED_STOPPED_STATUSES:
                        break
                    if status not in _HOSTED_SESSION_STATUSES or clock() >= deadline:
                        raise GatewayLifecycleError(
                            f"Could not verify stopped Hosted session for {agent_name}; Gateway cleanup is blocked."
                        )
                    sleep(min(5, deadline - clock()))
            remaining = _hosted_sessions(environment, agent_name, run_with_budget)
            if all(item["status"] in _HOSTED_STOPPED_STATUSES for item in remaining):
                break
            if clock() >= deadline:
                raise GatewayLifecycleError(
                    f"Hosted sessions remain visible for {agent_name}; Gateway cleanup is blocked."
                )
        else:
            raise GatewayLifecycleError(
                f"Hosted sessions kept appearing for {agent_name}; Gateway cleanup is blocked."
            )


def _read_drain_state(run_az: RunAz, endpoint: str) -> dict[str, object] | None:
    value = _published(run_az, endpoint, HOSTED_DRAIN_STATE)
    if value is None:
        return None
    try:
        state = json.loads(value)
    except ValueError:
        raise GatewayLifecycleError("AI Gateway drain state is invalid; cleanup is blocked.") from None
    if (
        not isinstance(state, dict)
        or state.get("version") != 1
        or state.get("host") not in {"hosted", "container_apps"}
        or not isinstance(state.get("publications"), list)
        or any(not isinstance(name, str) or not name for name in state["publications"])
        or ("confirmationResetRequired" in state and type(state["confirmationResetRequired"]) is not bool)
    ):
        raise GatewayLifecycleError("AI Gateway drain state is incomplete; cleanup is blocked.")
    return state


def _write_drain_state(run_az: RunAz, endpoint: str, state: Mapping[str, object]) -> None:
    run_az([
        "appconfig", "kv", "set", "--endpoint", endpoint, "--key", HOSTED_DRAIN_STATE,
        "--value", json.dumps(state, separators=(",", ":")), "--label", APP_CONFIG_LABEL,
        "--content-type", "application/json", "--auth-mode", "login", "--yes", "--output", "none",
    ], required=False)


def _clear_drain_state(run_az: RunAz, endpoint: str) -> None:
    if _published(run_az, endpoint, HOSTED_DRAIN_STATE) is None:
        return
    run_az([
        "appconfig", "kv", "delete", "--endpoint", endpoint, "--key", HOSTED_DRAIN_STATE,
        "--label", APP_CONFIG_LABEL, "--auth-mode", "login", "--yes", "--output", "none",
    ], required=False)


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
    _validate_hosted_gateway_network(environment, selection, run_az)
    retained_subnet = (environment.get(MANAGED_BACKEND_SUBNET_SETTING) or "").strip()
    if retained_subnet:
        validate_backend_subnet(environment, retained_subnet, run_az)
    if selection["aiGatewayEnabled"] and selection["aiGatewayBackendSubnetId"]:
        validate_backend_subnet(environment, str(selection["aiGatewayBackendSubnetId"]), run_az)

    endpoint = (environment.get("APP_CONFIG_ENDPOINT") or "").strip()
    if not endpoint:
        LOGGER.info("No App Configuration store is provisioned yet; no Gateway route is published.")
        return False
    pending_drain = _read_drain_state(run_az, endpoint)
    resuming_drain = pending_drain is not None
    published_enabled = (_published(run_az, endpoint, "AI_GATEWAY_ENABLED") or "").strip().lower()
    if published_enabled != "true" and pending_drain is None:
        return False
    published_endpoint = _published(run_az, endpoint, "AI_GATEWAY_ENDPOINT")
    if pending_drain is None and _route_survives(environment, selection, published_endpoint or "", run_az):
        LOGGER.info("The published AI Gateway route is retained by this provision.")
        return False

    if pending_drain is None:
        try:
            previous = dict(environment)
            for key in ("ORCHESTRATION_HOST", "APPLICATION_MODE"):
                value = _published(run_az, endpoint, key)
                if value:
                    previous[key] = value
            host = resolve_application(previous).host.value
            publications = _hosted_publication_names(previous) if host == "hosted" else []
        except ValueError as error:
            raise GatewayLifecycleError(str(error)) from error
        pending_drain = {
            "version": 1, "host": host, "publications": publications,
            "gatewayEndpoint": published_endpoint,
            "confirmationResetRequired": (
                (environment.get(DIRECT_ROUTE_CONFIRMED) or "").strip().lower() == "true"
            ),
        }
        _write_drain_state(run_az, endpoint, pending_drain)
        if _read_drain_state(run_az, endpoint) != pending_drain:
            raise GatewayLifecycleError("Could not verify the saved AI Gateway drain state; cleanup is blocked.")
        LOGGER.info("Restoring direct model routing before the published AI Gateway can be removed.")
    if published_enabled != "false" or published_endpoint != "":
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
        if (
            _published(run_az, endpoint, "AI_GATEWAY_ENABLED") != "false"
            or _published(run_az, endpoint, "AI_GATEWAY_ENDPOINT") != ""
        ):
            raise GatewayLifecycleError("Could not verify the published direct route; Gateway cleanup is blocked.")
    if pending_drain["host"] == "hosted":
        if not pending_drain["publications"]:
            raise GatewayLifecycleError(
                "No Hosted publication was recorded for the Gateway drain; cleanup is blocked."
            )
        if resuming_drain and pending_drain.get("confirmationResetRequired", True):
            if (environment.get(DIRECT_ROUTE_CONFIRMED) or "").strip().lower() == "true":
                raise GatewayLifecycleError(
                    f"A previous {DIRECT_ROUTE_CONFIRMED}=true cannot authorize this transition. "
                    f"Set {DIRECT_ROUTE_CONFIRMED}=false and retry before confirming again."
                )
            pending_drain["confirmationResetRequired"] = False
            _write_drain_state(run_az, endpoint, pending_drain)
            if _read_drain_state(run_az, endpoint) != pending_drain:
                raise GatewayLifecycleError("Could not verify the saved AI Gateway drain state; cleanup is blocked.")
        confirmed = resuming_drain and (environment.get(DIRECT_ROUTE_CONFIRMED) or "").strip().lower() == "true"
        for app in _caller_apps(environment):
            _restart_and_wait(environment, app, run_az, sleep=sleep, clock=clock, timeout_seconds=timeout_seconds)
        try:
            _drain_hosted_publications(
                environment, list(pending_drain["publications"]), run_az,
                sleep=sleep, clock=clock, timeout_seconds=timeout_seconds,
            )
        except GatewayLifecycleError:
            if not confirmed:
                raise
            LOGGER.warning(
                "%s=true: operator confirmed Hosted publications no longer use the previous Gateway route.",
                DIRECT_ROUTE_CONFIRMED,
            )
            return True
        if not confirmed:
            raise GatewayLifecycleError(
                "Hosted sessions were stopped, but new sessions can start before Gateway cleanup. "
                f"Independently verify every publication no longer routes to the Gateway, set "
                f"{DIRECT_ROUTE_CONFIRMED}=true, and retry."
            )
        LOGGER.warning(
            "%s=true: operator confirmed Hosted publications no longer use the previous Gateway route.",
            DIRECT_ROUTE_CONFIRMED,
        )
        return True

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

def _stack_in_group(
    environment: Mapping[str, str], run_az: RunAz, group: str,
) -> dict | None:
    stacks = _json(
        run_az(
            [
                "stack", "group", "list", "--resource-group", group,
                "--subscription", _subscription(environment), "--output", "json",
            ],
        ),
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
                "--resource-group", group,
                "--subscription", _subscription(environment), "--output", "json",
            ],
        ),
        "deployment stack",
    )
    if not isinstance(stack, dict):
        raise GatewayLifecycleError("Deployment stack metadata must be an object.")
    return stack


def _stack(environment: Mapping[str, str], run_az: RunAz) -> tuple[dict, str] | None:
    """Find the current stack, or its pre-7.7.1 application-RG location."""
    foundry_group = resource_group_for(environment, "foundry")
    application_group = resource_group_for(environment, "application")
    current = _stack_in_group(environment, run_az, foundry_group)
    legacy = (
        _stack_in_group(environment, run_az, application_group)
        if application_group.casefold() != foundry_group.casefold() else None
    )
    if current is not None and legacy is not None:
        raise GatewayLifecycleError(
            "AI Gateway deployment stacks exist in both the Foundry and application resource groups; "
            "refusing ambiguous ownership."
        )
    if current is not None:
        return current, foundry_group
    if legacy is not None:
        return legacy, application_group
    return None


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
    clock: Callable[[], float] | None = None,
    wait_seconds: float = 900,
) -> None:
    """Connect the Gateway OpenTelemetry exporter to its own OTLP-enabled component."""
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    if wait_seconds <= 0:
        raise ValueError("Telemetry endpoint wait must be positive.")
    subscription = _subscription(environment)
    group = resource_group_for(environment, "foundry")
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
    deadline = clock() + wait_seconds
    while True:
        remaining = deadline - clock()
        if remaining <= 0:
            raise GatewayLifecycleError(
                f"{telemetry_component_name(name)} has no OTLP endpoints after {int(wait_seconds)} seconds. "
                "Azure creates them a few minutes after OTLP ingestion is enabled; run azd provision again."
            )
        endpoints = _json(
            run_az(["resource", "show", "--ids", component, "--api-version", "2020-02-02",
                    "--query", query, "--output", "json"], timeout=min(120, remaining)),
            "telemetry component",
        )
        if isinstance(endpoints, dict) and all(endpoints.get(key) for key in ("metrics", "logs", "traces", "rule")):
            break
        remaining = deadline - clock()
        if remaining <= 0:
            raise GatewayLifecycleError(
                f"{telemetry_component_name(name)} has no OTLP endpoints after {int(wait_seconds)} seconds. "
                "Azure creates them a few minutes after OTLP ingestion is enabled; run azd provision again."
            )
        sleep(min(_TELEMETRY_POLL_SECONDS, remaining))
    rule = str(endpoints["rule"])
    role_scope = [
        "role", "assignment", "list", "--assignee", principal, "--scope", rule,
        "--role", _MONITORING_METRICS_PUBLISHER, "--query", "length(@)", "--output", "json",
    ]
    assigned = _json(run_az(role_scope), "telemetry role assignment")
    if not assigned:
        # The rule sits in a managed resource group whose deny assignment blocks
        # template deployments, but not the role assignment API.
        run_az(["role", "assignment", "create", "--assignee-object-id", principal,
                "--assignee-principal-type", "ServicePrincipal", "--role", _MONITORING_METRICS_PUBLISHER,
                "--scope", rule, "--output", "none"], required=False)
        role_deadline = clock() + _TELEMETRY_ROLE_PROPAGATION_TIMEOUT_SECONDS
        while True:
            remaining = role_deadline - clock()
            if remaining <= 0:
                raise GatewayLifecycleError(
                    "AI Gateway telemetry role assignment was created but did not become visible; "
                    "the exporter was not configured."
                )
            assigned = _json(
                run_az(role_scope, timeout=min(120, remaining)),
                "telemetry role assignment",
            )
            if assigned:
                break
            sleep(min(_TELEMETRY_POLL_SECONDS, remaining))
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
        run_az(["rest", "--method", "put", "--url", url, "--body", f"@{payload}", "--output", "json"])
    observed = _json(
        run_az(["rest", "--method", "get", "--url", url, "--output", "json"]),
        "telemetry exporter",
    )
    observed_properties = observed.get("properties") if isinstance(observed, dict) else None
    if not isinstance(observed_properties, dict) or any(
        observed_properties.get(key) != value for key, value in body["properties"].items()
    ):
        raise GatewayLifecycleError("AI Gateway telemetry exporter did not match the requested configuration.")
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


def verify_stack_scope(
    environment: Mapping[str, str], stack: Mapping[str, object], *, resource_group: str | None = None,
) -> str | None:
    """Return the single Gateway managed by the stack; refuse any other managed resource."""
    group = resource_group or resource_group_for(environment, "foundry")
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
                "--resource-group", resource_group_for(environment, "foundry"),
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
                "--resource-group", resource_group_for(environment, "foundry"),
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


def _delete_stack(environment: Mapping[str, str], group: str, run_az: RunAz) -> None:
    run_az(
        [
            "stack", "group", "delete", "--name", stack_name(environment),
            "--resource-group", group,
            "--subscription", _subscription(environment),
            "--action-on-unmanage", "deleteResources", "--yes",
        ],
        required=False, timeout=1800,
    )


def _require_direct_route(environment: Mapping[str, str], run_az: RunAz) -> None:
    endpoint = (environment.get("APP_CONFIG_ENDPOINT") or "").strip()
    if not endpoint:
        raise GatewayLifecycleError("Cannot verify the direct route without APP_CONFIG_ENDPOINT; migration is blocked.")
    enabled = _published(run_az, endpoint, "AI_GATEWAY_ENABLED")
    gateway_endpoint = _published(run_az, endpoint, "AI_GATEWAY_ENDPOINT")
    if enabled != "false" or gateway_endpoint != "":
        raise GatewayLifecycleError(
            "The legacy AI Gateway route is still published or cannot be verified; "
            "restore and verify direct routing before migration."
        )
    drain = _read_drain_state(run_az, endpoint)
    if (
        drain is not None and drain.get("host") == "hosted"
        and (
            drain.get("confirmationResetRequired", True)
            or (environment.get(DIRECT_ROUTE_CONFIRMED) or "").strip().lower() != "true"
        )
    ):
        raise GatewayLifecycleError(
            f"Hosted Gateway migration requires {DIRECT_ROUTE_CONFIRMED}=true after the route transition."
        )


def _caller_principals(environment: Mapping[str, str]) -> list[str]:
    try:
        rows = json.loads(environment.get("CONTAINER_APPS") or "[]")
    except ValueError:
        raise GatewayLifecycleError("CONTAINER_APPS must be a JSON array.") from None
    principals: list[str] = []
    if not isinstance(rows, list):
        raise GatewayLifecycleError("CONTAINER_APPS must be a JSON array.")
    for row in rows:
        if isinstance(row, dict) and row.get("service_name") in _CALLER_SERVICES:
            principal = str((row.get("identity") or {}).get("principalId") or "")
            try:
                principals.append(str(UUID(principal)))
            except ValueError:
                raise GatewayLifecycleError("CONTAINER_APPS has a Gateway caller without a valid identity.") from None
    if not principals and resolve_application(environment).host is not OrchestrationHost.HOSTED:
        raise GatewayLifecycleError("A new AI Gateway requires the Orchestrator or MCP caller identity.")
    return sorted(set(principals))


def _finish_data_plane(
    environment: Mapping[str, str], selection: Mapping[str, object], run_az: RunAz,
) -> None:
    _reconcile_published_hosted_access(environment, selection, run_az)
    endpoint = (environment.get("APP_CONFIG_ENDPOINT") or "").strip()
    if endpoint:
        _clear_drain_state(run_az, endpoint)


def reconcile(
    environment: Mapping[str, str],
    source: Mapping[str, object],
    *,
    provider: str,
    run_az: RunAz,
    role_guids: Mapping[str, str],
    repo_root: Path,
    control_plane_only: bool = False,
) -> str:
    """Converge the Bicep Gateway-only stack; return applied, deleted or unchanged."""
    try:
        selection = resolve_inputs(
            source, environment, bundled=is_bundled_application(environment),
            validate_deployment_prerequisites=False,
        )
    except ValueError as error:
        raise GatewayLifecycleError(str(error)) from error
    managed_subnet_id = _managed_backend_subnet_id(environment, source, selection, run_az)
    if managed_subnet_id:
        selection["aiGatewayBackendSubnetId"] = managed_subnet_id

    if provider != "bicep":
        LOGGER.info("Terraform owns the AI Gateway through state; no stack reconciliation is needed.")
        if selection["aiGatewayEnabled"] and selection["aiGatewayMode"] == "new" and telemetry_workspace(environment):
            name = str(selection["aiGatewayName"])
            principal = _gateway_principal(environment, name, run_az)
            if principal is None:
                raise GatewayLifecycleError("The Terraform-managed AI Gateway has no system-assigned identity.")
            connect_telemetry(environment, name, principal, run_az)
        if not control_plane_only:
            _finish_data_plane(environment, selection, run_az)
        return "unchanged"
    foundry_group = resource_group_for(environment, "foundry")
    discovered = _stack(environment, run_az)
    existing: dict | None = None
    existing_group = foundry_group
    if discovered is not None:
        existing, existing_group = discovered
        verify_stack_scope(environment, existing, resource_group=existing_group)

    migrating_legacy_stack = (
        existing is not None and existing_group.casefold() != foundry_group.casefold()
        and selection["aiGatewayEnabled"] and selection["aiGatewayMode"] == "new"
    )
    if not (selection["aiGatewayEnabled"] and selection["aiGatewayMode"] == "new"):
        if existing is None:
            LOGGER.info("No Agent LZ Gateway stack exists; nothing is removed.")
            if not control_plane_only:
                _finish_data_plane(environment, selection, run_az)
            return "unchanged"
        if control_plane_only:
            LOGGER.warning("Gateway stack removal is deferred until the private network prerequisite is satisfied.")
            return "unchanged"
        _delete_stack(environment, existing_group, run_az)
        LOGGER.info("Deleted the Gateway-only stack. Gateway role assignments were not deleted.")
        if not control_plane_only:
            _finish_data_plane(environment, selection, run_az)
        return "deleted"

    if migrating_legacy_stack and control_plane_only:
        LOGGER.warning("Gateway stack migration is deferred until the direct route can be verified.")
        return "unchanged"

    try:
        selection = resolve_inputs(source, environment, bundled=is_bundled_application(environment))
        models = gateway_models(source)
    except ValueError as error:
        raise GatewayLifecycleError(str(error)) from error
    if managed_subnet_id:
        selection["aiGatewayBackendSubnetId"] = managed_subnet_id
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
    caller_principals = _caller_principals(environment)
    foundry_role = role_guids["AzureAIUser"]
    models_role = role_guids["AiGatewayModelsUser"]
    if migrating_legacy_stack:
        _require_direct_route(environment, run_az)
        _delete_stack(environment, existing_group, run_az)
        existing = None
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
            "callerPrincipalIds": caller_principals,
            "foundryUserRoleGuid": foundry_role,
            "modelsUserRoleGuid": models_role,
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
    discovered = _stack(environment, run_az)
    applied, applied_group = discovered if discovered is not None else (None, foundry_group)
    if (
        applied is None
        or verify_stack_scope(environment, applied, resource_group=applied_group)
        != _gateway_id(environment, name).casefold()
    ):
        raise GatewayLifecycleError("The Gateway-only stack does not manage exactly the selected Gateway.")
    if stack_parameters["telemetryWorkspaceId"]:
        connect_telemetry(environment, name, principal, run_az)
    LOGGER.info("Applied the Gateway-only stack %s.", stack_name(environment))
    if not control_plane_only:
        _finish_data_plane(environment, selection, run_az)
    return "applied"


def _declared_source(root: Path, environment: Mapping[str, str]) -> dict[str, object]:
    from config.deployment.appconfig_intent import resolve_declared_parameters

    return resolve_declared_parameters(root / "main.parameters.json", environment)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "reconcile"))
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--control-plane-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        root = find_repo_root(args.repo_root)
        environment = dict(os.environ)
        if args.command == "prepare":
            if args.control_plane_only:
                raise GatewayLifecycleError("--control-plane-only applies only to reconcile.")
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
                control_plane_only=args.control_plane_only,
            )
    except (GatewayLifecycleError, OSError, ValueError, KeyError, RuntimeError) as error:
        LOGGER.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    raise SystemExit(main())
