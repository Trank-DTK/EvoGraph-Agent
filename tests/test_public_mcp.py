"""Exercise the real MCP HTTP protocol in-process. No model, credentials or ports needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from mcp_server.public import create_public
from mcp_server.server import ROOT

SNAPSHOT = ROOT / "docs/run/public.json"


class PublicTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.audit = Path(temp.name) / "audit.jsonl"
        self.client = self.enterContext(TestClient(create_public(SNAPSHOT, "a" * 48, self.audit)))
        self.client.headers.update({
            "Authorization": "Bearer " + "a" * 48, "Accept": "application/json, text/event-stream",
        })

    def rpc(self, method, params):
        response = self.client.post("/mcp", json={
            "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
        })
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("result", body)
        return body["result"]

    def call(self, tool, **args):
        return self.rpc("tools/call", {"name": tool, "arguments": args})

    def test_private_and_public_domains(self):
        for auth in ("", "Bearer " + "b" * 48):
            r = self.client.post("/mcp", headers={"Authorization": auth}, json={})
            self.assertEqual(r.status_code, 401)
        tools = self.rpc("tools/list", {})["tools"]
        self.assertEqual({t["name"] for t in tools},
                         {"search_documents", "check_standard", "search_faultcase"})
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        with self.assertRaises(ValueError):
            create_public(ROOT / "docs/run/fixture.json", "a" * 48, self.audit)
        for scope in ([], ["D4"], ["unknown"]):
            data = self.call("search_documents", asset_ids=scope)["structuredContent"]
            self.assertEqual(data["status"], "not_found")
            self.assertFalse(data["evidence"])

    def test_n2_and_audit(self):
        reply = self.call("search_documents", question="Columbia", asset_ids=["N2"],
                          roles=["observation"], missing_fields=["unit_id"])
        data = reply["structuredContent"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual(set(data), {"status", "data", "evidence", "warnings", "missing_fields"})
        self.assertEqual([r["fields"]["unit_id"] for r in data["evidence"]], ["10", "12"])
        self.assertEqual([r["locator"]["columns"]["单元"] for r in data["evidence"]], ["B2", "B3"])
        for row in data["evidence"]:
            self.assertEqual((row["locator"]["page"], row["locator"]["figure"]), (17, "6"))
        event = json.loads(self.audit.read_text())
        self.assertEqual([s["evidence_id"] for s in event["sources"]],
                         [r["evidence_id"] for r in data["evidence"]])
        self.assertEqual(event["request_id"], reply["_meta"]["request_id"])
        self.assertNotIn("Columbia", self.audit.read_text())

    def test_input_errors_and_failure(self):
        for invalid in ({"limit": True}, {"limit": 101}, {"path": "private"},
                        {"limit": 0}, {"roles": ["wrong"]}):
            result = self.call("search_documents", **invalid)
            self.assertTrue(result["isError"])
            self.assertIn("req-", result["content"][0]["text"])
        with patch("mcp_server.public.EvidenceTools.search_documents",
                   side_effect=RuntimeError("private-value")):
            result = self.call("search_documents", question="Columbia")
            self.assertTrue(result["isError"])
            self.assertNotIn("private-value", str(result) + self.audit.read_text())

    def test_other_tools(self):
        fault = self.call("search_faultcase", device="Columbia")["structuredContent"]
        self.assertEqual(fault["status"], "ok")
        self.assertEqual(fault["evidence"][0]["asset_id"], "N1")
        result = self.call("check_standard", version="2024-10-01", object_type="SwitchboardBreaker",
                           item="nameplate", standard_id="46 CFR", facts={})["structuredContent"]
        self.assertEqual(result["status"], "pending")
        self.assertIn("subchapter_j_applicable", result["missing_fields"])
