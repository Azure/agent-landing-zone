"""Tests for the Spec Kit triage decision and label override."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


PATH = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "issue-triage-label.py"
SPEC = importlib.util.spec_from_file_location("issue_triage_label", PATH)
triage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(triage)


def request(issue_type, **fields):
    return {"issue_type": issue_type, "reason": "The issue identifies the relevant behavior.", **fields}


def complex_bug(**changes):
    return request(
        "Bug",
        bug_decisions_open=True,
        bug_decisions_required=True,
        bug_first_decision="What happens when an import fails?",
        bug_first_option_a="Undo the entire import",
        bug_first_option_b="Keep the imported items",
        bug_second_decision="How should a retry proceed?",
        bug_second_option_a="Start the whole import again",
        bug_second_option_b="Continue from the failed item",
        **changes,
    )


def issue(issue_type="Feature", labels=()):
    return {
        "state": "open",
        "type": {"name": issue_type},
        "labels": [{"name": label} for label in labels],
    }


def triage_comment(body=None):
    return {
        "id": 456,
        "author_association": "MEMBER",
        "user": {"login": "maintainer"},
        "updated_at": "2026-01-01T00:00:00Z",
        "body": body or (
            "<!-- agent-lz-triage:v1 -->\r\n"
            "### Automated triage\r\n\r\n"
            "| Item | Result |\r\n"
            "| --- | --- |\r\n"
            "| Type | Task |\r\n"
            "| Suggested path | `direct`: Old reason. |\r\n\r\n"
            "Other content and @requester must remain untouched.\r\n"
        ),
    }


class ClassificationTests(unittest.TestCase):
    def test_feature_defaults_to_spec_and_only_the_complete_exception_skips_it(self):
        self.assertTrue(triage.qualifies(request("Feature")))
        fields = {
            "feature_existing_or_static": True,
            "feature_outcome_and_defaults": True,
            "feature_no_new_rules_or_open_decisions": True,
        }
        self.assertFalse(triage.qualifies(request("Feature", **fields)))
        for key in fields:
            incomplete = {**fields, key: False}
            self.assertTrue(triage.qualifies(request("Feature", **incomplete)))

    def test_task_never_receives_an_automatic_label(self):
        self.assertFalse(triage.qualifies(request("Task")))

    def test_bug_needs_two_distinct_open_decisions_with_two_options_each(self):
        self.assertFalse(triage.qualifies(request("Bug")))
        self.assertTrue(triage.qualifies(complex_bug()))
        for key, value in (
            ("bug_decisions_open", False),
            ("bug_decisions_required", False),
            ("bug_second_decision", ""),
            ("bug_second_option_b", ""),
            ("bug_second_option_b", "Start the whole import again"),
            ("bug_second_decision", "What happens when an import fails?"),
        ):
            item = complex_bug()
            item[key] = value
            self.assertFalse(triage.qualifies(item), key)

    def test_invalid_input_is_not_silently_treated_as_an_exception(self):
        with self.assertRaises(ValueError):
            triage.qualifies(request("Feature", feature_existing_or_static="unknown"))
        with self.assertRaises(ValueError):
            triage.qualifies(request("Feature", feature_outcome_and_defaults="unknown"))
        with self.assertRaises(ValueError):
            triage.qualifies(request("Bug", bug_decisions_required="unknown"))
        with self.assertRaises(ValueError):
            triage.qualifies(request("Other"))


class OverrideTests(unittest.TestCase):
    endpoint = "repos/Azure/agent-landing-zone/issues/123"

    @patch.object(triage, "api")
    def test_adds_a_qualifying_label_when_it_has_not_been_removed(self, api):
        api.side_effect = [issue(), [[]], [{"name": "spec-driven"}]]
        self.assertEqual(triage.apply(request("Feature"), self.endpoint), "applied")
        self.assertEqual(api.call_args_list[1].args[:2], ("--paginate", "--slurp"))
        self.assertEqual(api.call_count, 3)

    @patch.object(triage, "api")
    def test_previous_removal_on_a_later_event_page_prevents_readdition(self, api):
        api.side_effect = [
            issue(),
            [[], [{"event": "unlabeled", "label": {"name": "spec-driven"}}]],
        ]
        self.assertEqual(triage.apply(request("Feature"), self.endpoint), "previously removed")
        self.assertEqual(api.call_count, 2)

    @patch.object(triage, "api")
    def test_a_manually_present_label_is_preserved(self, api):
        api.side_effect = [
            issue(labels=["spec-driven"]),
            [[{"event": "unlabeled", "label": {"name": "spec-driven"}}]],
        ]
        self.assertEqual(triage.apply(request("Feature"), self.endpoint), "already present")
        self.assertEqual(api.call_count, 2)

    @patch.object(triage, "api")
    def test_an_unavailable_history_fails_without_adding_a_label(self, api):
        api.side_effect = [issue(), triage.GitHubAPIError("history unavailable")]
        with self.assertRaises(triage.GitHubAPIError):
            triage.apply(request("Feature"), self.endpoint)
        self.assertEqual(api.call_count, 2)

    @patch.object(triage, "api")
    def test_staged_and_ineligible_requests_do_not_write(self, api):
        self.assertEqual(triage.apply(request("Feature"), self.endpoint, staged=True), "staged")
        self.assertEqual(triage.apply(request("Task"), self.endpoint), "not eligible")
        self.assertEqual(
            triage.apply(request("Task"), self.endpoint, staged=True, reassess_existing=True),
            "staged",
        )
        api.assert_not_called()

    @patch.object(triage, "api")
    def test_mismatched_issue_type_fails_before_adding_a_label(self, api):
        api.side_effect = [issue("Task"), [[]]]
        with self.assertRaises(ValueError):
            triage.apply(request("Feature"), self.endpoint)
        self.assertEqual(api.call_count, 2)

    @patch.object(triage, "api")
    def test_missing_issue_type_skips_without_writes_or_reassessment(self, api):
        for reassess_existing in (False, True):
            for missing_type in ({}, {"type": None}):
                with self.subTest(reassess_existing=reassess_existing, issue=missing_type):
                    current = issue()
                    del current["type"]
                    current.update(missing_type)
                    api.reset_mock()
                    api.side_effect = [current, [[]]]
                    with patch("builtins.print") as output:
                        self.assertEqual(
                            triage.apply(
                                request("Feature"), self.endpoint,
                                reassess_existing=reassess_existing,
                            ),
                            "missing issue type",
                        )
                    output.assert_called_once_with(
                        "::warning::The issue has no type. Skipping Spec Kit classification."
                    )
                    self.assertEqual(
                        [call.args for call in api.call_args_list],
                        [(self.endpoint,),
                         ("--paginate", "--slurp", self.endpoint + "/events?per_page=100")],
                    )

    @patch.object(triage, "write_outputs")
    @patch.object(triage.Path, "read_text")
    @patch.object(triage.sys, "argv", ["issue-triage-label.py", "apply"])
    @patch.dict(triage.os.environ, {
        "GITHUB_REPOSITORY": "Azure/agent-landing-zone",
        "ISSUE_NUMBER": "123",
        "GH_AW_AGENT_OUTPUT": "agent_output.json",
        "GH_AW_SAFE_OUTPUTS_STAGED": "false",
        "REASSESS_EXISTING": "false",
    })
    @patch.object(triage, "api")
    def test_missing_issue_type_completes_with_skipped_output(self, api, read_text, write_outputs):
        api.side_effect = [{**issue(), "type": None}, [[]]]
        read_text.return_value = (
            '{"items": [{"type": "classify_spec_driven", "issue_type": "Feature",'
            ' "reason": "A new capability."}]}'
        )
        with patch("builtins.print"):
            triage.main()
        write_outputs.assert_called_once_with({"status": "skipped"})
        self.assertEqual(api.call_count, 2)


class ReassessmentTests(unittest.TestCase):
    endpoint = "repos/Azure/agent-landing-zone/issues/123"

    @patch.object(triage, "api")
    def test_feature_reassessment_applies_label_and_updates_existing_comment(self, api):
        comment = triage_comment()
        before = issue(labels=["triaged"])
        after = issue(labels=["triaged", "spec-driven"])
        expected = comment["body"].replace(
            "| Suggested path | `direct`: Old reason. |",
            "| Suggested path | `spec-driven`: The issue identifies the relevant behavior. |",
        )
        api.side_effect = [
            before, [[]], [[comment]], [{"name": "spec-driven"}],
            after, [[]], comment, {"body": expected},
        ]
        self.assertEqual(
            triage.apply(request("Feature"), self.endpoint, reassess_existing=True), "applied"
        )
        posts = [call.args for call in api.call_args_list if call.args[:2] == ("--method", "POST")]
        self.assertEqual(posts, [
            ("--method", "POST", self.endpoint + "/labels", "--raw-field", "labels[]=spec-driven")
        ])
        self.assertEqual(api.call_args_list[-1].args[-1], f"body={expected}")

    @patch.object(triage, "api")
    def test_reuses_paginated_comment_and_preserves_every_other_line(self, api):
        comment = triage_comment()
        item = request("Task", reason="Maintenance | no new behavior.")
        expected = comment["body"].replace(
            "| Suggested path | `direct`: Old reason. |",
            "| Suggested path | `direct`: Maintenance &#124; no new behavior. |",
        )
        current = issue("Task", labels=["triaged"])
        api.side_effect = [current, [[]], [[], [comment]], current, [[]], comment, {"body": expected}]
        self.assertEqual(triage.apply(item, self.endpoint, reassess_existing=True), "not eligible")
        self.assertEqual(
            api.call_args_list[-1].args,
            ("--method", "PATCH", "repos/Azure/agent-landing-zone/issues/comments/456",
             "--raw-field", f"body={expected}"),
        )
        self.assertFalse(any(call.args[:2] == ("--method", "POST") for call in api.call_args_list))

    @patch.object(triage, "api")
    def test_manual_label_is_respected_even_for_a_task(self, api):
        comment = triage_comment()
        current = issue("Task", labels=["triaged", "spec-driven"])
        expected = comment["body"].replace(
            "| Suggested path | `direct`: Old reason. |",
            "| Suggested path | `spec-driven`: The current label selects this path. "
            "The issue identifies the relevant behavior. |",
        )
        api.side_effect = [current, [[]], [[comment]], current, [[]], comment, {"body": expected}]
        self.assertEqual(
            triage.apply(request("Task"), self.endpoint, reassess_existing=True), "not eligible"
        )
        self.assertFalse(any(call.args[:2] == ("--method", "POST") for call in api.call_args_list))
        self.assertEqual(api.call_args_list[-1].args[-1], f"body={expected}")

    @patch.object(triage, "api")
    def test_previous_removal_remains_authoritative_in_the_updated_comment(self, api):
        comment = triage_comment()
        current = issue(labels=["triaged"])
        history = [[{"event": "unlabeled", "label": {"name": "spec-driven"}}]]
        expected = comment["body"].replace(
            "| Suggested path | `direct`: Old reason. |",
            "| Suggested path | `direct`: The current label is absent; the maintainer's choice "
            "takes precedence. The issue identifies the relevant behavior. |",
        )
        api.side_effect = [current, history, [[comment]], current, history, comment, {"body": expected}]
        self.assertEqual(
            triage.apply(request("Feature"), self.endpoint, reassess_existing=True),
            "previously removed",
        )
        self.assertFalse(any(call.args[:2] == ("--method", "POST") for call in api.call_args_list))
        self.assertEqual(api.call_args_list[-1].args[-1], f"body={expected}")

    @patch.object(triage, "api")
    def test_missing_or_untrusted_comment_fails_before_adding_the_label(self, api):
        untrusted = {**triage_comment(), "author_association": "NONE"}
        api.side_effect = [issue(labels=["triaged"]), [[]], [[untrusted]]]
        with self.assertRaisesRegex(ValueError, "exactly one trusted"):
            triage.apply(request("Feature"), self.endpoint, reassess_existing=True)
        self.assertFalse(any(call.args[:2] == ("--method", "POST") for call in api.call_args_list))

    @patch.object(triage, "api")
    def test_concurrent_comment_edit_is_not_overwritten(self, api):
        comment = triage_comment()
        current = issue("Task", labels=["triaged"])
        changed = {**comment, "body": comment["body"] + "Maintainer update.\r\n"}
        api.side_effect = [current, [[]], [[comment]], current, [[]], changed]
        with self.assertRaisesRegex(ValueError, "changed during reassessment"):
            triage.apply(request("Task"), self.endpoint, reassess_existing=True)
        self.assertFalse(any(call.args[:2] == ("--method", "PATCH") for call in api.call_args_list))

    @patch.object(triage, "api")
    def test_edit_permission_failure_never_creates_a_replacement_comment(self, api):
        comment = triage_comment()
        current = issue("Task", labels=["triaged"])
        api.side_effect = [current, [[]], [[comment]], current, [[]], comment,
                           triage.GitHubAPIError("HTTP 403: cannot edit")]
        with self.assertRaisesRegex(triage.GitHubAPIError, "cannot edit"):
            triage.apply(request("Task"), self.endpoint, reassess_existing=True)
        self.assertFalse(any(call.args[:2] == ("--method", "POST") for call in api.call_args_list))


if __name__ == "__main__":
    unittest.main()
