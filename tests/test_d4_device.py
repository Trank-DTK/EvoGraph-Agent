from hashlib import sha256
import json
import unittest

from scripts.b_validation import SPEC, load, summarize
from scripts.d4_device import ROOT, TASK, CHECK, collect, decode, source


class DeviceTests(unittest.TestCase):
    def test_recorded_calls(self):
        folder = ROOT/"docs/run"
        traces = load(folder/"d4-traces.json")
        log = load(folder/"d4-calls.json")
        self.assertEqual((log["input"], log["task"], log["check"]), (source(), TASK, CHECK))
        self.assertEqual(len(traces), 5)
        for record, trace in zip(log["runs"], traces, strict=True):
            self.assertEqual(record["trace_id"], trace["trace_id"])
            self.assertEqual(trace["model"], log["options"]["model"])
            first, last = record["calls"]
            self.assertEqual([first["stage"], last["stage"]], ["draft", "check"])
            self.assertTrue(0 < first["cumulative_ns"] < last["cumulative_ns"])
            self.assertEqual(trace["elapsed_ms"], last["cumulative_ns"]/1e6)
            versions = []
            for call in record["calls"]:
                self.assertEqual(call["returned_model"], trace["model"])
                text = call["content"]
                self.assertEqual(sha256(text.encode()).hexdigest(), call["sha256"])
                draft = decode(text)
                if not versions or versions[-1] != draft:
                    versions.append(draft)
            self.assertEqual(versions, trace["versions"])
        self.assertEqual(summarize(traces, load(SPEC)["truth"]), load(folder/"b-validation.json")["device"])

    def test_missing_condition_is_not_filled(self):
        final = load(SPEC)["truth"]
        partial = dict(final, conditions={})
        for second in (partial, final):
            replies = iter([partial, second])
            trace, log = collect(lambda _: (json.dumps(next(replies)), "mock", "stop"), "mock", {})
            self.assertEqual(trace["versions"], [partial] if partial == second else [partial, final])
            self.assertEqual(len(log["calls"]), 2)

    def test_truncation_rejected(self):
        with self.assertRaises(ValueError):
            collect(lambda _: ("{}", "mock", "length"), "mock", {})
