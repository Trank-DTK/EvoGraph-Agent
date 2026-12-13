import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from evidence.tools import EvidenceTools
from scripts.ict_marine import DATA, build, export, photo_bytes, previous_cases, read_data, verify


class ExhibitionTests(unittest.TestCase):
    def setUp(self):
        self.pack = build()

    def test_count_and_overlap(self):
        m = verify(self.pack)
        self.assertEqual([m[k] for k in ("cases", "photos", "sections", "evidence", "entities",
                                        "candidate_edges", "case_lookups")], [83, 37, 42, 601, 510, 535, 166])
        old = previous_cases(self.pack)
        self.assertEqual(len(old), 12)
        self.assertEqual({k for k, v in old.items() if v["linked"]},
                         {"DCA24MM031", "DCA24FM035", "DCA24FM052", "DCA23FM026"})

    def test_same_vessel_different_investigations(self):
        found = EvidenceTools(self.pack).search_faultcase(device="American Mariner")
        self.assertEqual({e["fields"]["investigation"] for e in found["evidence"]},
                         {"DCA23FM013", "DCA24FM032"})
        self.assertTrue(found["warnings"])

    def test_edition_and_scope(self):
        tools = EvidenceTools(self.pack)
        c = self.pack["sections"][0]
        for version in ("2024-10-01", "2025-10-01"):
            result = tools.check_standard(c["object_type"], version, c["item"],
                                          dict(c["scope"], **c["requires"]), "46 CFR")
            self.assertEqual(result["status"], "pending")
            self.assertEqual(len(result["evidence"]), int(version == c["version"]))

    def test_reject_cross_case(self):
        edges = self.pack["relations"]
        edges[0]["evidence_ids"] = edges[6]["evidence_ids"]
        with self.assertRaises(ValueError):
            verify(self.pack)

    def test_reject_wrong_page(self):
        self.pack["evidence"][0]["locator"]["page"] += 1
        with self.assertRaises(ValueError):
            verify(self.pack)

    def test_reject_published(self):
        self.pack["relations"][0]["status"] = "published"
        with self.assertRaises(ValueError):
            verify(self.pack)

    def test_reject_missing_edge(self):
        self.pack["relations"].pop()
        with self.assertRaises(ValueError):
            verify(self.pack)

    def test_reject_changed_source_and_photo(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cases.csv").write_bytes((DATA / "cases.csv").read_bytes() + b"x")
            with self.assertRaisesRegex(ValueError, "snapshot"):
                read_data(root)
            (root / "images").mkdir()
            photo = self.pack["photos"][0]
            (root / "images" / photo["file"]).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "photo"):
                photo_bytes(root, photo)

    def test_offline_export(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "new"
            self.assertEqual(export(out)["unique_cases"], 91)
            self.assertEqual(json.loads((out / "graph.json").read_bytes()), self.pack)
            html = (out / "index.html").read_text(encoding="utf8")
            self.assertNotIn("/*DATA*/null", html)
            self.assertIn("DCA24FM013", html)
            with self.assertRaises(FileExistsError):
                export(out)
