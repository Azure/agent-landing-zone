"""Validate creation-only Foundry capability-host names before provisioning."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import re
import subprocess
from typing import Callable, Mapping
from urllib.parse import urlsplit
from uuid import UUID

from config import find_repo_root
from config.deployment.app_settings import substitute_values
from config.deployment.foundation_names import resolve_parent_names
from config.deployment.provider import resolve_provider
from config.deployment.resource_groups import resource_group_for
from util.azure_cli import resolve_az_command

LOGGER = logging.getLogger(__name__)
ACCOUNT_INPUT = "aiFoundryAccountCapabilityHostName"
PROJECT_INPUT = "aiFoundryProjectCapabilityHostName"
INPUTS = (ACCOUNT_INPUT, PROJECT_INPUT)
FLAGS = ("deployAiFoundry", "deployAfProject", "deployAAfAgentSvc",
         "networkIsolation", "deployAiFoundrySubnet")
HOST_API = "2025-07-01-preview"
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,254}")
Runner = Callable[[list[str]], object]


def _boolean(source: Mapping[str, object], key: str, default: bool) -> bool:
    value = source.get(key, default)
    if type(value) is bool:
        return value
    if key == "networkIsolation" and value == "":
        return False
    if isinstance(value, str) and value.lower() in {"true", "false"}:
        return value.lower() == "true"
    raise ValueError(f"{key} must be true or false to verify a capability-host override.")


def resolve_inputs(
    source: Mapping[str, object], environment: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Validate plain native values, or resolve raw composition inputs once."""
    values = {key: source[key] for key in (*INPUTS, *FLAGS) if key in source}
    if environment is not None:
        values = substitute_values(values, environment)
    result = {}
    for key in INPUTS:
        value = values.get(key)
        if value is None:
            value = ""
        if not isinstance(value, str) or (value and not NAME.fullmatch(value)):
            raise ValueError(
                f"{key} must contain 1-255 ASCII letters, digits, hyphens or underscores, "
                "starting with a letter or digit. Do not trim or repair the value."
            )
        result[key] = value
    if not any(result.values()):
        return result
    enabled = all(_boolean(values, key, True) for key in FLAGS[:3])
    for key, value in result.items():
        if value and not enabled:
            raise ValueError(
                f"{key} requires deployAiFoundry, deployAfProject and deployAAfAgentSvc. "
                "Remove the unused override or enable its capability."
            )
    injected = _boolean(values, "networkIsolation", False) and _boolean(values, "deployAiFoundrySubnet", True)
    if result[ACCOUNT_INPUT] and injected:
        raise ValueError(
            f"{ACCOUNT_INPUT} cannot be set with agent-subnet injection. The account "
            "host is service-managed. Remove this override. A project override is supported."
        )
    return result


def run_json(command: list[str]) -> object:
    # Composition imports this module. Load the Azure boundary only for preflight
    # to avoid importing metadata's composition consumers while they initialize.
    from config.deployment.metadata import run_json as read_json

    return read_json(command)


def _az(*arguments: str) -> list[str]:
    return [resolve_az_command(), *arguments, "--output", "json", "--only-show-errors"]


def read_collection(
    collection: str, endpoint: str, *, runner: Runner | None = None,
    api_version: str = HOST_API,
) -> list[dict]:
    """Read every page and reject continuation outside the verified ARM scope."""
    runner = runner or run_json
    url = endpoint.rstrip("/") + collection + f"?api-version={api_version}"
    origin = urlsplit(endpoint)
    visited = set()
    entries = []
    while url:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https" or parsed.netloc.casefold() != origin.netloc.casefold()
            or parsed.path.casefold() != collection.casefold()
            or parsed.fragment or url in visited or len(visited) >= 100
        ):
            raise ValueError("Capability-host inventory pagination is unverified. Retry with verified ARM results.")
        visited.add(url)
        page = runner(_az("rest", "--method", "get", "--url", url))
        if not isinstance(page, dict) or not isinstance(page.get("value"), list):
            raise ValueError("Capability-host inventory is unverified: incomplete collection response.")
        if any(not isinstance(entry, dict) for entry in page["value"]):
            raise ValueError("Capability-host inventory is unverified: malformed collection entry.")
        entries.extend(page["value"])
        url = page.get("nextLink")
        if url is not None and (not isinstance(url, str) or not url):
            raise ValueError("Capability-host inventory pagination is unverified.")
    return entries


def check_inventory(parent: str, requested: str, entries: list[dict], input_name: str) -> None:
    if len(entries) > 1:
        raise ValueError(f"{input_name}: inventory is unverified: more than one host exists.")
    for entry in entries:
        name = entry.get("name")
        properties = entry.get("properties")
        if (
            not isinstance(name, str) or not name or "/" in name
            or not isinstance(entry.get("id"), str)
            or entry["id"].casefold() != f"{parent}/capabilityHosts/{name}".casefold()
            or not isinstance(properties, dict) or properties.get("provisioningState") != "Succeeded"
        ):
            raise ValueError(f"{input_name}: inventory is unverified or provisioning is in progress.")
        if name != requested:
            raise ValueError(
                f"{input_name} cannot rename an existing host. Restore its last successful name "
                "and parent inputs. Do not delete the host to make this deployment succeed."
            )


def _parent(entries: list[dict], identity: str, collection: str) -> dict | None:
    matches = []
    for entry in entries:
        resource_id, name = entry.get("id"), entry.get("name")
        if isinstance(name, str) and collection.endswith("/projects"):
            # ARM project lists can qualify the name with its owning account.
            prefix, separator, leaf = name.partition("/")
            if separator and prefix.casefold() == collection.rsplit("/", 2)[-2].casefold():
                name = leaf
        if (
            not isinstance(resource_id, str) or not isinstance(name, str) or not name or "/" in name
            or resource_id.casefold() != f"{collection}/{name}".casefold()
        ):
            raise ValueError("Foundry parent inventory is unverified.")
        if resource_id.casefold() == identity.casefold():
            matches.append(entry)
    if len(matches) > 1:
        raise ValueError("Foundry parent inventory is unverified: duplicate parent.")
    if not matches:
        return None
    properties = matches[0].get("properties")
    if not isinstance(properties, dict) or properties.get("provisioningState") != "Succeeded":
        raise ValueError("Foundry parent inventory is unverified or provisioning is in progress.")
    return matches[0]


def preflight(
    source: Mapping[str, object], environment: Mapping[str, str], provider: str,
    *, runner: Runner | None = None,
    project_inventory_verifier: Callable[[str, str, list[dict] | None], None] | None = None,
) -> None:
    names = resolve_inputs(source)
    if not any(names.values()) and project_inventory_verifier is None:
        return
    selection = resolve_provider(find_repo_root())
    if selection["provider"] != provider:
        raise ValueError("Capability-host provider conflicts with the selected azure.yaml entrypoint.")
    runner = runner or run_json
    subscription = str(UUID(environment.get("AZURE_SUBSCRIPTION_ID", "")))
    tenant_values = [
        value for value in (environment.get("AZURE_TENANT_ID"), environment.get("TENANT_ID"), source.get("tenantId"))
        if value is not None and value != ""
    ]
    if any(not isinstance(value, str) for value in tenant_values):
        raise ValueError("Capability-host tenant must be a UUID from the selected environment.")
    tenants = {str(UUID(value)) for value in tenant_values}
    if len(tenants) > 1:
        raise ValueError("Capability-host tenant conflicts with the selected environment.")
    environment_name = environment.get("AZURE_ENV_NAME", "")
    if not environment_name or source.get("environmentName", environment_name) != environment_name:
        raise ValueError("Capability-host verification requires the selected environment's native inputs.")
    selected_subscription = source.get("subscriptionId", subscription)
    if not isinstance(selected_subscription, str) or selected_subscription.casefold() != subscription.casefold():
        raise ValueError("Capability-host subscription conflicts with the selected environment.")
    group = resource_group_for(environment, "foundry")
    selected_group = source.get("resourceGroupName", group)
    if not isinstance(selected_group, str) or selected_group.casefold() != group.casefold():
        raise ValueError("Capability-host resource group conflicts with the selected destination.")
    account = runner(_az("account", "show", "--subscription", subscription))
    if (
        not isinstance(account, dict)
        or str(account.get("id", "")).casefold() != subscription.casefold()
        or not isinstance(account.get("tenantId"), str)
    ):
        raise ValueError("Capability-host Azure subscription or tenant could not be verified.")
    tenant = str(UUID(account["tenantId"]))
    if tenants and tenant not in tenants:
        raise ValueError("Capability-host Azure tenant conflicts with the selected environment.")
    endpoint = runner(_az("cloud", "show", "--query", "endpoints.resourceManager"))
    if not isinstance(endpoint, str) or endpoint not in {
        "https://management.azure.com/", "https://management.usgovcloudapi.net/",
        "https://management.chinacloudapi.cn/",
    }:
        raise ValueError("Capability-host verification requires a supported, verified ARM endpoint.")
    group_exists = runner(_az("group", "exists", "--subscription", subscription, "--name", group))
    if type(group_exists) is not bool:
        raise ValueError("Capability-host resource-group existence is unverified.")
    group_id = f"/subscriptions/{subscription}/resourceGroups/{group}"
    group_info = None
    if group_exists:
        group_info = runner(_az("group", "show", "--subscription", subscription, "--name", group))
        properties = group_info.get("properties") if isinstance(group_info, dict) else None
        if (
            not isinstance(group_info, dict)
            or str(group_info.get("id", "")).casefold() != group_id.casefold()
            or not isinstance(properties, dict) or properties.get("provisioningState") != "Succeeded"
        ):
            raise ValueError("Capability-host resource-group context is unverified.")
    location = source.get("location")
    if location is not None and not isinstance(location, str):
        raise ValueError("Capability-host location must be a native string.")
    if not location:
        if provider == "terraform" and _boolean(source, "createResourceGroup", False):
            raise ValueError("Capability-host native naming requires location for a provider-owned group.")
        location = group_info.get("location") if group_info else environment.get("AZURE_LOCATION")
    if not isinstance(location, str) or not location:
        raise ValueError("Capability-host verification requires an explicit location for a new group.")
    account_name, project_name = resolve_parent_names(
        source, provider, subscription_id=subscription,
        environment_name=environment_name, location=location,
        foundation_directory=Path(selection["entrypoint"]).parent,
    )
    collection = group_id + "/providers/Microsoft.CognitiveServices/accounts"
    account_id = collection + "/" + account_name
    project_id = account_id + "/projects/" + project_name
    if project_inventory_verifier is not None:
        project_inventory_verifier(project_name, account_id, None)
    for key, expected in (
        ("AI_FOUNDRY_ACCOUNT_RESOURCE_ID", account_id),
        ("AZURE_AI_PROJECT_RESOURCE_ID", project_id),
        ("AI_FOUNDRY_PROJECT_RESOURCE_ID", project_id),
    ):
        if environment.get(key) and environment[key].casefold() != expected.casefold():
            raise ValueError("Saved Foundry parent conflicts with native naming. Restore the selected parent inputs.")
    if not group_exists:
        return
    account_parent = _parent(
        read_collection(collection, endpoint, runner=runner, api_version="2025-06-01"),
        account_id, collection,
    )
    if account_parent is None:
        return
    if names[ACCOUNT_INPUT]:
        check_inventory(account_id, names[ACCOUNT_INPUT], read_collection(
            account_id + "/capabilityHosts", endpoint, runner=runner,
        ), ACCOUNT_INPUT)
    if names[PROJECT_INPUT] or project_inventory_verifier is not None:
        projects = account_id + "/projects"
        entries = read_collection(projects, endpoint, runner=runner)
        if project_inventory_verifier is not None:
            project_inventory_verifier(project_name, account_id, entries)
        project = _parent(entries, project_id, projects)
        if names[PROJECT_INPUT] and project is not None:
            check_inventory(project_id, names[PROJECT_INPUT], read_collection(
                project_id + "/capabilityHosts", endpoint, runner=runner,
            ), PROJECT_INPUT)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--provider", choices=("bicep", "terraform"), required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        document = json.loads(args.input.read_text(encoding="utf-8-sig"))
        source = {key: entry["value"] for key, entry in document["parameters"].items()}
        if args.provider == "bicep":
            # Composition resolves the host inputs. Other Bicep parameters still
            # carry azd placeholders. Terraform's diagnostic is already native.
            source.update(substitute_values(
                {key: value for key, value in source.items() if key not in INPUTS},
                os.environ,
            ))
        preflight(source, os.environ, args.provider)
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        LOGGER.error("Capability-host creation-intent verification failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
