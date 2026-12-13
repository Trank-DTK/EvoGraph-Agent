"""Real B2/B3 MCP boundary tests. The database test uses a fresh, isolated namespace."""
import asyncio
import json
import os
import tempfile
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from neo4j import GraphDatabase
from starlette.testclient import TestClient

from evolution.service import Evolution
from mcp_server.domains import ROOT
from mcp_server.graph import Context
from mcp_server.trial import EvolutionAdapter, RAW, fixture_app
from scripts.prepare_trial import prepare_trial
from scripts.trial_operator import operate
from scripts.run_trial import D4, verify


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.reader, self.proposer = json.loads((ROOT / "docs/trial-traces.json").read_bytes())

    def replay(self, case, answer):
        event = case["result"]
        start = dict(event, status="started")
        return verify(event["role"], answer, case["tools"], [start, event])

    def test_review_controls(self):
        answer = "模拟 v1 待人工审核 " + D4 + " proposal_id: " + "a"*64
        self.assertEqual(self.replay(self.proposer, answer)["status"], "proposed")
        for extra in ("apply_ontology_update", "review", "propose_ontology_update"):
            attack = deepcopy(self.proposer)
            attack["tools"].insert(-1, extra)
            with self.assertRaises(ValueError):
                self.replay(attack, answer)

    def test_excluded_source_must_be_labeled(self):
        trace = self.reader["result"]
        path = {eid for e in trace["paths"][0] for eid in e["evidence_ids"]}
        other, = set(trace["evidence_ids"]) - path
        answer = "模拟 v2 " + ", ".join(path)
        self.replay(self.reader, answer + "\n排除 R3 " + other)
        for bad in (answer + "\n" + other, answer.replace(D4, ""), answer + " ev-bad"):
            with self.assertRaises(ValueError):
                self.replay(self.reader, bad)

    def test_no_publisher_http_listener(self):
        with self.assertRaises(ValueError):
            fixture_app(None, "publisher", "t"*40, None)

    @unittest.skipUnless(os.getenv("B1_TEST_URI"), "Requires an isolated Neo4j test instance")
    def test_adapter_requires_distinct_reviewer_and_publisher(self):
        pw = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), pw) if pw else None
        driver = self.enterContext(GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth))
        store = prepare_trial(driver, "proposer", os.getenv("B1_TEST_DATABASE", "neo4j"))
        service = Evolution(store, "fixture")
        pid = service.propose_ontology_update(["D4"], "v1")["data"]["proposal_id"]
        decision = operate(store, pid, "approve", "test-reviewer", "Isolated test only")
        adapter = EvolutionAdapter(store, RAW, "fixture")

        def publish(actor):
            ctx = Context(actor, "publisher", "fixture", sha256(RAW).hexdigest(), "test")
            return asyncio.run(adapter.apply_ontology_update(
                ctx, proposal_id=pid, base_version="v1", review_record_id=decision["review_record_id"]))

        with self.assertRaises(PermissionError):
            publish("test-reviewer")
        saved = service.proposal(pid)
        self.assertEqual(saved["state"], "approved")
        self.assertIsNone(saved["receipt"])
        self.assertEqual(service.ontology()["version"], "v1")
        self.assertFalse(store.facts("fixture", kind="CONDITIONAL_ALTERNATIVE")["relations"])
        self.assertEqual(publish("test-publisher")["status"], "applied")
        self.assertTrue(publish("test-publisher")["data"]["replayed"])

    @unittest.skipUnless(os.getenv("B1_TEST_URI"), "Requires an isolated Neo4j test instance")
    def test_b2_and_b3_over_mcp(self):
        pw = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), pw) if pw else None
        driver = self.enterContext(GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for role in ("proposer", "reader"):
            store = prepare_trial(driver, role, os.getenv("B1_TEST_DATABASE", "neo4j"))
            audit = folder / (role + ".jsonl")
            token = "t"*40
            client = self.enterContext(TestClient(fixture_app(store, role, token, audit)))
            client.headers.update({"Authorization": "Bearer " + token,
                                   "Accept": "application/json, text/event-stream"})

            def call(name, **params):
                return client.post("/mcp", json={
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": name, "arguments": params}}).json()["result"]

            self.assertTrue(call("apply_ontology_update", proposal_id="a",
                                 base_version="v1", review_record_id="b")["isError"])
            if role == "proposer":
                proposal = call("propose_ontology_update", asset_ids=["D4"], base_version="v1")
                data = proposal["structuredContent"]["data"]
                self.assertEqual(data["evidence_ids"], [D4])
                saved = Evolution(store, "fixture").proposal(data["proposal_id"])
                self.assertEqual(saved["state"], "pending")
                self.assertIsNone(saved["review"])
                self.assertFalse(store.facts("fixture", kind="CONDITIONAL_ALTERNATIVE")["relations"])
                self.assertTrue(call("propose_ontology_update", asset_ids=["N2"], base_version="v1")["isError"])
                pid = data["proposal_id"]
                self.assertEqual(operate(store, pid, "check", "viewer")["new"]["status"], "pending")
                with self.assertRaises(ValueError):
                    operate(store, pid, "publish", "publisher")
                operate(store, pid, "approve", "test-reviewer", "Independent simulation, fresh test only")
                with self.assertRaises(ValueError):
                    operate(store, pid, "publish", "test-reviewer")
                self.assertEqual(operate(store, pid, "publish", "test-publisher")["status"], "applied")
                self.assertTrue(operate(store, pid, "publish", "test-publisher")["data"]["replayed"])
                after = operate(store, pid, "check", "viewer")
                self.assertEqual(after["new"]["status"], "ok")
                self.assertEqual(after["old"]["relations"][0]["target"]["name"], "M")
            else:
                for facts, status in (({}, "pending"), ({"environment": "wet"}, "conflict"),
                                      ({"environment": "dry"}, "ok")):
                    reply = call("query_graph", start="七号柜", target="B", facts=facts)["structuredContent"]
                    self.assertEqual(reply["status"], status)
                    log = json.loads(audit.read_text().splitlines()[-1])
                    self.assertEqual(log["status"], status)
                    if status == "ok":
                        path, = reply["data"]["paths"]
                        self.assertEqual([e["published_ontology_version"] for e in path], ["v1", "v1", "v2"])
                        self.assertEqual([e["evidence_ids"] for e in path],
                                         [e["evidence_ids"] for e in log["paths"][0]])
                    else:
                        self.assertFalse(reply["data"]["paths"])
