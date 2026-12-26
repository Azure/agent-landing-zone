"""Release-notes amendment contract of util/release-validation/evidence.py."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

_PATH = Path(__file__).resolve().parents[1] / "util" / "release-validation" / "evidence.py"
_SPEC = importlib.util.spec_from_file_location("release_validation_evidence", _PATH)
evidence = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(evidence)

NOTES = (
    "## Changed\n- Fix.\n\n## Component versions\n\n| Component | Version |\n| --- | --- |\n"
    "| agent-app-ui | v1.0.0 |\n\n## Validation\n- Offline contracts passed.\n"
)


def status(provider, updated="2026-11-14T10:00:00Z"):
    return {"provider": provider, "location": "swedencentral", "updated": updated, "result": "passed"}


class AmendNotesTests(unittest.TestCase):
    def amend(self, notes, provider, **kwargs):
        return evidence.amend_notes(notes, status(provider, **kwargs), "https://run", f"https://{provider}.md")

    def test_adds_one_line_per_provider_and_keeps_headings_at_line_start(self):
        notes = self.amend(self.amend(NOTES, "bicep"), "terraform")
        lines = notes.splitlines()
        self.assertEqual([line for line in lines if line.startswith("## ")],
                         ["## Changed", "## Component versions", "## Validation"])
        validation = lines[lines.index("## Validation") + 1:]
        self.assertEqual(validation[0], "- Offline contracts passed.")
        self.assertIn("Live Bicep deployment", validation[1])
        self.assertIn("<!-- release-validation:bicep -->", validation[1])
        self.assertIn("Live Terraform deployment", validation[2])
        self.assertIn("<!-- release-validation:terraform -->", validation[2])
        self.assertIn("| agent-app-ui | v1.0.0 |", lines)

    def test_revalidation_replaces_only_the_same_provider_line(self):
        notes = self.amend(self.amend(NOTES, "bicep"), "terraform")
        notes = self.amend(notes, "bicep", updated="2026-11-21T10:00:00Z")
        self.assertEqual(notes.count("<!-- release-validation:bicep -->"), 1)
        self.assertEqual(notes.count("<!-- release-validation:terraform -->"), 1)
        self.assertIn("passed on 2026-11-21", notes)

    def test_appends_validation_section_when_missing(self):
        notes = self.amend("## Changed\n- Fix.\n\n", "terraform")
        self.assertEqual(notes.splitlines()[-2:][0], "## Validation")
        self.assertIn("<!-- release-validation:terraform -->", notes.splitlines()[-1])


class AmendHistoryTests(unittest.TestCase):
    def promoted(self):
        notes = evidence.amend_notes(NOTES, status("bicep"), "https://run", "https://bicep.md")
        return evidence.amend_notes(notes, status("terraform"), "https://run", "https://terraform.md")

    def revalidate(self, notes, day, **kwargs):
        statuses = [status(p, updated=f"2026-12-{day:02d}T10:00:00Z") for p in ("bicep", "terraform")]
        return evidence.amend_history(notes, statuses, f"https://run/{day}", **kwargs)

    def test_appends_compact_entries_after_promotion_evidence(self):
        notes = self.revalidate(self.revalidate(self.promoted(), 1), 2)
        validation = notes.splitlines()[notes.splitlines().index("## Validation") + 1:]
        self.assertIn("release-validation:bicep", validation[1])
        self.assertIn("release-validation:terraform", validation[2])
        self.assertEqual(validation[3], "- Revalidated on 2026-12-01: Bicep and Terraform passed "
                         "([workflow run](https://run/1)). <!-- release-validation:history -->")
        self.assertIn("2026-12-02", validation[4])

    def test_keeps_only_the_last_entries_and_ignores_a_repeated_run(self):
        notes = self.promoted()
        for day in range(1, 6):
            notes = self.revalidate(notes, day, keep=3)
        notes = self.revalidate(notes, 5, keep=3)
        history = [line for line in notes.splitlines() if "release-validation:history" in line]
        self.assertEqual([line[17:27] for line in history], ["2026-12-03", "2026-12-04", "2026-12-05"])

    def test_repromotion_keeps_provider_lines_before_history(self):
        notes = self.revalidate(self.promoted(), 1)
        notes = evidence.amend_notes(notes, status("bicep", updated="2026-12-09T10:00:00Z"), "https://run", "https://b.md")
        lines = notes.splitlines()
        self.assertIn("release-validation:history", lines[-1])
        self.assertIn("passed on 2026-12-09", lines[-2])


class DegradationTests(unittest.TestCase):
    def test_only_marked_blocklist_degradations_become_fixed_warnings(self):
        transcript = (
            "WARNING ⚠️ RAI_BLOCKLIST_DEGRADED state=not-applied blocklist=b: HTTP 500 token=canary\n"
            "WARNING ⚠️ RAI_BLOCKLIST_DEGRADED state=not-applied blocklist=b: repeated\n"
            "Docs mention RAI_BLOCKLIST_DEGRADED without a state.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "transcript.log").write_text(transcript, encoding="utf-8")
            warnings = evidence.evidence_warnings(Path(tmp) / "status.json")
        self.assertEqual(warnings, [evidence.DEGRADATION_TEXT["not-applied"]])
        self.assertNotIn("canary", " ".join(warnings))
        self.assertEqual(evidence.degradations("RAI_BLOCKLIST_DEGRADED state=preserved blocklist=b"),
                         [evidence.DEGRADATION_TEXT["preserved"]])

    def test_release_notes_keep_the_warning_next_to_the_pass(self):
        warning = evidence.DEGRADATION_TEXT["not-applied"]
        notes = evidence.amend_notes(NOTES, status("bicep"), "https://run", "https://b.md", [warning])
        line = next(line for line in notes.splitlines() if "release-validation:bicep" in line)
        self.assertIn(f"Warning: {warning}", line)
        notes = evidence.amend_history(notes, [status("bicep"), status("terraform")], "https://run/2",
                                       warnings=[f"Bicep: {warning}"])
        history = next(line for line in notes.splitlines() if "release-validation:history" in line)
        self.assertIn(f"passed ([workflow run](https://run/2)). Warning: Bicep: {warning}", history)


if __name__ == "__main__":
    unittest.main()
