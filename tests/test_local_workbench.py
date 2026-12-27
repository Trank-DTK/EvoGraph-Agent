"""Loopback only. No database, paid model, or real proposal required."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from tests import test_decision_ui
from workbench import bridge
from workbench.server import create_app, stream

HEADERS = {"X-EvoGraph": "sandbox"}
Q = "P-07 环境干燥，资料完整，B 能否列入候选？"
ASK = dict(email="nobody@example.invalid", password="secret-fixture", domain="fixture",
           question="查历史工单 H-01", consent=True)


def events(response):
    return [json.loads(line) for line in response.iter_lines()]


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        fake = test_decision_ui.SandboxTests()
        fake.setUp()

        @contextmanager
        def connect():
            yield fake.graph, fake.stamp

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.sqlite"
        self.client = TestClient(create_app(self.db, connect), base_url="http://127.0.0.1", headers=HEADERS)
        self.addCleanup(self.client.close)
        self.login = dict(username="local-test", password="local-test-pass")
        self.assertEqual(self.client.post("/api/auth/register", json=self.login).status_code, 200)

    def test_origin_and_routes(self):
        self.assertIn("设备适配核验", self.client.get("/").text)
        self.assertIn("决策沙盘", self.client.get("/sandbox").text)
        for asset in ["D2", "D2-08", "D2-09"]:
            self.assertTrue(self.client.get("/plate/" + asset).content.startswith(b"\x89PNG"))
        self.assertEqual(self.client.get("/plate/unknown").status_code, 422)
        self.assertEqual(self.client.get("/.env").status_code, 404)
        self.assertEqual(self.client.get("/api/tasks", headers={"Host": "elsewhere"}).status_code, 400)
        self.assertEqual(self.client.get("/api/tasks", headers={"X-EvoGraph": ""}).status_code, 403)
        self.assertEqual(self.client.post("/api/query", json={"question": Q},
                                          headers={"Origin": "https://elsewhere.invalid"}).status_code, 403)

    def test_stream_emits_before_work_returns(self):
        import asyncio
        from threading import Event
        release = Event()

        def work(emit):
            emit({"event": "delta", "text": "第一段"})
            release.wait(5)
            return {"answer": "完整"}

        async def consume():
            response = stream(work, "failed")
            iterator = response.body_iterator
            try:
                first = await iterator.__anext__()
            finally:
                release.set()
            rest = [chunk async for chunk in iterator]
            return first, rest

        first, rest = asyncio.run(consume())
        rows = [json.loads(chunk.decode() if isinstance(chunk, bytes) else chunk)
                for chunk in [first, *rest]]
        self.assertEqual([row["event"] for row in rows], ["delta", "result"])
        self.assertEqual(rows[0]["text"], "第一段")
        self.assertEqual(rows[-1]["value"]["answer"], "完整")

    def test_read_only_marine_network(self):
        data = self.client.get("/api/marine-network").json()
        ids = {n["id"] for n in data["nodes"]}
        self.assertEqual(len(ids), 510)
        self.assertEqual(len(data["links"]), 535)
        self.assertEqual(len(data["refs"]), 601)
        for edge in data["links"]:
            self.assertEqual(edge["status"], "candidate")
            self.assertIn(edge["source"], ids)
            self.assertIn(edge["target"], ids)
            self.assertTrue(set(edge["refs"]) <= data["refs"].keys())
        self.assertTrue(all(r["url"].startswith("https://") for r in data["refs"].values()))
        self.assertEqual(self.client.post("/api/marine-network", json={}).status_code, 405)
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/marine-network").status_code, 401)

    def test_dry_and_pending(self):
        for question, expected, hops in [(Q, "supported", 3), (Q.replace("干燥", "潮湿"), "conflict", 2),
                                         (Q.replace("干燥", "未知"), "pending", 2),
                                         (Q.replace("干燥", "不干燥"), "pending", 2),
                                         (Q.replace("完整", "不完整"), "conflict", 3),
                                         (Q.replace("完整", "是否完整"), "pending", 3),
                                         (Q.replace("完整", "完整，资料不全"), "pending", 3)]:
            with self.subTest(question=question):
                rows = events(self.client.post("/api/query", json={"question": question}))
                plan = rows[-1]["value"]
                self.assertEqual(plan["status"], expected)
                self.assertEqual(len(plan["path"]), hops)
                starts = [r["tool"] for r in rows[:-1] if r["state"] == "start"]
                self.assertEqual(starts, [r["tool"] for r in plan["assessment"]["data"]["calls"]])
                self.assertEqual(len(rows), 2 * len(starts) + 1)
        self.assertEqual(self.client.get("/api/tasks").json(), [])

    def test_unsupported_scope(self):
        for q in ["天气怎么样", Q.replace("07", "08"), Q.replace("B", "B2"), Q.replace("B", "部件 C")]:
            self.assertEqual(self.client.post("/api/query", json={"question": q}).status_code, 422)

    def test_all_workbench_presets(self):
        for question, expected in [
            ("P-07 温升告警，环境干燥，资料完整，B 能否列入候选？", "supported"),
            ("P-07 环境潮湿，资料完整，B 能否列入候选？", "conflict"),
            ("七号柜环境未知，资料完整，候选件 B 是否适配？", "pending"),
            ("P-07 环境干燥，资料不全，能否使用候选件 B？", "conflict"),
        ]:
            with self.subTest(question=question):
                rows = events(self.client.post("/api/query", json={"question": question}))
                self.assertEqual(rows[-1]["value"]["status"], expected)

    def test_replacement_direction(self):
        stem = "P-07，环境干燥，资料完整，"
        for request in ("B 能否替代 A？", "能否用 B 替换原件 A？", "候选件 B 是否适配？",
                        "B 能否列入候选？", "A 能否由 B 替代？"):
            with self.subTest(request=request):
                rows = events(self.client.post("/api/query", json={"question": stem + request}))
                self.assertEqual(rows[-1]["value"]["status"], "supported")
        for request in ("A 能否替代 B？", "B 能否替代 C？", "B 是否可被 A 替换？",
                        "B 能否替代？", "A 和 B 可以互换吗？", "B 能否替代 A 或 C？",
                        "原件B，候选件A，B 能否列入候选？", "B 能否替代 A？A 能否替代 B？"):
            with self.subTest(request=request):
                response = self.client.post("/api/query", json={"question": stem + request})
                self.assertEqual(response.status_code, 422)

    def test_uncertain_or_withdrawn_facts(self):
        for facts, env, records in (
                ("环境干燥？资料完整？", None, None),
                ("环境干燥?资料完整，", None, True),
                ("环境干燥，资料完整吗？", "dry", None),
                ("环境干燥，资料完整，但现场环境不确定，", None, True),
                ("环境干燥，资料完整，但资料并不完整，", "dry", None),
                ("环境干燥，资料完整，实际并非干燥，", None, True),
                ("环境干燥，资料完整，但以上信息尚未确认，", None, None),
                ("环境干燥且资料完整？", None, None)):
            with self.subTest(facts=facts):
                q = "P-07，" + facts + "B 能否列入候选？"
                result = events(self.client.post("/api/query", json={"question": q}))[-1]["value"]
                self.assertEqual(result["assumptions"], dict(environment=env, records_complete=records))
                self.assertEqual(result["status"], "pending")

    def test_nexent_completion_boundary(self):
        skill = bridge.package("fixture")[0]
        tools = [dict(type="tool", tool_name="read_skill_md", tool_arguments={"skill_name": skill}),
                 dict(type="tool", tool_name="search_faultcase")]
        delta = dict(type="final_answer", answer_phase="delta", content="目前查到的记录中，")
        complete = dict(type="final_answer", answer_phase="complete", content="")
        post = dict(type="final_answer", answer_phase="delta", content="不应出现的后续片段")
        factory = httpx.Client

        def reply(request):
            if request.url.path.endswith("/agent/run"):
                return httpx.Response(200, text=payload)
            return httpx.Response(200, json={})

        for tail, end, expected in (
                ([], "", None), ([], "data: [DONE]\n\n", delta["content"]),
                ([complete], "", delta["content"]),
                ([dict(complete, content="修订正文")], "", "修订正文"),
                ([dict(complete, content="旧", accepted_answer="最终正文")], "", "最终正文"),
                ([complete, post], "", None),
                ([complete, dict(type="error")], "", None),
                ([], 'data: {"data":', None)):
            with self.subTest(tail=tail, end=end), patch.object(bridge, "agent_id", return_value=7), \
                    patch.object(httpx, "Client", side_effect=lambda **kw: factory(
                        transport=httpx.MockTransport(reply), **kw)):
                payload = "".join("data: " + json.dumps({"data": e}) + "\n\n"
                                  for e in tools + [delta] + tail) + end
                rows = events(self.client.post("/api/nexent", json=ASK))
                if expected is None:
                    kinds = [e["event"] for e in rows]
                    self.assertEqual(kinds[-1], "error")
                    self.assertNotIn("result", kinds)
                    self.assertNotIn(post["content"], str(rows))
                else:
                    self.assertEqual(rows[-1]["event"], "result")
                    self.assertEqual(rows[-1]["value"]["answer"], expected)

    def test_explicit_compare(self):
        plan = events(self.client.post("/api/query", json={"question": Q}))[-1]["value"]
        saved = self.client.post("/api/tasks", json=dict(name="验证", **plan["assumptions"])).json()
        self.assertEqual(plan["checksum"], saved["checksum"])
        path = "/api/tasks/" + saved["task_id"]
        copy = self.client.post(path + "/" + saved["plan_id"] + "/copy",
                                json={"environment": None, "records_complete": True}).json()
        self.assertEqual(copy["status"], "pending")
        self.assertEqual(copy["steps"]["history"]["action"], "reuse")
        self.assertEqual(len(self.client.get(path).json()), 2)

    def test_fail_closed_on_knowledge_change(self):
        @contextmanager
        def stale():
            with patch("workbench.server.run", return_value={"status": "supported"}):
                yield None, {}
            raise RuntimeError("internal details")
        with TestClient(create_app(self.db, stale), base_url="http://127.0.0.1", headers=HEADERS) as c:
            self.assertEqual(c.post("/api/auth/login", json=self.login).status_code, 200)
            rows = events(c.post("/api/query", json={"question": Q}))
            self.assertEqual([r["event"] for r in rows], ["error"])
            self.assertNotIn("internal details", str(rows))

    @patch("workbench.server.proposal")
    def test_no_web_publication(self, proposal):
        body = dict(proposal="a" * 64, decision="approve", reason="试验", token="test")
        self.assertEqual(self.client.post("/api/proposal", json=body).status_code, 403)
        with TestClient(create_app(self.db, review_token="test"), base_url="http://127.0.0.1", headers=HEADERS) as c:
            self.assertEqual(c.post("/api/auth/login", json=self.login).status_code, 200)
            for extra in ({"decision": "publish"}, {"reason": " "}, {"actor": "fake"}):
                self.assertEqual(c.post("/api/proposal", json=body | extra).status_code, 422)
            self.assertEqual(c.post("/api/proposal", json=body | {"token": "bad"}).status_code, 403)
            proposal.assert_not_called()
            proposal.return_value = {"state": "approved"}
            self.assertEqual(c.post("/api/proposal", json=body).json()["state"], "approved")

    def test_reject_stale_review(self):
        from workbench.server import Review, proposal
        from fastapi import HTTPException
        pid = "b" * 64
        with patch("workbench.server.receipts", return_value=([], [{}, {"result": {"paths": [[{"relation_id": "r", "evidence_ids": ["e"]}]]}}], pid)), \
                patch("workbench.server.connect_test_db"), patch("workbench.server.store_for"), \
                patch("workbench.server.Evolution"), patch("workbench.server.decision"), \
                patch("workbench.server.operate", return_value={
                    "state": "approved", "data": {"proposal_id": pid, "evidence_ids": ["e"],
                                                 "changes": [{"relation_id": "r"}]}}) as operate:
            with self.assertRaises(HTTPException) as result:
                proposal(Review(proposal=pid, decision="reject", reason="试验", token="test"))
            self.assertEqual(result.exception.status_code, 409)
            self.assertEqual(operate.call_count, 1)
            self.assertEqual(operate.call_args.args[2], "show")

    def test_no_secret_echo(self):
        with patch("workbench.server.ask", side_effect=RuntimeError(ASK["password"])) as ask:
            answer = self.client.post("/api/nexent", json=ASK | {"consent": False})
            self.assertEqual(answer.status_code, 422)
            self.assertNotIn(ASK["password"], answer.text)
            ask.assert_not_called()
            answer = self.client.post("/api/nexent", json=ASK)
            self.assertEqual(events(answer)[0]["event"], "error")
            self.assertNotIn(ASK["password"], answer.text)

    def test_mocked_nexent_stream_and_tool_scope(self):
        skill = bridge.package("fixture")[0]
        citation = "ev-da0cb0499c086f9f45e476ff"
        paths = []
        ids = [1, 2, 3]

        def reply(request):
            path = request.url.path.removeprefix("/api/")
            paths.append(path)
            if path == "agent/run":
                rows = [dict(type="tool", tool_name="read_skill_md", tool_arguments={"skill_name": skill}),
                        dict(type="tool", tool_name="search_faultcase"),
                        dict(type="final_answer", answer_phase="delta", content="历史"),
                        dict(type="final_answer", answer_phase="delta", content="工单 " + citation)]
                body = "".join("data: " + json.dumps({"data": r}) + "\n\n" for r in rows)
                return httpx.Response(200, text=body + "data: [DONE]\n")
            responses = {
                "agent/list": [{"agent_id": 1, "name": "evo_" + skill.replace("-", "_")}],
                "skills": {"skills": [{"skill_id": 4, "name": skill}]},
                "tool/list": [dict(source="mcp", usage="evograph-fixture", origin_name=n, tool_id=i)
                              for i, n in enumerate(sorted(bridge.TOOLS), 1)],
                "agent/search_info": dict(tools=[{"tool_id": i, "enabled": True} for i in ids],
                                          skills=[{"skill_id": 4, "enabled": True}]),
                "user/signin": {}, "user/logout": {},
            }
            return httpx.Response(200, json=responses[path])

        factory = httpx.Client
        with patch("workbench.bridge.httpx.Client",
                   side_effect=lambda **kw: factory(transport=httpx.MockTransport(reply), **kw)):
            result = events(self.client.post("/api/nexent", json=ASK))
            self.assertEqual(result[-1]["value"]["answer"], "历史工单 " + citation)
            self.assertEqual([e["asset_id"] for e in result[-1]["value"]["evidence"]], ["D1"])
            self.assertEqual(result[1]["tool"], "search_faultcase")
            self.assertEqual(paths[-1], "user/logout")
            paths.clear()
            ids.append(99)
            self.assertEqual(events(self.client.post("/api/nexent", json=ASK))[0]["event"], "error")
            self.assertNotIn("agent/run", paths)
            self.assertEqual(paths[-1], "user/logout")
