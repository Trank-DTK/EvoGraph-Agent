"""Source fidelity and isolation for private Markdown tables."""
import json
from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from mcp_server.documents import Documents
from mcp_server.server import create_app

SAMPLE = """# 示例
正文关键词
<table>
<tr><th rowspan="2">设备编号</th><th colspan="2">运行参数</th></tr>
<tr><td>甲&amp;乙</td><td>示例值</td></tr>
<tr><td></td><td>示例值</td><td>示例值</td></tr>
</table>"""


class TableTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "example.md"
        self.path.write_bytes(SAMPLE.replace("\n", "\r\n").encode("utf-8-sig"))
        self.docs = Documents(self.folder)

    def search(self, term, **options):
        return self.docs.search(term, table_only=True, **options)["evidence"]

    def test_spans_coordinates_and_empty_cells(self):
        first, = self.search("设备编号")
        self.assertEqual(first["locator"], dict(filename="example.md", table=1, row=1, col=1,
                                               rowspan=2, colspan=1, line=4, column=5))
        self.assertEqual(self.search("运行参数")[0]["locator"]["colspan"], 2)
        self.assertEqual(self.search("甲&乙")[0]["locator"]["col"], 2)
        hits = self.search("示例值")
        self.assertEqual([(h["locator"]["row"], h["locator"]["col"]) for h in hits],
                         [(2, 3), (3, 2), (3, 3)])
        self.assertEqual(len({h["evidence_id"] for h in hits}), 3)
        self.assertEqual(self.search("示例值", limit=1), hits[:1])
        for hit in hits:
            pos = hit["locator"]
            raw = SAMPLE.splitlines()[pos["line"]-1][pos["column"]-1:]
            self.assertTrue(raw.startswith("<td>示例值</td>"))
            self.assertEqual(hit["review_status"], "unreviewed")

    def test_literal_scope_and_version(self):
        self.assertTrue(self.docs.search("正文关键词")["evidence"])
        self.assertFalse(self.search("正文关键词"))
        self.assertFalse(self.search("甲乙"))
        self.assertFalse(self.search("示例值示例值"))
        for options in (dict(asset_ids=[]), dict(asset_ids=["other"]), dict(equipment_id="unknown")):
            self.assertEqual(self.search("示例值", **options), [])
        hit = self.search("示例值")[0]
        self.assertEqual(self.search("示例值", asset_ids=[hit["asset_id"]])[0], hit)
        self.path.write_bytes(self.path.read_bytes() + b"\n")
        revised = Documents(self.folder).search("示例值", table_only=True)["evidence"][0]
        self.assertNotEqual(hit["evidence_id"], revised["evidence_id"])

    def test_table_short_literals_preserve_symbols_and_paragraph_validation(self):
        self.path.write_text("<table><tr><td>25°C</td><td>5*</td><td>50</td></tr></table>", encoding="utf8")
        docs = Documents(self.folder)
        for term, expected in (("°C", "25°C"), ("5*", "5*")):
            with self.subTest(term=term):
                for query in (term, f" {term} "):
                    self.assertEqual([h["excerpt"] for h in docs.search(query, table_only=True)["evidence"]],
                                     [expected])
                with self.assertRaises(ValueError):
                    docs.search(term)
        for term in (" ° ", "5 ", "  ", "5" * 101):
            with self.subTest(term=term), self.assertRaises(ValueError):
                docs.search(term, table_only=True)

    def test_reject_whole_malformed_table_but_keep_text(self):
        for bad in ('<tr><td rowspan="2">错误</td></tr>', '<tr><td colspan="0">错误</td></tr>',
                    '<tr><td>错误</td><td>内容</td></tr><tr><td>错误</td></tr>',
                    '<tr><td>错误</td><td rowspan="2">内容</td></tr><tr><td colspan="2">错误</td></tr>',
                    '<tr><td>错误<table></table></td></tr>', '<tr><td>错误</tr>'):
            with self.subTest(markup=bad):
                self.path.write_text(f"<table>{bad}</table>\n{SAMPLE}", encoding="utf8")
                docs = Documents(self.folder)
                result = docs.search("错误", table_only=True)
                self.assertFalse(result["evidence"])
                self.assertIn("跳过", result["warnings"][-1])
                self.assertEqual(docs.search("设备编号", table_only=True)["evidence"][0]["locator"]["table"], 2)
                self.assertTrue(docs.search("正文关键词")["evidence"])

    def test_mcp_audit_coordinates_without_cell_text(self):
        log = self.folder / "audit.jsonl"
        token = "t"*40
        with TestClient(create_app(self.folder, token, log)) as client:
            client.headers.update({"Authorization": "Bearer " + token, "Accept": "application/json, text/event-stream"})
            response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "search_documents", "arguments": {"query": "示例值", "table_only": True}}})
            data = response.json()["result"]["structuredContent"]
        self.assertEqual(data["evidence"], self.search("示例值"))
        raw = log.read_text(encoding="utf8")
        event = json.loads(raw)
        self.assertTrue(event["table_only"])
        self.assertEqual(event["request_id"], data["request_id"])
        self.assertEqual([r["col"] for r in event["sources"]], [3, 2, 3])
        self.assertNotIn("示例值", json.dumps(event, ensure_ascii=False))
        self.assertNotIn("example.md", raw)
