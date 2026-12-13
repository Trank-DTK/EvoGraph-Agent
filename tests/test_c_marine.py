import unittest

from evidence.bundle import build, load
from evidence.crosscheck import RUN
from evidence.tools import EvidenceTools
from scripts.c_marine import MANIFEST, review_marine


class Marine(unittest.TestCase):
    def setUp(self):
        self.pack = build(MANIFEST)

    def test_round_trip(self):
        out = review_marine(self.pack)
        self.assertEqual(len({r["evidence_id"] for r in out["records"]}), 10)
        self.assertEqual(out["lookups"], 20)
        self.assertEqual(out["by_finding"]["control"], 1)

    def test_isolation(self):
        frozen = load(RUN / "public.json")
        self.assertTrue(set(frozen["active_versions"]).isdisjoint(self.pack["active_versions"]))
        self.assertEqual(EvidenceTools(frozen).search_faultcase(device="Flagship")["status"], "not_found")
        self.assertEqual(EvidenceTools(self.pack).search_faultcase(device="P-07")["status"], "not_found")

    def test_wrong_source(self):
        self.pack["assets"][0]["source_uri"] = self.pack["assets"][1]["source_uri"]
        with self.assertRaisesRegex(ValueError, "URL"):
            review_marine(self.pack)

    def test_cannot_infer_part(self):
        self.pack["evidence"][0]["fields"]["candidate"] = "B"
        with self.assertRaisesRegex(ValueError, "fitment"):
            review_marine(self.pack)

    def test_preserve_uncertainty(self):
        self.pack["evidence"][1]["fields"]["cause"] = "已确定"
        with self.assertRaisesRegex(ValueError, "unresolved"):
            review_marine(self.pack)

    def test_non_electrical_control(self):
        self.pack["evidence"][-1]["fields"]["cause"] = "报警系统失效导致火灾"
        with self.assertRaisesRegex(ValueError, "control"):
            review_marine(self.pack)
