"""Execute provider validation in both lifecycle hook variants."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
START = "# BEGIN infrastructure provider validation"
END = "# END infrastructure provider validation"


@pytest.mark.parametrize("shell", ["pwsh", "bash"])
@pytest.mark.parametrize("provider", ["bicep", "terraform"])
@pytest.mark.parametrize("failure", [False, True])
def test_capability_host_guard_cannot_be_skipped(tmp_path, shell, provider, failure):
    extension = "ps1" if shell == "pwsh" else "sh"
    source = (ROOT / "scripts" / f"preProvision.{extension}").read_text(encoding="utf-8-sig")
    start = "# BEGIN Foundry capability-host creation intent"
    end = "# END Foundry capability-host creation intent"
    assert source.index(start) < source.index("AGENTLZ_REGIONAL_PREFLIGHT_SKIP")
    block = source.split(start, 1)[1].split(end, 1)[0]
    script = tmp_path / ("guard." + extension)
    if shell == "pwsh":
        prefix = (
            "$ErrorActionPreference='Stop'\n$parameterDestination='selected inputs.json'\n"
            f"$infrastructureProvider='{provider}'\n"
            "function Invoke-PythonModule { param($ModuleName,$Arguments)\n"
            "if ($ModuleName -ne 'config.deployment.capability_hosts' -or "
            "$Arguments[0] -ne '--input' -or $Arguments[1] -ne 'selected inputs.json' -or "
            "$Arguments[2] -ne '--provider' -or $Arguments[3] -ne $infrastructureProvider) { exit 9 }\n"
            "Write-Output 'CHECK'\n$global:LASTEXITCODE=[int]$env:GUARD_EXIT\n}\n"
        )
        suffix = "\nWrite-Output 'PROVISION'\n"
        command = [shutil.which(shell), "-NoProfile", "-File", str(script)]
    else:
        prefix = (
            'PROJECT_ROOT="$PWD"\nPARAMETER_DESTINATION="selected inputs.json"\n'
            f'INFRA_PROVIDER="{provider}"\nPYTHON_CMD=guard_python\n'
            'guard_python() {\n'
            '[ "$*" = "-m config.deployment.capability_hosts --input selected inputs.json --provider $INFRA_PROVIDER" ] || return 9\n'
            'echo CHECK\nreturn "$GUARD_EXIT"\n}\n'
        )
        suffix = "\necho PROVISION\n"
        command = [shutil.which(shell), str(script)]
    assert command[0]
    script.write_text(prefix + block + suffix, encoding="utf-8", newline="\n")
    result = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, timeout=30,
        env={**os.environ, "GUARD_EXIT": "24" if failure else "0",
             "PREFLIGHT_SKIP": "true", "AGENTLZ_REGIONAL_PREFLIGHT_SKIP": "true"},
    )
    assert "CHECK" in result.stdout, result.stdout + result.stderr
    assert ("PROVISION" in result.stdout) is not failure
    assert (result.returncode == 0) is not failure


@pytest.mark.parametrize("shell", ["pwsh", "bash"])
@pytest.mark.parametrize("provider", ["bicep", "terraform"])
@pytest.mark.parametrize("failure", [False, True])
def test_predeploy_presentation_reconciliation_uses_shared_publisher_and_stops(
    tmp_path, shell, provider, failure
):
    """Execute only the affected lifecycle block; no Azure or component deploy."""
    extension = "ps1" if shell == "pwsh" else "sh"
    source = (ROOT / "scripts" / f"preDeploy.{extension}").read_text(encoding="utf-8-sig")
    block = source.split("# BEGIN native application lifecycle", 1)[1].split(
        "# END native application lifecycle", 1
    )[0]
    if shell == "pwsh":
        prefix = (
            "$ErrorActionPreference='Stop'\n$nativeMode=$true\n$repoRoot=$PSScriptRoot\n"
            "function Get-AzdEnv { param($projectPath) return [pscustomobject]@{} }\n"
            "function Invoke-PythonModule { param($ModuleName, $Arguments)\n"
            "if ($ModuleName -eq 'config.deployment.native_deploy') {\n"
            "if ($Arguments -notcontains '--deploy') { exit 9 }; Write-Output 'PREPARE'; $global:LASTEXITCODE=0\n"
            "} elseif ($ModuleName -eq 'config.deployment.appconfig') {\n"
            "if ($Arguments -notcontains '--require-hosted-endpoint') { exit 9 }\n"
            "Write-Output 'RECONCILE'; $global:LASTEXITCODE=[int]$env:PUBLISH_EXIT\n"
            "} else { exit 9 }\n}\n"
        )
        suffix = "\nWrite-Output 'COMPONENTS'\n"
        command = [shutil.which(shell), "-NoProfile", "-File", str(tmp_path / "local.ps1")]
    else:
        prefix = (
            'native_mode=true\nrepo_root="$PWD"\nred() { echo "$*"; }\n'
            'python3() {\ncase "$*" in\n'
            '"-m config.deployment.native_deploy --deploy") echo PREPARE;;\n'
            '"-m config.deployment.appconfig --require-hosted-endpoint") echo RECONCILE; return "$PUBLISH_EXIT";;\n'
            '*) return 9;;\nesac\n}\n'
        )
        suffix = "\necho COMPONENTS\n"
        command = [shutil.which(shell), str(tmp_path / "local.sh")]
    assert command[0], f"{shell} is required"
    Path(command[-1]).write_text(prefix + block + suffix, encoding="utf-8", newline="\n")
    result = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, timeout=10,
        env={**os.environ, "INFRA_PROVIDER": provider, "PUBLISH_EXIT": "17" if failure else "0"},
    )
    assert "PREPARE" in result.stdout
    assert "RECONCILE" in result.stdout
    assert ("COMPONENTS" in result.stdout) is not failure
    assert (result.returncode == 0) is not failure


@pytest.mark.parametrize("shell", ["pwsh", "bash"])
@pytest.mark.parametrize("failure", [False, True])
def test_postgresql_protection_runs_before_private_deferral_and_publication(tmp_path, shell, failure):
    extension = "ps1" if shell == "pwsh" else "sh"
    source = (ROOT / "scripts" / f"postProvision.{extension}").read_text(encoding="utf-8-sig")
    start = "# BEGIN PostgreSQL protection"
    end = "# END PostgreSQL protection"
    assert source.index(start) < source.index("config.deployment.private_network")
    assert source.index(start) < source.index("config.deployment.outputs")
    assert "postgresql_bootstrap" not in source
    block = source.split(start, 1)[1].split(end, 1)[0]
    path = tmp_path / ("protect." + extension)
    if shell == "pwsh":
        prefix = (
            "$ErrorActionPreference='Stop'\nSet-StrictMode -Version Latest\n"
            "$env:AGENTLZ_REPO_ROOT=$PSScriptRoot\n$repoRoot=$PSScriptRoot\n"
            "function Invoke-PythonModule { param($ModuleName, $Arguments)\n"
            "if ($ModuleName -ne 'config.deployment.postgresql' -or $Arguments -notcontains 'protect') { exit 9 }\n"
            "Write-Output 'PROTECT'; $global:LASTEXITCODE=[int]$env:PROTECT_EXIT }\n"
            "function python {\n"
            "if ($args[0] -ne '-c' -or $args[1] -notmatch \"'protect'\" -or "
            "$args[1] -notmatch 'config.deployment.postgresql') { throw 'Wrong protection boundary' }\n"
            "Write-Output 'PROTECT'\n$global:LASTEXITCODE=[int]$env:PROTECT_EXIT\n}\n"
        )
        suffix = "\nWrite-Output 'PUBLISH'\n"
        command = [shutil.which(shell), "-NoProfile", "-File", str(path)]
    else:
        prefix = (
            'PROJECT_ROOT="$PWD"\npython3() {\n'
            '[ "$*" = "-m config.deployment.postgresql protect --azure-dir $PROJECT_ROOT/.azure" ] || return 9\n'
            'echo PROTECT\nreturn "$PROTECT_EXIT"\n}\n'
        )
        suffix = "\necho PUBLISH\n"
        command = [shutil.which(shell), str(path)]
    assert command[0]
    path.write_text(prefix + block + suffix, encoding="utf-8", newline="\n")
    result = subprocess.run(command, cwd=tmp_path, env={**os.environ, "PROTECT_EXIT": "17" if failure else "0"},
                            capture_output=True, text=True, timeout=30)
    assert "PROTECT" in result.stdout, result.stdout + result.stderr
    assert ("PUBLISH" in result.stdout) is not failure
    assert (result.returncode == 0) is not failure


@pytest.mark.parametrize("shell", ["pwsh", "bash"])
@pytest.mark.parametrize(
    ("configuration", "exit_code", "expected"),
    [
        ({"provider": "bicep"}, 0, "bicep"),
        ({"provider": "terraform"}, 0, "terraform"),
        ({"provider": "unsupported"}, 0, None),
        ({"provider": None}, 0, None),
        ({}, 0, None),
        ([], 0, None),
        ("invalid-json", 0, None),
        ({"provider": "terraform"}, 1, None),
    ],
)
def test_provider_validation_propagates_selection_or_stops(
    tmp_path, shell, configuration, exit_code, expected
):
    extension = "ps1" if shell == "pwsh" else "sh"
    source = (ROOT / "scripts" / f"preProvision.{extension}").read_text(encoding="utf-8-sig")
    block = source[source.index(START) : source.index(END)]
    values = configuration if isinstance(configuration, str) else json.dumps(configuration)
    environment = {
        **os.environ,
        "PROVIDER_CONFIGURATION": values,
        "PROVIDER_EXIT_CODE": str(exit_code),
    }
    if shell == "pwsh":
        script = tmp_path / "provider.ps1"
        script.write_text(
            "Set-StrictMode -Version Latest\n$ErrorActionPreference = 'Stop'\n"
            "$projectRoot = '.'\n"
            "function Invoke-PythonModule { param($ModuleName, $Arguments)\n"
            "if ($ModuleName -ne 'config.deployment.provider' -or "
            "$Arguments -notcontains '--repo-root') { exit 9 }\n"
            "$global:LASTEXITCODE = [int]$env:PROVIDER_EXIT_CODE\n"
            "return $env:PROVIDER_CONFIGURATION }\n"
            + block
            + "\nWrite-Output \"SELECTED=$infrastructureProvider\"\n",
            encoding="utf-8",
        )
        command = [shutil.which("pwsh"), "-NoProfile", "-File", str(script)]
    else:
        script = tmp_path / "provider.sh"
        script.write_text(
            'PROJECT_ROOT=.\nPYTHON_CMD=provider_python\n'
            "provider_python() {\n"
            'if [ "$1" = "-m" ]; then\n'
            '[ "$*" = "-m config.deployment.provider --repo-root ." ] || return 9\n'
            'printf "%s" "$PROVIDER_CONFIGURATION"\n'
            'return "$PROVIDER_EXIT_CODE"\n'
            "fi\n"
            'python "$@"\n}\n'
            + block
            + '\nprintf "SELECTED=%s\\n" "$INFRA_PROVIDER"\n',
            encoding="utf-8",
            newline="\n",
        )
        command = [shutil.which("bash"), str(script)]
    assert command[0], f"{shell} is required to exercise the shipped hook."
    result = subprocess.run(
        command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=30
    )
    if expected is not None:
        assert result.returncode == 0, result.stdout + result.stderr
        assert f"SELECTED={expected}" in result.stdout
    else:
        assert result.returncode != 0, result.stdout + result.stderr
        assert "SELECTED=" not in result.stdout
        assert "Infrastructure provider validation" in result.stdout + result.stderr


@pytest.mark.parametrize("shell", ["pwsh", "bash"])
@pytest.mark.parametrize(
    "values",
    [
        {"AGENTLZ_IMPORT_TEST": "literal ${UNEXPANDED} $(not-a-command) `text` 'quoted'\nnext"},
        {},
        [],
        {"INVALID-NAME": "value"},
        {"AGENTLZ_IMPORT_TEST": True},
        {"AGENTLZ_IMPORT_TEST": None},
        {"AGENTLZ_IMPORT_TEST": "invalid\0value"},
        "{",
    ],
)
def test_environment_import_preserves_literals_and_rejects_invalid_values(tmp_path, shell, values):
    extension = "ps1" if shell == "pwsh" else "sh"
    source = (ROOT / "scripts" / f"preProvision.{extension}").read_text(encoding="utf-8-sig")
    block = source.split("# BEGIN azd environment import\n", 1)[1].split(
        "# END azd environment import", 1
    )[0]
    environment = {
        **os.environ,
        "IMPORT_JSON": values if isinstance(values, str) else json.dumps(values),
    }
    if shell == "pwsh":
        helper = source.split("function Import-AzdEnvironment {", 1)[1].split(
            "# Locate the repository root", 1
        )[0]
        prefix = (
            "$ErrorActionPreference = 'Stop'\nSet-StrictMode -Version Latest\n"
            "function Import-AzdEnvironment {"
            + helper
            + "function Get-AzdEnvironmentJson { return $env:IMPORT_JSON }\n"
        )
        suffix = "\n@{ value = $env:AGENTLZ_IMPORT_TEST } | ConvertTo-Json -Compress\n"
        command = [shutil.which("pwsh"), "-NoProfile", "-File", str(tmp_path / "import.ps1")]
    else:
        helper = source.split("import_azd_environment() {", 1)[1].split(
            "# BEGIN azd environment import", 1
        )[0]
        prefix = (
            "PYTHON_CMD=python\n"
            "load_azd_environment_json() { printf '%s' \"$IMPORT_JSON\"; }\n"
            "import_azd_environment() {"
            + helper
        )
        suffix = (
            "\npython -c 'import json,os; "
            'print(json.dumps({"value": os.environ.get("AGENTLZ_IMPORT_TEST")}))'
            "'\n"
        )
        command = [shutil.which("bash"), str(tmp_path / "import.sh")]
    assert command[0], f"{shell} is required to exercise the shipped hook."
    (tmp_path / f"import.{extension}").write_text(
        prefix + block + suffix, encoding="utf-8", newline="\n"
    )
    result = subprocess.run(
        command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=30
    )
    valid = isinstance(values, dict) and isinstance(values.get("AGENTLZ_IMPORT_TEST"), str)
    valid = valid and "\0" not in values["AGENTLZ_IMPORT_TEST"]
    if valid:
        assert result.returncode == 0, result.stdout + result.stderr
        assert json.loads(result.stdout)["value"] == values["AGENTLZ_IMPORT_TEST"]
    else:
        assert result.returncode != 0, result.stdout + result.stderr


def test_powershell_python_module_receives_json_through_stdin(tmp_path):
    source = (ROOT / "scripts" / "preProvision.ps1").read_text(encoding="utf-8-sig")
    helper = source.split("function Invoke-PythonModule {", 1)[1].split(
        "function Get-AzdEnvironmentJson", 1
    )[0]
    value = {"literal": "${NOT_EXPANDED} and $(not-a-command)", "typed": [True, None, 7]}
    script = tmp_path / "stdin.ps1"
    script.write_text(
        "$ErrorActionPreference = 'Stop'\n"
        "$env:AGENTLZ_REPO_ROOT = $PWD.Path\n"
        "function Invoke-PythonModule {"
        + helper
        + "\nInvoke-PythonModule -ModuleName 'json.tool' -StandardInput $env:INPUT_JSON\n"
        "exit $LASTEXITCODE\n",
        encoding="utf-8",
    )
    executable = shutil.which("pwsh")
    assert executable, "PowerShell is required to exercise the shipped hook."
    result = subprocess.run(
        [executable, "-NoProfile", "-File", str(script)],
        cwd=tmp_path,
        env={**os.environ, "INPUT_JSON": json.dumps(value)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == value


HOOK_DRIVER = r'''
import json
import os
from pathlib import Path
import re
import subprocess
import sys

root = Path(os.environ["HOOK_ROOT"])
snapshot = root / "environment.json"
trace = root / "trace"
failure = os.environ["HOOK_FAILURE"]
provider = os.environ.get("HOOK_PROVIDER", "terraform")
provider_path = os.environ.get("HOOK_PROVIDER_PATH", "infra/foundation")
provider_module = os.environ.get("HOOK_PROVIDER_MODULE", "foundation")
diagnostic = (root / "infra/shared/main.parameters.json" if provider == "terraform"
              else root / provider_path / (provider_module + ".parameters.json"))

def record(event):
    with trace.open("a", encoding="utf-8") as stream:
        stream.write(event + "\n")

def save(values):
    snapshot.write_text(json.dumps(values), encoding="utf-8")

command, *args = sys.argv[1:]
values = json.loads(snapshot.read_text(encoding="utf-8"))
private_endpoint_names = {"storage": "pe-storage-custom"}
private_endpoint_names_json = json.dumps(private_endpoint_names)
if command == "azd":
    if args[:2] == ["env", "get-values"]:
        assert "--output" in args and "json" in args
        if values.get("HOOK_PREPARED") == "true":
            record("environment-reload")
            if failure == "reload":
                print("[]")
                sys.exit(0)
        print(json.dumps(values))
    else:
        assert args[:2] == ["env", "set"]
        values[args[2]] = args[3]
        save(values)
    sys.exit(0)

assert command == "python"
if args[0] == "-m":
    module, args = args[1], args[2:]
else:
    assert args[0] == "-c"
    match = re.search(r"runpy\.run_module\('([^']+)'", args[1])
    if not match:
        sys.exit(subprocess.call([sys.executable, *args]))
    module, args = match[1], args[2:]

def argument(name):
    return args[args.index(name) + 1]

if module == "config.deployment.provider":
    print(json.dumps({
        "provider": provider, "path": provider_path, "module": provider_module,
    }))
elif module == "config.appdefinition":
    record("appdefinition")
    assert Path(argument("--validate")).is_file()
elif module in ("config.deployment.terraform_groups", "config.deployment.resource_groups"):
    record("terraform_groups" if provider == "terraform" else "resource_groups")
    if provider == "terraform":
        assert argument("--environment") == "-"
        assert json.load(sys.stdin)["HOOK_LITERAL"] == values["HOOK_LITERAL"]
    values.update(AZURE_RESOURCE_GROUP="rg-ai", AZURE_APP_RESOURCE_GROUP="rg-app",
                  AZURE_NETWORK_RESOURCE_GROUP="rg-net", CREATE_RESOURCE_GROUPS="true")
    save(values)
    ownership = root / ".azure" / "offline" / "terraform-resource-groups.json"
    ownership.parent.mkdir(parents=True)
    ownership.write_text("{}", encoding="utf-8")
    print(json.dumps({
        "foundry": "rg-ai", "application": "rg-app", "network": "rg-net",
        "create_resource_groups": True, "ownershipFile": str(ownership),
    }))
elif module == "config.deployment.topology":
    if "--describe" in args:
        record("selection-validation")
        print("{}")
        sys.exit(0)
    record("topology")
    print("ORCHESTRATION_HOST=container_apps")
    print("APPLICATION_MODE=conversational")
elif module == "config.deployment.firewall":
    record("firewall")
    assert Path(argument("--input")) == root / "main.parameters.json"
    if failure == "firewall":
        sys.exit(19)
    print("AZURE_FIREWALL_SKU=Basic")
    print("DEPLOY_AZURE_FIREWALL_SUBNET=true")
    print("DEPLOY_AZURE_FIREWALL_MANAGEMENT_SUBNET=true")
    print("DEPLOY_GATEWAY_SUBNET=false")
elif module == "config.deployment.mcp":
    record("mcp-capture")
    assert args == ["--capture-capabilities"]
    captured = {"COSMOS_ACCOUNT_CAPABILITIES": '["EnableServerless"]'}
    values.update(captured)
    save(values)
    print(json.dumps(captured))
elif module == "config.deployment.terraform_inputs":
    record("inputs")
    assert argument("--environment") == "-"
    assert Path(argument("--app-definition")) == root / "app-definition.json"
    incoming = json.load(sys.stdin)
    assert values["AZURE_PRIVATE_ENDPOINT_NAMES"] == private_endpoint_names_json
    assert incoming["AZURE_PRIVATE_ENDPOINT_NAMES"] == private_endpoint_names_json
    assert incoming["ORCHESTRATION_HOST"] == "container_apps"
    assert incoming["APPLICATION_MODE"] == "conversational"
    assert incoming["AZURE_FIREWALL_SKU"] == "Basic"
    assert incoming["DEPLOY_AZURE_FIREWALL_MANAGEMENT_SUBNET"] == "true"
    assert incoming["DEPLOY_GATEWAY_SUBNET"] == "false"
    assert incoming["HOOK_LITERAL"] == values["HOOK_LITERAL"]
    assert Path(argument("--input")) == root / "main.parameters.json"
    assert Path(argument("--resource-group-ownership")).is_file()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    commit = next(c["commit"] for c in manifest["components"]
                  if c["name"].endswith("-orchestrator"))
    assert argument("--hosted-source-commit") == commit
    destination = Path(argument("--output"))
    assert destination == root / "infra" / "foundation" / "foundation.tfvars.json"
    assert Path(argument("--diagnostic-output")) == diagnostic
    if failure == "inputs":
        sys.exit(17)
    destination.parent.mkdir(parents=True)
    destination.write_text(json.dumps({"literal": incoming["HOOK_LITERAL"]}), encoding="utf-8")
    diagnostic.parent.mkdir(parents=True, exist_ok=True)
    diagnostic.write_text(
        json.dumps({"parameters": {
            "location": {"value": "eastus2"},
            "additionalAiFoundryProjects": {"value": [{"name": "sales"}] if failure == "project-bypass" else []},
        }}), encoding="utf-8")
    values.update(ARM_ENVIRONMENT="public", TF_STATE_SUBSCRIPTION_ID="normalized",
                  HOOK_PREPARED="true")
    save(values)
elif module == "config.deployment.composition":
    record("inputs")
    assert provider == "bicep"
    assert values["AZURE_PRIVATE_ENDPOINT_NAMES"] == private_endpoint_names_json
    assert os.environ["AZURE_PRIVATE_ENDPOINT_NAMES"] == private_endpoint_names_json
    assert Path(argument("--input")) == root / "main.parameters.json"
    assert Path(argument("--output")) == diagnostic
    if failure == "inputs":
        sys.exit(17)
    diagnostic.write_text(
        json.dumps({"parameters": {
            "location": {"value": "eastus2"},
            "additionalAiFoundryProjects": {"value": [{"name": "sales"}] if failure == "project-bypass" else []},
        }}), encoding="utf-8")
elif module == "config.deployment.foundry_projects":
    record("foundry-project-guard")
    assert Path(argument("--input")) == diagnostic and argument("--provider") == provider
    assert "--guard-only" in args
    sys.path.insert(0, os.environ["ACTUAL_ROOT"])
    from config.deployment.foundry_projects import main
    sys.exit(main(args))
elif module == "config.deployment.ai_gateway_lifecycle":
    record("ai-gateway-prepare")
    assert args[0] == "prepare"
elif module == "config.deployment.postgresql":
    record("postgresql")
    assert args[0] == "preflight"
    assert Path(argument("--input")) == diagnostic and diagnostic.is_file()
    assert argument("--provider") == provider
    assert Path(argument("--azure-dir")) == root / ".azure"
    if failure == "postgresql":
        sys.exit(23)
elif module == "config.deployment.egress":
    record("egress")
    assert args == ["--plan", "--save"]
    if provider == "terraform":
        assert os.environ["ARM_ENVIRONMENT"] == "public"
        assert os.environ["TF_STATE_SUBSCRIPTION_ID"] == "normalized"
    assert os.environ["HOOK_LITERAL"] == values["HOOK_LITERAL"]
    assert diagnostic.is_file()
    if provider == "terraform":
        assert (root / "infra" / "foundation" / "foundation.tfvars.json").is_file()
    if failure == "egress":
        sys.exit(19)
elif module == "config.deployment.capability_hosts":
    record("capability-hosts")
    assert Path(argument("--input")) == diagnostic and diagnostic.is_file()
    assert argument("--provider") == provider
    if failure == "capability-hosts":
        sys.exit(24)
else:
    raise AssertionError("Unexpected module: " + module)
'''


@pytest.mark.parametrize("shell", ["pwsh", "bash"])
@pytest.mark.parametrize(("provider", "provider_path", "provider_module", "failure"), [
    ("terraform", "infra/foundation", "foundation", failure)
    for failure in ("none", "firewall", "inputs", "reload", "postgresql", "capability-hosts", "egress", "project-bypass", "single-bypass")
] + [
    ("bicep", path, module, failure)
    for path, module in (("infra/bicep", "main"), ("custom foundation", "platform"))
    for failure in ("none", "firewall", "inputs", "postgresql", "capability-hosts", "egress", "project-bypass", "single-bypass")
])
def test_complete_hook_prepares_selected_inputs_and_short_circuits(
    tmp_path, shell, provider, provider_path, provider_module, failure,
):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "infra").mkdir()
    if provider == "bicep":
        entrypoint = tmp_path / provider_path / (provider_module + ".bicep")
        entrypoint.parent.mkdir(parents=True)
        entrypoint.touch()
        if provider_path == "infra/bicep":
            seed = entrypoint.with_name("main.parameters.json")
            seed.write_text('{"parameters": {}}', encoding="utf-8")
            subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
            subprocess.run(
                ["git", "-C", str(tmp_path), "add", "infra/bicep/main.parameters.json"],
                check=True,
            )
    for name in ("manifest.json", "azure.yaml", "app-definition.json", "main.parameters.json"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    extension = "ps1" if shell == "pwsh" else "sh"
    hook = scripts / f"preProvision.{extension}"
    shutil.copyfile(ROOT / "scripts" / hook.name, hook)
    literal = "${UNEXPANDED} $(not-a-command) 'quoted'\nnext"
    (tmp_path / "environment.json").write_text(json.dumps({
        "AZURE_ENV_NAME": "offline", "HOOK_LITERAL": literal,
        "AZURE_PRIVATE_ENDPOINT_NAMES": json.dumps({"storage": "pe-storage-custom"}),
        "ARM_ENVIRONMENT": "AzureCloud", "PREFLIGHT_SKIP": "true" if failure in ("project-bypass", "single-bypass") else "false",
        "AGENTLZ_REGIONAL_PREFLIGHT_SKIP": "false",
        "AZURE_SKIP_NETWORK_ISOLATION_WARNING": "true",
    }), encoding="utf-8")
    driver = tmp_path / "driver.py"
    driver.write_text(HOOK_DRIVER, encoding="utf-8")
    preflight = (
        "param([string]$ProjectRoot, [Alias('ParametersFile')][string]$ParameterFile)\n"
        "$ErrorActionPreference = 'Stop'\n"
        "if ($env:HOOK_PROVIDER -eq 'terraform' -and $env:ARM_ENVIRONMENT -ne 'public') { throw 'Environment not reloaded' }\n"
        "if (-not $ParameterFile) { throw 'Diagnostic input must be explicit' }\n"
        "if ([IO.Path]::GetFullPath($ParameterFile) -ne [IO.Path]::GetFullPath($env:HOOK_DIAGNOSTIC)) { throw 'Wrong diagnostic path' }\n"
        "$document = Get-Content -LiteralPath $ParameterFile -Raw | ConvertFrom-Json\n"
        "if ($document.parameters.location.value -ne 'eastus2') { throw 'Wrong diagnostic input' }\n"
    )
    (scripts / "Invoke-RegionalPreflight.ps1").write_text(
        preflight + "Add-Content -LiteralPath (Join-Path $env:HOOK_ROOT 'trace') -Value regional-preflight\n",
        encoding="utf-8",
    )
    (scripts / "infra" / "Invoke-PreflightChecks.ps1").write_text(
        preflight + "Add-Content -LiteralPath (Join-Path $env:HOOK_ROOT 'trace') -Value foundation-preflight\n",
        encoding="utf-8",
    )
    environment = {
        **os.environ, "HOOK_ROOT": str(tmp_path), "HOOK_FAILURE": failure,
        "REAL_PYTHON": sys.executable, "HOOK_DRIVER": str(driver),
        "ACTUAL_ROOT": str(ROOT),
        "HOOK_PROVIDER": provider, "HOOK_PROVIDER_PATH": provider_path,
        "HOOK_PROVIDER_MODULE": provider_module,
        "HOOK_DIAGNOSTIC": str(tmp_path / (
            "infra/shared/main.parameters.json" if provider == "terraform"
            else f"{provider_path}/{provider_module}.parameters.json"
        )),
    }
    if shell == "pwsh":
        wrapper = tmp_path / "wrapper.ps1"
        wrapper.write_text(
            "function azd { & $env:REAL_PYTHON $env:HOOK_DRIVER azd @args; "
            "$global:LASTEXITCODE = $LASTEXITCODE }\n"
            "function python { $input | & $env:REAL_PYTHON $env:HOOK_DRIVER python @args; "
            "$global:LASTEXITCODE = $LASTEXITCODE }\n"
            "& (Join-Path $PSScriptRoot 'scripts/preProvision.ps1')\nexit $LASTEXITCODE\n",
            encoding="utf-8",
        )
        command = [shutil.which(shell), "-NoProfile", "-NonInteractive", "-File", str(wrapper)]
    else:
        binaries = tmp_path / "bin"
        binaries.mkdir()
        for name in ("azd", "python3", "python"):
            executable = binaries / name
            executable.write_text(
                '#!/bin/sh\nexec "$REAL_PYTHON" "$HOOK_DRIVER" '
                + ("azd" if name == "azd" else "python") + ' "$@"\n',
                encoding="utf-8", newline="\n",
            )
            executable.chmod(0o755)
        environment["PATH"] = str(binaries) + os.pathsep + environment["PATH"]
        command = [shutil.which(shell), str(hook)]
    assert command[0], f"{shell} is required to exercise the shipped hook."
    result = subprocess.run(
        command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=300
    )
    output = result.stdout + result.stderr
    expected = ["selection-validation", "appdefinition", "terraform_groups" if provider == "terraform" else "resource_groups",
                "topology", "firewall"]
    if failure != "firewall":
        expected += ["mcp-capture", "inputs"]
    if failure not in ("firewall", "inputs"):
        if provider == "terraform":
            expected.append("environment-reload")
        if failure != "reload":
            expected.append("foundry-project-guard")
            if failure != "project-bypass":
                expected += ["ai-gateway-prepare", "postgresql"]
            if failure not in ("postgresql", "project-bypass"):
                expected.append("capability-hosts")
            if failure not in ("postgresql", "capability-hosts", "project-bypass"):
                expected.append("egress")
            if failure == "none":
                expected += ["regional-preflight", "foundation-preflight"]
    assert (tmp_path / "trace").read_text(encoding="utf-8-sig").splitlines() == expected, output
    assert (result.returncode == 0) == (failure in ("none", "single-bypass")), output
    if failure == "inputs":
        assert result.returncode == 17, output
    if failure == "none" and provider == "terraform":
        native = tmp_path / "infra" / "foundation" / "foundation.tfvars.json"
        assert json.loads(native.read_text(encoding="utf-8"))["literal"] == literal
    if failure == "none" and provider == "bicep":
        diagnostic = tmp_path / provider_path / (provider_module + ".parameters.json")
        assert json.loads(diagnostic.read_text(encoding="utf-8-sig"))["parameters"]["location"]["value"] == "eastus2"
        assert not (tmp_path / "infra/shared/main.parameters.json").exists()
        if provider_path == "infra/bicep":
            indexed = subprocess.run(
                ["git", "-C", str(tmp_path), "ls-files", "-v", "--",
                 "infra/bicep/main.parameters.json"],
                check=True, capture_output=True, text=True,
            )
            assert indexed.stdout.startswith("S "), indexed.stdout
    assert not (tmp_path / "infra/main.parameters.json").exists()
