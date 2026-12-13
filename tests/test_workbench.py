import unittest
from unittest.mock import patch

from evidence.bundle import load
from evidence.crosscheck import RUN
from evidence.proposals import evaluate, model_callbacks, reviewed_config, skill_plan
from evidence.review import assess
from evidence.sandbox import Session, recall
from evidence.workbench import walkthrough
from mcp_server.domains import skill_config


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.pack = load(RUN / "fixture.json")
        self.before = load(RUN / "before.json")
        self.args = load(RUN / "cases/test-02.json")["inputs"]
        self.schemas = load(RUN / "b2-evolution.json")["schemas"]
        self.config = skill_config("fixture")
        self.ids = [r["relation_id"] for r in self.pack["relations"]
                    if r["type"] == "CONDITIONAL_ALTERNATIVE"]
        self.session = Session(self.pack, "v2")

    def rank(self, **kwargs):
        return evaluate(self.pack, self.schemas["v1"], self.ids, standard=self.args["standard"],
                        facts=self.args["facts"], **kwargs)

    def test_program(self):
        result = self.rank()
        self.assertEqual(result["selected"], "minimal")
        self.assertEqual(result["candidates"][0]["schema"], self.schemas["v2"])
        self.assertIn("incomplete", result["candidates"][2]["rejected"])
        self.assertFalse(result["published"])

    def test_hybrid(self):
        def complete(request):
            if "candidates" not in request:
                return [dict(name="small", ids=self.ids), dict(name="fake", ids=["absent"]),
                        dict(name="omit", ids=[])]
            names = {p["name"] for p in request["candidates"]}
            self.assertEqual(names, {"minimal", "batch", "small"})
            return {"minimal": 60, "batch": 100, "small": 90}
        generate, judge = model_callbacks(complete)
        result = self.rank(generate=generate, judge=judge)
        self.assertEqual(result["selected"], "small")
        self.assertEqual(result["mode"], "hybrid")
        self.assertTrue(result["requires_review"])

    def test_clause_veto(self):
        self.args["facts"]["records_complete"] = False
        self.assertIsNone(self.rank()["selected"])
        self.args["facts"].pop("records_complete")
        self.assertIsNone(self.rank()["selected"])

    def test_judge_range(self):
        generate = lambda ctx: [dict(name="one", ids=[]), dict(name="two", ids=[])]
        for score in (True, 101, -1, 1.5):
            with self.assertRaises(ValueError):
                self.rank(generate=generate, judge=lambda *_: dict(minimal=score, batch=0))

    def test_unverified(self):
        self.ids.append("unknown")
        with self.assertRaises(ValueError):
            self.rank()

    def test_standard_and_budget_cache(self):
        base = self.session.decide(**self.args, business=dict(price=99, budget=120))
        with patch("evidence.sandbox._trace", side_effect=AssertionError):
            edited = self.session.edit(base["id"], business=dict(budget=50))
            self.assertEqual(edited["recomputed"], ["business"])
            self.assertEqual(edited["record"]["status"], "conflict")
            changed = self.session.edit(base["id"], facts=dict(records_complete=False))
            self.assertEqual(changed["recomputed"], ["standard", "assessment"])
            self.assertEqual(changed["record"]["status"], "conflict")
        self.assertEqual(self.session.compare(base["id"])[0]["status"], "supported")

    def test_change_candidate(self):
        old = self.session.decide(**self.args, business=dict(price=1, budget=10, in_stock=True))
        row = self.session.edit(old["id"], candidate="C")["record"]
        self.assertEqual(row["inputs"]["business"], {"budget": 10})
        self.assertIn("price", row["missing_fields"])
        self.assertIn("fitment_evidence", row["missing_fields"])

    def test_dependency_diff(self):
        old = self.session.decide(**self.args)
        edit = self.session.edit(old["id"], candidate="C")
        diff = edit["difference"]
        self.assertEqual(diff["changed_inputs"]["candidate"], {"before": "B", "after": "C"})
        self.assertTrue(diff["removed_evidence"])
        self.assertEqual(diff["previous_status"], "supported")

    def test_equivalence(self):
        for file in sorted((RUN / "cases").glob("test-*.json")):
            args = load(file)["inputs"]
            record = self.session.decide(**args)["record"]
            self.assertEqual(record["assessment"], assess(self.pack, **args))

    def test_preserve_record(self):
        saved = self.session.decide(**self.args)
        saved["record"]["inputs"]["facts"]["records_complete"] = False
        row = self.session.edit(saved["id"], facts={"environment": None})
        self.assertEqual(row["record"]["status"], "pending")
        self.assertEqual(row["record"]["missing_fields"], ["environment"])
        self.assertIn("standard", row["reused"])

    def test_switch_device(self):
        saved = self.session.decide(**self.args)
        row = self.session.edit(saved["id"], device="P-08")
        self.assertEqual(row["record"]["inputs"]["facts"], {})

    def test_invalid_money(self):
        for budget in (True, -1, 0.5):
            with self.assertRaises(ValueError):
                self.session.decide(**self.args, business=dict(budget=budget))

    def test_knowledge_gap(self):
        request, = skill_plan(self.pack, self.schemas["v1"], self.config)["requests"]
        self.assertEqual(request["operations"][0]["relation_id"], self.ids[0])
        self.assertEqual(request["relation"], "CONDITIONAL_ALTERNATIVE")

    def test_skill_approval(self):
        self.config["relations"] = self.config["relations"][:-1]
        params = self.pack, self.schemas["v2"], self.config
        plan = skill_plan(*params)
        approval = dict(proposer="one", reviewer="two", approved=True, proposal_id=plan["proposal_id"])
        self.assertEqual(reviewed_config(*params, plan, approval), skill_config("fixture"))
        self.assertEqual(len(self.config["relations"]), 2)
        for bad in (dict(reviewer=" ＯＮＥ "), dict(approved=False), dict(proposal_id="other")):
            with self.assertRaises(ValueError):
                reviewed_config(*params, plan, dict(approval, **bad))
        with self.assertRaises(ValueError):
            reviewed_config(*params, dict(plan, add=["HAS_UNIT"]), approval)

    def test_skill_config_isolation(self):
        self.config["relations"].pop()
        self.assertIn("CONDITIONAL_ALTERNATIVE", skill_config("fixture")["relations"])

    def test_scope(self):
        for change in (dict(dataset="public"), dict(max_retries=8), dict(relations=["HAS_UNIT"])):
            with self.assertRaises(ValueError):
                skill_plan(self.pack, self.schemas["v2"], dict(self.config, **change))

    def test_recall(self):
        saved = self.session.decide(**self.args)
        same, = recall([saved], self.pack, self.pack, "v2", "v2")
        self.assertFalse(same["requires_review"])
        withdrawn, = recall([saved], self.pack, self.before, "v2", "v2")
        self.assertIn(self.ids[0], withdrawn["reasons"])
        self.assertEqual(withdrawn["recheck"]["record"]["status"], "pending")
        self.assertEqual(saved["record"]["status"], "supported")
        version, = recall([saved], self.pack, self.pack, "v2", "v3")
        self.assertEqual(version["reasons"], ["ontology_version"])

    def test_edited_record_refused(self):
        saved = self.session.decide(**self.args)
        saved["record"]["status"] = "pending"
        with self.assertRaises(ValueError):
            recall([saved], self.pack, self.before, "v2", "v1")

    def test_walkthrough(self):
        demo = walkthrough()
        self.assertTrue(demo["skill_gap"]["requests"][0]["execution_id"])
        self.assertEqual(demo["history"]["record"]["status"], "pending")
        self.assertEqual(demo["recall"][0]["recheck"]["record"]["status"], "supported")
        self.assertEqual([r["status"] for r in demo["comparison"]],
                         ["supported", "conflict", "pending", "conflict", "pending"])
