"""Synthetic receipts exercise the parser, never the actual publication path."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.c3_handoff import FILES, RUN, archive, collect, evaluate, load, run


class C3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = archive()

    def setUp(self):
        before = deepcopy(self.ref["historical"])
        before.pop("checked_at")
        after = deepcopy(before)
        actual = dict(after["integration"]["separate_simulation"], state="applied")
        after["integration"].update(proposer=actual, publication_verified=True)
        old = dict(deepcopy(self.ref["baseline"]), proposer=actual,
                   separate_simulation=after["integration"]["separate_simulation"])
        new = deepcopy(old)
        new["proposer"] = dict(before["integration"]["proposer"], state="pending")
        for i, row in enumerate(new["review"] + new["trials"], 1):
            row["run_id"] = f"debug-{i:032x}"
            for n, call in enumerate(row.get("calls", [row])):
                call["request_id"] = f"req-{10*i+n:016x}"
        self.files = dict(zip(FILES, (before, after, old, new)))
        self.new = new

    def check(self):
        return evaluate(self.files, self.ref)

    def test_absent(self):
        result = evaluate({}, self.ref)
        self.assertEqual(result["missing"], list(FILES))
        self.assertEqual(result["original"], {})
        self.assertFalse(result["replay_ids"])

    def test_complete(self):
        result = self.check()
        self.assertTrue(result["manual_review_required"])
        self.assertFalse(result["missing"])
        self.assertIn("批准后发布", result["publication"])
        self.assertEqual(len(result["replay_ids"]), 4)

    def test_repeat_check(self):
        self.files[FILES[0]] = self.files[FILES[1]]
        self.assertIn("到场时已发布", self.check()["publication"])

    def test_b_only(self):
        result = evaluate({FILES[3]: self.new}, self.ref)
        self.assertEqual(result["missing"], list(FILES[:3]))
        self.assertIn("待补", result["publication"])

    def test_old_id(self):
        self.new["trials"][0]["run_id"] = self.ref["runs"][0]
        with self.assertRaisesRegex(ValueError, "复用"):
            self.check()

    def test_duplicate_request(self):
        self.new["trials"][1]["request_id"] = self.new["review"][0]["calls"][1]["request_id"]
        with self.assertRaisesRegex(ValueError, "重复"):
            self.check()

    def test_wrong_agent(self):
        self.new["review"][1]["skill"] = self.new["review"][0]["skill"]
        with self.assertRaisesRegex(ValueError, "Skill"):
            self.check()

    def test_one_history_lookup_allowed(self):
        self.new["review"][1]["calls"].pop()
        self.assertEqual(self.check()["replay_ids"][1], "req-0000000000000014")

    def test_no_public_followup(self):
        self.new["review"][0]["calls"].pop()
        with self.assertRaisesRegex(ValueError, "补检"):
            self.check()

    def test_mixed_publication(self):
        self.files[FILES[1]]["integration"]["proposer"] = self.new["proposer"]
        with self.assertRaises(ValueError):
            self.check()

    def test_receipt_flag(self):
        self.files[FILES[1]]["integration"]["publication_verified"] = False
        with self.assertRaisesRegex(ValueError, "发布核验"):
            self.check()

    def test_changed_receipt(self):
        self.files[FILES[1]]["integration"]["receipt_ids"].reverse()
        with self.assertRaisesRegex(ValueError, "原平台"):
            self.check()

    def test_control_wrong_cases(self):
        self.new["separate_simulation"]["cases"]["missing"] = "ok"
        with self.assertRaisesRegex(ValueError, "三种条件"):
            self.check()

    def test_no_duplicate_proposal(self):
        self.new["trials"][0]["tools"].append("propose_ontology_update")
        with self.assertRaisesRegex(ValueError, "提案"):
            self.check()

    def test_wrong_source(self):
        self.new["trials"][0]["evidence_ids"] = [self.ref["independent"]["excluded_R3"]]
        with self.assertRaisesRegex(ValueError, "来源"):
            self.check()

    def test_wrong_snapshot(self):
        self.new["review"][0]["snapshot"] = self.new["review"][1]["snapshot"]
        with self.assertRaisesRegex(ValueError, "快照"):
            self.check()

    def test_fields_and_exclusion(self):
        rows = {e["evidence_id"]: e for e in load(RUN / "fixture.json")["evidence"]}
        path = self.ref["path_ids"]
        self.assertEqual([rows[i]["fields"] for i in path[:3]],
                         [{"device": "P-07"}, {"model": "M"}, {"revision": "R2"}])
        self.assertEqual(len(set(path)), 5)
        self.assertNotIn(self.ref["independent"]["excluded_R3"], path)

    def test_split_and_redaction(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root / "A", root / "B"
            a.mkdir()
            b.mkdir()
            self.new["ignored"] = "NEVER_PRINT_THIS_VALUE"
            for name, doc in self.files.items():
                ((b if name == FILES[-1] else a) / name).write_text(json.dumps(doc), encoding="utf-8-sig")
            out = root / "out"
            result = run([a, b], out)
            self.assertFalse(result["missing"])
            self.assertEqual(len(list(out.iterdir())), 3)
            for path in out.iterdir():
                self.assertNotIn("NEVER_PRINT_THIS_VALUE", path.read_text(encoding="utf8"))
            with self.assertRaisesRegex(ValueError, "重复"):
                collect([a, a])
            with self.assertRaises(FileExistsError):
                run([a, b], out)

    def test_duplicate_json_key(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / FILES[3]
            path.write_text('{"state":"approved","state":"applied"}', encoding="utf8")
            with self.assertRaisesRegex(ValueError, "重复"):
                collect([path.parent])
