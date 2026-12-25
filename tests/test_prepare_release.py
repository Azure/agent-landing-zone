"""Release preparation contracts and fail-closed behavior."""

import json
import contextlib
import io
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))
import prepare_release as prepare


MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
TABLE = prepare.component_table(MANIFEST)
CHANGELOG = """# Changelog

## [Unreleased]

### Fixed

- Correct the release process.

## [v7.5.29] - 2026-12-08

### Changed

- Earlier release.
"""


class PrepareReleaseTests(unittest.TestCase):
    def test_version_requires_canonical_semver_without_prefix(self):
        self.assertEqual("v7.6.1", prepare.check_version("7.6.1"))
        for value in ("v7.6.1", "07.6.1", "7.6", "7.6.1-beta", "7.6.1\n"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                prepare.check_version(value)

    def test_changelog_adds_component_table_and_preserves_history(self):
        result = prepare.prepare_changelog(CHANGELOG, "v7.6.1", "2026-12-17", TABLE, "v7.5.29")
        self.assertIn("## [v7.6.1] - 2026-12-17\n\n### Fixed", result)
        self.assertIn("### Validation\n\n" + TABLE, result)
        self.assertIn("## [v7.5.29] - 2026-12-08\n", result)
        changed, _, table = prepare.publication.sections(result, "v7.6.1", "v7.5.29")
        self.assertIn("Correct the release process.", changed[0])
        prepare.publication.verify_table(table, MANIFEST)

    def test_changelog_fails_without_content_or_previous_release(self):
        for content in (
            CHANGELOG.replace("- Correct the release process.", "- "),
            CHANGELOG.replace("v7.5.29", "v7.5.28"),
            CHANGELOG.replace("[Unreleased]", "[v7.6.0] - 2026-12-14"),
            CHANGELOG.replace("### Fixed", "## [Unreleased]\n\n### Fixed"),
        ):
            with self.subTest(content=content), self.assertRaises(ValueError):
                prepare.prepare_changelog(content, "v7.6.1", "2026-12-17", TABLE, "v7.5.29")

    def test_changelog_rejects_mismatched_component_table(self):
        mcp_tag = next(item["tag"] for item in MANIFEST["components"] if item["name"] == "agent-app-mcp")
        content = CHANGELOG.replace(
            "## [v7.5.29]",
            "### Validation\n\n" + TABLE.replace(mcp_tag, "v0.0.0") + "\n\n## [v7.5.29]",
        )
        with self.assertRaisesRegex(ValueError, "component table"):
            prepare.prepare_changelog(content, "v7.6.1", "2026-12-17", TABLE, "v7.5.29")

    def test_existing_component_bindings_match_manifest(self):
        prepare.check_component_bindings(ROOT, MANIFEST)
        manifest = json.loads(json.dumps(MANIFEST))
        manifest["components"][0]["commit"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "Application definition"):
            prepare.check_component_bindings(ROOT, manifest)

    def test_existing_branch_stops_before_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
            (root / "file").write_text("test", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "file"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "base"], check=True)
            sha = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
            env = {"RELEASE_VERSION": "7.6.1", "GITHUB_SHA": sha,
                   "GITHUB_REPOSITORY": prepare.REPOSITORY, "CANDIDATE_DIR": str(root)}
            original = Path.cwd()
            try:
                with patch.dict(os.environ, env), \
                     patch.object(prepare, "assert_refs"), \
                     patch.object(prepare.publication, "get_optional", return_value={"ref": "existing"}), \
                     patch.object(prepare, "api_write") as write:
                    with self.assertRaisesRegex(ValueError, "already exists"):
                        prepare.main()
                    write.assert_not_called()
            finally:
                os.chdir(original)

    def test_moving_main_or_develop_fails_closed(self):
        with patch.object(prepare.publication, "api", side_effect=[
            {"commit": {"sha": "a" * 40}}, {"commit": {"sha": "c" * 40}},
        ]):
            with self.assertRaisesRegex(ValueError, "develop changed"):
                prepare.assert_refs("a" * 40, "b" * 40)

    def test_command_preserves_body_for_bash_and_powershell(self):
        body = prepare.make_pr_body(
            "v7.6.1", "a" * 40, "b" * 40,
            {(prepare.REPOSITORY, 123), ("Azure/agent-app-mcp", 456)},
        )
        command = prepare.pr_command("v7.6.1", "release/7.6.1", body)
        args = shlex.split(command)
        self.assertEqual(args[args.index("--body") + 1], body.rstrip())
        self.assertIn("Refs #123", command)
        self.assertIn("Refs Azure/agent-app-mcp#456", command)
        self.assertNotIn("'", body)
        with self.assertRaisesRegex(ValueError, "cannot safely"):
            prepare.pr_command("v7.6.1", "release/7.6.1", "Can't quote this")

    def test_prepare_branch_end_to_end_and_partial_failures(self):
        for scenario in ("success", "merge-conflict", "ref-unconfirmed", "ref-mismatch", "summary-failure"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "candidate"
                root.mkdir()
                for name in (
                    "manifest.json", "app-definition.json",
                    "infra/tests/contracts/fixtures/incorporated-foundation-normalization.json",
                ):
                    target = root / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ROOT / name, target)
                (root / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
                subprocess.run(["git", "init", "-q", str(root)], check=True)
                subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.invalid"], check=True)
                subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
                subprocess.run(["git", "-C", str(root), "add", "."], check=True)
                subprocess.run(["git", "-C", str(root), "commit", "-qm", "base"], check=True)
                sha = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
                summary = Path(directory) / "summary"
                env = {"RELEASE_VERSION": "7.6.1", "GITHUB_SHA": sha,
                       "GITHUB_REPOSITORY": prepare.REPOSITORY, "CANDIDATE_DIR": str(root),
                       "GITHUB_STEP_SUMMARY": str(root / "absent" / "summary") if scenario == "summary-failure" else str(summary)}
                writes = []

                def write(path, data):
                    writes.append(path)
                    if path.endswith("/git/blobs"):
                        return {"sha": "b" * 40}
                    if path.endswith("/git/trees"):
                        return {"sha": prepare.git("write-tree")}
                    if path.endswith("/git/commits"):
                        return {"sha": "c" * 40}
                    if path.endswith("/git/refs"):
                        if scenario == "ref-unconfirmed":
                            raise subprocess.CalledProcessError(1, ["gh"])
                        if scenario == "ref-mismatch":
                            return {"ref": data["ref"], "object": {"sha": "d" * 40}}
                        return {"ref": data["ref"], "object": {"sha": data["sha"]}}
                    raise self.failureException(f"Unexpected write: {path}")

                original = Path.cwd()
                output = io.StringIO()
                original_git = prepare.git

                def git(*args):
                    if scenario == "merge-conflict" and args[0] == "merge-tree":
                        raise subprocess.CalledProcessError(1, ["git", *args])
                    return original_git(*args)

                try:
                    with patch.dict(os.environ, env), contextlib.redirect_stdout(output), \
                         patch.object(prepare, "git", side_effect=git), \
                         patch.object(prepare, "assert_refs"), \
                         patch.object(prepare, "verify_component_releases"), \
                         patch.object(prepare, "api_write", side_effect=write), \
                         patch.object(prepare.publication, "get_optional", return_value=None), \
                         patch.object(prepare.publication, "api", return_value=[[]]), \
                         patch.object(prepare.publication, "previous_release", return_value={"tag_name": "v7.5.29"}), \
                         patch.object(prepare.publication, "tag_commit", side_effect=lambda repo, tag: (
                             None if repo == prepare.REPOSITORY and tag == "v7.6.1"
                             else sha if repo == prepare.REPOSITORY
                             else next(item["commit"] for item in MANIFEST["components"] if repo == "Azure/" + item["name"])
                         )), \
                         patch.object(prepare.publication, "previously_recorded", return_value={}), \
                         patch.object(prepare.publication, "commit_subjects", return_value=[]), \
                         patch.object(prepare.publication, "verified_prs", return_value={}), \
                         patch.object(prepare.publication, "issue_references", return_value={(prepare.REPOSITORY, 123)}):
                        if scenario == "success":
                            prepare.main()
                        elif scenario == "merge-conflict":
                            with self.assertRaisesRegex(ValueError, "conflicts with main"):
                                prepare.main()
                        else:
                            with self.assertRaisesRegex(RuntimeError, "inspect"):
                                prepare.main()
                finally:
                    os.chdir(original)
                self.assertEqual(0 if scenario == "merge-conflict" else 1,
                                 sum(path.endswith("/git/refs") for path in writes))
                if scenario == "merge-conflict":
                    self.assertEqual([], writes)
                self.assertTrue(all(not path.endswith("/pulls") for path in writes))
                if scenario == "success":
                    text = summary.read_text(encoding="utf-8")
                    self.assertIn("--head release/7.6.1", text)
                    self.assertIn("Refs #123", text)
                    self.assertIn("No pull request was created", text)
                elif scenario == "summary-failure":
                    self.assertIn("gh pr create", output.getvalue())


if __name__ == "__main__":
    unittest.main()
