"""Issue release tracking contract of util/issue-tracking/release_tracking.py."""

import importlib.util
from pathlib import Path
import unittest

_PATH = Path(__file__).resolve().parents[1] / "util" / "issue-tracking" / "release_tracking.py"
_SPEC = importlib.util.spec_from_file_location("release_tracking", _PATH)
tracking = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tracking)

SHA = "a" * 40


class LinkedIssuesTests(unittest.TestCase):
    def test_hub_pull_request_accepts_short_and_full_references(self):
        body = "Fixes #12\nresolves Azure/agent-landing-zone#13\nCloses https://github.com/Azure/agent-landing-zone/issues/14"
        self.assertEqual(tracking.linked_issues(tracking.HUB, body, []), [12, 13, 14])

    def test_component_pull_request_needs_the_hub_reference(self):
        body = "Fixes #5\nFixes Azure/agent-landing-zone#20"
        self.assertEqual(tracking.linked_issues("Azure/agent-app-ui", body, []), [20])

    def test_mentions_without_a_closing_keyword_are_ignored(self):
        self.assertEqual(tracking.linked_issues(tracking.HUB, "Refs #12, see #13", []), [])

    def test_development_links_count_only_for_the_hub(self):
        refs = [
            {"number": 30, "repository": {"nameWithOwner": "Azure/agent-landing-zone"}},
            {"number": 31, "repository": {"nameWithOwner": "Azure/agent-app-ui"}},
        ]
        self.assertEqual(tracking.linked_issues("Azure/agent-app-ui", None, refs), [30])


class TrackingStateTests(unittest.TestCase):
    def test_markers_round_trip_from_comments(self):
        comments = [{"body": tracking.marker("Azure/agent-app-ui", 227, SHA) + "\nMerged."}, {"body": None}]
        self.assertEqual(tracking.tracked_prs(comments), {("Azure/agent-app-ui", 227): SHA})

    def test_released_refs_use_hub_tag_and_pinned_component_commits(self):
        manifest = {"components": [
            {"repo": "https://github.com/Azure/agent-app-ui.git", "tag": "v3.7.3", "commit": SHA},
            {"repo": "https://github.com/Azure/agent-app-mcp.git", "tag": "v2.0.4"},
        ]}
        self.assertEqual(tracking.released_refs(manifest, "v7.5.19"), {
            "azure/agent-landing-zone": "v7.5.19",
            "azure/agent-app-ui": SHA,
            "azure/agent-app-mcp": "v2.0.4",
        })


class ArgumentTests(unittest.TestCase):
    def test_default_lookback_covers_prolonged_workflow_outages(self):
        self.assertEqual(tracking.parse_args([]).lookback_days, 90)

    def test_lookback_must_be_positive(self):
        with self.assertRaises(SystemExit) as error:
            tracking.parse_args(["--lookback-days", "0"])
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
