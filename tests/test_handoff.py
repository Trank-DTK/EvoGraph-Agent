"""Read-only replay checks. All write transitions below use fresh synthetic namespaces."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

from neo4j import GraphDatabase

from evolution.service import Evolution
from mcp_server.domains import ROOT
from scripts.check_handoff import decision, inspect_graph, trial_record
from scripts.prepare_trial import prepare_trial
from scripts.run_trial import D4
from scripts.trial_operator import operate


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.reader, self.proposer = json.loads((ROOT / "docs/trial-traces.json").read_bytes())
        self.trace = self.reader["result"]

    def test_trial_receipt_requires_exact_mcp_pair(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        logs = root / "logs"
        logs.mkdir()
        entry = self.proposer["result"]
        key = self.proposer["run_id"]
        start = {k: entry[k] for k in ("tool", "role", "dataset", "snapshot", "request_id")}
        start["status"] = "started"
        record = dict(answer="模拟 v1 待审核 " + D4 + " proposal_id: " + "a"*64,
                      calls=self.proposer["tools"], rows=[start, entry])
        local = logs / f"trial-{key}.json"
        local.write_text(json.dumps(record), encoding="utf8")
        audit = logs / "trial-proposer.jsonl"

        def write(rows):
            audit.write_text("\n".join(map(json.dumps, rows)), encoding="utf8")

        for rows in ([entry], [entry, start], [start, entry, entry], [start, dict(entry, status="failed")]):
            write(rows)
            with self.assertRaises(ValueError):
                trial_record("proposer", key, root)
        write([dict(start, request_id="other"), start, entry])
        self.assertEqual(trial_record("proposer", key, root), (self.proposer, "a"*64))
        record["answer"] += " proposal_id: " + "b"*64
        local.write_text(json.dumps(record), encoding="utf8")
        with self.assertRaises(ValueError):
            trial_record("proposer", key, root)
        with self.assertRaises(ValueError):
            trial_record("proposer", "../bad", root)

    def test_inconsistent_decisions_are_not_publishable(self):
        review = dict(decision="approve", reviewer="one", review_record_id="r")
        receipt = dict(publisher="one", proposal_id="p", review_record_id="r",
                       ontology_version="v2", affected_ids=["d4"])
        saved = dict(data=dict(proposal_id="p"), review=review, receipt=receipt)
        for state in ("pending", "approved", "rejected", "applied", "stale"):
            with self.assertRaises(ValueError):
                decision(dict(saved, state=state), dict(publication=receipt), "d4")

    @unittest.skipUnless(os.getenv("B1_TEST_URI"), "Requires isolated test Neo4j")
    def test_stages_in_same_namespace_and_independent_simulation(self):
        pw = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), pw) if pw else None
        driver = self.enterContext(GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth))
        db = os.getenv("B1_TEST_DATABASE", "neo4j")
        demo = prepare_trial(driver, "reader", db)
        result = inspect_graph(demo, self.trace)
        self.assertEqual(result["state"], "simulation")
        self.assertEqual(result["cases"], dict(dry="ok", wet="conflict", missing="pending"))
        changed = deepcopy(self.trace)
        changed["paths"][0][1]["evidence_ids"] = [D4]
        with self.assertRaises(ValueError):
            inspect_graph(demo, changed)
        for action, expected in (("reject", "rejected"), ("approve", "approved")):
            store = prepare_trial(driver, "proposer", db)
            service = Evolution(store, "fixture")
            pid = service.propose_ontology_update(["D4"], "v1")["data"]["proposal_id"]
            with self.assertRaises(ValueError):
                inspect_graph(demo, self.trace, pid)
            before = service.proposal(pid)
            self.assertEqual(inspect_graph(store, self.trace, pid)["state"], "pending")
            self.assertEqual(service.proposal(pid), before)
            operate(store, pid, action, "test-reviewer", "Synthetic test only")
            status = inspect_graph(store, self.trace, pid)
            self.assertEqual((status["state"], status["ontology"], status["edges"]), (expected, "v1", 7))
            self.assertEqual(set(status["cases"].values()), {"pending"})
            if action == "approve":
                operate(store, pid, "publish", "test-publisher")
                self.assertEqual(inspect_graph(store, self.trace, pid), dict(result, state="applied"))
