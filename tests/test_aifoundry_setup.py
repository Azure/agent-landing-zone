"""Foundry RAI policies, blocklist recovery and evaluation keys."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError, ServiceRequestError, ServiceResponseError
from azure.mgmt.cognitiveservices import CognitiveServicesManagementClient
from azure.mgmt.cognitiveservices.models import Deployment, DeploymentProperties, DeploymentModel, Sku

from config.aifoundry import setup


class FoundrySdkCompatibilityTests(unittest.TestCase):
    def test_blocklist_models_preserve_description_pattern_and_regex(self):
        sdk = CognitiveServicesManagementClient(Mock(), "subscription")
        self.addCleanup(sdk.close)
        with (
            patch.object(sdk.rai_blocklists, "create_or_update") as create,
            patch.object(sdk.rai_blocklist_items, "list", return_value=[
                SimpleNamespace(name="old-item"),
            ]),
            patch.object(sdk.rai_blocklist_items, "begin_delete") as delete,
            patch.object(sdk.rai_blocklist_items, "create_or_update") as create_item,
        ):
            delete.return_value.result.side_effect = lambda: create_item.assert_called_once()
            setup.configure_blocklist(sdk, "group", "account", {
                "description": "Blocked terms",
                "blocklistItems": [{"pattern": "blocked.*", "isRegex": True}],
            }, "blocklist")
        self.assertEqual(
            create.call_args.kwargs["rai_blocklist"].as_dict(),
            {"properties": {"description": "Blocked terms"}},
        )
        delete.assert_called_once_with(
            resource_group_name="group", account_name="account",
            rai_blocklist_name="blocklist", rai_blocklist_item_name="old-item",
            retry_total=0,
        )
        delete.return_value.result.assert_called_once_with()
        self.assertEqual(
            create_item.call_args.kwargs["rai_blocklist_item"].as_dict(),
            {"properties": {"pattern": "blocked.*", "isRegex": True}},
        )

    def test_stale_items_are_deleted_only_after_replacements_exist(self):
        client = Mock()
        client.rai_blocklist_items.list.return_value = [SimpleNamespace(name="old-item")]
        client.rai_blocklist_items.begin_delete.return_value.result.side_effect = RuntimeError(
            "deletion failed"
        )
        with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit) as error:
            setup.configure_blocklist(client, "group", "account", {
                "blocklistItems": [{"pattern": "replacement"}],
            }, "blocklist", "warn")
        self.assertEqual(error.exception.code, 1)
        client.rai_blocklist_items.create_or_update.assert_called_once()
        client.rai_blocklists.get.assert_not_called()

    def test_policy_association_preserves_deployment_model_and_capacity(self):
        sdk = CognitiveServicesManagementClient(Mock(), "subscription")
        self.addCleanup(sdk.close)
        deployment = Deployment(
            sku=Sku(name="GlobalStandard", capacity=10),
            properties=DeploymentProperties(
                model=DeploymentModel(format="OpenAI", name="gpt-4", version="test-version"),
                rai_policy_name="old-policy",
            ),
        )
        with (
            patch.object(sdk.rai_policies, "create_or_update") as policy,
            patch.object(sdk.deployments, "get", return_value=deployment),
            patch.object(sdk.deployments, "begin_create_or_update") as update,
        ):
            name = setup.configure_policy(sdk, "group", "account", {
                "name": "policy",
                "properties": {
                    "mode": "blocking",
                    "promptBlocklists": [{"blocklistName": "blocklist", "blocking": True}],
                    "contentFilters": [{
                        "name": "Hate", "source": "prompt", "allowedContentLevel": "high",
                    }],
                },
            }, "blocklist", "policy")
            setup.associate_policy_to_deployment(sdk, "group", "account", "chat", name)
        self.assertEqual(policy.call_args.kwargs["rai_policy"]["properties"], {
            "mode": "Blocking",
            "customBlocklists": [{
                "blocklistName": "blocklist", "blocking": True, "source": "Prompt",
            }],
            "contentFilters": [{
                "name": "Hate", "source": "Prompt", "severityThreshold": "High",
            }],
        })
        expected = deployment.as_dict()
        expected["properties"]["raiPolicyName"] = "policy"
        update.assert_called_once_with(
            resource_group_name="group", account_name="account",
            deployment_name="chat", deployment=expected,
        )
        self.assertEqual(expected["sku"]["capacity"], 10)
        self.assertEqual(expected["properties"]["model"]["name"], "gpt-4")
        update.return_value.result.assert_called_once_with()


def http_error(status: int, code: str = "InternalServerError") -> HttpResponseError:
    response = Mock(status_code=status, reason="Blocklist request failed for custom-term")
    response.text.return_value = json.dumps({"error": {"code": code, "message": response.reason}})
    error_type = ResourceNotFoundError if status == 404 else HttpResponseError
    return error_type(response=response)


class BlocklistResilienceTests(unittest.TestCase):
    EMPTY = {"blocklistItems": [{"pattern": ""}]}
    TERMS = {"blocklistItems": [{"pattern": "blocked"}]}

    def setUp(self):
        self.client = Mock()
        self.client.rai_blocklist_items.list.return_value = []
        self.client.rai_blocklists.get.return_value = SimpleNamespace(name="blocklist")
        self.sleep = Mock()

    def configure(self, definition, mode="auto"):
        return setup.configure_blocklist(
            self.client, "group", "account", definition, "blocklist", mode, sleep=self.sleep,
        )

    def test_transient_failure_recovers_without_a_warning(self):
        for failure in (http_error(500), http_error(408, "RequestTimeout"), http_error(429, "TooManyRequests"),
                        ServiceRequestError("Connection reset"), ServiceResponseError("Read timed out")):
            with self.subTest(failure=failure), self.assertLogs(level="INFO") as logs:
                self.sleep.reset_mock()
                self.client.rai_blocklists.create_or_update.side_effect = [failure, None]
                self.assertEqual(self.configure(self.TERMS), "applied")
                self.sleep.assert_called_once_with(30)
                self.assertTrue(all(
                    call.kwargs["retry_total"] == 0
                    for call in self.client.rai_blocklists.create_or_update.call_args_list
                ))
                self.assertEqual(
                    self.client.rai_blocklist_items.create_or_update.call_args.kwargs["retry_total"],
                    0,
                )
                self.assertEqual(
                    self.client.rai_blocklist_items.list.call_args.kwargs["retry_total"],
                    0,
                )
                self.assertNotIn(setup.BLOCKLIST_DEGRADED_MARKER, "\n".join(logs.output))

    def test_confirmed_absent_list_without_terms_is_not_applied_with_a_warning(self):
        self.client.rai_blocklists.create_or_update.side_effect = http_error(500)
        self.client.rai_blocklists.get.side_effect = http_error(404, "ResourceNotFound")
        with self.assertLogs(level="WARNING") as logs:
            self.assertEqual(self.configure(self.EMPTY), "not-applied")
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [30, 90])
        self.assertEqual(self.client.rai_blocklists.create_or_update.call_count, 3)
        self.assertEqual(
            self.client.rai_blocklists.get.call_args.kwargs["retry_total"],
            0,
        )
        output = "\n".join(logs.output)
        self.assertIn("RAI_BLOCKLIST_DEGRADED state=not-applied blocklist=blocklist", output)
        self.assertIn("Content filters remain active", output)

    def test_existing_list_is_preserved_when_items_fail_midway(self):
        self.client.rai_blocklist_items.list.return_value = [SimpleNamespace(name="old-item")]
        self.client.rai_blocklist_items.create_or_update.side_effect = http_error(503)
        with self.assertLogs(level="WARNING") as logs:
            self.assertEqual(self.configure(self.TERMS, "warn"), "preserved")
        self.client.rai_blocklist_items.begin_delete.assert_not_called()
        output = "\n".join(logs.output)
        self.assertIn("RAI_BLOCKLIST_DEGRADED state=preserved", output)
        self.assertIn("keeps using the existing list", output)

    def test_unknown_list_state_is_not_treated_as_absent(self):
        self.client.rai_blocklists.create_or_update.side_effect = http_error(500)
        self.client.rai_blocklists.get.side_effect = http_error(500)
        with self.assertLogs(level="ERROR") as logs, self.assertRaises(SystemExit) as error:
            self.configure(self.EMPTY)
        self.assertEqual(error.exception.code, 1)
        output = "\n".join(logs.output)
        self.assertIn("could not be confirmed", output)
        self.assertNotIn(setup.BLOCKLIST_DEGRADED_MARKER, output)

    def test_permanent_status_overrides_transient_error_code_even_in_warn_mode(self):
        for status in (400, 401, 403, 404, 409):
            with self.subTest(status=status):
                self.client.rai_blocklists.create_or_update.side_effect = http_error(status)
                with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit):
                    self.configure(self.EMPTY, "warn")
                self.sleep.assert_not_called()
                self.client.rai_blocklists.get.assert_not_called()

    def test_invalid_failure_mode_is_rejected(self):
        for value in ("ignore", ""):
            with (
                self.subTest(value=value), patch.dict("os.environ", {"RAI_BLOCKLIST_ON_FAILURE": value}),
                self.assertLogs(level="ERROR"), self.assertRaises(SystemExit),
            ):
                setup.blocklist_failure_mode()
        with patch.dict("os.environ", {"RAI_BLOCKLIST_ON_FAILURE": " Warn "}):
            self.assertEqual(setup.blocklist_failure_mode(), "warn")

    def test_policy_omits_only_the_absent_blocklist_and_keeps_filters(self):
        self.client.rai_policies.create_or_update.return_value = None
        filters = [{"name": "hate", "source": "prompt", "allowedContentLevel": "medium"}]
        setup.configure_policy(self.client, "group", "account", {
            "name": "policy",
            "properties": {
                "contentFilters": filters,
                "promptBlocklists": [{"blocklistName": "blocklist"}, {"blocklistName": "other"}],
                "completionBlocklists": [{"blocklistName": "blocklist"}],
                "customBlocklists": [{"blocklistName": "additional", "source": "Completion"}],
            },
        }, "blocklist", "policy", include_blocklist=False)
        properties = self.client.rai_policies.create_or_update.call_args.kwargs["rai_policy"]["properties"]
        self.assertEqual(properties["customBlocklists"], [
            {"blocklistName": "other", "source": "Prompt"},
            {"blocklistName": "additional", "source": "Completion"},
        ])
        self.assertEqual(properties["contentFilters"][0]["severityThreshold"], "Medium")


class BlocklistHookTests(unittest.TestCase):
    """Run main through the real retry, policy and model association paths, offline."""

    def setUp(self):
        self.env = self.enterContext(patch.dict("os.environ", clear=True))
        self.enterContext(patch.object(setup, "BLOCKLIST_RETRY_DELAYS_SECONDS", (0, 0)))
        self.enterContext(patch.object(setup, "load_setup_settings", return_value={
            "DEPLOY_AI_FOUNDRY": "true", "SUBSCRIPTION_ID": "sub",
            "AZURE_RESOURCE_GROUP": "group", "AI_FOUNDRY_ACCOUNT_NAME": "foundry",
            "MODEL_DEPLOYMENTS": [{"canonical_name": "GPT_MODEL", "name": "chat"}],
        }))
        self.enterContext(patch.object(setup, "get_azure_credential"))
        self.client = self.enterContext(patch.object(setup, "CognitiveServicesManagementClient")).return_value
        self.client.accounts.get.return_value.properties.disable_local_auth = True
        self.client.deployments.get.return_value.as_dict.return_value = {"properties": {}}
        self.lists = self.client.rai_blocklists
        self.lists.create_or_update.side_effect = http_error(500)
        self.lists.get.side_effect = http_error(404, "ResourceNotFound")

    def use_terms(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "terms.json"
        path.write_text(json.dumps({
            "blocklistname": "{{BlocklistName}}", "blocklistItems": [{"pattern": "custom-term"}],
        }), encoding="utf-8")
        self.enterContext(patch.object(setup, "RAI_BLOCKLIST_JSON_FILE", str(path)))

    def assert_hook_continues(self, state):
        with self.assertLogs(level="INFO") as logs:
            setup.main()
        self.assertEqual(self.lists.create_or_update.call_count, 3)
        self.lists.get.assert_called_once_with(
            "group", "foundry", setup.BLOCKLIST_NAME, retry_total=0,
        )
        output = "\n".join(logs.output)
        self.assertIn(f"RAI_BLOCKLIST_DEGRADED state={state}", output)
        self.assertIn("HTTP 500: InternalServerError", output)
        self.assertIn("azd hooks run postprovision", output)
        self.assertIn("finished with a warning", output)
        self.assertNotIn("RAI blocklist, policy, and deployment association complete.", output)
        self.client.rai_policies.create_or_update.assert_called_once()
        policy = self.client.rai_policies.create_or_update.call_args.kwargs
        props = policy["rai_policy"]["properties"]
        if state == "preserved":
            self.assertEqual(props["customBlocklists"], [
                {"blocklistName": setup.BLOCKLIST_NAME, "blocking": True, "source": source}
                for source in ("Prompt", "Completion")
            ])
        else:
            self.assertNotIn("customBlocklists", props)
        self.assertEqual(
            {(f["name"], f["source"]) for f in props["contentFilters"] if f["enabled"] and f["blocking"]},
            {(name, source) for source in ("Prompt", "Completion")
             for name in ("hate", "sexual", "selfharm", "violence")},
        )
        update = self.client.deployments.begin_create_or_update
        update.assert_called_once_with(
            resource_group_name="group", account_name="foundry", deployment_name="chat",
            deployment={"properties": {"raiPolicyName": policy["rai_policy_name"]}},
        )
        update.return_value.result.assert_called_once_with()
        return output

    def assert_hook_stops_before_policy(self):
        with self.assertLogs(level="WARNING") as logs, self.assertRaises(SystemExit) as error:
            setup.main()
        self.assertEqual(error.exception.code, 1)
        self.assertEqual(self.lists.create_or_update.call_count, 3)
        self.assertNotIn("RAI_BLOCKLIST_DEGRADED", "\n".join(logs.output))
        self.client.rai_policies.create_or_update.assert_not_called()
        self.client.deployments.begin_create_or_update.assert_not_called()

    def test_default_auto_empty_list_omits_references_after_confirmed_404(self):
        self.assert_hook_continues("not-applied")

    def test_default_auto_keeps_existing_list_even_with_empty_definition(self):
        self.lists.get.side_effect = None
        self.lists.get.return_value = SimpleNamespace(name=setup.BLOCKLIST_NAME)
        self.assert_hook_continues("preserved")

    def test_auto_with_terms_stops_after_retries(self):
        self.env["RAI_BLOCKLIST_ON_FAILURE"] = "auto"
        self.use_terms()
        self.assert_hook_stops_before_policy()
        self.lists.get.assert_not_called()

    def test_fail_stops_even_with_empty_list_after_retries(self):
        self.env["RAI_BLOCKLIST_ON_FAILURE"] = "fail"
        self.assert_hook_stops_before_policy()
        self.lists.get.assert_not_called()

    def test_warn_with_terms_reports_missing_protection_after_confirmed_404(self):
        self.env["RAI_BLOCKLIST_ON_FAILURE"] = "warn"
        self.use_terms()
        output = self.assert_hook_continues("not-applied")
        self.assertIn("1 configured term(s) are not enforced", output)
        self.assertNotIn("custom-term", output)

    def test_rerun_after_recovery_reapplies_terms_and_references(self):
        self.env["RAI_BLOCKLIST_ON_FAILURE"] = "warn"
        self.use_terms()
        self.assert_hook_continues("not-applied")
        self.client.reset_mock()
        self.lists.create_or_update.side_effect = None
        self.client.rai_blocklist_items.list.return_value = []
        with self.assertLogs(level="INFO") as logs:
            setup.main()
        self.assertNotIn("RAI_BLOCKLIST_DEGRADED", "\n".join(logs.output))
        self.client.rai_blocklist_items.create_or_update.assert_called_once()
        props = self.client.rai_policies.create_or_update.call_args.kwargs["rai_policy"]["properties"]
        self.assertEqual([ref["source"] for ref in props["customBlocklists"]], ["Prompt", "Completion"])
        self.client.deployments.begin_create_or_update.return_value.result.assert_called_once_with()

    def test_warn_preserves_existing_list_for_prompt_and_completion(self):
        self.env["RAI_BLOCKLIST_ON_FAILURE"] = "warn"
        self.use_terms()
        self.lists.get.side_effect = None
        self.lists.get.return_value = SimpleNamespace(name=setup.BLOCKLIST_NAME)
        self.assert_hook_continues("preserved")
        self.client.rai_blocklist_items.begin_delete.assert_not_called()

    def test_warn_stops_when_get_cannot_confirm_the_list(self):
        self.env["RAI_BLOCKLIST_ON_FAILURE"] = "warn"
        for response in (None, SimpleNamespace(name="other"), http_error(404, "ParentResourceNotFound"),
                         http_error(403, "Forbidden"), http_error(503, "ServiceUnavailable")):
            with self.subTest(response=response):
                self.client.reset_mock()
                self.lists.get.side_effect = response if isinstance(response, Exception) else None
                self.lists.get.return_value = response
                self.assert_hook_stops_before_policy()

    def test_policy_failure_after_a_degraded_blocklist_still_stops_setup(self):
        self.client.rai_policies.create_or_update.side_effect = http_error(500)
        with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit) as error:
            setup.main()
        self.assertEqual(error.exception.code, 1)
        self.client.deployments.begin_create_or_update.assert_not_called()

    def test_association_failure_after_a_degraded_blocklist_still_stops_setup(self):
        self.client.deployments.begin_create_or_update.return_value.result.side_effect = http_error(500)
        with self.assertLogs(level="INFO") as logs, self.assertRaises(SystemExit) as error:
            setup.main()
        self.assertEqual(error.exception.code, 1)
        self.assertNotIn("finished with a warning", "\n".join(logs.output))


class FoundryEvaluationKeyTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.accounts.get.return_value = SimpleNamespace(
            properties=SimpleNamespace(disable_local_auth=False)
        )
        self.client.accounts.list_keys.return_value = SimpleNamespace(key1="test-key")
        self.vault_patch = patch.object(setup, "KeyVaultClient")
        self.vault = self.vault_patch.start()
        self.addCleanup(self.vault_patch.stop)

    def inject(self):
        return setup.add_ai_foundry_account_api_key_to_key_vault(
            self.client, "test-group", "test-foundry",
            "https://test-vault.vault.azure.net/", "evaluationsModelApiKey",
        )

    def test_disabled_local_auth_never_reads_or_stores_a_key(self):
        self.client.accounts.get.return_value.properties.disable_local_auth = True
        with self.assertLogs(level="INFO") as logs:
            self.assertFalse(self.inject())
        self.assertIn("Use Microsoft Entra ID", "\n".join(logs.output))
        self.client.accounts.list_keys.assert_not_called()
        self.vault.assert_not_called()

    def test_enabled_local_auth_preserves_key_injection(self):
        with self.assertLogs(level="INFO") as logs:
            self.assertTrue(self.inject())
        self.client.accounts.get.assert_called_once_with("test-group", "test-foundry")
        self.client.accounts.list_keys.assert_called_once_with("test-group", "test-foundry")
        self.vault.return_value.set_secret.assert_called_once_with(
            "evaluationsModelApiKey", "test-key"
        )
        output = "\n".join(logs.output)
        self.assertIn("Evaluation API key stored in Key Vault", output)
        self.assertNotIn("test-key", output)

    def test_failure_messages_never_echo_the_key_value(self):
        self.vault.return_value.set_secret.side_effect = RuntimeError(
            "vault rejected value test-key for test-key"
        )
        with self.assertLogs(level="ERROR") as logs, self.assertRaises(SystemExit):
            self.inject()
        output = "\n".join(logs.output)
        self.assertNotIn("test-key", output)
        self.assertIn("vault rejected value [REDACTED] for [REDACTED]", output)

    def test_read_and_write_failures_are_not_reported_as_success(self):
        for boundary in (
            self.client.accounts.get,
            self.client.accounts.list_keys,
            self.vault.return_value.set_secret,
        ):
            with self.subTest(boundary=boundary):
                boundary.side_effect = RuntimeError("boundary unavailable")
                with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit) as error:
                    self.inject()
                self.assertEqual(error.exception.code, 1)
                boundary.side_effect = None

    def test_empty_key_is_rejected_before_vault_write(self):
        self.client.accounts.list_keys.return_value.key1 = ""
        with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit):
            self.inject()
        self.vault.assert_not_called()

    def test_missing_vault_never_falls_back_to_store_discovery(self):
        with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit):
            setup.add_ai_foundry_account_api_key_to_key_vault(
                self.client, "test-group", "test-foundry", None, "evaluationsModelApiKey",
            )
        self.client.accounts.list_keys.assert_not_called()
        self.vault.assert_not_called()

    def test_store_free_setup_performs_rai_and_evaluation_operations(self):
        settings = {
            "SUBSCRIPTION_ID": "sub", "AZURE_RESOURCE_GROUP": "group",
            "AI_FOUNDRY_ACCOUNT_NAME": "foundry",
            "KEY_VAULT_URI": "https://vault.vault.azure.net/",
            "MODEL_DEPLOYMENTS": [
                {"canonical_name": "GPT_MODEL", "name": "native-chat"},
                {"canonical_name": "CHAT_DEPLOYMENT_NAME", "name": "selected-chat"},
            ],
        }
        with (
            patch.object(setup, "load_setup_settings", return_value=settings),
            patch.object(setup, "get_azure_credential"),
            patch.object(setup, "CognitiveServicesManagementClient", return_value=self.client),
            patch.object(setup, "AzureAppConfigurationClient") as store,
            patch.object(setup, "configure_blocklist") as blocklist,
            patch.object(setup, "configure_policy", return_value="policy"),
            patch.object(setup, "associate_policy_to_deployment") as associate,
        ):
            setup.main()
        store.assert_not_called()
        blocklist.assert_called_once()
        associate.assert_called_once_with(self.client, "group", "foundry", "selected-chat", "policy")
        self.vault.return_value.set_secret.assert_called_once_with("evaluationsModelApiKey", "test-key")

    def test_disabled_foundry_needs_no_account_models_or_credentials(self):
        with (
            patch.object(setup, "load_setup_settings", return_value={"DEPLOY_AI_FOUNDRY": "false"}),
            patch.object(setup, "get_azure_credential") as credential,
            patch.object(setup, "CognitiveServicesManagementClient") as client,
            patch.object(setup, "configure_blocklist") as blocklist,
        ):
            setup.main()
        credential.assert_not_called()
        client.assert_not_called()
        blocklist.assert_not_called()
        self.vault.assert_not_called()

    def test_selected_foundry_without_account_does_not_report_success(self):
        with (
            patch.object(setup, "load_setup_settings", return_value={
                "DEPLOY_AI_FOUNDRY": "true", "SUBSCRIPTION_ID": "sub",
                "AZURE_RESOURCE_GROUP": "group",
            }),
            patch.object(setup, "get_azure_credential"),
            self.assertRaises(KeyError),
        ):
            setup.main()
        self.vault.assert_not_called()

    def test_native_fallback_chat_model_receives_selected_rai_policy(self):
        settings = {
            "DEPLOY_AI_FOUNDRY": "true", "SUBSCRIPTION_ID": "sub",
            "AZURE_RESOURCE_GROUP": "group", "AI_FOUNDRY_ACCOUNT_NAME": "foundry",
            "MODEL_DEPLOYMENTS": [
                {"canonical_name": "GPT_MODEL", "name": "gpt-5-nano"},
                {"canonical_name": "EMBEDDING_MODEL", "name": "text-embedding-3-large"},
            ],
        }
        self.client.accounts.get.return_value.properties.disable_local_auth = True
        with (
            patch.object(setup, "load_setup_settings", return_value=settings),
            patch.object(setup, "get_azure_credential"),
            patch.object(setup, "CognitiveServicesManagementClient", return_value=self.client),
            patch.object(setup, "configure_blocklist"),
            patch.object(setup, "configure_policy", return_value="policy"),
            patch.object(setup, "associate_policy_to_deployment") as associate,
        ):
            setup.main()
        associate.assert_called_once_with(self.client, "group", "foundry", "gpt-5-nano", "policy")
        self.client.accounts.list_keys.assert_not_called()
        self.vault.assert_not_called()

    def test_selected_foundry_does_not_guess_an_unrecognized_chat_mapping(self):
        with (
            patch.object(setup, "load_setup_settings", return_value={
                "DEPLOY_AI_FOUNDRY": "true", "SUBSCRIPTION_ID": "sub",
                "AZURE_RESOURCE_GROUP": "group", "AI_FOUNDRY_ACCOUNT_NAME": "foundry",
                "MODEL_DEPLOYMENTS": [{"canonical_name": "UNRELATED_MODEL", "name": "arbitrary"}],
            }),
            patch.object(setup, "get_azure_credential"),
            patch.object(setup, "CognitiveServicesManagementClient") as client,
            self.assertLogs(level="ERROR"), self.assertRaises(SystemExit),
        ):
            setup.main()
        client.assert_not_called()
        self.vault.assert_not_called()

    def test_selected_foundry_with_local_models_enabled_still_fails_on_empty_deployments(self):
        for flag in ("true", "TRUE", None):
            with self.subTest(flag=flag):
                settings = {
                    "DEPLOY_AI_FOUNDRY": "true", "SUBSCRIPTION_ID": "sub",
                    "AZURE_RESOURCE_GROUP": "group", "AI_FOUNDRY_ACCOUNT_NAME": "foundry",
                    "MODEL_DEPLOYMENTS": [],
                }
                if flag is not None:
                    settings["DEPLOY_MODEL_DEPLOYMENTS"] = flag
                with (
                    patch.object(setup, "load_setup_settings", return_value=settings),
                    patch.object(setup, "get_azure_credential"),
                    patch.object(setup, "CognitiveServicesManagementClient") as client,
                    self.assertLogs(level="ERROR"), self.assertRaises(SystemExit) as error,
                ):
                    setup.main()
                self.assertEqual(error.exception.code, 1)
                client.assert_not_called()
                self.vault.assert_not_called()

    def test_external_gateway_mode_configures_account_rai_and_eval_key_without_local_deployment(self):
        for raw_flag in ("false", "FALSE"):
            for raw_deployments in ([], "[]"):
                with self.subTest(raw_flag=raw_flag, raw_deployments=raw_deployments):
                    self.client.reset_mock()
                    self.vault.reset_mock()
                    self.client.accounts.get.return_value = SimpleNamespace(
                        properties=SimpleNamespace(disable_local_auth=False)
                    )
                    settings = {
                        "DEPLOY_AI_FOUNDRY": "true",
                        "DEPLOY_MODEL_DEPLOYMENTS": raw_flag,
                        "SUBSCRIPTION_ID": "sub",
                        "AZURE_RESOURCE_GROUP": "group",
                        "AI_FOUNDRY_ACCOUNT_NAME": "foundry",
                        "KEY_VAULT_URI": "https://vault.vault.azure.net/",
                        "MODEL_DEPLOYMENTS": raw_deployments,
                    }
                    with (
                        patch.object(setup, "load_setup_settings", return_value=settings),
                        patch.object(setup, "get_azure_credential"),
                        patch.object(setup, "CognitiveServicesManagementClient", return_value=self.client),
                        patch.object(setup, "configure_blocklist") as blocklist,
                        patch.object(setup, "configure_policy", return_value="policy") as policy,
                        patch.object(setup, "associate_policy_to_deployment") as associate,
                        self.assertLogs(level="INFO") as logs,
                    ):
                        setup.main()
                    blocklist.assert_called_once()
                    policy.assert_called_once()
                    associate.assert_not_called()
                    self.vault.return_value.set_secret.assert_called_once_with(
                        "evaluationsModelApiKey", "test-key"
                    )
                    self.assertIn("DEPLOY_MODEL_DEPLOYMENTS=false", "\n".join(logs.output))

    def test_external_gateway_mode_entra_only_account_skips_key_injection(self):
        self.client.accounts.get.return_value.properties.disable_local_auth = True
        settings = {
            "DEPLOY_AI_FOUNDRY": "true",
            "DEPLOY_MODEL_DEPLOYMENTS": "false",
            "SUBSCRIPTION_ID": "sub",
            "AZURE_RESOURCE_GROUP": "group",
            "AI_FOUNDRY_ACCOUNT_NAME": "foundry",
            "MODEL_DEPLOYMENTS": [],
        }
        with (
            patch.object(setup, "load_setup_settings", return_value=settings),
            patch.object(setup, "get_azure_credential"),
            patch.object(setup, "CognitiveServicesManagementClient", return_value=self.client),
            patch.object(setup, "configure_blocklist") as blocklist,
            patch.object(setup, "configure_policy", return_value="policy") as policy,
            patch.object(setup, "associate_policy_to_deployment") as associate,
        ):
            setup.main()
        blocklist.assert_called_once()
        policy.assert_called_once()
        associate.assert_not_called()
        self.client.accounts.list_keys.assert_not_called()
        self.vault.assert_not_called()


if __name__ == "__main__":
    unittest.main()
