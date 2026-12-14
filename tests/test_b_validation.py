from copy import deepcopy
import unittest

from scripts.b_validation import SPEC, benchmark, load, public_check, summarize


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.spec = load(SPEC)
        self.truth = self.spec["truth"]
        draft = deepcopy(self.truth)
        del draft["conditions"]["revision"]
        self.record = dict(trace_id="test", model="mock", asset="D4",
                           versions=[draft, self.truth], elapsed_ms=20)

    def test_condition_vs_cost(self):
        report = benchmark(self.spec, 1)
        full, cheap, first = (report["arms"][k] for k in ("full", "no_filter", "first_valid_rule_first"))
        self.assertEqual(report["options"]["edge"], dict(self.truth, form="edge"))
        self.assertEqual([r["rejected"] for r in report["screening"]],
                         [[], [], ["revision"], ["model"], ["environment"], ["direction"], ["evidence_ids"]])
        self.assertTrue(full["exact"] and first["exact"])
        self.assertLess(full["impact"], first["impact"])
        self.assertLess(cheap["cost"], full["cost"])
        self.assertEqual(cheap["missing_or_wrong"], ["revision"])

    def test_public_cells_and_locator(self):
        case = self.spec["public"]
        result = public_check(case)
        self.assertEqual([r["cell"] for r in result["evidence"]], ["B2", "B3"])
        self.assertIsNone(result["human_ms"])
        with self.assertRaises(ValueError):
            public_check(dict(case, page=25))

    def test_no_invented_duration_or_revisions(self):
        self.assertIsNone(summarize([], self.truth))
        data = summarize([self.record, dict(self.record, trace_id="other", versions=[self.truth],
                                            elapsed_ms=40)], self.truth)
        self.assertEqual((data["retained"], data["total"], data["revisions"], data["median_ms"]),
                         (6, 6, 1, 30))
        self.assertEqual(data["trials"][0]["initial"]["retained"], 2)

    def test_revision_count_ignores_metadata(self):
        first, final = self.record["versions"]
        for versions, expected in (
            ([final, dict(final, timestamp="later")], 0),
            ([first, dict(first, note="review"), final, dict(final, note="approved")], 1),
            ([final, dict(final, direction=["B", "A"]), final], 2),
        ):
            with self.subTest(expected=expected):
                result = summarize([dict(self.record, versions=versions)], self.truth)
                self.assertEqual(result["revisions"], expected)
                self.assertEqual(result["trials"][0]["revisions"], expected)
                self.assertTrue(result["trials"][0]["final"]["exact"])

    def test_invalid_trace(self):
        for change in (dict(versions=[]), dict(elapsed_ms=float("nan")), dict(elapsed_ms=-1),
                       dict(asset="D3"), dict(versions=[self.truth]*2), dict(versions=[{}])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize([dict(self.record, **change)], self.truth)
        with self.assertRaises(ValueError):
            summarize([self.record, self.record], self.truth)
