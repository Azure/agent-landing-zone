"""Regression coverage for documentation-only quality gate routing."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))
SPEC = importlib.util.spec_from_file_location(
    "quality_gate", ROOT / ".github" / "scripts" / "quality-gate.py",
)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def prerequisites(required):
    return {
        "changes": {"result": "success", "outputs": {"infrastructure": required, "reused": "false"}},
        "agentic-assets": {"result": "success"},
        **{
            name: {"result": "success" if required == "true" else "skipped"}
            for name in gate.INFRASTRUCTURE_JOBS
        },
    }


class RoutingTests(unittest.TestCase):
    def test_missing_release_evidence_falls_back_to_full_push_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            output = str(Path(directory) / "output")
            environment = {
                "EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main",
                "GITHUB_REPOSITORY": "Azure/agent-landing-zone",
                "GITHUB_SHA": "a" * 40, "GITHUB_OUTPUT": output,
            }
            with patch.dict(os.environ, environment), \
                 patch.object(sys, "argv", ["quality-gate.py", "classify"]), \
                 patch.object(gate, "reusable", side_effect=ValueError("missing artifact")):
                gate.main()
            self.assertEqual("infrastructure=true\nreused=false\n", Path(output).read_text())

    def test_specification_and_documentation_markdown_skip_infrastructure(self):
        self.assertTrue(gate.documentation_only([
            "docs/adr/ADR-0044-customer-managed-routing.md",
            "specs/008-customer-managed-routing/spec.md",
            "specs/008-customer-managed-routing/contracts/routing-scenario-matrix.md",
            "README.md", "CHANGELOG.md", "CONTRIBUTING.md",
        ]))

    def test_mixed_and_unknown_paths_require_all_infrastructure_checks(self):
        for path in (
            "infra/bicep/main.bicep", "infra/terraform/main.tf",
            "scripts/preDeploy.sh", "scripts/preDeploy.ps1", "config/setup.py",
            "contracts/schema.json", "main.parameters.json", "manifest.json",
            "azure.yaml", "tests/test_quality_gate.py",
            ".github/workflows/quality-gate.yml", ".github/scripts/quality-gate.py",
            ".github/skills/example/SKILL.md", "AGENTS.md", "unknown.md",
            "docs/example.py", "specs/example.json", "docs/../infra/README.md",
        ):
            with self.subTest(path=path):
                self.assertFalse(gate.documentation_only(["specs/example/spec.md", path]))
        self.assertFalse(gate.documentation_only([]))

    @patch.object(gate.subprocess, "run")
    def test_non_pr_events_always_run_full_checks(self, run):
        for event in ("push", "merge_group", "workflow_dispatch"):
            self.assertTrue(gate.infrastructure_required(event, "", ""))
        run.assert_not_called()

    def test_invalid_pr_revisions_fail_explicitly(self):
        with self.assertRaises(ValueError):
            gate.infrastructure_required("pull_request", "", "a" * 40)

    @patch.object(gate.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "git"))
    def test_unavailable_diff_fails_instead_of_skipping_checks(self, run):
        with self.assertRaises(subprocess.CalledProcessError):
            gate.infrastructure_required("pull_request", "a" * 40, "b" * 40)

    @patch.object(gate.subprocess, "run")
    def test_large_diffs_are_not_truncated_and_paths_are_nul_delimited(self, run):
        docs = [f"specs/example/{index}.md".encode() for index in range(3100)]
        run.return_value.stdout = b"\0".join(docs + [b"infra/main.bicep", b""])
        self.assertTrue(gate.infrastructure_required("pull_request", "a" * 40, "b" * 40))
        run.return_value.stdout = b"docs/with\nnewline.md\0specs/with space.md\0"
        self.assertFalse(gate.infrastructure_required("pull_request", "a" * 40, "b" * 40))

    def test_git_diff_includes_deleted_and_renamed_code_but_not_base_only_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", directory, *args], text=True,
                ).strip()

            def write(path, content):
                target = Path(directory) / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

            def commit():
                git("add", ".")
                git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-qm", "test")
                return git("rev-parse", "HEAD")

            git("init", "-q")
            write("infra/source.py", "original\n")
            original = commit()
            write("infra/base-only.py", "new base\n")
            base = commit()
            git("checkout", "-q", "--detach", original)
            write("specs/example/spec.md", "# Specification\n")
            head = commit()
            run = gate.subprocess.run

            def in_repository(*args, **kwargs):
                return run(*args, cwd=directory, **kwargs)

            with patch.object(gate.subprocess, "run", side_effect=in_repository):
                self.assertFalse(gate.infrastructure_required("pull_request", base, head))
                git("mv", "infra/source.py", "specs/example/renamed.md")
                head = commit()
                self.assertTrue(gate.infrastructure_required("pull_request", base, head))
                git("checkout", "-q", "--detach", original)
                git("rm", "-q", "infra/source.py")
                head = commit()
                self.assertTrue(gate.infrastructure_required("pull_request", base, head))


class AggregateTests(unittest.TestCase):
    def test_complete_full_and_docs_only_runs_pass(self):
        for required in ("true", "false"):
            gate.verify(prerequisites(required))

    def test_release_evidence_allows_only_the_expected_skips(self):
        needs = prerequisites("false")
        needs["changes"]["outputs"]["reused"] = "true"
        needs["agentic-assets"]["result"] = "skipped"
        gate.verify(needs)
        needs["terraform-contracts"]["result"] = "success"
        with self.assertRaises(ValueError):
            gate.verify(needs)

    def test_failure_cancellation_and_unexpected_skips_never_pass(self):
        for required in ("true", "false"):
            for name in gate.EXPECTED_JOBS:
                for result in ("failure", "cancelled", "skipped"):
                    if required == "false" and name in gate.INFRASTRUCTURE_JOBS and result == "skipped":
                        continue
                    needs = prerequisites(required)
                    needs[name]["result"] = result
                    with self.subTest(required=required, name=name, result=result):
                        with self.assertRaises(ValueError):
                            gate.verify(needs)

    def test_missing_jobs_outputs_or_unknown_jobs_fail_closed(self):
        for required in ("", "unknown", None):
            needs = prerequisites("false")
            needs["changes"]["outputs"] = {"infrastructure": required}
            with self.assertRaises(ValueError):
                gate.verify(needs)
        for name in gate.EXPECTED_JOBS:
            needs = prerequisites("true")
            del needs[name]
            with self.assertRaises(ValueError):
                gate.verify(needs)
        needs = prerequisites("true")
        needs["unknown"] = {"result": "success"}
        with self.assertRaises(ValueError):
            gate.verify(needs)


if __name__ == "__main__":
    unittest.main()
