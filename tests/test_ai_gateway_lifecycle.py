import json
from pathlib import Path

import pytest

from config import find_repo_root
from config.deployment import ai_gateway_lifecycle as lifecycle
from config.deployment.ai_gateway_lifecycle import (
    GatewayLifecycleError,
    prepare,
    reconcile,
)

SUBSCRIPTION = "11111111-1111-1111-1111-111111111111"
GATEWAY_PRINCIPAL = "22222222-2222-2222-2222-222222222222"
ORCHESTRATOR_PRINCIPAL = "33333333-3333-3333-3333-333333333333"
MCP_PRINCIPAL = "44444444-4444-4444-4444-444444444444"
ENVIRONMENT = "agentlz-test"
APPLICATION_GROUP = "rg-application"
FOUNDRY_GROUP = "rg-foundry"
STACK = f"agentlz-aigw-{ENVIRONMENT}"
GATEWAY_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/{FOUNDRY_GROUP}/providers/"
    "Microsoft.ApiManagement/aigateways/gateway"
)
LEGACY_GATEWAY_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/{APPLICATION_GROUP}/providers/"
    "Microsoft.ApiManagement/aigateways/gateway"
)
FOUNDRY_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-foundry/providers/"
    "Microsoft.CognitiveServices/accounts/foundry"
)
APP_CONFIG = "https://appcs-test.azconfig.io"
PROJECT_ENDPOINT = "https://foundry-test.services.ai.azure.com/api/projects/project"
SUBNET_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-net/providers/"
    "Microsoft.Network/virtualNetworks/vnet/subnets/aigw"
)
VNET_ID = f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-net/providers/Microsoft.Network/virtualNetworks/vnet"
PE_SUBNET_ID = f"{VNET_ID}/subnets/pe-subnet"
ZONE_GROUP = f"/subscriptions/{SUBSCRIPTION}/resourceGroups/{FOUNDRY_GROUP}"
PE_ID = f"{ZONE_GROUP}/providers/Microsoft.Network/privateEndpoints/pe-gateway"
PRIVATE_ZONE = "privatelink.eastus2-01.ai.gateway.azure.com"
LAW_ID = f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-mon/providers/Microsoft.OperationalInsights/workspaces/law"
INSIGHTS_ID = f"{ZONE_GROUP}/providers/Microsoft.Insights/components/gateway-insights"
DCR_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/ai_gateway-insights_managed/providers/"
    "Microsoft.Insights/dataCollectionRules/dcr"
)
ROLE_GUIDS = {"AzureAIUser": "foundry-user", "AiGatewayModelsUser": "models-user"}
SOURCE = {
    "modelDeploymentList": [
        {"canonical_name": "CHAT_DEPLOYMENT_NAME", "name": "chat",
         "model": {"name": "gpt-5-nano", "version": "2025-08-07"}},
        {"canonical_name": "EMBEDDING_DEPLOYMENT_NAME", "name": "text-embedding",
         "model": {"name": "text-embedding-3-large", "version": "1"}},
    ],
}


@pytest.fixture(autouse=True)
def _bundled(monkeypatch):
    monkeypatch.setattr(lifecycle, "is_bundled_application", lambda environment: True)


def _environment(**overrides):
    return {
        "AZURE_ENV_NAME": ENVIRONMENT,
        "AZURE_SUBSCRIPTION_ID": SUBSCRIPTION,
        "AZURE_RESOURCE_GROUP": "rg-foundry",
        "AZURE_APP_RESOURCE_GROUP": APPLICATION_GROUP,
        "AZURE_LOCATION": "eastus2",
        "AI_FOUNDRY_ACCOUNT_RESOURCE_ID": FOUNDRY_ID,
        "APP_CONFIG_ENDPOINT": APP_CONFIG,
        "ORCHESTRATION_HOST": "container_apps",
        "CONTAINER_APPS": json.dumps([
            {"service_name": "orchestrator", "name": "ca-orchestrator",
             "identity": {"principalId": ORCHESTRATOR_PRINCIPAL}},
            {"service_name": "mcp", "name": "ca-mcp", "identity": {"principalId": MCP_PRINCIPAL}},
            {"service_name": "frontend", "name": "ca-frontend",
             "identity": {"principalId": "55555555-5555-5555-5555-555555555555"}},
        ]),
        "AI_GATEWAY_ENABLED": "false",
        **overrides,
    }


def _new_mode(**overrides):
    return _environment(AI_GATEWAY_ENABLED="true", AI_GATEWAY_MODE="new", AI_GATEWAY_NAME="gateway", **overrides)


class FakeAz:
    """Records Azure CLI calls and answers from in-memory state."""

    def __init__(self, *, stack_resources=None, gateway=False, published=None, hostname="gw.ai.gateway.azure.com"):
        self.calls: list[list[str]] = []
        self.stack_resources = stack_resources
        self.stack_group = self._resource_group(stack_resources[0]) if stack_resources else None
        self.gateway = gateway
        self.published = dict(published or {})
        self.hostname = hostname
        self.stack_parameters: list[dict] = []
        self.role_parameters: list[dict] = []
        self.clock = 1_000.0
        self.subnets = {PE_SUBNET_ID}
        self.feature_state = "Registered"
        self.monitor_state = "Registered"
        self.otlp_ready_after = 0
        self.telemetry_roles = 0
        self.telemetry_role_visibility_delay = 0
        self.exporters: list[dict] = []
        self.exporter_put_count = 0

    @staticmethod
    def _resource_group(resource_id):
        parts = resource_id.split("/resourceGroups/", 1)
        return parts[1].split("/", 1)[0].casefold() if len(parts) == 2 else ""

    def __call__(self, arguments, *, required=True, allow_failure=False, timeout=120):
        self.calls.append(list(arguments))
        head = arguments[:3]
        group = arguments[arguments.index("--resource-group") + 1] if "--resource-group" in arguments else ""
        if head == ["stack", "group", "list"]:
            return json.dumps([{"name": STACK}] if self.stack_group == group.casefold() else [])
        if head == ["stack", "group", "show"]:
            return json.dumps({"name": STACK, "resources": [{"id": rid} for rid in self.stack_resources]})
        if head == ["stack", "group", "create"]:
            parameters = self._parameters(arguments)
            self.stack_parameters.append(parameters)
            self.gateway = True
            self.stack_group = group.casefold()
            resources = [GATEWAY_ID]
            if parameters.get("privateEndpointSubnetId"):
                resources.append(PE_ID)
            if parameters.get("privateDnsZoneName"):
                resources.append(f"{ZONE_GROUP}/providers/Microsoft.Network/privateDnsZones/{parameters['privateDnsZoneName']}")
            if parameters["publishModels"]:
                resources += [f"{GATEWAY_ID}/workspaces/default/aliases/chat"]
            self.stack_resources = resources
            return ""
        if head == ["stack", "group", "delete"]:
            self.stack_resources = [
                resource_id for resource_id in (self.stack_resources or [])
                if self._resource_group(resource_id) != group.casefold()
            ] or None
            self.gateway = bool(self.stack_resources)
            if self.stack_group == group.casefold():
                self.stack_group = None
            return ""
        if head == ["deployment", "group", "create"]:
            self.role_parameters.append(self._parameters(arguments))
            return ""
        if arguments[:2] == ["resource", "show"] and "2020-02-02" in arguments:
            if self.otlp_ready_after:
                self.otlp_ready_after -= 1
                return json.dumps({"metrics": None, "logs": None, "traces": None, "rule": None})
            return json.dumps({"metrics": "https://dce/metrics", "logs": "https://dce/logs",
                               "traces": "https://dce/traces", "rule": DCR_ID})
        if head == ["provider", "show", "--namespace"]:
            return json.dumps(self.monitor_state)
        if head == ["provider", "register", "--namespace"]:
            self.monitor_state = "Registered"
            return ""
        if head == ["role", "assignment", "list"]:
            if self.telemetry_role_visibility_delay:
                self.telemetry_role_visibility_delay -= 1
                return json.dumps(0)
            return json.dumps(self.telemetry_roles)
        if head == ["role", "assignment", "create"]:
            self.telemetry_roles += 1
            return ""
        if head == ["rest", "--method", "put"]:
            assert arguments[4].startswith(f"{GATEWAY_ID}/workspaces/default/telemetryExporters/appinsights")
            self.exporter_put_count += 1
            path = arguments[arguments.index("--body") + 1].removeprefix("@")
            self.exporters.append(json.loads(Path(path).read_text(encoding="utf-8")))
            return json.dumps({"id": "exporter"})
        if arguments[:2] == ["resource", "show"]:
            if not self.gateway:
                if allow_failure:
                    return ""
                raise GatewayLifecycleError("missing")
            if "identity.principalId" in arguments:
                return json.dumps(GATEWAY_PRINCIPAL)
            return json.dumps(self.hostname)
        if head == ["cognitiveservices", "account", "show"]:
            return json.dumps("https://foundry.cognitiveservices.azure.com/")
        if head == ["appconfig", "kv", "list"]:
            key = arguments[arguments.index("--key") + 1]
            return json.dumps(
                [{"key": key, "label": "agent-lz", "value": self.published[key]}]
                if key in self.published else []
            )
        if head == ["appconfig", "kv", "set"]:
            key = arguments[arguments.index("--key") + 1]
            self.published[key] = arguments[arguments.index("--value") + 1]
            return ""
        if head == ["appconfig", "kv", "delete"]:
            key = arguments[arguments.index("--key") + 1]
            self.published.pop(key, None)
            return ""
        if head == ["containerapp", "revision", "list"]:
            name = arguments[arguments.index("--name") + 1]
            return json.dumps([{"name": f"{name}--r1", "properties": {"active": True}}])
        if head == ["containerapp", "revision", "restart"]:
            return ""
        if head == ["containerapp", "replica", "list"]:
            return json.dumps([{"properties": {"createdTime": "2100-01-01T00:00:00Z", "runningState": "Running"}}])
        if head == ["rest", "--method", "get"] and "telemetryExporters/" in arguments[4]:
            return json.dumps(self.exporters[-1]) if self.exporters else ""
        if head == ["rest", "--method", "get"] and "AllowPrivateEndpoints" in arguments[4]:
            return json.dumps(self.feature_state)
        if head == ["rest", "--method", "get"]:
            assert arguments[4].startswith(f"{GATEWAY_ID}/privateLinkResources")
            return json.dumps({"value": [{"properties": {
                "groupId": "Gateway", "requiredZoneNames": [PRIVATE_ZONE]}}]})
        if head == ["network", "vnet", "subnet"] and "--query" in arguments:
            subnet = arguments[arguments.index("--ids") + 1]
            return json.dumps(subnet) if subnet in self.subnets else ""
        if head == ["network", "vnet", "subnet"]:
            subnet_id = arguments[arguments.index("--ids") + 1]
            return json.dumps({
                "id": subnet_id,
                "delegations": [{"serviceName": "Microsoft.App/environments"}],
            })
        if head == ["network", "vnet", "show"]:
            return json.dumps({"location": "eastus2"})
        raise AssertionError(f"Unexpected Azure CLI call: {arguments}")

    @staticmethod
    def _parameters(arguments):
        path = arguments[arguments.index("--parameters") + 1].removeprefix("@")
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        return {key: value["value"] for key, value in document["parameters"].items()}

    def commands(self, *prefix):
        return [call for call in self.calls if call[: len(prefix)] == list(prefix)]


def _reconcile(environment, az, provider="bicep", source=SOURCE, *, control_plane_only=False):
    return reconcile(
        environment, source, provider=provider, run_az=az,
        role_guids=ROLE_GUIDS, repo_root=find_repo_root(Path(__file__).parent),
        control_plane_only=control_plane_only,
    )


@pytest.mark.parametrize("provider", ["bicep", "terraform"])
def test_control_plane_reconcile_defers_appconfig_and_hosted_access(provider, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Hosted data plane must wait for the private network gate")

    monkeypatch.setattr(lifecycle, "_reconcile_published_hosted_access", forbidden)
    az = FakeAz()
    assert _reconcile(_environment(), az, provider=provider, control_plane_only=True) == "unchanged"
    assert not az.commands("appconfig")


def test_control_plane_reconcile_defers_existing_hosted_publication_access(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Hosted data plane must wait for the private network gate")

    monkeypatch.setattr(lifecycle, "_reconcile_published_hosted_access", forbidden)
    az = FakeAz()
    environment = _new_mode(ORCHESTRATION_HOST="hosted", HOSTED_AGENT_BASE_URL="https://agent.test")
    assert _reconcile(environment, az, provider="terraform", control_plane_only=True) == "unchanged"
    assert not az.commands("appconfig")


@pytest.mark.parametrize("provider", ["bicep", "terraform"])
def test_deferred_drain_state_is_cleared_only_when_full_reconcile_resumes(provider):
    az = FakeAz(published={lifecycle.HOSTED_DRAIN_STATE: '{"version":1}'})
    assert _reconcile(_environment(), az, provider=provider, control_plane_only=True) == "unchanged"
    assert lifecycle.HOSTED_DRAIN_STATE in az.published
    assert _reconcile(_environment(), az, provider=provider) == "unchanged"
    assert lifecycle.HOSTED_DRAIN_STATE not in az.published


def test_control_plane_reconcile_still_creates_a_new_bicep_gateway():
    az = FakeAz()
    assert _reconcile(_new_mode(), az, control_plane_only=True) == "applied"
    assert len(az.commands("stack", "group", "create")) == 2
    assert not az.commands("appconfig")


def test_control_plane_reconcile_defers_legacy_migration_without_route_verification():
    az = FakeAz(stack_resources=[LEGACY_GATEWAY_ID], gateway=True)
    assert _reconcile(_new_mode(), az, control_plane_only=True) == "unchanged"
    assert not az.commands("appconfig")
    assert not az.commands("stack", "group", "delete")
    assert not az.commands("stack", "group", "create")


def test_control_plane_reconcile_preserves_disabled_gateway_stack():
    az = FakeAz(stack_resources=[GATEWAY_ID], gateway=True)
    assert _reconcile(_environment(), az, control_plane_only=True) == "unchanged"
    assert not az.commands("appconfig")
    assert not az.commands("stack", "group", "delete")


def _forbid_role_and_resource_deletion(az):
    assert not az.commands("role", "assignment", "delete")
    assert not az.commands("resource", "delete")


def test_new_mode_creates_gateway_then_roles_then_models():
    az = FakeAz()

    assert _reconcile(_new_mode(), az) == "applied"

    order = [call[:3] for call in az.calls if call[:3] in (
        ["stack", "group", "create"], ["deployment", "group", "create"],
    )]
    assert order == [["stack", "group", "create"], ["deployment", "group", "create"], ["stack", "group", "create"]]
    assert [parameters["publishModels"] for parameters in az.stack_parameters] == [False, True]
    create = az.commands("stack", "group", "create")[0]
    assert create[create.index("--resource-group") + 1] == FOUNDRY_GROUP
    stack_lists = az.commands("stack", "group", "list")
    assert stack_lists[0][stack_lists[0].index("--resource-group") + 1] == FOUNDRY_GROUP
    assert stack_lists[1][stack_lists[1].index("--resource-group") + 1] == APPLICATION_GROUP
    role_deployment = az.commands("deployment", "group", "create")[0]
    assert role_deployment[role_deployment.index("--resource-group") + 1] == FOUNDRY_GROUP
    assert create[create.index("--action-on-unmanage") + 1] == "deleteResources"
    assert create[create.index("--deny-settings-mode") + 1] == "none"
    roles = az.role_parameters[0]
    assert roles["gatewayPrincipalId"] == GATEWAY_PRINCIPAL
    assert roles["foundryAccountId"] == FOUNDRY_ID
    assert roles["callerPrincipalIds"] == sorted([ORCHESTRATOR_PRINCIPAL, MCP_PRINCIPAL])
    assert az.stack_parameters[1]["chatModel"] == {
        "name": "chat", "modelName": "gpt-5-nano", "modelVersion": "2025-08-07",
    }
    _forbid_role_and_resource_deletion(az)


def test_new_mode_migrates_legacy_stack_after_direct_route_is_verified():
    az = FakeAz(
        stack_resources=[LEGACY_GATEWAY_ID],
        gateway=True,
        published={"AI_GATEWAY_ENABLED": "false", "AI_GATEWAY_ENDPOINT": ""},
    )

    assert _reconcile(_new_mode(), az) == "applied"

    deleted = az.commands("stack", "group", "delete")
    created = az.commands("stack", "group", "create")
    assert len(deleted) == 1 and deleted[0][deleted[0].index("--resource-group") + 1] == APPLICATION_GROUP
    assert created and created[0][created[0].index("--resource-group") + 1] == FOUNDRY_GROUP
    assert az.calls.index(deleted[0]) < az.calls.index(created[0])


def test_legacy_stack_migration_refuses_a_published_gateway_route():
    az = FakeAz(
        stack_resources=[LEGACY_GATEWAY_ID],
        gateway=True,
        published={"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://old.ai.gateway.azure.com"},
    )

    with pytest.raises(GatewayLifecycleError, match="legacy AI Gateway route is still published"):
        _reconcile(_new_mode(), az)

    assert not az.commands("stack", "group", "delete")
    assert not az.commands("stack", "group", "create")


def test_legacy_stack_migration_validates_new_configuration_before_deletion():
    az = FakeAz(
        stack_resources=[LEGACY_GATEWAY_ID], gateway=True,
        published={"AI_GATEWAY_ENABLED": "false", "AI_GATEWAY_ENDPOINT": ""},
    )
    with pytest.raises(GatewayLifecycleError, match="CONTAINER_APPS"):
        _reconcile(_new_mode(CONTAINER_APPS="invalid"), az)

    assert not az.commands("stack", "group", "delete")


@pytest.mark.parametrize("published", [
    {},
    {"AI_GATEWAY_ENABLED": "false"},
    {"AI_GATEWAY_ENABLED": "invalid", "AI_GATEWAY_ENDPOINT": ""},
])
def test_legacy_stack_migration_refuses_an_unverifiable_direct_route(published):
    az = FakeAz(stack_resources=[LEGACY_GATEWAY_ID], gateway=True, published=published)

    with pytest.raises(GatewayLifecycleError, match="cannot be verified"):
        _reconcile(_new_mode(), az)

    assert not az.commands("stack", "group", "delete")


def test_stack_discovery_rejects_empty_response():
    def run_az(*args, **kwargs):
        return ""

    with pytest.raises(GatewayLifecycleError, match="invalid JSON"):
        lifecycle._stack(_environment(), run_az)


def test_legacy_hosted_stack_migration_requires_drain_confirmation():
    az = FakeAz(
        stack_resources=[LEGACY_GATEWAY_ID],
        gateway=True,
        published={
            "AI_GATEWAY_ENABLED": "false",
            "AI_GATEWAY_ENDPOINT": "",
            "AI_GATEWAY_DRAIN_STATE": json.dumps({
                "version": 1,
                "host": "hosted",
                "publications": ["agent"],
                "gatewayEndpoint": "https://old.ai.gateway.azure.com",
                "confirmationResetRequired": False,
            }),
        },
    )

    with pytest.raises(GatewayLifecycleError, match="AI_GATEWAY_DIRECT_ROUTE_CONFIRMED=true"):
        _reconcile(_new_mode(ORCHESTRATION_HOST="hosted", CONTAINER_APPS="[]"), az)

    assert not az.commands("stack", "group", "delete")
    assert not az.commands("stack", "group", "create")


def test_new_bicep_gateway_can_precede_first_hosted_publication_without_mcp():
    az = FakeAz()

    assert _reconcile(_new_mode(ORCHESTRATION_HOST="hosted", CONTAINER_APPS="[]"), az) == "applied"
    assert az.role_parameters[0]["callerPrincipalIds"] == []


def test_existing_stack_skips_gateway_only_pass():
    az = FakeAz(stack_resources=[GATEWAY_ID], gateway=True)

    assert _reconcile(_new_mode(), az) == "applied"

    assert [parameters["publishModels"] for parameters in az.stack_parameters] == [True]
    assert len(az.role_parameters) == 1


def test_disable_deletes_only_a_gateway_only_stack_and_keeps_role_assignments():
    az = FakeAz(stack_resources=[GATEWAY_ID, f"{GATEWAY_ID}/workspaces/default/aliases/chat"], gateway=True)

    assert _reconcile(_environment(), az) == "deleted"

    delete = az.commands("stack", "group", "delete")
    assert len(delete) == 1 and delete[0][delete[0].index("--action-on-unmanage") + 1] == "deleteResources"
    _forbid_role_and_resource_deletion(az)


def test_disable_deletes_legacy_stack_from_its_application_resource_group():
    az = FakeAz(stack_resources=[LEGACY_GATEWAY_ID], gateway=True)

    assert _reconcile(_environment(), az) == "deleted"

    delete = az.commands("stack", "group", "delete")
    assert len(delete) == 1 and delete[0][delete[0].index("--resource-group") + 1] == APPLICATION_GROUP


def test_switching_to_existing_mode_deletes_the_owned_stack():
    az = FakeAz(stack_resources=[GATEWAY_ID], gateway=True)
    environment = _environment(
        AI_GATEWAY_ENABLED="true", AI_GATEWAY_MODE="existing",
        AI_GATEWAY_RESOURCE_ID=GATEWAY_ID.replace("/gateway", "/shared"),
        AI_GATEWAY_ENDPOINT="https://shared.ai.gateway.azure.com",
    )

    assert _reconcile(environment, az) == "deleted"


def test_disable_without_stack_never_deletes_by_name_or_tag():
    az = FakeAz(gateway=True)

    assert _reconcile(_environment(), az) == "unchanged"

    assert not az.commands("stack", "group", "delete")
    _forbid_role_and_resource_deletion(az)


def test_stack_managing_a_non_gateway_resource_is_never_deleted():
    foreign = f"/subscriptions/{SUBSCRIPTION}/resourceGroups/{APPLICATION_GROUP}/providers/Microsoft.Storage/storageAccounts/data"
    az = FakeAz(stack_resources=[GATEWAY_ID, foreign], gateway=True)

    with pytest.raises(GatewayLifecycleError, match="non-Gateway resource"):
        _reconcile(_environment(), az)

    assert not az.commands("stack", "group", "delete")


def test_terraform_reconcile_is_a_noop():
    az = FakeAz()

    assert _reconcile(_new_mode(), az, provider="terraform") == "unchanged"
    assert az.commands("appconfig", "kv", "list")
    assert not az.commands("stack", "group", "create")


def _prepare(environment, az):
    now = [4_000_000_000.0]

    def sleep(seconds):
        now[0] += seconds

    return prepare(environment, az, sleep=sleep, clock=lambda: now[0], timeout_seconds=60)


def test_container_app_poll_requests_use_remaining_lifecycle_budget():
    now = 0.0
    timeouts = []

    def run(arguments, *, required=True, allow_failure=False, timeout=120):
        nonlocal now
        timeouts.append(timeout)
        now += 1
        if arguments[:3] == ["containerapp", "revision", "list"]:
            return json.dumps([{"name": "app--r1", "properties": {"active": True}}])
        if arguments[:3] == ["containerapp", "replica", "list"]:
            return json.dumps([{
                "properties": {"createdTime": "2100-01-01T00:00:00Z", "runningState": "Running"},
            }])
        return ""

    lifecycle._restart_and_wait(
        _environment(),
        "app",
        run,
        sleep=lambda _seconds: None,
        clock=lambda: now,
        timeout_seconds=10,
    )

    assert timeouts == [10, 9, 8]


def test_hosted_session_drain_requests_use_remaining_lifecycle_budget():
    now = 0.0
    timeouts = []
    status = {"value": "active"}

    def run(arguments, *, required=True, allow_failure=False, timeout=120):
        nonlocal now
        timeouts.append(timeout)
        now += 1
        url = arguments[arguments.index("--url") + 1]
        if arguments[2] == "post":
            status["value"] = "idle"
            return ""
        if url.endswith("limit=100"):
            return json.dumps({
                "data": [{"id": "session-1", "status": status["value"]}],
                "has_more": False,
            })
        return json.dumps({"id": "session-1", "status": status["value"]})

    lifecycle._drain_hosted_publications(
        {
            "AZURE_AI_PROJECT_ENDPOINT": PROJECT_ENDPOINT,
        },
        ["agent"],
        run,
        sleep=lambda _seconds: None,
        clock=lambda: now,
        timeout_seconds=10,
    )

    assert timeouts == [10, 9, 8, 7]


def test_prepare_restores_direct_route_and_restarts_callers_before_disable():
    az = FakeAz(published={"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com"},
                stack_resources=[GATEWAY_ID], gateway=True)

    assert _prepare(_environment(), az) is True

    assert az.published["AI_GATEWAY_ENABLED"] == "false"
    assert az.published["AI_GATEWAY_ENDPOINT"] == ""
    assert json.loads(az.published["AI_GATEWAY_DRAIN_STATE"])["host"] == "container_apps"
    restarted = {call[call.index("--name") + 1] for call in az.commands("containerapp", "revision", "restart")}
    assert restarted == {"ca-orchestrator", "ca-mcp"}
    assert not az.commands("stack", "group", "delete")
    _forbid_role_and_resource_deletion(az)


def test_prepare_keeps_a_retained_new_mode_route():
    az = FakeAz(published={"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com"},
                gateway=True)

    assert _prepare(_new_mode(), az) is False
    assert not az.commands("appconfig", "kv", "set")


def test_prepare_drains_when_new_mode_switches_to_another_gateway():
    az = FakeAz(published={"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com"},
                gateway=True)
    environment = _environment(
        ORCHESTRATION_HOST="container_apps",
        AI_GATEWAY_ENABLED="true", AI_GATEWAY_MODE="existing",
        AI_GATEWAY_RESOURCE_ID=GATEWAY_ID.replace("/gateway", "/shared"),
        AI_GATEWAY_ENDPOINT="https://shared.ai.gateway.azure.com",
    )

    assert _prepare(environment, az) is True


def test_prepare_is_a_noop_when_no_route_is_published():
    az = FakeAz(published={"AI_GATEWAY_ENABLED": "false"})

    assert _prepare(_environment(), az) is False
    assert not az.commands("containerapp")


def test_prepare_distinguishes_unreadable_route_from_missing_route():
    class UnreadableConfigAz(FakeAz):
        def __call__(self, arguments, **kwargs):
            if arguments[:3] == ["appconfig", "kv", "list"]:
                if kwargs.get("allow_failure"):
                    return ""
                raise GatewayLifecycleError("App Configuration unavailable")
            return super().__call__(arguments, **kwargs)

    az = UnreadableConfigAz()
    with pytest.raises(GatewayLifecycleError, match="App Configuration unavailable"):
        _prepare(_environment(), az)

    assert not az.commands("appconfig", "kv", "set")
    assert not az.commands("containerapp")


def test_prepare_blocks_cleanup_if_direct_route_write_is_not_visible():
    class StaleRouteAz(FakeAz):
        def __call__(self, arguments, **kwargs):
            if arguments[:3] == ["appconfig", "kv", "set"] and "AI_GATEWAY_ENDPOINT" in arguments:
                return ""
            return super().__call__(arguments, **kwargs)

    az = StaleRouteAz(published={
        "AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com",
    })

    with pytest.raises(GatewayLifecycleError, match="Could not verify the published direct route"):
        _prepare(_environment(), az)

    assert not az.commands("containerapp")
    assert az.published["AI_GATEWAY_DRAIN_STATE"]


def test_prepare_fails_closed_when_fresh_replicas_are_not_confirmed():
    class StaleAz(FakeAz):
        def __call__(self, arguments, **kwargs):
            if arguments[:3] == ["containerapp", "replica", "list"]:
                self.calls.append(list(arguments))
                return json.dumps([{"properties": {"createdTime": "2000-01-01T00:00:00Z", "runningState": "Running"}}])
            return super().__call__(arguments, **kwargs)

    az = StaleAz(published={"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com"})

    with pytest.raises(GatewayLifecycleError, match="Timed out"):
        _prepare(_environment(), az)


def test_prepare_requires_operator_confirmation_without_restartable_callers():
    az = FakeAz(published={"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com"})

    with pytest.raises(GatewayLifecycleError, match="AI_GATEWAY_DIRECT_ROUTE_CONFIRMED"):
        _prepare(_environment(CONTAINER_APPS="[]"), az)
    assert az.published["AI_GATEWAY_ENABLED"] == "false"
    az = FakeAz(published={"AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com"})
    assert _prepare(_environment(CONTAINER_APPS="[]", AI_GATEWAY_DIRECT_ROUTE_CONFIRMED="true"), az) is True


def test_prepare_rejects_backend_subnet_without_container_apps_delegation():
    class UndelegatedAz(FakeAz):
        def __call__(self, arguments, **kwargs):
            if arguments[:3] == ["network", "vnet", "subnet"]:
                self.calls.append(list(arguments))
                return json.dumps({"id": SUBNET_ID, "delegations": []})
            return super().__call__(arguments, **kwargs)

    az = UndelegatedAz()

    with pytest.raises(GatewayLifecycleError, match="delegated only to Microsoft.App/environments"):
        _prepare(_new_mode(AI_GATEWAY_BACKEND_SUBNET_ID=SUBNET_ID), az)
    assert not [call for call in az.calls if call[:2] == ["network", "vnet"] and "update" in call]


def test_validate_backend_subnet_accepts_provider_verified_cross_subscription_id():
    network_subscription = "99999999-9999-9999-9999-999999999999"
    subnet_id = SUBNET_ID.replace(SUBSCRIPTION, network_subscription)
    vnet_id = VNET_ID.replace(SUBSCRIPTION, network_subscription)
    calls = []

    def run_az(arguments, **kwargs):
        calls.append(arguments)
        if arguments[:3] == ["network", "vnet", "subnet"]:
            return json.dumps({
                "id": subnet_id,
                "delegations": [{"serviceName": "Microsoft.App/environments"}],
            })
        if arguments[:3] == ["network", "vnet", "show"]:
            return json.dumps({"location": "eastus2"})
        raise AssertionError(f"Unexpected Azure CLI call: {arguments}")

    lifecycle.validate_backend_subnet(_environment(), subnet_id, run_az)

    assert calls == [
        ["network", "vnet", "subnet", "show", "--ids", subnet_id, "--output", "json"],
        ["network", "vnet", "show", "--ids", vnet_id, "--output", "json"],
    ]


def test_validate_backend_subnet_fails_closed_when_provider_denies_access():
    calls = []

    def denied(arguments, **kwargs):
        calls.append(arguments)
        raise GatewayLifecycleError("Azure CLI denied access to the supplied subnet.")

    with pytest.raises(GatewayLifecycleError, match="denied access"):
        lifecycle.validate_backend_subnet(_environment(), SUBNET_ID, denied)

    assert calls == [
        ["network", "vnet", "subnet", "show", "--ids", SUBNET_ID, "--output", "json"],
    ]


def _private_mode(**overrides):
    return _new_mode(**{
        "NETWORK_ISOLATION": "true",
        "AI_GATEWAY_BACKEND_SUBNET_ID": SUBNET_ID,
        "VNET_RESOURCE_ID": VNET_ID,
        **overrides,
    })


def test_managed_private_gateway_uses_and_persists_the_verified_foundation_subnet(monkeypatch):
    persisted = []
    monkeypatch.setattr(lifecycle, "_persist_managed_backend_subnet", persisted.append)
    subnet_id = f"{VNET_ID}/subnets/ai-gateway-subnet"
    az = FakeAz()

    assert reconcile(
        _private_mode(AI_GATEWAY_BACKEND_SUBNET_ID=""), SOURCE,
        provider="bicep", run_az=az, role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
    ) == "applied"

    assert persisted == [subnet_id]
    assert all(parameters["backendSubnetId"] == subnet_id for parameters in az.stack_parameters)
    assert az.commands("network", "vnet", "subnet")[0][4:] == ["--ids", subnet_id, "--output", "json"]


def test_terraform_reconcile_persists_a_verified_managed_subnet(monkeypatch):
    persisted = []
    monkeypatch.setattr(lifecycle, "_persist_managed_backend_subnet", persisted.append)
    subnet_id = f"{VNET_ID}/subnets/ai-gateway-subnet"
    az = FakeAz()

    assert _reconcile(
        _private_mode(AI_GATEWAY_BACKEND_SUBNET_ID=""), az, provider="terraform",
    ) == "unchanged"

    assert persisted == [subnet_id]
    assert az.commands("network", "vnet", "subnet")


def test_retained_managed_subnet_must_match_current_foundation_vnet():
    az = FakeAz()
    environment = _private_mode(
        AI_GATEWAY_BACKEND_SUBNET_ID="",
        AI_GATEWAY_MANAGED_SUBNET_ID=f"{VNET_ID}/subnets/other-subnet",
    )

    with pytest.raises(GatewayLifecycleError, match="does not match the current VNet"):
        _reconcile(environment, az)

    assert not az.commands("stack", "group", "create")


def test_prepare_blocks_hosted_with_private_new_gateway_before_route_changes():
    az = FakeAz(published={
        "AI_GATEWAY_ENABLED": "true", "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com",
    })

    with pytest.raises(GatewayLifecycleError, match="Hosted.*private AI Gateway"):
        _prepare(_private_mode(
            ORCHESTRATION_HOST="hosted",
            AI_GATEWAY_BACKEND_SUBNET_ID="",
        ), az)

    assert not az.commands("appconfig", "kv", "set")
    assert not az.commands("stack", "group", "delete")


def test_prepare_drains_hosted_sessions_across_pages_and_records_resume_state():
    class HostedSessionsAz(FakeAz):
        def __init__(self):
            super().__init__(published={
                "AI_GATEWAY_ENABLED": "true",
                "AI_GATEWAY_ENDPOINT": "https://gw.ai.gateway.azure.com",
                "ORCHESTRATION_HOST": "hosted",
                "APPLICATION_MODE": "both",
            })
            self.sessions = {
                "session-1": "active",
                "session-2": "creating",
            }
            self.list_pages = []

        def __call__(self, arguments, **kwargs):
            if arguments[:2] == ["rest", "--method"]:
                url = arguments[arguments.index("--url") + 1]
                if "/endpoint/sessions" in url:
                    self.calls.append(list(arguments))
                    if arguments[2] == "get" and "after=" not in url and url.endswith("limit=100"):
                        self.list_pages.append(url)
                        return json.dumps({
                            "data": [{"id": "session-1", "status": self.sessions["session-1"]}],
                            "has_more": True, "last_id": "session-1",
                        })
                    if arguments[2] == "get" and "after=session-1" in url:
                        self.list_pages.append(url)
                        return json.dumps({
                            "data": [{"id": "session-2", "status": self.sessions["session-2"]}],
                            "has_more": False, "last_id": "session-2",
                        })
                    if arguments[2] == "post":
                        session_id = "session-1" if "session-1:stop" in url else "session-2"
                        self.sessions[session_id] = "idle"
                        return ""
                    if arguments[2] == "get":
                        session_id = "session-1" if "/session-1?" in url else "session-2"
                        return json.dumps({"id": session_id, "status": self.sessions[session_id]})
            return super().__call__(arguments, **kwargs)

    az = HostedSessionsAz()
    environment = _environment(
        ORCHESTRATION_HOST="container_apps", APPLICATION_MODE="conversational",
        AZURE_AI_PROJECT_ENDPOINT=PROJECT_ENDPOINT,
        HOSTED_AGENT_BASE_URL="https://agent.test",
        HOSTED_WORKFLOW_BASE_URL="https://workflow.test",
    )

    with pytest.raises(GatewayLifecycleError, match="Independently verify every publication"):
        _prepare({**environment, "AI_GATEWAY_DIRECT_ROUTE_CONFIRMED": "true"}, az)

    state = json.loads(az.published["AI_GATEWAY_DRAIN_STATE"])
    assert state["publications"] == ["agent-app-orchestrator", "agent-app-orchestrator-workflow"]
    assert az.sessions == {"session-1": "idle", "session-2": "idle"}
    assert any("after=session-1" in url for url in az.list_pages)
    assert az.published["AI_GATEWAY_ENABLED"] == "false"
    assert any("ca-mcp" in call for call in az.commands("containerapp", "revision", "restart"))
    with pytest.raises(GatewayLifecycleError, match="previous AI_GATEWAY_DIRECT_ROUTE_CONFIRMED"):
        _prepare({**environment, "AI_GATEWAY_DIRECT_ROUTE_CONFIRMED": "true"}, az)
    with pytest.raises(GatewayLifecycleError, match="Independently verify every publication"):
        _prepare({**environment, "AI_GATEWAY_DIRECT_ROUTE_CONFIRMED": "false"}, az)
    assert _prepare({**environment, "AI_GATEWAY_DIRECT_ROUTE_CONFIRMED": "true"}, az) is True


def test_prepare_resumes_hosted_drain_after_partial_failure():
    class HostedSessionsAz(FakeAz):
        def __init__(self):
            super().__init__(published={
                "AI_GATEWAY_ENABLED": "false",
                "AI_GATEWAY_ENDPOINT": "",
                "AI_GATEWAY_DRAIN_STATE": json.dumps({
                    "version": 1, "host": "hosted",
                    "publications": ["agent-app-orchestrator"],
                    "gatewayEndpoint": "https://gw.ai.gateway.azure.com",
                }),
            })
            self.status = "active"

        def __call__(self, arguments, **kwargs):
            if arguments[:2] == ["rest", "--method"]:
                url = arguments[arguments.index("--url") + 1]
                if "/endpoint/sessions" in url:
                    self.calls.append(list(arguments))
                    if arguments[2] == "get" and url.endswith("limit=100"):
                        return json.dumps({
                            "data": [{"id": "session-1", "status": self.status}],
                            "has_more": False, "last_id": "session-1",
                        })
                    if arguments[2] == "post":
                        return ""
                    if arguments[2] == "get":
                        return json.dumps({"id": "session-1", "status": self.status})
            return super().__call__(arguments, **kwargs)

    az = HostedSessionsAz()
    environment = _environment(ORCHESTRATION_HOST="hosted", AZURE_AI_PROJECT_ENDPOINT=PROJECT_ENDPOINT)
    with pytest.raises(GatewayLifecycleError, match="Could not verify stopped Hosted session"):
        _prepare(environment, az)

    assert az.published["AI_GATEWAY_DRAIN_STATE"]
    az.status = "idle"
    with pytest.raises(GatewayLifecycleError, match="Independently verify every publication"):
        _prepare(environment, az)
    assert _prepare({**environment, "AI_GATEWAY_DIRECT_ROUTE_CONFIRMED": "true"}, az) is True
    assert az.published["AI_GATEWAY_DRAIN_STATE"]


@pytest.mark.parametrize(
    ("mode", "published", "expected"),
    [
        ("conversational", {"HOSTED_AGENT_BASE_URL": "https://agent.test"}, ["agent-app-orchestrator"]),
        ("both", {
            "HOSTED_AGENT_BASE_URL": "https://agent.test",
            "HOSTED_WORKFLOW_BASE_URL": "https://workflow.test",
        }, ["agent-app-orchestrator", "agent-app-orchestrator-workflow"]),
        ("both", {"HOSTED_AGENT_BASE_URL": "https://agent.test"}, ["agent-app-orchestrator"]),
        ("workflow", {}, []),
    ],
)
def test_reconcile_grants_each_published_hosted_identity_before_route_publication(
    monkeypatch, mode, published, expected,
):
    discovered = []
    applied = []

    class Plan:
        gateway_mode = "new"

    monkeypatch.setattr(
        lifecycle.hosted_access, "discover",
        lambda environment, *, name, run: discovered.append(name) or Plan(),
    )
    monkeypatch.setattr(lifecycle.hosted_access, "apply", lambda plan, *, run: applied.append(plan))
    environment = {
        **_environment(
            ORCHESTRATION_HOST="hosted", APPLICATION_MODE=mode,
            AI_GATEWAY_ENABLED="true", AI_GATEWAY_MODE="new",
            AI_GATEWAY_NAME="gateway",
        ),
        **published,
    }

    assert _reconcile(environment, FakeAz(), provider="terraform") == "unchanged"

    assert discovered == expected
    assert len(applied) == len(expected)


def test_hosted_reconcile_uses_access_cli_for_typed_rbac_errors(monkeypatch):
    def access_cli(arguments):
        raise lifecycle.hosted_access.AzureCommandError("PrincipalNotFound")

    def discover(environment, *, name, run):
        with pytest.raises(lifecycle.hosted_access.AzureCommandError) as error:
            run(["role", "assignment", "create"])
        assert error.value.code == "PrincipalNotFound"
        return object()

    monkeypatch.setattr(lifecycle.hosted_access, "run_az", access_cli)
    monkeypatch.setattr(lifecycle.hosted_access, "discover", discover)
    monkeypatch.setattr(lifecycle.hosted_access, "apply", lambda plan, *, run: ())
    environment = _new_mode(
        ORCHESTRATION_HOST="hosted", HOSTED_AGENT_BASE_URL="https://agent.test",
    )

    lifecycle._reconcile_published_hosted_access(
        environment, {"aiGatewayEnabled": True}, lifecycle._run_az,
    )


@pytest.mark.parametrize("public_access", ["Disabled", None])
def test_prepare_blocks_hosted_with_private_or_unknown_existing_gateway(public_access):
    shared_gateway_id = GATEWAY_ID.replace("/gateway", "/shared")

    class GatewayStatusAz(FakeAz):
        def __call__(self, arguments, **kwargs):
            if arguments[:2] == ["resource", "show"] and "--query" in arguments:
                self.calls.append(list(arguments))
                return json.dumps({
                    "id": shared_gateway_id,
                    "type": "Microsoft.ApiManagement/aigateways",
                    "publicNetworkAccess": public_access,
                })
            return super().__call__(arguments, **kwargs)

    environment = _environment(
        ORCHESTRATION_HOST="hosted",
        AI_GATEWAY_ENABLED="true",
        AI_GATEWAY_MODE="existing",
        AI_GATEWAY_RESOURCE_ID=shared_gateway_id,
        AI_GATEWAY_ENDPOINT="https://shared.ai.gateway.azure.com",
    )
    az = GatewayStatusAz()

    with pytest.raises(GatewayLifecycleError, match="Hosted.*public AI Gateway"):
        _prepare(environment, az)

    assert not az.commands("appconfig", "kv", "set")


@pytest.mark.parametrize("control_plane_only", [False, True])
def test_private_new_mode_creates_endpoint_first_then_the_cluster_dns_zone(control_plane_only):
    az = FakeAz()

    assert reconcile(
        _private_mode(), SOURCE, provider="bicep", run_az=az, role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
        control_plane_only=control_plane_only,
    ) == "applied"

    first, second = az.stack_parameters
    for parameters in (first, second):
        assert parameters["privateEndpointSubnetId"] == PE_SUBNET_ID
        assert parameters["privateEndpointName"] == "pe-gateway"
        assert parameters["privateDnsZoneVnetId"] == VNET_ID
        assert parameters["manageDnsZoneGroup"] is True
    assert "privateDnsZoneName" not in first
    assert second["privateDnsZoneName"] == PRIVATE_ZONE
    assert first["existingPrivateDnsZoneResourceId"] == second["existingPrivateDnsZoneResourceId"] == ""
    assert not any(call[:2] == ["network", "vnet"] and "create" in call for call in az.calls)
    if control_plane_only:
        assert not az.commands("appconfig")
        assert az.role_parameters


def test_private_gateway_creates_no_zone_when_azure_policy_manages_dns():
    az = FakeAz()

    reconcile(
        _private_mode(POLICY_MANAGED_PRIVATE_DNS="true"), SOURCE, provider="bicep", run_az=az,
        role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
    )

    assert all("privateDnsZoneName" not in parameters for parameters in az.stack_parameters)
    assert all(parameters["manageDnsZoneGroup"] is False for parameters in az.stack_parameters)
    assert not any(call[:1] == ["rest"] and "privateLinkResources" in call[4] for call in az.calls)


def test_private_gateway_links_an_existing_dns_zone_without_creating_one():
    az = FakeAz()
    zone = (
        "/subscriptions/00000000-0000-0000-0000-000000000009/resourceGroups/rg-hub-dns/providers/"
        f"Microsoft.Network/privateDnsZones/{PRIVATE_ZONE}"
    )

    reconcile(
        _private_mode(EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID=zone), SOURCE, provider="bicep", run_az=az,
        role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
    )

    first, second = az.stack_parameters
    assert first["existingPrivateDnsZoneResourceId"] == ""
    assert second["existingPrivateDnsZoneResourceId"] == zone
    assert all("privateDnsZoneName" not in parameters for parameters in az.stack_parameters)


def test_existing_dns_zone_must_match_the_gateway_cluster_zone():
    az = FakeAz()
    zone = (
        "/subscriptions/00000000-0000-0000-0000-000000000009/resourceGroups/rg-hub-dns/providers/"
        "Microsoft.Network/privateDnsZones/privatelink.westus-01.ai.gateway.azure.com"
    )

    with pytest.raises(GatewayLifecycleError, match=PRIVATE_ZONE.replace(".", r"\.")):
        reconcile(
            _private_mode(EXISTING_PRIVATE_DNS_ZONE_AI_GATEWAY_RESOURCE_ID=zone), SOURCE, provider="bicep", run_az=az,
            role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
        )
    assert all(parameters["existingPrivateDnsZoneResourceId"] == "" for parameters in az.stack_parameters)

def test_private_gateway_never_creates_a_missing_private_endpoint_subnet():
    az = FakeAz()
    az.subnets = set()

    with pytest.raises(GatewayLifecycleError, match="never creates it"):
        reconcile(
            _private_mode(), SOURCE, provider="bicep", run_az=az, role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
        )
    assert az.stack_parameters == []


def test_disable_deletes_the_gateway_with_its_own_private_ingress():
    az = FakeAz(stack_resources=[
        GATEWAY_ID, PE_ID, f"{PE_ID}/privateDnsZoneGroups/aiGatewayDnsZoneGroup",
        f"{ZONE_GROUP}/providers/Microsoft.Network/privateDnsZones/{PRIVATE_ZONE}",
        f"{ZONE_GROUP}/providers/Microsoft.Network/privateDnsZones/{PRIVATE_ZONE}/virtualNetworkLinks/gateway-aigw-link",
    ], gateway=True)

    assert reconcile(
        _environment(), {}, provider="bicep", run_az=az, role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
    ) == "deleted"


@pytest.mark.parametrize(
    "resource",
    [
        f"{ZONE_GROUP}/providers/Microsoft.Network/privateEndpoints/pe-other",
        f"{ZONE_GROUP}/providers/Microsoft.Network/privateDnsZones/privatelink.openai.azure.com",
    ],
)
def test_stack_with_foreign_private_network_resources_is_never_deleted(resource):
    az = FakeAz(stack_resources=[GATEWAY_ID, resource], gateway=True)

    with pytest.raises(GatewayLifecycleError, match="refusing deletion"):
        reconcile(_environment(), {}, provider="bicep", run_az=az, role_guids=ROLE_GUIDS, repo_root=find_repo_root())
    assert not any(call[:3] == ["stack", "group", "delete"] for call in az.calls)


@pytest.mark.parametrize("state", ["Pending", "NotRegistered", None])
def test_private_gateway_requires_the_approved_private_endpoint_feature(state):
    az = FakeAz()
    az.feature_state = state

    with pytest.raises(GatewayLifecycleError, match="AllowPrivateEndpoints"):
        reconcile(
            _private_mode(), SOURCE, provider="bicep", run_az=az, role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
        )
    assert az.stack_parameters == []


def _no_sleep(seconds):
    return None


def test_new_gateway_exports_telemetry_without_payloads_to_the_workload_workspace(monkeypatch):
    monkeypatch.setattr(lifecycle.time, "sleep", _no_sleep)
    az = FakeAz()

    reconcile(
        _new_mode(LOG_ANALYTICS_RESOURCE_ID=LAW_ID), SOURCE, provider="bicep", run_az=az,
        role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
    )

    assert all(parameters["telemetryWorkspaceId"] == LAW_ID for parameters in az.stack_parameters)
    assert az.telemetry_roles == 1
    (exporter,) = az.exporters
    properties = exporter["properties"]
    assert properties["payloadCapture"] is False
    assert properties["authentication"] == {"managedIdentity": {"resource": "https://monitor.azure.com"}}
    assert properties["openTelemetry"]["logsEndpoint"] == {"url": "https://dce/logs"}
    assert {attribute["source"]["value"] for attribute in properties["telemetry"]["attributes"]} == {
        "tid", "oid", "appid", "azp"}


def test_telemetry_reuses_the_role_and_waits_for_endpoints_and_role_propagation(monkeypatch):
    monkeypatch.setattr(lifecycle.time, "sleep", _no_sleep)
    az = FakeAz()
    az.otlp_ready_after = 2
    az.telemetry_role_visibility_delay = 2
    az.monitor_state = "NotRegistered"

    reconcile(
        _new_mode(LOG_ANALYTICS_RESOURCE_ID=LAW_ID), SOURCE, provider="bicep", run_az=az,
        role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
    )

    assert len(az.commands("role", "assignment", "create")) == 1
    assert az.commands("provider", "register")
    assert len(az.exporters) == 1
    assert len(az.commands("role", "assignment", "list")) == 3
    assert az.exporter_put_count == 1


def test_telemetry_fails_clearly_when_endpoints_never_appear(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(lifecycle.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lifecycle.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    az = FakeAz()
    az.otlp_ready_after = 10_000

    with pytest.raises(GatewayLifecycleError, match="no OTLP endpoints"):
        reconcile(
            _new_mode(LOG_ANALYTICS_RESOURCE_ID=LAW_ID), SOURCE, provider="bicep", run_az=az,
            role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
        )
    assert az.exporters == []


def test_telemetry_exporter_write_is_single_attempt_and_verified():
    az = FakeAz()
    az.telemetry_roles = 1

    lifecycle.connect_telemetry(
        _new_mode(LOG_ANALYTICS_RESOURCE_ID=LAW_ID),
        "gateway",
        ORCHESTRATOR_PRINCIPAL,
        az,
        sleep=_no_sleep,
    )

    assert az.exporter_put_count == 1
    assert az.commands("rest", "--method", "get")[-1][4].startswith(
        f"{GATEWAY_ID}/workspaces/default/telemetryExporters/"
    )


@pytest.mark.parametrize("environment", [
    {"AI_GATEWAY_TELEMETRY_ENABLED": "false", "LOG_ANALYTICS_RESOURCE_ID": LAW_ID},
    {},
])
def test_no_telemetry_without_a_workspace_or_when_turned_off(environment):
    az = FakeAz()

    reconcile(_new_mode(**environment), SOURCE, provider="bicep", run_az=az,
              role_guids=ROLE_GUIDS, repo_root=find_repo_root())

    assert all(parameters["telemetryWorkspaceId"] == "" for parameters in az.stack_parameters)
    assert az.exporters == [] and not az.commands("role", "assignment")


def test_terraform_gateway_telemetry_is_connected_by_the_shared_lifecycle(monkeypatch):
    monkeypatch.setattr(lifecycle.time, "sleep", _no_sleep)
    az = FakeAz(gateway=True)

    assert reconcile(
        _new_mode(LOG_ANALYTICS_RESOURCE_ID=LAW_ID), {}, provider="terraform", run_az=az,
        role_guids=ROLE_GUIDS, repo_root=find_repo_root(),
    ) == "unchanged"

    assert len(az.exporters) == 1 and not az.commands("stack")


def test_disable_deletes_the_gateway_with_its_own_telemetry_component():
    az = FakeAz(stack_resources=[GATEWAY_ID, INSIGHTS_ID])

    assert _reconcile(_environment(), az) == "deleted"


def test_stack_with_another_telemetry_component_is_never_deleted():
    az = FakeAz(stack_resources=[GATEWAY_ID, INSIGHTS_ID.replace("gateway-insights", "shared-insights")])

    with pytest.raises(GatewayLifecycleError, match="refusing deletion"):
        _reconcile(_environment(), az)
    assert not az.commands("stack", "group", "delete")
