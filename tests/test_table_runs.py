import json
import unittest

from scripts.check_table_runs import ROOT, verify


class TableRunTests(unittest.TestCase):
    def setUp(self):
        self.source = json.loads((ROOT / "docs/run/a2-tables.json").read_bytes())["probes"][-1]
        args = dict(query="5*", asset_ids=[self.source["asset_id"]], table_only=True, limit=1)
        self.row = dict(request_id="req-" + "a"*16, tool="search_documents", status="ok",
                        table_only=True, sources=[self.source])
        self.record = dict(run_id="debug-" + "1"*32, calls=[dict(tool="search_documents", args=args)],
                           rows=[self.row], errors=[], answer="", question="query 为「5*」")

    def test_mcp_success_and_missing_answer_are_distinct(self):
        report = verify(self.record, [self.row], self.source, "5*")
        self.assertEqual((report["tool_status"], report["answer_status"]), ("ok", "empty"))
        self.record["answer"] = (f"原文「5*」，证据 {self.source['evidence_id']}，表 69，"
                                 "表内第 6 行第 1 列，源文件第 7675 行第 349 列。")
        report = verify(self.record, [self.row], self.source, "5*")
        self.assertEqual(report["answer_status"], "matched")
        self.assertNotIn("answer", report)
        for old, new in (("349", "34"), ("5*", "5"), ("5*", "5 *"), ("表 69", "表 6"), ("ev-", "ev-a")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify(dict(self.record, answer=self.record["answer"].replace(old, new)), [self.row], self.source, "5*")

    def test_reject_corrections_even_after_correct_citation(self):
        answer = (f"原文「5*」，证据 {self.source['evidence_id']}，表 69，"
                  "表内第 6 行第 1 列，源文件第 7675 行第 349 列。")
        note = (f"（request_id：{self.row['request_id']}；源文件：船舶电气设备维修指南.md；"
                "命中字段：excerpt，仅命中符号本身，未作任何设备判断。）")
        report = verify(dict(self.record, answer=answer + "\n\n" + note), [self.row], self.source, "5*")
        self.assertEqual(report["answer_status"], "matched")
        for suffix in ("更正，前面的定位作废，实际是表 12，第 30 行。", "\n以上信息有误。",
                       note + "另见表12。", note.replace("指南", "手册"), note.replace("req-a", "req-b")):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                verify(dict(self.record, answer=answer + suffix), [self.row], self.source, "5*")

    def test_needs_exact_audit_and_single_scoped_call(self):
        for rows in ([], [self.row]*2, [dict(self.row, table_only=False)]):
            with self.assertRaises(ValueError):
                verify(self.record, rows, self.source, "5*")
        with self.assertRaises(ValueError):
            verify(dict(self.record, question="query 为「°C」"), [self.row], self.source, "5*")
        self.record["calls"][0]["args"]["asset_ids"] = []
        with self.assertRaises(ValueError):
            verify(self.record, [self.row], self.source, "5*")

    def test_stream_delta_final_and_empty(self):
        from scripts.run_table_dialogue import parse
        event = dict(type="tool", tool_name="search_documents", tool_arguments='{"query":"5*"}')

        def stream(items):
            return ["data: " + json.dumps(dict(data=e)) for e in items] + ["data: [DONE]"]

        result = parse(stream([event]))
        self.assertEqual(result["answer"], "")
        self.assertEqual(result["calls"][0]["args"]["query"], "5*")
        delta = dict(type="final_answer", content="原文", answer_phase="delta")
        self.assertEqual(parse(stream([delta, delta]))["answer"], "原文原文")
        final = dict(type="final_answer", content="完整答复")
        self.assertEqual(parse(stream([delta, final]))["answer"], "完整答复")
        self.assertTrue(parse(stream([dict(type="error")]))["errors"])
