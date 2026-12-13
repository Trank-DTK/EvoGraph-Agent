import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from evidence.bundle import load
from evidence.crosscheck import RUN
from scripts.c_delivery import build_report, check_local_summary, check_pdf, columbia, compare_b


class Delivery(unittest.TestCase):
    def test_public_reference_only(self):
        pack = load(RUN / "public.json")
        out = columbia(pack)
        self.assertEqual(out["device"], "COL-MSB")
        self.assertEqual([r["locator"]["row"] for r in out["table"]], [2, 3])
        self.assertNotIn(out["photo_reference"]["asset_id"], pack["active_versions"])
        self.assertFalse(out["photo_reference"]["verified_this_run"])
        self.assertTrue(out["photo_reference"]["image_verified"])
        photo = out["photo_reference"]
        self.assertEqual(photo["review_status"], "confirmed_reference_only")
        self.assertEqual(photo["evidence_id"], "ev-7368536b7cc1934f9afcd22c")
        self.assertTrue(photo["review"]["source"].endswith("#issuecomment-7671450044"))
        self.assertEqual(photo["review"]["spacing_positions"], [9, 11])
        self.assertEqual(out["snapshot_update"], "on_hold")
        self.assertEqual(out["fitment"], "pending")
        self.assertEqual(out["oem_project_use"]["status"], "confirmed_by_project_owner")
        self.assertTrue(out["oem_project_use"]["source"].endswith("/issues/7"))
        self.assertTrue(out["manufacturer_reference"]["source"].endswith("#page=21"))
        self.assertEqual(out["outstanding"], ["OEM configuration match and applicability to COL-MSB"])
        self.assertEqual(pack, load(RUN / "public.json"))

    def test_wrong_investigation_in_asset_and_evidence(self):
        pack = load(RUN / "public.json")
        for row in pack["assets"] + pack["evidence"]:
            if row["asset_id"] == "N1":
                row["source_uri"] = "https://www.ntsb.gov/investigations/Pages/DCA95MM014.aspx"
        with self.assertRaisesRegex(ValueError, "metadata mismatch"):
            columbia(pack)

    def test_n4_must_remain_separate(self):
        pack = load(RUN / "public.json")
        pack["active_versions"]["N4"] = "1"
        with self.assertRaisesRegex(ValueError, "reference only"):
            columbia(pack)

    def test_unreviewed_unit_coordinates(self):
        pack = load(RUN / "public.json")
        unit = next(e for e in pack["evidence"] if e["asset_id"] == "N2")
        unit["locator"]["columns"]["单元"] = "B99"
        with self.assertRaisesRegex(ValueError, "rows mismatch"):
            columbia(pack)

    def test_replaced_image(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "substitute.jpg"
            path.write_bytes(b"other")
            with patch("scripts.c_delivery.PHOTO", path):
                with self.assertRaisesRegex(ValueError, "N4 image hash mismatch"):
                    columbia(load(RUN / "public.json"))

    def test_pdf_change(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "other.pdf"
            path.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "hash"):
                check_pdf(path)

    def test_wrong_figure(self):
        pack = load(RUN / "public.json")
        next(e for e in pack["evidence"] if e["asset_id"] == "N2")["locator"]["figure"] = "5"
        with self.assertRaises(ValueError):
            columbia(pack)

    def test_b_mismatches(self):
        case = load(RUN / "cases/test-02.json")["output"]
        steps = load(RUN / "b2-evolution.json")["steps"]
        for field in ("edition", "source", "revision", "instance", "condition"):
            with self.subTest(field=field):
                b = load(RUN / "b-minimal-evolution.json")
                if field == "edition":
                    b["comparison"]["standard"]["clauses"][0]["card"]["version"] = "T2"
                elif field == "source":
                    b["published"]["changes"][0]["evidence_ids"] = case["data"]["path"][0]["evidence_ids"]
                elif field == "revision":
                    del b["published"]["changes"][0]["rule"]["conditions"]["revision"]
                elif field == "condition":
                    b["published"]["after"]["wet"] = "ok"
                else:
                    b["instance_only"]["ontology"] = "v3"
                with self.assertRaises(ValueError):
                    compare_b(b, case, steps)

    def test_local_is_not_platform(self):
        report = build_report()["C2"]
        local = report["B_local"]
        ids = report["A_separate_runs"]["query_graph"]["path_ids"]
        for field, value in (("platform_dialogues", 4), ("publication_verified", True),
                             ("calls", 6.0), ("path_evidence", 6), ("excluded_R3", ids[0])):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "local summary"):
                check_local_summary(dict(local, **{field: value}), ids, local["excluded_R3"])

    def test_final_judgments(self):
        c = build_report()["C2"]
        self.assertEqual(c["S1"]["missing"], ["subchapter_j_applicable"])
        self.assertEqual(len(c["S1"]["citations"]), 2)
        self.assertEqual(c["local"]["test-05"]["missing"], ["environment"])
        self.assertEqual(c["local"]["test-06"]["standard"], "conflict")
        self.assertEqual(c["local"]["test-06"]["status"], "conflict")
        graph = c["B_graph_archive"]
        self.assertEqual(len(graph["sources"]), 5)
        self.assertNotIn(graph["excluded"], graph["sources"])
        self.assertFalse(c["A_separate_runs"]["propose_ontology_update"]["approval_verified"])
