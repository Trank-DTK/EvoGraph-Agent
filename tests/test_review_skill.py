"""A3 deployment, isolation, and handoff checks. Does not call an online model."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from starlette.testclient import TestClient

from mcp_server.domains import ROOT, VERSIONS, skill_config
from mcp_server.public import create_scope
from scripts.check_review import verify
from scripts.deploy_review import package
from scripts.run_review import parse_events


class ReviewTests(unittest.TestCase):
    def test_packages_include_correct_domain_only(self):
        for domain in VERSIONS:
            name, body = package(domain)
            with ZipFile(BytesIO(body)) as archive:
                self.assertEqual(set(archive.namelist()), {name + "/SKILL.md", name + "/config.json"})
                md = archive.read(name + "/SKILL.md").decode()
                self.assertIn(f"name: {name}\n", md)
                config = json.loads(archive.read(name + "/config.json"))
                self.assertEqual(config, skill_config(domain))
                self.assertEqual(set(config["asset_ids"]), set(VERSIONS[domain]))
                self.assertEqual(config["max_retries"], 1)
                self.assertIn(config["standard_id"], md)
                if domain == "public":
                    self.assertEqual(config["relations"], ["HAS_HISTORY", "HAS_UNIT"])
                    self.assertNotIn("P-07", md)
                else:
                    self.assertIn("CONDITIONAL_ALTERNATIVE", config["relations"])
                    self.assertNotIn("46 CFR", md)

    def test_fixture_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            audit = Path(temp) / "events.jsonl"
            with self.assertRaises(ValueError):
                create_scope(ROOT / "docs/run/public.json", "x"*48, audit, "fixture")
            app = create_scope(ROOT / "docs/run/fixture.json", "x"*48, audit, "fixture")
            with TestClient(app) as client:
                client.headers["Accept"] = "application/json, text/event-stream"
                client.headers["Authorization"] = "Bearer " + "y"*48
                self.assertEqual(client.get("/mcp").status_code, 401)
                client.headers["Authorization"] = "Bearer " + "x"*48
                for allowed, status in [(["N2"], "not_found"), (["D1"], "ok")]:
                    response = client.post("/mcp", json={
                        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "search_documents", "arguments": {"asset_ids": allowed}},
                    })
                    data = response.json()["result"]["structuredContent"]
                    self.assertEqual(data["status"], status)
                    self.assertTrue(all(e["dataset"] == "fixture" for e in data["evidence"]))

    def test_trace_rejects_duplicate_followup_bad_sources_and_missing_referral(self):
        raw = (ROOT / "docs/run/public.json").read_bytes()
        refs = [{k: row[k] for k in ("asset_id", "asset_version", "evidence_id")}
                for row in json.loads(raw)["evidence"] if row["asset_id"] == "S1"]
        calls = [dict(tool=tool, status=status, request_id="req-"+str(i)*16,
                      snapshot=sha256(raw).hexdigest(), sources=refs if not i else [])
                 for i, (tool, status) in enumerate([("check_standard", "pending"),
                                                    ("search_documents", "not_found")])]
        answer = "证据不足 转人工 subchapter_j_applicable " + " ".join(r["evidence_id"] for r in refs)
        receipt = dict(run_id="debug-"+"1"*32, records=calls, answer=answer)
        self.assertEqual(verify("public", receipt, calls, raw)["expected_asset"], "S1")
        mutations = [dict(records=calls+calls[1:]), dict(answer=answer.replace("人工", "")),
                     dict(answer=answer+" ev-bad"), dict(records=calls[:1])]
        for change in mutations:
            with self.assertRaises(ValueError):
                verify("public", {**receipt, **change}, calls, raw)
        tampered = deepcopy(receipt)
        tampered["records"][0]["sources"][0]["asset_id"] = "D1"
        with self.assertRaises(ValueError):
            verify("public", tampered, tampered["records"], raw)

    def test_sse_load_and_retry(self):
        def message(kind, **kwargs):
            return "data: " + json.dumps({"data": dict(type=kind, **kwargs)})
        events = [message("tool", tool_name="read_skill_md", tool_arguments={"skill_name": "a"}),
                  message("tool", tool_name="check_standard"),
                  message("tool", tool_name="search_documents",
                          tool_arguments=json.dumps({"missing_fields": ["subchapter_j_applicable"]})),
                  message("final_answer", answer_phase="delta", content="a"),
                  message("final_answer", content="ab")]
        self.assertEqual(parse_events(events, "a"), ("ab", ["check_standard", "search_documents"], True))
        with self.assertRaises(ValueError):
            parse_events(events, "wrong")
