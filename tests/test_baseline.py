"""A2/B1 tested via MCP, using an isolated namespace for opt-in database tests."""
from copy import deepcopy
import json
import os
from uuid import uuid4
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from neo4j import GraphDatabase
from starlette.testclient import TestClient

from graph_reasoning.snapshot import digest, prepare
from graph_reasoning.store import GraphStore
from mcp_server.baseline import create_reader, SNAPSHOT
from scripts.seed_baseline import RID, EID
from scripts.run_baseline import verify


class BaselineTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.log = Path(folder) / "test.jsonl"
        self.raw = SNAPSHOT.read_bytes()
        self.bundle = json.loads(self.raw)
        prepared = prepare(self.bundle)
        self.store = Mock(spec=GraphStore)
        self.reply = dict(dataset="public", version=1, digest=digest(prepared), historical=False, relations=[])
        self.store.facts.return_value = self.reply
        self.client = self.connect(self.store)

    def connect(self, store):
        app = create_reader(store, self.raw, "x"*48, self.log)
        client = self.enterContext(TestClient(app))
        client.headers.update({"Authorization": "Bearer " + "x"*48,
                               "Accept": "application/json, text/event-stream"})
        return client

    def query(self, **options):
        r = self.client.post("/mcp", json={
            "jsonrpc": "2.0", "method": "tools/call", "id": 1,
            "params": {"name": "query_graph", "arguments": {"start": "Columbia", **options}},
        })
        return r.json()["result"]

    def test_unpublished_and_wrong_snapshot(self):
        result = self.query()["structuredContent"]
        self.assertEqual(result["status"], "not_found")
        self.assertIsNone(result["data"]["ontology_version"])
        self.assertFalse(result["evidence"])
        self.store.inspect.assert_not_called()
        self.store.publish_baseline.assert_not_called()
        for invalid in (dict(historical=True), dict(digest="other"), dict(dataset="fixture")):
            self.store.facts.return_value = dict(self.reply, **invalid)
            self.assertTrue(self.query()["isError"])

    def test_reject_unsupported_condition_and_role(self):
        self.assertTrue(self.query(facts={"environment": "dry"})["isError"])
        self.assertTrue(self.query(relations=["CONDITIONAL_ALTERNATIVE"])["isError"])
        self.store.facts.assert_not_called()

    def test_unapproved_row_never_returned(self):
        row = deepcopy(next(r for r in self.bundle["relations"] if r["relation_id"] == RID))
        self.reply["relations"] = [row]
        self.assertTrue(self.query()["isError"])

    def test_receipt_requires_correct_row(self):
        from hashlib import sha256
        h = sha256(self.raw).hexdigest()
        graph = [dict(status=s, request_id="req-test", dataset="public", role="reader", snapshot=h)
                 for s in ("started", "ok")]
        docs = [dict(status="ok", request_id="req-test2", snapshot=h, sources=[
            dict(evidence_id=EID, asset_id="N2", asset_version="extract-1")])]
        answer = "模拟审核 N2 B2 单元10 原页17 图6 " + EID
        args = (["query_graph", "search_documents"], graph, docs)
        self.assertEqual(verify(answer, *args)["evidence_id"], EID)
        for wrong in ("", answer+" B3", answer+" 单元12", answer+" ev-bogus", answer.replace(EID, "")):
            with self.assertRaises(ValueError):
                verify(wrong, *args)

    @unittest.skipUnless(os.getenv("B1_TEST_URI"), "Set B1_TEST_URI to run database tests")
    def test_real_neo4j_before_and_after_review(self):
        password = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
        driver = self.enterContext(GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth))
        store = GraphStore(driver, os.getenv("B1_TEST_DATABASE", "neo4j"), "a2test_" + uuid4().hex)
        store.init_schema()
        store.ingest(self.bundle)
        self.client = self.connect(store)
        self.assertEqual(self.query()["structuredContent"]["status"], "not_found")
        store.publish_baseline("public", 1, [RID], reviewer="test", reason="test only",
                               ontology_version="test-v1")
        self.assertTrue(store.ingest(self.bundle)["replayed"])
        data = self.query(relations=["HAS_UNIT"], max_hops=1)["structuredContent"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual([p[0]["target"] for p in data["data"]["paths"]], ["10"])
        self.assertEqual([e["evidence_id"] for e in data["evidence"]], [EID])
        self.assertEqual(data["evidence"][0]["locator"]["columns"]["单元"], "B2")
        self.assertEqual(self.query(target="12")["structuredContent"]["status"], "not_found")
