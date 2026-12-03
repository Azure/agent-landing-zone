"""Evaluate existing provider-native naming without deployment or state access."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Mapping

from config import find_repo_root
from util.azure_cli import resolve_az_command

NAMING_KEYS = (
    "resourceToken", "resourceNamingMode", "cafWorkloadName",
    "cafEnvironmentName", "cafRegionName", "cafInstance",
)
PARENT_KEYS = ("aiFoundryAccountName", "aiFoundryProjectName")


def resolve_parent_names(
    source: Mapping[str, object],
    provider: str,
    *,
    subscription_id: str,
    environment_name: str,
    location: str,
    foundation_directory: Path | None = None,
) -> tuple[str, str]:
    """Return exact names using the same functions/module as the selected root.

    Only naming values enter temporary files. Neither compiler command deploys,
    reads a backend, initializes providers or requires Azure authentication.
    """
    root = find_repo_root()
    foundation = foundation_directory or root / "infra" / provider
    options = {key: source[key] for key in (*NAMING_KEYS, *PARENT_KEYS) if key in source}
    if not environment_name or not location:
        raise ValueError("Parent-name evaluation requires the selected environment and location.")
    if any(value is not None and not isinstance(value, str) for value in options.values()):
        raise ValueError("Parent-name evaluation requires native string naming inputs.")
    # Bicep imports must be relative, including when Windows TEMP is on another drive.
    with tempfile.TemporaryDirectory(
        prefix="agentlz-foundry-names-", dir=foundation if provider == "bicep" else None,
    ) as directory:
        scratch = Path(directory)
        values_path = scratch / "values.json"
        result_path = scratch / "names.json"
        if provider == "bicep":
            module = foundation / "constants" / "naming.bicep"
            relative = os.path.relpath(module, scratch).replace("\\", "/").replace("'", "\\'")
            values_path.write_text(json.dumps({
                "subscriptionId": f"/subscriptions/{subscription_id}",
                "environmentName": environment_name, "location": location, "options": options,
            }), encoding="utf-8")
            parameters = scratch / "names.bicepparam"
            parameters.write_text(
                f"using none\nimport {{ foundryParentNames }} from '{relative}'\n"
                "var values = loadJsonContent('values.json')\n"
                "param names = foundryParentNames(values.subscriptionId, "
                "values.environmentName, values.location, values.options)\n",
                encoding="utf-8",
            )
            command = [
                resolve_az_command(), "bicep", "build-params", "--file", str(parameters),
                "--outfile", str(result_path), "--only-show-errors",
            ]
            stdin = None
        elif provider == "terraform":
            values_path.write_text(json.dumps({"context": {
                **{key: source[key] for key in NAMING_KEYS if key in source},
                "subscriptionId": subscription_id, "environmentName": environment_name,
                "location": location,
                "nameOverrides": {key: source[key] for key in PARENT_KEYS if key in source},
            }}), encoding="utf-8")
            command = [
                "terraform", f"-chdir={foundation / 'modules' / 'naming'}",
                "console", f"-state={scratch / 'unused.tfstate'}", f"-var-file={values_path}",
            ]
            stdin = "jsonencode(local.resource_names)\n"
        else:
            raise ValueError("Parent-name evaluation requires bicep or terraform.")
        completed = subprocess.run(
            command, input=stdin, capture_output=True, text=True, encoding="utf-8",
            timeout=120, check=False,
        )
        if completed.returncode:
            raise ValueError(
                f"{provider} native naming evaluation failed. Use the repository's pinned "
                "compiler and valid native naming inputs before provisioning."
            )
        if provider == "bicep":
            payload = json.loads(result_path.read_text(encoding="utf-8"))
            parameters = payload.get("parameters") if isinstance(payload, dict) else None
            entry = parameters.get("names") if isinstance(parameters, dict) else None
            names = entry.get("value") if isinstance(entry, dict) else None
        else:
            encoded = json.loads(completed.stdout)
            names = json.loads(encoded) if isinstance(encoded, str) else None
    if not isinstance(names, dict) or any(
        not isinstance(names.get(key), str)
        or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", names[key])
        for key in PARENT_KEYS
    ):
        raise ValueError("Native parent-name evaluation returned unresolved or invalid names.")
    return names[PARENT_KEYS[0]], names[PARENT_KEYS[1]]
