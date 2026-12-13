"""The acceptance checks must run without the team's private documents or credentials."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from mcp_server.documents import Documents
from scripts.check_documents import verify


class SourceChecks(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "example.md"
        self.path.write_bytes(("# 标题\r\n示例段落\r\n![图](https://example.invalid/img)\r\n"
                               "<table></table>\r\n异常\x82\r\n").encode("utf-8-sig"))
        self.docs = Documents(self.folder)
        self.reply = self.docs.search("示例段落")
        hit = self.reply["evidence"][0]
        self.cases = {hit["asset_id"]: (hit["asset_version"], "示例段落", 2)}

    def test_output_withholds_excerpt_and_filename(self):
        report = verify(self.folder, self.docs.search, self.cases)
        row, = report["sources"]
        self.assertEqual((row["external_images"], row["html_tables"], row["suspect_lines"]), (1, 1, [5]))
        for term in ("示例段落", "example.md", "example.invalid"):
            self.assertNotIn(term, str(report))

    def test_changed_source_fails_before_query(self):
        self.path.write_bytes(self.path.read_bytes() + b"\n")
        search = Mock()
        with self.assertRaisesRegex(RuntimeError, "Version changed"):
            verify(self.folder, search, self.cases)
        search.assert_not_called()

    def test_inconsistent_evidence_rejected(self):
        for key, wrong in (("line", 3), ("filename", "other.md"), ("asset_id", "wrong"),
                           ("evidence_id", "wrong"), ("excerpt", "示例段落以及无依据内容")):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                reply = self.docs.search("示例段落")
                hit = reply["evidence"][0]
                (hit["locator"] if key in hit["locator"] else hit)[key] = wrong
                verify(self.folder, Mock(return_value=reply), self.cases)

    def test_empty_allowlist_cannot_return_a_match(self):
        with self.assertRaisesRegex(RuntimeError, "empty asset scope"):
            verify(self.folder, Mock(return_value=self.reply), self.cases)

    def test_missing_audit_rejected(self):
        log = self.folder / "search.jsonl"
        log.write_bytes(b"")
        with self.assertRaisesRegex(RuntimeError, "audit mismatch"):
            verify(self.folder, self.docs.search, self.cases, log)
