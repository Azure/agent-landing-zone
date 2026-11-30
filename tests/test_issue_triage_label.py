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
        api.assert_not_called()

    @patch.object(triage, "api")
    def test_mismatched_issue_type_fails_before_adding_a_label(self, api):
        api.side_effect = [issue("Task"), [[]]]
        with self.assertRaises(ValueError):
            triage.apply(request("Feature"), self.endpoint)
        self.assertEqual(api.call_count, 2)

    @patch.object(triage, "api")
    def test_missing_issue_type_fails_before_adding_a_label(self, api):
        api.side_effect = [{**issue(), "type": None}, [[]]]
        with self.assertRaises(ValueError):
            triage.apply(request("Feature"), self.endpoint)
        self.assertEqual(api.call_count, 2)


if __name__ == "__main__":
    unittest.main()
