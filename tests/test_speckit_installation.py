"""Regression checks for the repository's managed Spec Kit installation."""

import hashlib
import json
import re
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("integration", ["copilot", "speckit"])
def test_managed_files_match_installation_manifest(integration):
    manifest = json.loads(
        (ROOT / ".specify" / "integrations" / f"{integration}.manifest.json").read_text(
            encoding="utf-8"
        )
    )
    for relative_path, expected_hash in manifest["files"].items():
        content = (ROOT / relative_path).read_bytes()
        assert hashlib.sha256(content).hexdigest() == expected_hash, relative_path


def test_installation_metadata_agrees():
    state = json.loads((ROOT / ".specify" / "integration.json").read_text(encoding="utf-8"))
    options = json.loads(
        (ROOT / ".specify" / "init-options.json").read_text(encoding="utf-8")
    )
    assert state["version"] == options["speckit_version"]
    assert state["integration_settings"]["copilot"]["script"] == "ps"
    assert state["integration_settings"]["copilot"]["parsed_options"]["skills"] is True
    for integration in ("copilot", "speckit"):
        manifest = json.loads(
            (
                ROOT / ".specify" / "integrations" / f"{integration}.manifest.json"
            ).read_text(encoding="utf-8")
        )
        assert manifest["version"] == state["version"]


def test_bug_extension_and_copilot_skills_are_available():
    registry = json.loads(
        (ROOT / ".specify" / "extensions" / ".registry").read_text(encoding="utf-8")
    )
    bug = registry["extensions"]["bug"]
    assert bug["enabled"] is True
    expected_skills = {
        "speckit-bug-assess",
        "speckit-bug-fix",
        "speckit-bug-test",
    }
    assert expected_skills <= set(bug["registered_skills"])

    extension_manifest = ROOT / ".specify" / "extensions" / "bug" / "extension.yml"
    assert bug["manifest_hash"] == (
        "sha256:" + hashlib.sha256(extension_manifest.read_bytes()).hexdigest()
    )
    version = re.search(
        r"""(?m)^  version:\s*["']?([^"'\s]+)""",
        extension_manifest.read_text(encoding="utf-8"),
    )
    assert version is not None and version.group(1) == bug["version"]
    for skill in expected_skills:
        content = (ROOT / ".github" / "skills" / skill / "SKILL.md").read_text(
            encoding="utf-8"
        )
        assert f"name: {skill}\n" in content
        assert "  source: extension:bug\n" in content
        assert f"  version: {bug['version']}\n" in content
