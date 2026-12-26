"""Release publication and PR quality evidence contracts."""

import io
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))
import publish_release as publish
import release_evidence as evidence


HEAD = "a" * 40
BASE = "b" * 40
MERGE = "c" * 40
TREE = "d" * 40
CHECKOUT = "e" * 40
REPO = "Azure/agent-landing-zone"


def release_pr():
    return {
        "number": 42, "merged_at": "2026-01-02T00:00:00Z",
        "merge_commit_sha": MERGE,
        "head": {"sha": HEAD, "ref": "release/1.2.3", "repo": {"full_name": REPO}},
        "base": {"sha": BASE, "ref": "main", "repo": {"full_name": REPO}},
    }


def workflow_run():
    return {
        "id": 99, "run_attempt": 1, "path": evidence.WORKFLOW,
        "event": "pull_request", "head_sha": HEAD,
        "status": "completed", "conclusion": "success",
    }


class EvidenceTests(unittest.TestCase):
    def test_record_binds_pr_and_checked_out_tree(self):
        event = {"repository": {"full_name": REPO}, "pull_request": release_pr()}
        with patch.object(evidence, "git", side_effect=[CHECKOUT, TREE]):
            recorded = evidence.record(event, CHECKOUT, "99", "1")
        self.assertEqual((42, HEAD, BASE, CHECKOUT, TREE), (
            recorded["pr"], recorded["head"], recorded["base"],
            recorded["checkout"], recorded["tree"],
        ))
        for field, value in (("ref", "feature/test"), ("sha", "bad")):
            event["pull_request"]["head"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                evidence.record(event, CHECKOUT, "99", "1")
            event["pull_request"] = release_pr()
        with patch.object(evidence, "git", return_value=HEAD), self.assertRaises(ValueError):
            evidence.record(event, CHECKOUT, "99", "1")

    def test_run_requires_successful_github_actions_check_for_the_pr_head(self):
        check = {
            "id": 10, "name": "quality-gate", "app": {"id": 15368},
            "started_at": "2026-01-01T00:00:00Z",
            "completed_at": "2026-01-01T01:00:00Z",
            "status": "completed", "conclusion": "success",
            "details_url": f"https://github.com/{REPO}/actions/runs/99/job/10",
        }
        with patch.object(evidence, "api", side_effect=[[{"check_runs": [check]}], workflow_run()]):
            self.assertEqual(99, evidence._quality_run(REPO, HEAD, release_pr()["merged_at"])["id"])
        for key, value in (("conclusion", "failure"), ("completed_at", "2026-01-03T00:00:00Z"),
                           ("details_url", "https://evil.invalid/actions/runs/99/job/10")):
            invalid = dict(check, **{key: value})
            with self.subTest(key=key), patch.object(
                evidence, "api", return_value=[{"check_runs": [invalid]}],
            ), self.assertRaises(ValueError):
                evidence._quality_run(REPO, HEAD, release_pr()["merged_at"])
        bad_run = dict(workflow_run(), path=".github/workflows/other.yml")
        with patch.object(evidence, "api", side_effect=[[{"check_runs": [check]}], bad_run]):
            with self.assertRaises(ValueError):
                evidence._quality_run(REPO, HEAD, release_pr()["merged_at"])

    def test_newer_failed_check_does_not_reuse_older_success(self):
        checks = [
            {"id": 1, "name": "quality-gate", "app": {"id": 15368},
             "started_at": "2026-01-01T00:00:00Z", "status": "completed", "conclusion": "success"},
            {"id": 2, "name": "quality-gate", "app": {"id": 15368},
             "started_at": "2026-01-01T01:00:00Z", "status": "completed", "conclusion": "failure"},
        ]
        with patch.object(evidence, "api", return_value=[{"check_runs": checks}]):
            with self.assertRaises(ValueError):
                evidence._quality_run(REPO, HEAD, release_pr()["merged_at"])

    def test_reuse_requires_matching_artifact_and_unchanged_gate(self):
        payload = {"pr": 42, "head": HEAD, "base": BASE, "checkout": CHECKOUT,
                   "tree": TREE, "run_id": "99", "attempt": "1"}
        def fake_git(*args):
            return f"{MERGE} {BASE}" if args[0] == "rev-list" else TREE

        with patch.object(evidence, "merged_release", return_value=release_pr()), \
             patch.object(evidence, "git", side_effect=fake_git), \
             patch.object(evidence.subprocess, "run") as run, \
             patch.object(evidence, "_quality_run", return_value=workflow_run()), \
             patch.object(evidence, "_read_artifact", return_value=payload):
            self.assertTrue(evidence.reusable(REPO, MERGE))
            self.assertIn(".github/workflows/quality-gate.yml", run.call_args.args[0])
            for key, value in (("tree", BASE), ("head", BASE), ("pr", 43), ("attempt", "2")):
                with self.subTest(key=key):
                    with patch.object(evidence, "_read_artifact", return_value=dict(payload, **{key: value})):
                        with self.assertRaises(ValueError):
                            evidence.reusable(REPO, MERGE)
            run.side_effect = subprocess.CalledProcessError(1, "git")
            with self.assertRaises(subprocess.CalledProcessError):
                evidence.reusable(REPO, MERGE)

    def test_artifact_is_from_the_matching_run_and_has_one_bounded_file(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("release-quality-evidence.json", '{"tree":"test"}')
        artifact = {"name": "release-quality-evidence-99-1", "expired": False,
                    "size_in_bytes": len(buffer.getvalue()), "id": 12}
        result = subprocess.CompletedProcess(["gh"], 0, stdout=buffer.getvalue())
        with patch.object(evidence, "api", return_value=[{"artifacts": [artifact]}]), \
             patch.object(evidence.subprocess, "run", return_value=result):
            self.assertEqual({"tree": "test"}, evidence._read_artifact(REPO, workflow_run()))
        with patch.object(evidence, "api", return_value=[{"artifacts": [artifact, artifact]}]):
            with self.assertRaises(ValueError):
                evidence._read_artifact(REPO, workflow_run())


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {
            "tag": "v1.2.3",
            "components": [
                {"name": name, "tag": "v1.0.0"}
                for name in sorted(publish.COMPONENTS)
            ],
        }
        table = "\n".join(f"| {item['name']} | {item['tag']} |" for item in self.manifest["components"])
        self.changelog = (
            "## [v1.2.3] - 2026-01-02\n\n### Added\n\n- New functionality.\n\n"
            "### Validation\n\n| Component | Version |\n| --- | --- |\n"
            + table + "\n\n### Migration\n\n- No migration.\n\n"
            "## [v1.2.2] - 2026-01-01\n\n### Fixed\n\n- Unpublished fix.\n\n"
            "## [v1.2.1] - 2025-12-01\n\n### Fixed\n\n- Already published.\n"
        )

    def test_notes_include_unpublished_intermediate_changes_and_verified_references(self):
        prs = {REPO: {42: {}}, "Azure/agent-app-ui": {7: {}}}
        body = publish.notes("v1.2.3", "v1.2.1", self.manifest, self.changelog, prs, {(REPO, 9)})
        self.assertIn("Unpublished fix.", body)
        self.assertNotIn("Already published.", body)
        self.assertIn("Azure/agent-app-ui#7", body)
        self.assertIn("**Issues:** #9", body)
        self.assertLess(body.index("## Changed"), body.index("## Component versions"))
        self.assertLess(body.index("## Component versions"), body.index("## Validation"))
        self.assertNotIn("infra / AI Landing Zone", body)

    def test_validation_evidence_preserves_generated_references(self):
        body = publish.notes("v1.2.3", "v1.2.1", self.manifest, self.changelog,
                             {REPO: {42: {}}}, {(REPO, 9)})
        path = ROOT / "util" / "release-validation" / "evidence.py"
        spec = importlib.util.spec_from_file_location("validation_evidence", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        status = {"provider": "bicep", "location": "swedencentral",
                  "updated": "2026-01-02T00:00:00Z", "result": "passed"}
        amended = module.amend_notes(body, status, "https://run", "https://evidence")
        self.assertIn("<!-- release-validation:bicep -->", amended)
        self.assertIn("- **Azure/agent-landing-zone:** #42.", amended)
        self.assertIn("- **Issues:** #9.", amended)

    def test_component_table_mismatch_and_private_names_fail_closed(self):
        with self.assertRaises(ValueError):
            publish.notes("v1.2.3", "v1.2.1", self.manifest,
                          self.changelog.replace("v1.0.0", "v1.0.1", 1), {}, set())
        with self.assertRaises(ValueError):
            publish.notes("v1.2.3", "v1.2.1", self.manifest,
                          self.changelog.replace("New functionality.", "gptrag-1234567890"), {}, set())

    def test_previous_release_uses_semver_and_never_a_draft(self):
        releases = [
            {"tag_name": "v1.2.9", "draft": False},
            {"tag_name": "v1.2.10", "draft": False},
            {"tag_name": "v1.2.11", "draft": True},
            {"tag_name": "v2.0.0", "draft": False},
        ]
        self.assertEqual("v1.2.10", publish.previous_release(releases, "v1.3.0")["tag_name"])

    def test_release_input_requires_v_prefixed_version(self):
        manifest = {"tag": "v1.2.3", "components": [
            {"name": name, "repo": f"https://github.com/Azure/{name}.git",
             "tag": "v1.0.0", "commit": HEAD}
            for name in sorted(publish.COMPONENTS)
        ]}
        with patch.object(publish, "show", side_effect=[json.dumps(manifest), "v1.2.3", self.changelog]):
            self.assertEqual("v1.2.3", publish.release_input(MERGE, "release/1.2.3")[0])
        with patch.object(publish, "show", side_effect=[json.dumps(manifest), "1.2.3"]):
            with self.assertRaises(ValueError):
                publish.release_input(MERGE, "release/1.2.3")

    def test_previous_reference_sections_prevent_repeating_old_prs(self):
        releases = [{
            "tag_name": "v1.2.1", "draft": False,
            "body": "## Included pull requests and issues\n\n"
                    "- **agent-landing-zone:** #4, #5.\n"
                    "- **agent-app-ui:** Azure/agent-app-ui#7.\n"
                    "- **Issues:** #9.\n",
        }]
        previous = publish.previously_recorded(releases, "v1.2.1")
        self.assertEqual({4, 5}, previous[REPO.lower()])
        self.assertEqual({7}, previous["azure/agent-app-ui"])
        self.assertNotIn(9, previous[REPO.lower()])

    def test_issue_references_are_verified_as_issues(self):
        prs = {1: {"body": "Refs #969. Implements the specification.\n"}}
        with patch.object(publish, "planning_only", return_value=False), \
             patch.object(publish, "api", return_value={"number": 969}):
            self.assertEqual({(REPO, 969)}, publish.issue_references(REPO, prs))
        with patch.object(publish, "planning_only", return_value=False), \
             patch.object(publish, "api", return_value={"number": 969, "pull_request": {}}):
            with self.assertRaises(ValueError):
                publish.issue_references(REPO, prs)
        with patch.object(publish, "planning_only", return_value=False), \
             self.assertRaises(ValueError):
            publish.issue_references(REPO, {1: {"body": "Refs Azure/..#1"}})

    def test_multiple_issue_references_on_one_line(self):
        prs = {1: {"body": "Refs: #969, #970, and Azure/agent-app-ui#5.\n"}}
        with patch.object(publish, "planning_only", return_value=False), \
             patch.object(publish, "api", return_value={"number": 969}):
            self.assertEqual(
                {(REPO, 969), (REPO, 970), ("Azure/agent-app-ui", 5)},
                publish.issue_references(REPO, prs),
            )

    def test_spec_and_adr_only_prs_do_not_deliver_their_issues(self):
        files = {
            1: [{"filename": "specs/009-gateway/spec.md"},
                {"filename": "docs/adr/0050-gateway.md"}],
            2: [{"filename": "specs/009-gateway/tasks.md"},
                {"filename": "infra/bicep/main.bicep"}],
            3: [{"filename": "specs/009-gateway/plan.md",
                 "previous_filename": "config/gateway.py"}],
        }

        def fake_api(path, **kwargs):
            if "/files?" in path:
                return [files[int(path.split("/pulls/")[1].split("/")[0])]]
            return {"number": int(path.rsplit("/", 1)[1])}

        prs = {
            1: {"body": "Refs #1023\n"},
            2: {"body": "Refs #1076\n"},
            3: {"body": "Refs #1075\n"},
            4: {"body": "No issue.\n"},
        }
        with patch.object(publish, "api", side_effect=fake_api) as api:
            self.assertEqual({(REPO, 1076), (REPO, 1075)}, publish.issue_references(REPO, prs))
        self.assertFalse(any("/pulls/4/" in call.args[0] for call in api.call_args_list))

    def test_component_source_prs_require_same_release_head_and_merge_tree(self):
        pr = release_pr()
        pr["head"]["ref"] = "release/1.2.3"
        with patch.object(publish, "api", side_effect=[
            {"commit": {"tree": {"sha": TREE}}},
            {"commit": {"tree": {"sha": BASE}}},
        ]):
            with self.assertRaises(ValueError):
                publish.component_release_prs("Azure/agent-app-ui", "v1.0.0", {42: pr})

    def test_required_branch_checks_must_pass_before_merge(self):
        rules = [{"type": "required_status_checks", "parameters": {
            "required_status_checks": [
                {"context": "quality-gate", "integration_id": 15368},
                {"context": "release-branch-required", "integration_id": 15368},
                {"context": "extra", "integration_id": 123},
            ]}}]
        checks = [
            {"id": n, "name": name, "app": {"id": app}, "status": "completed",
             "conclusion": "success", "started_at": "2026-01-01T00:00:00Z",
             "completed_at": "2026-01-01T01:00:00Z"}
            for n, (name, app) in enumerate((
                ("quality-gate", 15368), ("release-branch-required", 15368), ("extra", 123),
                ("CodeQL", 57789),
            ))
        ]
        with patch.object(publish, "check_run"), patch.object(
            publish, "api", side_effect=[rules, [{"check_runs": checks}]],
        ):
            publish.verify_required_checks(release_pr())
        checks[-1]["conclusion"] = "failure"
        with patch.object(publish, "check_run"), patch.object(
            publish, "api", side_effect=[rules, [{"check_runs": checks}]],
        ), self.assertRaises(ValueError):
            publish.verify_required_checks(release_pr())

    def test_main_publishes_only_exact_pre_release_and_verifies_it(self):
        pr = release_pr()
        payload = {"repository": {"full_name": REPO}, "workflow_run": {
            "id": 99, "event": "push", "head_sha": MERGE,
            "head_branch": "main", "conclusion": "success",
        }}
        run = dict(workflow_run(), event="push", head_sha=MERGE, head_branch="main")
        previous = {"tag_name": "v1.2.1", "draft": False, "body": ""}
        published = {"draft": False, "prerelease": True, "name": "v1.2.3", "body": "notes\n"}
        components = [
            {"name": name, "repo": f"https://github.com/Azure/{name}.git",
             "tag": "v1.0.0", "commit": HEAD}
            for name in sorted(publish.COMPONENTS)
        ]
        tag_calls = []

        def fake_tag(repo, tag):
            if repo != REPO:
                return HEAD
            if tag == "v1.2.1":
                return BASE
            tag_calls.append(tag)
            return None if len(tag_calls) == 1 else MERGE

        def fake_api(path, **kwargs):
            if "/actions/runs/99" in path:
                return run
            if "/commits/" in path and "/pulls?" in path:
                return [[pr]]
            if "/releases?per_page=" in path:
                return [[previous]]
            if "/releases/tags/v1.2.3" in path:
                return published
            if "/releases/tags/v1.0.0" in path:
                return {"draft": False}
            raise AssertionError(path)

        with tempfile.TemporaryDirectory() as directory:
            event = Path(directory) / "event.json"
            event.write_text(json.dumps(payload), encoding="utf-8")
            with patch.dict("os.environ", {"GITHUB_EVENT_PATH": str(event)}), \
                 patch.object(publish, "api", side_effect=fake_api), \
                 patch.object(publish, "merged_release", return_value=pr), \
                 patch.object(publish, "verify_required_checks"), \
                 patch.object(publish, "release_input", return_value=("v1.2.3", {"components": components}, "")), \
                 patch.object(publish, "get_optional", return_value=None), \
                 patch.object(publish, "tag_commit", side_effect=fake_tag), \
                 patch.object(publish, "git", return_value=TREE), \
                 patch.object(publish, "show", return_value=json.dumps({"components": components})), \
                 patch.object(publish, "commit_subjects", return_value=[]), \
                 patch.object(publish, "notes", return_value="notes\n"), \
                 patch.object(publish.subprocess, "run") as process:
                publish.main()
            commands = [call.args[0] for call in process.call_args_list]
            create = next(command for command in commands if command[:3] == ["gh", "release", "create"])
            self.assertIn("--prerelease", create)
            self.assertEqual(MERGE, create[create.index("--target") + 1])
            self.assertEqual("v1.2.3", create[create.index("--title") + 1])
            self.assertNotIn("--latest", create)

    def test_existing_release_is_left_unchanged_and_conflicting_tag_fails(self):
        pr = release_pr()
        payload = {"repository": {"full_name": REPO}, "workflow_run": {
            "id": 99, "event": "push", "head_sha": MERGE,
            "head_branch": "main", "conclusion": "success",
        }}
        run = dict(workflow_run(), event="push", head_sha=MERGE, head_branch="main")
        existing = {"draft": False, "name": "v1.2.3"}

        def fake_api(path, **kwargs):
            return run if "/actions/runs/" in path else [[pr]]

        with tempfile.TemporaryDirectory() as directory:
            event = Path(directory) / "event.json"
            event.write_text(json.dumps(payload), encoding="utf-8")
            with patch.dict("os.environ", {"GITHUB_EVENT_PATH": str(event)}), \
                 patch.object(publish, "api", side_effect=fake_api), \
                 patch.object(publish, "merged_release", return_value=pr), \
                 patch.object(publish, "verify_required_checks"), \
                 patch.object(publish, "release_input", return_value=("v1.2.3", {}, "")), \
                 patch.object(publish, "get_optional", return_value=existing), \
                 patch.object(publish, "tag_commit", return_value=MERGE), \
                 patch.object(publish.subprocess, "run") as process:
                publish.main()
                process.assert_not_called()
                with patch.object(publish, "tag_commit", return_value=HEAD):
                    with self.assertRaises(ValueError):
                        publish.main()
                process.assert_not_called()


if __name__ == "__main__":
    unittest.main()
