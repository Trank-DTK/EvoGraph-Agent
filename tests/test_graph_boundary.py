"""The fake backend verifies transport and access checks only. No ontology is published."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock

from starlette.testclient import TestClient

from mcp_server.domains import ROOT
from mcp_server.graph import Backend, TOOLS, create_graph_apps


def result(status, data, evidence=None):
    return dict(status=status, data=data, evidence=evidence or [], warnings=[], missing_fields=[])


class GraphBoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audit = Path(tmp.name) / "graph.jsonl"
        self.raw = (ROOT / "docs/run/public.json").read_bytes()
        self.source = next(e for e in json.loads(self.raw)["evidence"] if e["asset_id"] == "N2")
        self.bindings = {role: ("test-" + role, str(i)*40) for i, role in enumerate(TOOLS)}
        self.backend = AsyncMock(spec=Backend)
        apps = create_graph_apps(self.raw, "public", self.backend, self.bindings, self.audit)
        self.clients = {}
        for role, app in apps.items():
            client = self.enterContext(TestClient(app))
            client.headers.update({"Authorization": "Bearer " + self.bindings[role][1],
                                   "Accept": "application/json, text/event-stream"})
            self.clients[role] = client

    def rpc(self, role, name, **kwargs):
        r = self.clients[role].post("/mcp", json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": kwargs},
        })
        self.assertEqual(r.status_code, 200)
        return r.json()["result"]

    def test_role_isolation_and_direct_call(self):
        for role, tool in TOOLS.items():
            response = self.clients[role].post("/mcp", json={
                "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
            self.assertEqual([x["name"] for x in response.json()["result"]["tools"]], [tool])
        for role in ("reader", "proposer"):
            bad = self.rpc(role, "apply_ontology_update", proposal_id="p", base_version="v1",
                           review_record_id="r")
            self.assertTrue(bad["isError"])
        r = self.clients["publisher"].post("/mcp", headers=self.clients["reader"].headers, json={})
        self.assertEqual(r.status_code, 401)
        self.backend.apply_ontology_update.assert_not_called()

    def test_token_reuse_rejected(self):
        with self.assertRaises(ValueError):
            create_graph_apps(self.raw, "public", self.backend,
                              {"reader": ("r", "a"*40), "publisher": ("w", "a"*40)}, self.audit)

    def test_graph_scope_and_provenance(self):
        edge = dict(relation_id="test-has-unit", type="HAS_UNIT", source="test-board", target="test-unit",
                    conditions={}, matched={}, evidence_ids=[self.source["evidence_id"]],
                    ontology_version="test-v1", status="published")
        data = dict(paths=[[edge]], excluded=[], ontology_version="test-v1")
        self.backend.query_graph.return_value = result("ok", data, [self.source])
        out = self.rpc("reader", "query_graph", start="Columbia", relations=["HAS_UNIT"])
        self.assertFalse(out["isError"])
        context = self.backend.query_graph.await_args.args[0]
        self.assertEqual(context.request_id, out["_meta"]["request_id"])
        self.assertEqual((context.dataset, context.role, context.principal), ("public", "reader", "test-reader"))
        for fields in (dict(evidence_ids=["bogus"]), dict(status="candidate"), dict(type="HAS_MODEL"),
                       dict(ontology_version="test-v0")):
            changed = deepcopy(data)
            changed["paths"][0][0].update(fields)
            self.backend.query_graph.return_value = result("ok", changed, [self.source])
            self.assertTrue(self.rpc("reader", "query_graph", start="Columbia")["isError"])
        self.backend.query_graph.return_value = result("ok", data, [dict(self.source, dataset="fixture")])
        self.assertTrue(self.rpc("reader", "query_graph", start="Columbia")["isError"])

    def test_rejected_inputs_never_reach_backend(self):
        for kwargs in (dict(max_hops=True), dict(max_hops=4), dict(relations=[]), dict(relations=["HAS_MODEL"]),
                       dict(dataset="fixture"), dict(principal="admin"), dict(cypher="bogus")):
            self.assertTrue(self.rpc("reader", "query_graph", start="Columbia", **kwargs)["isError"])
        for assets in ([], ["D4"], ["N2", "N2"]):
            self.assertTrue(self.rpc("proposer", "propose_ontology_update", asset_ids=assets,
                                     base_version="v1")["isError"])
        for attrs in (dict(approved=True, review_record_id="r"), dict(review_record_id=" "), {}):
            self.assertTrue(self.rpc("publisher", "apply_ontology_update", proposal_id="p",
                                     base_version="v1", **attrs)["isError"])
        self.assertEqual(self.backend.mock_calls, [])

    def test_proposal_then_stale_receipt_no_auto_retry(self):
        self.backend.propose_ontology_update.return_value = result("proposed", {
            "base_version": "v1", "classification": "schema", "changes": ["test"],
            "evidence_ids": [self.source["evidence_id"]], "proposal_id": "p-test"}, [self.source])
        proposed = self.rpc("proposer", "propose_ontology_update", asset_ids=["N2"], base_version="v1")
        self.assertEqual(proposed["structuredContent"]["status"], "proposed")
        self.backend.apply_ontology_update.assert_not_called()
        self.backend.apply_ontology_update.return_value = result("stale", dict(
            proposal_id="p-test", ontology_version="v2", affected_ids=[], replayed=False))
        receipt = self.rpc("publisher", "apply_ontology_update", proposal_id="p-test",
                           base_version="v1", review_record_id="review-private")
        self.assertEqual(receipt["structuredContent"]["status"], "stale")
        self.backend.apply_ontology_update.assert_awaited_once()
        self.assertNotIn("review-private", self.audit.read_text())

    def test_backend_failure_redacted(self):
        self.backend.apply_ontology_update.side_effect = RuntimeError("sensitive-value")
        r = self.rpc("publisher", "apply_ontology_update", proposal_id="p", base_version="v1",
                     review_record_id="review-private")
        self.assertTrue(r["isError"])
        self.assertNotIn("sensitive-value", str(r) + self.audit.read_text())
        self.assertIn("req-", r["content"][0]["text"])
        self.backend.apply_ontology_update.assert_awaited_once()
