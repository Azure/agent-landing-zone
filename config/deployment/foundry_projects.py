"""Guard the mandatory preflight for additional Foundry projects."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess

from config import find_repo_root
from config.deployment.app_settings import substitute_values
from config.deployment import capability_hosts
from config.deployment.provider import resolve_provider

LOGGER = logging.getLogger(__name__)
PROJECT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,63}")


def require_preflight(projects: object, skip: str, *, preflight_available: bool) -> None:
    if not isinstance(projects, list):
        raise ValueError("additionalAiFoundryProjects must be an array.")
    if not projects:
        return
    if skip.lower() in {"1", "true", "t"}:
        raise ValueError(
            "PREFLIGHT_SKIP cannot be used with additionalAiFoundryProjects. "
            "Remove the bypass and run the Foundry project preflight."
        )
    if not preflight_available:
        raise ValueError(
            "Additional Foundry projects require PowerShell 7 and the repository "
            "infrastructure preflight script. Install or restore them before provisioning."
        )


def check_project_inventory(
    projects: list[dict], primary: str, account_id: str, entries: list[dict] | None,
) -> None:
    requested: set[str] = set()
    for project in projects:
        if not isinstance(project, dict) or set(project) - {"name", "displayName", "description"}:
            raise ValueError("Additional Foundry projects must contain only name, displayName and description.")
        name = project.get("name")
        if not isinstance(name, str) or not PROJECT_NAME.fullmatch(name):
            raise ValueError("Additional Foundry project names must be 2-64 valid ASCII characters.")
        if any(key in project and not isinstance(project[key], str) for key in ("displayName", "description")):
            raise ValueError("Additional Foundry project displayName and description must be strings.")
        key = name.casefold()
        if key == primary.casefold():
            raise ValueError("An additional Foundry project cannot match the primary project.")
        if key in requested:
            raise ValueError("Additional Foundry project names must be unique ignoring case.")
        requested.add(key)

    if entries is None:
        return
    seen: set[str] = set()
    account_name = account_id.rsplit("/", 1)[-1]
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Foundry project inventory contains an invalid entry.")
        name = entry.get("name")
        if isinstance(name, str) and "/" in name:
            prefix, separator, leaf = name.partition("/")
            name = leaf if separator and prefix.casefold() == account_name.casefold() else ""
        identity = entry.get("id")
        properties = entry.get("properties")
        if (
            not isinstance(name, str) or not PROJECT_NAME.fullmatch(name)
            or not isinstance(identity, str)
            or identity.casefold() != f"{account_id}/projects/{name}".casefold()
            or not isinstance(properties, dict) or properties.get("provisioningState") != "Succeeded"
            or name.casefold() in seen
        ):
            raise ValueError("Foundry project inventory is incomplete or ambiguous. Verify the account and retry.")
        key = name.casefold()
        seen.add(key)
        tags = entry.get("tags")
        if key in requested and (
            not isinstance(tags, dict) or tags.get("agent-lz-managed") != "additional-foundry-project"
        ):
            raise ValueError(f"Existing Foundry project '{name}' does not have the accelerator ownership marker.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--provider", choices=("bicep", "terraform"))
    parser.add_argument("--guard-only", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        document = json.loads(args.input.read_text(encoding="utf-8-sig"))
        parameters = document["parameters"]
        projects = parameters.get("additionalAiFoundryProjects", {"value": []})["value"]
        script = find_repo_root() / "scripts" / "infra" / "Invoke-PreflightChecks.ps1"
        require_preflight(
            projects, os.environ.get("PREFLIGHT_SKIP", ""),
            preflight_available=bool(shutil.which("pwsh")) and script.is_file(),
        )
        if projects and not args.guard_only:
            provider = args.provider or resolve_provider(find_repo_root())["provider"]
            source = {key: entry["value"] for key, entry in parameters.items()}
            if provider == "bicep":
                source = substitute_values(source, os.environ)
            projects = source["additionalAiFoundryProjects"]
            check_project_inventory(projects, "", "", None)
            if not all(capability_hosts._boolean(source, key, True) for key in ("deployAiFoundry", "deployAfProject")):
                raise ValueError("Additional Foundry projects require the account and primary project to be enabled.")
            capability_hosts.preflight(
                source, os.environ, provider,
                project_inventory_verifier=lambda primary, account, entries: check_project_inventory(
                    projects, primary, account, entries,
                ),
            )
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        LOGGER.error("Foundry project preflight guard failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
