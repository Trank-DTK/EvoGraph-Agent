from pathlib import Path
import tempfile
import unittest

from mcp_server.documents import Documents


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "示例.md"
        self.path.write_text("# 手册\n\n## 第一节\n术语甲又称术语乙。\n", encoding="utf-8-sig")
        self.index = Documents(self.root)

    def test_verbatim_and_stable(self):
        one = self.index.search("术语甲")
        e = one["evidence"][0]
        self.assertEqual(e["locator"], dict(filename="示例.md", section="手册 / 第一节", line=4, column=1))
        self.assertEqual(e["excerpt"], "术语甲又称术语乙。")
        self.assertEqual(one["data"]["matches"][0]["evidence_ids"], [e["evidence_id"]])
        two = Documents(self.root).search("术语甲")
        self.assertEqual(one["evidence"], two["evidence"])
        self.assertNotEqual(one["request_id"], two["request_id"])
        self.path.write_text("术语甲改称术语丙。", encoding="utf-8")
        revised = Documents(self.root).search("术语甲")["evidence"][0]
        self.assertEqual(e["asset_id"], revised["asset_id"])
        self.assertNotEqual(e["asset_version"], revised["asset_version"])
        self.assertNotEqual(e["evidence_id"], revised["evidence_id"])

    def test_missing_and_filters(self):
        for options in (dict(asset_ids=[]), dict(asset_ids=["absent"]), dict(equipment_id="DEMO")):
            r = self.index.search("术语甲", **options)
            self.assertEqual(r["status"], "insufficient_evidence")
            self.assertEqual(r["evidence"], [])
            self.assertTrue(r["missing_fields"])
        self.assertEqual(self.index.search("星际旅行")["missing_fields"], ["matching_passage"])
        e = self.index.search("术语甲")["evidence"][0]
        self.assertEqual(self.index.search("术语甲", asset_ids=[e["asset_id"]])["evidence"], [e])

    def test_long_line_overlap_and_limit(self):
        text = "甲" * 359 + "交界位置" + "乙" * 450
        self.path.write_text(text + "\n第二处交界位置", encoding="utf-8")
        docs = Documents(self.root)
        result = docs.search("交界位置", limit=1)
        self.assertEqual(len(result["evidence"]), 1)
        e = result["evidence"][0]
        self.assertEqual(e["locator"]["line"], 1)
        self.assertTrue(text[e["locator"]["column"]-1:].startswith(e["excerpt"]))
        self.assertIn("交界位置", e["excerpt"])
        self.assertEqual(len(docs.search("交界位置")["evidence"]), 2)

    def test_validation(self):
        for term, limit in (("   ", 5), ("。！", 1), ("甲" * 101, 1), ("术语", 21), ("术语", 0)):
            with self.assertRaises(ValueError):
                self.index.search(term, limit=limit)
