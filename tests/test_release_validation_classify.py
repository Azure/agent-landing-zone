"""Failure classification contract of util/release-validation/classify.py."""

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

_PATH = Path(__file__).resolve().parents[1] / "util" / "release-validation" / "classify.py"
sys.path.insert(0, str(_PATH.parent))
_SPEC = importlib.util.spec_from_file_location("release_validation_classify", _PATH)
classify = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(classify)
_REPORT_SPEC = importlib.util.spec_from_file_location("release_validation_report", _PATH.with_name("report.py"))
report = importlib.util.module_from_spec(_REPORT_SPEC)
with patch.dict(sys.modules, {"classify": classify}):
    _REPORT_SPEC.loader.exec_module(report)


def evidence(root: Path, steps, transcript="", health=None, result="failed") -> Path:
    path = root / "bicep"
    path.mkdir()
    status = {"provider": "bicep", "result": result, "state": "completed", "steps": [
        {"name": name, "kind": kind, "exit": code, "seconds": 1} for name, kind, code in steps]}
    (path / "status.json").write_text(json.dumps(status), encoding="utf-8")
    (path / "transcript.log").write_text(transcript, encoding="utf-8")
    if health is not None:
        (path / "service-health.json").write_text(json.dumps({"issues": health}), encoding="utf-8")
    return path


PROVISION = [("az-login", "harness", 0), ("azd-provision", "user", 1)]


def provision_log(output: str) -> str:
    return f"$ az login\n[exit 0, 2s]\n\n$ azd provision --no-prompt\n{output}\n[exit 1, 300s]\n"


class ClassifyProviderTests(unittest.TestCase):
    def classify(self, *args, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            return classify.classify_provider(evidence(Path(tmp), *args, **kwargs))

    def test_azure_capacity_error_is_environment(self):
        result = self.classify(PROVISION, provision_log("ERROR: SkuNotAvailable: not available in swedencentral"))
        self.assertEqual(result["category"], "environment")
        self.assertEqual(result["azure_codes"], ["SkuNotAvailable"])

    def test_search_capacity_details_are_in_classification_and_summary(self):
        output = ("ERROR: A resource with this name already exists or is in a conflicting state.\n"
                  "Deployment Error Details:\n"
                  "ResourcesForSkuUnavailable: The region does not have enough resources for the standard SKU.")
        result = self.classify(PROVISION, provision_log(output))
        self.assertEqual(result["category"], "environment")
        self.assertEqual(result["azure_codes"], ["ResourcesForSkuUnavailable"])
        self.assertIn("ResourcesForSkuUnavailable: The region", result["error_excerpt"])
        self.assertIn("ResourcesForSkuUnavailable: The region", "\n".join(classify.summary_lines([result], "")))

    def test_summary_redacts_failed_step_excerpt(self):
        result = self.classify(PROVISION, provision_log("ERROR: request failed token=canary-secret"))
        summary = "\n".join(classify.summary_lines([result], ""))
        self.assertIn("request failed", summary)
        self.assertNotIn("canary-secret", summary)

    def test_template_error_is_regression(self):
        result = self.classify(PROVISION, provision_log("main.bicep(12,3) : Error BCP035: missing property"))
        self.assertEqual(result["category"], "regression")

    def test_smoke_failure_without_a_known_cause_needs_comparison(self):
        steps = [("azd-deploy", "user", 1)]
        result = self.classify(steps, "$ azd deploy\norchestrator: smoke test did not pass.\n[exit 1, 9s]\n")
        self.assertEqual(result["category"], "ambiguous")

    def test_both_kinds_or_unknown_errors_are_ambiguous(self):
        mixed = provision_log("Traceback (most recent call last):\nHttpResponseError: ServiceUnavailable")
        self.assertEqual(self.classify(PROVISION, mixed)["category"], "environment")
        mixed = provision_log("Error BCP035: missing property\nServiceUnavailable")
        self.assertEqual(self.classify(PROVISION, mixed)["category"], "ambiguous")
        self.assertEqual(self.classify(PROVISION, provision_log("ERROR: deployment failed"))["category"], "ambiguous")

    def test_only_the_failed_step_output_counts(self):
        log = ("$ azd provision --no-prompt\nInternalServerError\n[exit 1, 9s]\n"
               "$ azd provision --no-prompt\nok\n[exit 0, 9s]\n"
               "$ azd deploy\nError: Unsupported argument\n[exit 2, 9s]\n")
        steps = [("azd-provision", "user", 1), ("azd-provision-retry-1", "user", 0), ("azd-deploy", "user", 2)]
        result = self.classify(steps, log)
        self.assertEqual(result["category"], "regression")
        self.assertEqual(result["step"], "azd-deploy")

    def test_terraform_retry_list_is_not_an_azure_error(self):
        log = provision_log('  + retryable_errors = [\n      "InternalServerError",\n  ]\nError: Invalid reference')
        self.assertEqual(self.classify(PROVISION, log)["category"], "regression")

    def test_harness_failure_is_environment(self):
        harness = [("connect-hub", "harness", 1)]
        self.assertEqual(self.classify(harness, "$ connect\n[exit 1, 1s]\n")["category"], "environment")
    def test_related_service_health_confirms_an_unknown_service_failure(self):
        issue = {"trackingId": "AB-123", "services": ["Virtual Machines"], "status": "Active"}
        result = self.classify(PROVISION, provision_log("Virtual Machines provisioning failed"), health=[issue])
        self.assertEqual(result["category"], "environment")

    def test_service_health_does_not_hide_product_or_unrelated_failures(self):
        issue = {"trackingId": "AB-123", "services": ["Virtual Machines"], "status": "Active"}
        self.assertEqual(self.classify(PROVISION, provision_log("Error BCP035"), health=[issue])["category"], "regression")
        self.assertEqual(self.classify(PROVISION, provision_log("Search provisioning failed"), health=[issue])["category"],
                         "ambiguous")

    def test_cleanup_failures_do_not_replace_the_product_failure(self):
        log = provision_log("Error BCP035") + "$ disconnect_hub\nServiceUnavailable\n[exit 1, 3s]\n"
        steps = PROVISION + [("disconnect-hub", "harness", 1)]
        self.assertEqual(self.classify(steps, log)["category"], "regression")

    def test_bicep_warnings_and_identity_propagation_are_not_proven_regressions(self):
        self.assertEqual(self.classify(PROVISION, provision_log("Warning BCP036\nPrincipalNotFound"))["category"],
                         "ambiguous")

    def test_passed_evidence_must_match_the_requested_release_and_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = evidence(Path(tmp), [], result="passed")
            self.assertEqual(classify.classify_provider(directory, "terraform", "v1.2.3")["category"], "ambiguous")

    def test_missing_status_is_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(classify.classify_provider(Path(tmp))["category"], "environment")

    def test_failed_step_reports_redacted_excerpt_and_stable_signature(self):
        log = provision_log("Deploying...\nERROR: request failed key=abc123secret\n"
                            "ERROR: token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig on run 0601261130")
        result = self.classify(PROVISION, log)
        self.assertIn("ERROR: request failed", result["error_excerpt"])
        self.assertNotIn("abc123secret", result["error_excerpt"])
        self.assertNotIn("eyJhbGci", result["error_excerpt"])
        other_run = self.classify(PROVISION, log.replace("0601261130", "0702271245"))
        self.assertEqual(result["signature"], other_run["signature"])
        other_cause = self.classify(PROVISION, provision_log("ERROR: quota exceeded"))
        self.assertNotEqual(result["signature"], other_cause["signature"])

    def test_diagnostics_are_captured_but_never_become_the_failed_step(self):
        steps = [("azd-deploy", "user", 1), ("diagnostic-acr-runs", "diagnostic", 1)]
        log = ("$ azd deploy\nERROR: predeploy hook failed\n[exit 1, 9s]\n"
               "$ az acr task list-runs\nrun dt2 Succeeded\n[exit 1, 2s]\n")
        result = self.classify(steps, log)
        self.assertEqual(result["step"], "azd-deploy")
        self.assertIn("run dt2 Succeeded", result["diagnostics"])

    def test_passed_run_keeps_retried_steps_visible(self):
        steps = [("azd-deploy", "user", 1), ("azd-deploy-retry-1", "user", 0)]
        result = self.classify(steps, "", result="passed")
        self.assertEqual(result["category"], "passed")
        self.assertEqual(result["recovered"], ["azd-deploy"])

    def test_blocklist_degradation_is_a_warning_only_on_a_passed_run(self):
        hook = ("$ azd hooks run postprovision --no-prompt\nWARNING ⚠️ RAI_BLOCKLIST_DEGRADED "
                "state=not-applied blocklist=b: HTTP 500: (InternalServerError) Failed.\n[exit 0, 60s]\n")
        passed = self.classify([("azd-hooks-postprovision", "user", 0)], hook, result="passed")
        self.assertEqual(passed["category"], "passed")
        self.assertEqual(len(passed["warnings"]), 1)
        self.assertIn("did not create the custom RAI blocklist", passed["warnings"][0])
        summary = "\n".join(classify.summary_lines([passed], ""))
        self.assertIn("**Bicep passed with a warning**", summary)
        self.assertIn("custom RAI blocklist", summary)
        failed = self.classify([("azd-hooks-postprovision", "user", 0), ("azd-deploy", "user", 1)],
                               hook + "$ azd deploy --no-prompt\nERROR: GatewayTimeout\n[exit 1, 9s]\n")
        self.assertEqual(failed["category"], "environment")
        self.assertEqual(failed["step"], "azd-deploy")

    def test_overall_prefers_regression_then_ambiguous(self):
        results = [{"category": "environment"}, {"category": "ambiguous"}, {"category": "passed"}]
        self.assertEqual(classify.overall(results), "ambiguous")
        self.assertEqual(classify.overall(results + [{"category": "regression"}]), "regression")


class ServiceIssueTests(unittest.TestCase):
    START = datetime(2026, 11, 20, 9, tzinfo=timezone.utc)
    END = datetime(2026, 11, 20, 12, tzinfo=timezone.utc)

    def event(self, region="Sweden Central", start="2026-11-20T10:00:00Z", mitigated=None, kind="ServiceIssue"):
        return {"name": "AB-1", "properties": {
            "eventType": kind, "title": "Outage", "status": "Active", "impactStartTime": start,
            "impactMitigationTime": mitigated,
            "impact": [{"impactedService": "Virtual Machines", "impactedRegions": [{"impactedRegion": region}]}]}}

    def issues(self, *events):
        return classify.service_issues({"value": list(events)}, "swedencentral", self.START, self.END)

    def test_keeps_service_issues_in_the_region_during_the_run(self):
        found = self.issues(self.event())
        self.assertEqual([issue["trackingId"] for issue in found], ["AB-1"])
        self.assertEqual(found[0]["services"], ["Virtual Machines"])

    def test_ignores_other_regions_times_and_event_types(self):
        self.assertEqual(self.issues(
            self.event(region="West Europe"),
            self.event(start="2026-11-20T13:00:00Z"),
            self.event(start="2026-11-19T10:00:00Z", mitigated="2026-11-19T11:00:00Z"),
            self.event(kind="PlannedMaintenance"),
        ), [])

    def test_global_incident_can_overlap_more_than_one_day(self):
        self.assertEqual(len(self.issues(self.event(region="Global", start="2026-11-01T10:00:00Z"))), 1)


class ReportingTests(unittest.TestCase):
    CONTEXT = {
        "repo": "Azure/agent-landing-zone", "tag": "v1.2.4", "latest": "v1.2.3",
        "run_url": "https://github.com/Azure/agent-landing-zone/actions/runs/123",
        "location": "swedencentral", "scope": "https://ai.azure.com/.default",
        "validate_result": "failure",
    }

    def setUp(self):
        patcher = patch.object(report, "last_good_runs", return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def result(category, provider="bicep", signature="abc"):
        return {"provider": provider, "category": category, "step": "azd-provision", "reasons": ["Evidence reason"],
                "signature": signature, "error_excerpt": "ERROR: boom", "exit": 1, "command_kind": "user"}

    def test_environment_failure_does_not_open_an_issue_or_dispatch(self):
        with patch.object(report, "gh") as github:
            report.report([self.result("environment")], **self.CONTEXT)
            github.assert_not_called()

    def test_regression_opens_an_issue_with_provider_and_run_evidence(self):
        with patch.object(report, "open_issue") as issue:
            report.report([self.result("regression")], **self.CONTEXT)
            repo, tag, body = issue.call_args.args
            self.assertEqual(tag, "v1.2.4")
            self.assertIn("bicep", body)
            self.assertIn(self.CONTEXT["run_url"], body)

    def test_ambiguous_candidate_does_not_dispatch_or_open_an_issue(self):
        for bicep in ("passed", "ambiguous"):
            with self.subTest(bicep=bicep), patch.object(report, "gh") as github, \
                    patch.object(report, "open_issue") as issue:
                lines = report.report([self.result("ambiguous", "terraform"), self.result(bicep)], **self.CONTEXT)
                github.assert_not_called()
                issue.assert_not_called()
                self.assertIn("no automatic baseline comparison", lines[-1])

    def test_passing_comparison_reports_candidate_not_latest(self):
        context = {**self.CONTEXT, "tag": "v1.2.3", "validate_result": "success",
                   "compare_for": "v1.2.4", "compare_run": self.CONTEXT["run_url"]}
        with patch.object(report, "open_issue") as issue, patch.object(report, "gh") as github:
            report.report([self.result("passed")], **context)
            self.assertEqual(issue.call_args.args[1], "v1.2.4")
            github.assert_not_called()

    def test_failed_or_ambiguous_baseline_never_becomes_proof_of_an_outage(self):
        for category in ("environment", "ambiguous"):
            with self.subTest(category=category), patch.object(report, "gh") as github:
                lines = report.report([self.result(category)], **{
                    **self.CONTEXT, "tag": "v1.2.3", "compare_for": "v1.2.4",
                    "compare_run": self.CONTEXT["run_url"],
                })
                self.assertIn("inconclusive", lines[-1])
                github.assert_not_called()

    def test_ambiguous_latest_cannot_recurse_to_another_comparison(self):
        with patch.object(report, "gh") as github:
            report.report([self.result("ambiguous")], **{**self.CONTEXT, "tag": "v1.2.3"})
            github.assert_not_called()

    def test_passed_warning_is_reported_without_blocking_or_opening_issues(self):
        results = [{**self.result("passed"), "reasons": [], "warnings": ["Blocklist not applied."]},
                   {**self.result("passed", "terraform"), "reasons": []}]
        with patch.object(report, "close_issues") as close, patch.object(report, "open_issue") as issue, \
                self.assertLogs(report.LOGGER, level="WARNING") as logs:
            lines = report.report(results, **{**self.CONTEXT, "validate_result": "success"})
        close.assert_called_once()
        issue.assert_not_called()
        self.assertIn("- bicep: **passed**. Warning: Blocklist not applied.", lines)
        self.assertIn("::warning::bicep passed with a warning: Blocklist not applied.", logs.output[0])

    def test_only_a_successful_both_provider_run_closes_issues(self):
        results = [self.result("passed"), self.result("passed", "terraform")]
        with patch.object(report, "close_issues") as close:
            report.report(results, **{**self.CONTEXT, "validate_result": "success"})
            close.assert_called_once_with(self.CONTEXT["repo"], self.CONTEXT["tag"], self.CONTEXT["run_url"])
        with patch.object(report, "close_issues") as close:
            report.report(results[:1], **{**self.CONTEXT, "validate_result": "success"})
            close.assert_not_called()

    def test_regression_issue_carries_diagnosis_last_good_run_and_next_step(self):
        good = {"bicep": "https://github.com/Azure/agent-landing-zone/actions/runs/99 (2026-11-30)"}
        with patch.object(report, "open_issue") as issue, patch.object(report, "last_good_runs", return_value=good):
            lines = report.report([self.result("regression")], **self.CONTEXT)
        body = issue.call_args.args[2]
        for expected in ("azd-provision", "ERROR: boom", "runs/99", "Next step", "feature branch"):
            self.assertIn(expected, body)
        self.assertEqual(issue.call_args.kwargs["signature"], "abc")
        self.assertIn("ERROR: boom", "\n".join(lines))

    def test_non_regression_summary_explains_without_asking_for_a_patch(self):
        with patch.object(report, "gh"):
            lines = "\n".join(report.report([self.result("environment")], **self.CONTEXT))
        self.assertIn("not the product", lines)
        self.assertNotIn("patch release", lines)

    def test_acr_output_image_failure_is_flagged_as_a_possible_race(self):
        result = {**self.result("ambiguous"),
                  "error_excerpt": "ERROR ACR build run 'dt2' succeeded without the expected image app:tag."}
        self.assertIn("transient race", report.diagnosis(result, {}))

    def test_same_cause_comments_briefly_and_new_cause_updates_the_body(self):
        old = f"{report.marker('v1.2.4')}\n{report.signature_marker('abc')}\n\nold"
        existing = [{"number": 7, "title": "Release validation regression in v1.2.4", "body": old}]
        with patch.object(report, "issues", return_value=existing), patch.object(report, "gh") as github:
            report.open_issue("repo", "v1.2.4", "new", signature="abc", run_url="RUN")
            self.assertEqual(github.call_count, 1)
            self.assertIn("Failed again", github.call_args.args[-1])
        with patch.object(report, "issues", return_value=existing), patch.object(report, "gh") as github:
            report.open_issue("repo", "v1.2.4", "new", signature="def", run_url="RUN")
            commands = [call.args[:2] for call in github.call_args_list]
            self.assertEqual(commands, [("issue", "comment"), ("issue", "edit")])
            self.assertIn("old", github.call_args_list[0].args[-1])

    def test_passing_revalidation_also_closes_the_legacy_issue(self):
        legacy = [{"number": 5, "title": "Scheduled release validation failed for v1.2.4", "body": "static"}]
        with patch.object(report, "gh", side_effect=["[]", json.dumps(legacy), ""]) as github:
            report.close_issues("repo", "v1.2.4", "RUN")
            self.assertEqual(github.call_args.args[:3], ("issue", "close", "5"))

    def test_only_marked_automation_issues_are_updated(self):
        found = [
            {"number": 1, "title": "Release validation regression in v1.2.4", "body": "A human issue"},
            {"number": 2, "title": "Release validation regression in v1.2.4", "body": report.marker("v1.2.4")},
        ]
        with patch.object(report, "gh", return_value=json.dumps(found)):
            self.assertEqual([issue["number"] for issue in report.issues(self.CONTEXT["repo"], "v1.2.4")], [2])


class ValidationSummaryTests(unittest.TestCase):
    def test_short_failure_explanation_is_first_and_links_to_run(self):
        lines = classify.summary_lines([{
            "provider": "terraform", "location": "westus3", "category": "environment",
            "step": "azd-hooks-postprovision", "exit": 1,
            "reasons": ["Terraform init encountered a sanitized authorization error."],
        }], "https://github.com/Azure/agent-landing-zone/actions/runs/123")
        self.assertEqual(lines[0], "## Validation outcome")
        self.assertIn("**Terraform failed** in `westus3` at `azd-hooks-postprovision` (exit 1)", lines[2])
        self.assertIn("[workflow run](https://github.com/Azure/agent-landing-zone/actions/runs/123)", lines[4])

    def test_missing_status_gets_a_concise_harness_explanation(self):
        lines = classify.summary_lines([{
            "provider": "bicep", "category": "environment",
            "reasons": ["The validation never reported a status: executor or Run Command failed."],
        }], "")
        self.assertIn("executor or Run Command failed", lines[2])


class ArtifactLayoutTests(unittest.TestCase):
    def test_single_downloaded_artifact_can_be_read_from_the_artifact_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "status.json").write_text(json.dumps({
                "provider": "terraform", "release": "v1.2.4",
                "source_ref": "v1.2.4", "location": "westus3",
            }), encoding="utf-8")
            self.assertEqual(
                report.provider_evidence_dir(root, "v1.2.4", "terraform", "123", "westus3", 1),
                root,
            )

    def test_multi_artifact_download_does_not_accept_an_unscoped_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "status.json").write_text(json.dumps({
                "provider": "terraform", "release": "v1.2.4",
                "source_ref": "v1.2.4", "location": "westus3",
            }), encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                report.provider_evidence_dir(root, "v1.2.4", "terraform", "123", "westus3", 2)

    def test_single_artifact_root_must_match_expected_release_and_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "status.json").write_text(json.dumps({
                "provider": "terraform", "release": "v1.2.4",
                "source_ref": "v1.2.4", "location": "eastus",
            }), encoding="utf-8")
            with self.assertRaisesRegex(FileNotFoundError, "does not match"):
                report.provider_evidence_dir(root, "v1.2.4", "terraform", "123", "westus3", 1)


class LastGoodRunTests(unittest.TestCase):
    def test_latest_revalidation_wins_over_the_publication_evidence(self):
        notes = ("## Validation\n- Live Bicep passed. Evidence: [workflow run](https://github.com/o/r/actions/runs/1). "
                 "<!-- release-validation:bicep -->\n- Revalidated on 2026-11-30: Bicep passed "
                 "([workflow run](https://github.com/o/r/actions/runs/2)). <!-- release-validation:history -->")
        with patch.object(report, "gh", return_value=notes):
            found = report.last_good_runs("o/r", "v1.2.4")
        self.assertEqual(found, {"bicep": "https://github.com/o/r/actions/runs/2 (2026-11-30)"})

    def test_missing_release_notes_do_not_block_the_report(self):
        error = report.subprocess.CalledProcessError(1, ["gh"])
        with patch.object(report, "gh", side_effect=error):
            self.assertEqual(report.last_good_runs("o/r", "v1.2.4"), {})


if __name__ == "__main__":
    unittest.main()
