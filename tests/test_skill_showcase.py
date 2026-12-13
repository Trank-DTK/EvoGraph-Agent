"""Portable fixture-only Skill comparison, without a database or model."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evidence.bundle import load
from graph_reasoning.snapshot import digest
from scripts import skill_showcase as page


class ShowcaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page.build()

    def test_six_cases_and_source_scope(self):
        cases = self.data["cases"]
        self.assertEqual(set(cases), {"dry", "wet", "missing"})
        before = cases["dry"]["before"]
        for row in cases.values():
            self.assertEqual(row["before"], before)
        self.assertEqual(before["status"], "pending")
        self.assertEqual(cases["dry"]["after"]["status"], "supported")
        self.assertEqual(cases["wet"]["after"]["status"], "conflict")
        self.assertEqual(cases["missing"]["after"]["missing"], ["environment"])
        d2, d3, d4 = self.data["sources"]
        self.assertEqual(before["evidence"], d2["ids"] + d3["ids"])
        self.assertEqual(cases["dry"]["after"]["evidence"], before["evidence"] + d4["ids"])
        self.assertEqual((d3["row"], d4["row"]), (2, 2))
        for key in ("missing", "wet"):
            self.assertEqual(cases[key]["after"]["evidence"], before["evidence"])

    def test_feedback_and_privileges_are_separate(self):
        feedback = self.data["feedback"]
        self.assertEqual(feedback["evidence"], self.data["sources"][2]["ids"])
        self.assertEqual(feedback["controls"], dict(timeout="retry", missing_source="retrieve", misread="clarify"))
        self.assertEqual(self.data["skills"]["knowledge-evolution"]["tools"], ["propose_ontology_update"])
        self.assertEqual(set(self.data["skills"]["maintenance-review"]["tools"]),
                         {"search_faultcase", "search_documents", "query_graph", "check_standard"})

    def test_changed_archive_is_not_presented(self):
        saved = load(page.ARCHIVE)
        expected = dict(saved, neo4j=None)
        for change in ("event", "rollback", "evidence", "publication"):
            bad = deepcopy(saved)
            if change == "event":
                bad["archived_event"] = "other"
            elif change == "rollback":
                bad["neo4j"]["reader"]["rollback_matches"] = False
            elif change == "evidence":
                bad["neo4j"]["reader"]["after"]["source_checks"][-1]["evidence_ids"] = []
            else:
                bad["neo4j"]["fresh_namespace"]["submission"]["publication"] = True
            with self.assertRaises(ValueError, msg=change):
                page._check_archive(bad, expected, self.data["cases"])

    def test_optional_summary_requires_pinned_content_and_current_snapshot(self):
        self.assertEqual(self.data["drafts"], [])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "untrusted.json"
            rows = [dict(snapshot="other", variant="before", path_evidence_ids=[])]
            path.write_text(json.dumps(rows), encoding="utf8")
            with self.assertRaises(ValueError):
                page._drafts(path, self.data["cases"])
            with patch.object(page, "DRAFT_DIGEST", digest(rows)), self.assertRaises(ValueError):
                page._drafts(path, self.data["cases"])

    def test_standalone_encoding_and_repeatability(self):
        self.assertEqual(page.render(self.data), page.render(page.build()))
        html = page.render(dict(self.data, marker="</script><script>alert(1)</script>"))
        self.assertNotIn("<script>alert(1)", html)
        self.assertNotIn("__RECORD__", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("http://", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("debug-", html)
