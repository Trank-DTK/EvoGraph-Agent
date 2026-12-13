"""Issue 19. Model callbacks are synthetic and the test graph is always isolated."""
import os
import unittest
from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4

from evidence.bundle import load
from evolution.comparison import evaluate, model_callbacks, prepare_inputs
from evolution.comparison_demo import _simulated_judge
from evolution.service import Evolution, _draft
from graph_reasoning.snapshot import digest, prepare
from graph_reasoning.store import GraphStore
from tests.test_evolution import RUN, samples


def setup_case():
    pack = load(RUN / "fixture.json")
    base = load(RUN / "b2-evolution.json")["schemas"]["v1"]
    case = load(RUN / "cases/test-02.json")["inputs"]
    refs = {e["evidence_id"]: e for e in pack["evidence"]}
    rows = [dict(r, status="candidate", evidence=[refs[k] for k in r["evidence_ids"]])
            for r in samples()]
    snapshot = dict(dataset="fixture", version=2, digest=digest(prepare(pack)), relations=rows)
    return pack, base, case, snapshot


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.pack, self.base, self.case, self.snapshot = setup_case()

    def compare(self, **options):
        draft = _draft("test", "v1", self.base, self.snapshot, ["D4"])
        inputs = prepare_inputs(draft, self.base, self.pack, self.case["standard"], self.case["facts"], **options)
        return evaluate(self.base, self.snapshot, draft["data"], inputs)

    def test_semantics_before_cost(self):
        def propose(ctx):
            claim = ctx["claim"]
            bad = deepcopy(claim)
            del bad["conditions"]["revision"]
            return [dict(bad, form="edge"), dict(claim, form="edge", direction=["B", "A"]),
                    dict(claim, form="edge", types=["Part", "Device"])]

        result = self.compare(generate=propose)
        edge, rule, cheap, reversed_edge, mistyped = result["candidates"]
        self.assertEqual(result["selected"], "edge")
        self.assertLess(edge["impact"], rule["impact"])
        self.assertLess(cheap["cost"], edge["cost"])
        for item, field in ((cheap, "revision"), (reversed_edge, "direction"), (mistyped, "types")):
            self.assertIn(field, item["rejected"])
        self.assertEqual(edge["diff"][0]["name"], "CONDITIONAL_ALTERNATIVE")

    def test_unknown_cannot_be_promoted(self):
        for v in (False, None):
            self.case["facts"]["records_complete"] = v
            self.assertIsNone(self.compare()["selected"])

    def test_unknown_semantics_and_missing_reasons(self):
        def uncertain(ctx):
            return {k: {"valid": None, "reason": "模拟，需人工复核"} for k in ctx["items"]}
        self.assertIsNone(self.compare(judge=uncertain)["selected"])
        self.assertIsNone(self.compare(judge=lambda _: {})["selected"])

    def test_wrong_source(self):
        self.pack["evidence"][-1]["excerpt"] = "changed"
        with self.assertRaises(ValueError):
            self.compare()

    def test_callback_cannot_overrule_constraints_or_force_a_migration(self):
        seen = []

        def complete(request):
            context = request["context"]
            self.assertEqual(context["base_schema"], self.base)
            if "option" not in context:
                return [dict(context["claim"], form="edge", evidence_ids=["unrelated"])]
            seen.append(context["option"]["form"])
            answers = _simulated_judge(context)
            if seen[-1] == "edge":
                answers["revision"]["valid"] = None
            return answers

        generate, judge = model_callbacks(complete)
        result = self.compare(generate=generate, judge=judge)
        self.assertIsNone(result["selected"])
        self.assertEqual(result["reason"], "requires_rule_migration")
        self.assertEqual(seen, ["edge", "rule"])
        self.assertIn("evidence_ids", result["candidates"][-1]["rejected"])

    def test_existing_relation_only_adds_missing_condition(self):
        rule = load(RUN / "b2-evolution.json")["schemas"]["v2"]
        del rule["relation_types"]["CONDITIONAL_ALTERNATIVE"]["conditions"]["environment"]
        self.base = rule
        result = self.compare()
        edge = result["candidates"][0]
        self.assertEqual((edge["cost"], edge["diff"][0]["op"]), (1, "add_condition"))
        self.assertEqual(edge["diff"][0]["name"], "environment")


@unittest.skipUnless(os.getenv("B1_TEST_URI"), "Requires isolated Neo4j")
class ComparisonIntegration(unittest.TestCase):
    def setUp(self):
        from neo4j import GraphDatabase
        pw = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), pw) if pw else None
        self.driver = GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth)
        self.addCleanup(self.driver.close)
        self.db = os.getenv("B1_TEST_DATABASE", "neo4j")
        self.store = GraphStore(self.driver, self.db, "compare_" + uuid4().hex)
        self.service = Evolution(self.store, "fixture")
        self.service.init_schema()
        self.pack, _, case, _ = setup_case()
        self.params = dict(bundle=self.pack, standard=case["standard"], facts=case["facts"])
        self.reviewer = Evolution(self.store, "fixture", role="reviewer", actor="test-review")
        self.publisher = Evolution(self.store, "fixture", role="publisher", actor="test-release")

    def test_roundtrip(self):
        from evolution.comparison_demo import run
        report = run(self.driver, self.db)
        self.assertEqual(report["published"]["ontology"], "v2")
        self.assertEqual(report["instance_only"]["ontology"], "v2")
        self.assertEqual(report["published"]["event"]["scope"]["revision"], "R2")
        self.assertEqual(report["published"]["event"]["kind"], "ontology")
        self.assertEqual(report["instance_only"]["event"]["kind"], "fact")
        self.assertEqual(report["published"]["after"]["dry"], "ok")
        self.assertTrue(report["published"]["replay_same_event"])

    def test_gate_and_binding(self):
        self.store.ingest(self.pack)
        propose = self.service.propose_compared_update
        for missing in (["missing"], ["D1", "D4"]):
            self.assertIsNone(propose(missing, "v0", **self.params)["data"]["proposal_id"])
        self.params["facts"]["records_complete"] = False
        self.assertIsNone(propose(["D4"], "v0", **self.params)["data"]["proposal_id"])
        self.params["facts"]["records_complete"] = True
        self.assertIsNone(propose(["D4"], "v0", **self.params, judge=lambda _: {})["data"]["proposal_id"])
        calls = []

        def judge(ctx):
            calls.append(ctx["option"]["form"])
            return _simulated_judge(ctx)

        pid = propose(["D4"], "v0", **self.params, judge=judge)["data"]["proposal_id"]
        other = propose(["D4"], "v0", **self.params)["data"]["proposal_id"]
        self.assertNotEqual(pid, other)
        self.assertEqual(other, propose(["D4"], "v0", **self.params)["data"]["proposal_id"])
        review = self.reviewer.review(pid, "approve", "synthetic")
        rid = review["review_record_id"]
        self.assertEqual(self.publisher.apply_ontology_update(other, "v0", rid)["status"], "pending")
        self.reviewer.review(other, "approve", "independent simulated decision")
        with self.assertRaises(PermissionError):
            self.publisher.apply_ontology_update(other, "v0", rid)
        same = Evolution(self.store, "fixture", role="publisher", actor="test-review")
        with self.assertRaises(PermissionError):
            same.apply_ontology_update(pid, "v0", rid)
        with self.assertRaises(ValueError):
            self.service.publication_event(pid)
        with patch.dict("evolution.comparison.WEIGHTS", {"add_relation_type": 99}):
            self.assertEqual(self.publisher.apply_ontology_update(pid, "v0", rid)["status"], "stale")
        self.assertFalse(self.store.facts("fixture")["relations"])
        self.assertEqual(self.publisher.apply_ontology_update(pid, "v0", rid)["status"], "applied")
        self.assertEqual(calls, ["edge", "rule"])

    def test_snapshot_change_during_judgment(self):
        self.store.ingest(self.pack)

        def advance(ctx):
            self.store.ingest(load(RUN / "before.json"), 1)
            return _simulated_judge(ctx)

        result = self.service.propose_compared_update(["D4"], "v0", judge=advance, **self.params)
        self.assertEqual(result["status"], "stale")
        self.assertIsNone(result["data"]["proposal_id"])
