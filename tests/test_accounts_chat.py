"""Private, temporary accounts with no live graph, platform or model calls."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from tests import test_decision_ui
from workbench import accounts, bridge, conversations, providers
from workbench.server import create_app

USER = dict(username="Crew一", password="local-passphrase")
BIND = dict(action="bind", email="nobody@example.invalid", password="nexent-private", memory="call-me-captain")
CHAT = dict(slot="CHAT", question="Which ship?", context="vessel-secret")
AGENT = dict(slot="nexent", question="工单编号？", domain="fixture")


class AccountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "private.sqlite"
        fake = test_decision_ui.SandboxTests()
        fake.setUp()

        @contextmanager
        def connect():
            yield fake.graph, fake.stamp

        self.c = self.client(create_app(self.db, connect))
        config = patch.object(providers, "settings", return_value={
            "CHAT_API_BASE_URL": "http://localhost:1234", "CHAT_MODEL": "local"})
        config.start()
        self.addCleanup(config.stop)

    def client(self, app):
        client = TestClient(app, base_url="http://127.0.0.1", headers={"X-EvoGraph": "sandbox"})
        self.addCleanup(client.close)
        return client

    def register(self, username=USER["username"]):
        r = self.c.post("/api/auth/register", json=dict(USER, username=username))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(USER["password"], r.text)
        return r

    def send(self, **data):
        r = self.c.post("/api/chat", json=data)
        self.assertEqual(r.status_code, 200)
        return json.loads(r.text.splitlines()[-1])

    def test_session_and_validation(self):
        self.assertEqual(self.c.get("/").url.path, "/login")
        for path in ["account", "threads", "tasks", "providers", "proposal"]:
            self.assertEqual(self.c.get("/api/" + path).status_code, 401)
        self.assertEqual(self.c.post("/api/chat", json=CHAT).status_code, 401)
        self.assertEqual(self.c.post("/api/auth/register", headers={"Origin": "https://invalid.test"},
                                     json=USER).status_code, 403)
        self.assertEqual(self.c.post("/api/auth/register", headers={"X-EvoGraph": ""}, json=USER).status_code, 403)
        bad = self.c.post("/api/auth/register", json=dict(USER, username="?"))
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn(USER["password"], bad.text)
        r = self.register()
        cookie = r.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertEqual(self.c.post("/api/auth/register", json=dict(USER, username="crew一")).status_code, 409)
        self.assertEqual(self.c.get("/api/account", headers={"X-Account": "other"}).status_code, 401)
        token = self.c.cookies[accounts.COOKIE]
        self.assertTrue(self.c.post("/api/logout").json()["ok"])
        self.c.cookies.set(accounts.COOKIE, token)
        self.assertEqual(self.c.get("/api/account").status_code, 401)
        self.c.cookies.clear()
        self.assertEqual(self.c.post("/api/auth/login", json=dict(USER, password="wrong-pass")).status_code, 401)
        self.assertEqual(self.c.post("/api/auth/login", json=USER).json(), r.json())
        with patch.object(accounts.time, "monotonic", return_value=10**12):
            self.assertEqual(self.c.get("/api/account").status_code, 401)

    @patch.object(accounts, "verify_nexent")
    @patch.object(bridge, "ask", return_value=dict(answer="H-01", evidence=[]))
    def test_binding_and_encrypted_persistence(self, ask, verify):
        self.register()
        self.assertEqual(self.c.post("/api/chat", json=AGENT).status_code, 409)
        bound = self.c.post("/api/account", json=BIND)
        verify.assert_called_once_with(BIND["email"], BIND["password"])
        self.assertTrue(bound.json()["connected"])
        self.assertNotIn("password", bound.json())
        verify.side_effect = HTTPException(422, "invalid")
        self.assertEqual(self.c.post("/api/account", json=dict(BIND, password="other")).status_code, 422)
        self.assertEqual(self.c.get("/api/account").json(), bound.json())
        self.assertEqual(self.c.post("/api/chat", json=dict(AGENT, password="other")).status_code, 422)
        v = self.send(**AGENT)["value"]
        self.assertNotIn(BIND["password"], str(v))
        self.assertEqual(ask.call_args.args[0].password.get_secret_value(), BIND["password"])
        self.assertIn(BIND["memory"], ask.call_args.kwargs["question"])
        self.send(**AGENT, thread=v["id"], revision=1)
        self.assertEqual(ask.call_args.kwargs["history"][-1]["content"], "H-01")
        self.assertEqual(self.c.post("/api/chat", json=dict(AGENT, domain="public", thread=v["id"],
                                                           revision=2)).status_code, 409)
        other = self.client(create_app(self.db))
        other.cookies.update(self.c.cookies)
        self.assertEqual(other.get("/api/account").status_code, 401)
        self.assertEqual(other.post("/api/auth/login", json=USER).json(), bound.json())
        self.assertEqual(len(other.get("/api/threads/" + v["id"]).json()["turns"]), 2)
        self.assertNotIn("_destination", other.get("/api/threads/" + v["id"]).text)
        verify.side_effect = None
        self.assertTrue(other.post("/api/account", json=dict(BIND, email="other@example.invalid")).json()["connected"])
        changed = other.post("/api/chat", json=dict(AGENT, thread=v["id"], revision=2))
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(ask.call_count, 2)
        blob = self.db.with_name("private-users.sqlite").read_bytes()
        for value in [USER["password"], BIND["email"], BIND["password"], BIND["memory"], AGENT["question"], "H-01"]:
            self.assertNotIn(value.encode(), blob)
        removed = other.post("/api/account", json={"action": "remove"}).json()
        self.assertFalse(removed["connected"])
        self.assertEqual(removed["memory"], "")
        self.assertEqual(other.post("/api/chat", json=AGENT).status_code, 409)

    @patch.object(providers, "call", return_value="Sea Star")
    def test_memory_and_revisions(self, call):
        self.register()
        v = self.send(**CHAT)["value"]
        path = "/api/threads/" + v["id"]
        self.assertEqual(call.call_args.kwargs["history"], [])
        nxt = dict(slot="CHAT", question="Repeat", thread=v["id"], revision=1)
        self.assertEqual(self.send(**nxt)["value"]["revision"], 2)
        before, after = call.call_args.kwargs["history"]
        self.assertIn(CHAT["context"], before["content"])
        self.assertEqual(after, dict(role="assistant", content="Sea Star"))
        self.assertEqual(self.c.post("/api/chat", json=nxt).status_code, 409)
        with patch.object(providers, "profile", return_value=("https://example.invalid", "new", "")):
            self.assertEqual(self.c.post("/api/chat", json=dict(nxt, revision=2)).status_code, 409)
        self.assertEqual(call.call_count, 2)
        self.send(**CHAT)
        self.assertEqual(call.call_args.kwargs["history"], [])
        call.side_effect = RuntimeError("provider-secret")
        failure = self.send(**dict(nxt, revision=2))
        self.assertEqual(failure["event"], "error")
        self.assertNotIn("provider-secret", str(failure))
        self.assertEqual(len(self.c.get(path).json()["turns"]), 2)
        self.assertEqual(self.c.post(path + "/delete").status_code, 200)
        self.assertEqual(self.c.get(path).status_code, 404)
        self.assertEqual(len(self.c.get("/api/threads").json()), 1)

    @patch.object(providers, "call", return_value="Sea Star")
    def test_accounts_isolated(self, call):
        self.register()
        self.c.post("/api/account", json={"memory": "use short names"})
        tid = self.send(**CHAT)["value"]["id"]
        task = self.c.post("/api/tasks", json=dict(name="private", environment="dry",
                                                  records_complete=True)).json()["task_id"]
        self.register("Other")
        self.assertEqual(self.c.get("/api/account").json()["memory"], "")
        self.assertEqual(self.c.get("/api/tasks").json(), [])
        self.assertEqual(self.c.get("/api/tasks/" + task).json(), [])
        self.assertEqual(self.c.get("/api/threads").json(), [])
        self.assertEqual(self.c.get("/api/threads/" + tid).status_code, 404)
        self.assertEqual(self.c.post("/api/threads/" + tid + "/delete").status_code, 404)
        self.assertEqual(self.c.post("/api/chat", json=dict(CHAT, thread=tid, revision=1)).status_code, 404)
        call.assert_called_once()

    @patch.object(accounts, "verify_nexent")
    @patch.object(bridge, "ask")
    def test_action_error_never_saved_or_replayed(self, ask, verify):
        self.register()
        self.c.post("/api/account", json=BIND)
        ask.side_effect = bridge.UnfinishedAction(True)
        failure = self.send(**AGENT)
        self.assertEqual(failure["event"], "error")
        self.assertIn("步数上限", failure["message"])
        self.assertEqual(self.c.get("/api/threads").json(), [])

        # Simulate a record already persisted by a previous workbench version.
        ask.side_effect = None
        ask.return_value = dict(answer="<code>c1 = check_standard(facts={})\nprint(c1)</code>",
                                evidence=[{"asset_id": "D2"}])
        tid = self.send(**AGENT)["value"]["id"]
        path = "/api/threads/" + tid
        old = self.c.get(path).json()["turns"][0]
        self.assertTrue(old["invalid_answer"])
        self.assertNotIn("check_standard", old["answer"])
        self.assertEqual(old["evidence"], [])
        self.assertEqual(old["question"], AGENT["question"])
        ask.return_value = dict(answer="H-01", evidence=[])
        self.send(**AGENT, thread=tid, revision=1)
        self.assertEqual(ask.call_args.kwargs["history"], [])
        self.send(**AGENT, thread=tid, revision=2)
        self.assertEqual(len(ask.call_args.kwargs["history"]), 2)
        self.assertEqual(self.c.get(path).json()["revision"], 3)

    def test_direct_followup_pins_checked_destination(self):
        self.register()
        a = dict(CHAT_API_BASE_URL="https://a.invalid/v1", CHAT_MODEL="model-a", CHAT_API_KEY="key-a")
        b = dict(CHAT_API_BASE_URL="https://b.invalid/v1", CHAT_MODEL="model-b", CHAT_API_KEY="key-b")
        requests = []
        factory = httpx.Client

        def reply(req):
            sent = json.loads(req.content)
            requests.append((req.url.host, req.headers["authorization"], sent))
            if sent.get("stream"):
                body = "".join("data: " + json.dumps(e) + "\n\n" for e in [
                    {"choices": [{"delta": {"content": req.url.host}, "finish_reason": None}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ])
                return httpx.Response(200, text=body + "data: [DONE]\n\n",
                                      headers={"content-type": "text/event-stream"})
            return httpx.Response(200, json={"choices": [
                {"message": {"content": req.url.host}, "finish_reason": "stop"}]})

        with patch.object(httpx, "Client", side_effect=lambda **kw: factory(
                transport=httpx.MockTransport(reply), **kw)):
            with patch.object(providers, "settings", return_value=a):
                first = self.send(**CHAT)["value"]
            # A second read in the worker would silently send the history to B.
            with patch.object(providers, "settings", side_effect=[a, b]) as settings:
                nxt = dict(slot="CHAT", question="Repeat", thread=first["id"], revision=1)
                follow = self.send(**nxt)["value"]
                self.assertEqual([host for host, _, _ in requests], ["a.invalid", "a.invalid"])
                settings.assert_called_once_with()
                _, auth, sent = requests[-1]
                self.assertEqual(auth, "Bearer key-a")
                self.assertTrue(sent["stream"])
                self.assertEqual(len(sent["messages"]), 3)
                self.assertIn(CHAT["context"], sent["messages"][0]["content"])
                saved = self.c.get("/api/threads/" + first["id"]).json()["turns"][-1]
                self.assertEqual(saved, follow["turn"])
                self.assertEqual(saved["answer"], "a.invalid")
                self.assertEqual(saved["model"], sent["model"])
                self.assertEqual(saved["trace"][0]["tool"], "model-a")
                self.assertNotIn("key-a", str(saved))
                self.assertEqual(self.c.post("/api/chat", json=dict(nxt, revision=2)).status_code, 409)
                self.assertEqual(len(requests), 2)

    def test_chat_streams_direct_content_and_saves_final_once(self):
        self.register()
        factory = httpx.Client
        sent = []

        def reply(request):
            payload = json.loads(request.content)
            sent.append(payload)
            events = [
                {"choices": [{"delta": {"reasoning_content": "secret-reasoning"}, "finish_reason": None}]},
                {"choices": [{"delta": {"content": "第一段"}, "finish_reason": None}]},
                {"choices": [{"delta": {
                    "content": "第二段",
                    "tool_calls": [{"function": {"name": "x", "arguments": "secret-args"}}],
                }, "finish_reason": None}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]
            body = "".join("data: " + json.dumps(e) + "\n\n" for e in events)
            return httpx.Response(200, text=body + "data: [DONE]\n\n",
                                  headers={"content-type": "text/event-stream"})

        with patch.object(httpx, "Client", side_effect=lambda **kw: factory(
                transport=httpx.MockTransport(reply), **kw)):
            response = self.c.post("/api/chat", json=dict(slot="CHAT", question="请逐步说明"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(sent[0]["stream"])
        rows = [json.loads(line) for line in response.iter_lines()]
        self.assertEqual([e["event"] for e in rows], ["tool", "delta", "delta", "result"])
        self.assertEqual([e["text"] for e in rows if e["event"] == "delta"], ["第一段", "第二段"])
        self.assertNotIn("secret-reasoning", response.text)
        self.assertNotIn("secret-args", response.text)
        turn = rows[-1]["value"]["turn"]
        self.assertEqual(turn["answer"], "第一段第二段")
        self.assertEqual(turn["trace"], [rows[0]])
        path = "/api/threads/" + rows[-1]["value"]["id"]
        history = self.c.get(path).json()
        self.assertEqual(history["turns"], [turn])
        self.assertEqual(history["revision"], 1)

    def test_chat_streams_nexent_tool_and_revised_final(self):
        self.register()
        with patch.object(accounts, "verify_nexent"):
            self.assertTrue(self.c.post("/api/account", json=BIND).json()["connected"])
        skill = bridge.package("fixture")[0]
        factory = httpx.Client

        def reply(request):
            if not request.url.path.endswith("/agent/run"):
                return httpx.Response(200, json={})
            citation = "ev-da0cb0499c086f9f45e476ff"
            rows = [
                dict(type="tool", tool_name="read_skill_md", tool_arguments={"skill_name": skill}),
                dict(type="tool", tool_name="search_faultcase", tool_arguments={"secret": "raw-arg"}),
                dict(type="final_answer", answer_phase="delta", content="流式第一段"),
                dict(type="final_answer", answer_phase="delta", content="流式第二段"),
                dict(type="final_answer", answer_phase="complete", content="",
                     accepted_answer="修订后的完整答案 " + citation),
            ]
            body = "".join("data: " + json.dumps({"data": e}) + "\n\n" for e in rows)
            return httpx.Response(200, text=body + "data: [DONE]\n\n",
                                  headers={"content-type": "text/event-stream"})

        with patch.object(bridge, "agent_id", return_value=7), \
                patch.object(httpx, "Client", side_effect=lambda **kw: factory(
                    transport=httpx.MockTransport(reply), **kw)):
            response = self.c.post("/api/chat", json=dict(
                slot="nexent", domain="fixture", question="请给出较长分析"))
        self.assertEqual(response.status_code, 200)
        rows = [json.loads(line) for line in response.iter_lines()]
        self.assertEqual([e["event"] for e in rows],
                         ["tool", "tool", "delta", "delta", "result"])
        self.assertEqual([e["text"] for e in rows if e["event"] == "delta"],
                         ["流式第一段", "流式第二段"])
        self.assertNotIn("raw-arg", response.text)
        turn = rows[-1]["value"]["turn"]
        self.assertEqual(turn["answer"], "修订后的完整答案 ev-da0cb0499c086f9f45e476ff")
        self.assertEqual([e["asset_id"] for e in turn["evidence"]], ["D1"])
        self.assertEqual([e["tool"] for e in turn["trace"]], ["read_skill_md", "search_faultcase"])
        self.assertTrue(all(e["event"] == "tool" for e in turn["trace"]))
        path = "/api/threads/" + rows[-1]["value"]["id"]
        history = self.c.get(path).json()
        self.assertEqual(history["turns"], [turn])
        self.assertEqual(history["revision"], 1)

    @patch.object(providers, "call")
    def test_interrupted_chat_not_saved_or_used_as_context(self, call):
        self.register()
        seen = []

        def fail(slot, content, *, history=None, config=None, emit=None):
            seen.append(history)
            emit({"event": "delta", "text": "残缺正文"})
            raise providers.IncompleteCompletion("length")

        def succeed(slot, content, *, history=None, config=None, emit=None):
            seen.append(history)
            emit({"event": "delta", "text": "完整"})
            return "完整"

        call.side_effect = fail
        failed = self.c.post("/api/chat", json=dict(slot="CHAT", question="需要重试的问题"))
        rows = [json.loads(line) for line in failed.iter_lines()]
        self.assertEqual([e["event"] for e in rows], ["tool", "delta", "error"])
        self.assertIn("未完成", rows[-1]["message"])
        self.assertEqual(self.c.get("/api/threads").json(), [])
        self.assertEqual(seen[-1], [])

        call.side_effect = succeed
        saved = self.send(slot="CHAT", question="需要重试的问题")
        self.assertEqual(saved["value"]["turn"]["answer"], "完整")
        self.assertEqual(seen[-1], [])
        tid = saved["value"]["id"]
        self.assertEqual(len(self.c.get("/api/threads").json()), 1)

        call.side_effect = fail
        failed = self.c.post("/api/chat", json=dict(
            slot="CHAT", question="续问失败", thread=tid, revision=1))
        rows = [json.loads(line) for line in failed.iter_lines()]
        self.assertEqual(rows[-1]["event"], "error")
        history = self.c.get("/api/threads/" + tid).json()
        self.assertEqual(len(history["turns"]), 1)
        self.assertEqual(history["revision"], 1)
        self.assertEqual(history["turns"][0]["answer"], "完整")

    def test_context_limits(self):
        turns = [dict(question=str(i), answer="ok", context="") for i in range(15)]
        history = conversations.messages(turns)
        self.assertEqual(len(history), 16)
        self.assertEqual(history[0]["content"], "7")
        history = conversations.messages([dict(t, context="x"*24000, answer="a"*5000) for t in turns])
        self.assertLessEqual(sum(len(m["content"]) for m in history), 12000)
        self.assertTrue(history[-2]["content"].startswith("问题\n14"))


class AgentTests(unittest.TestCase):
    def test_direct_stream_uses_only_primary_choice(self):
        primary = {"index": 0, "delta": {"content": "首段"}}
        other = {"index": 1, "delta": {"content": "另一个候选"}, "finish_reason": "stop"}
        final = {"index": 0, "delta": {"content": "末段"}, "finish_reason": "stop"}
        chunks = [[primary, other], [final]]
        payload = "".join("data: " + json.dumps({"choices": choices}) + "\n\n" for choices in chunks)
        trace = []
        self.assertEqual(providers._stream_chat(httpx.Response(200, text=payload), trace.append),
                         "首段末段")
        self.assertEqual([e["text"] for e in trace], ["首段", "末段"])
        truncated = "data: " + json.dumps({"choices": [primary, other]}) + "\n\ndata: [DONE]\n\n"
        with self.assertRaises(providers.IncompleteCompletion):
            providers._stream_chat(httpx.Response(200, text=truncated), trace.append)

    def test_action_prefixes_never_flash_in_stream(self):
        history = [dict(role="user", content="核对铭牌")]
        for parts in (["<thi", "nk>草稿</think>"], ["search_doc", "uments", "(query='x')"],
                      ["&lt;tool_", "call&gt;调用"], ['{"tool_name":"search_', 'documents"}']):
            self.trace = []
            frames = [dict(type="final_answer", answer_phase="delta", content=p) for p in parts]
            frames.append(dict(type="final_answer", answer_phase="complete", accepted_answer="已核对"))
            self.assertEqual(self.run_agent(frames, history)["answer"], "已核对")
            self.assertEqual(self.trace, [])

    def run_agent(self, events, history=None):
        payload = "".join("data: " + json.dumps(e) + "\n\n" for e in events)
        factory = httpx.Client

        def reply(request):
            if request.url.path.endswith("/agent/run"):
                self.assertEqual(json.loads(request.content)["history"], history or [])
                return httpx.Response(200, text=payload)
            return httpx.Response(200, json={})

        with patch.object(bridge, "agent_id", return_value=7), patch.object(
                httpx, "Client", side_effect=lambda **kw: factory(transport=httpx.MockTransport(reply), **kw)):
            return bridge.ask(bridge.RunInput(**{k: v for k, v in AGENT.items() if k != "slot"},
                                             email=BIND["email"], password=BIND["password"]),
                              self.trace.append, history=history)

    def test_tool_code_in_final_answer(self):
        self.trace = []
        history = [dict(role="user", content="核对铭牌")]
        action = '<code>c1 = check_standard(standard_id="46 CFR", facts={"function_shown":True})\nprint(c1)</code>'
        complete = dict(type="final_answer", answer_phase="complete", content="")
        delta = dict(type="final_answer", answer_phase="delta", content=action)
        for bad in (action, action.replace("<", "&lt;"), "第二步\n```python\nc = check_standard(item='x')\n```",
                    "<tool_call>payload</tool_call>", '{"name":"search_documents","arguments":{}}'):
            with self.subTest(bad=bad), self.assertRaises(bridge.UnfinishedAction):
                self.run_agent([dict(complete, content="误导性文本", accepted_answer=bad)], history)
        with self.assertRaises(bridge.UnfinishedAction):
            self.run_agent([dict(delta, content=action[:12]), dict(delta, content=action[12:]), complete], history)
        normal = "工具 search_documents 返回的原文不足，仍需核对型号。"
        self.assertEqual(self.run_agent([delta, dict(complete, accepted_answer=normal)], history)["answer"], normal)

    def test_step_limit_summary_checks(self):
        self.trace = []
        tools = [dict(type="tool", tool_name="read_skill_md", tool_arguments={"skill_name": bridge.package("fixture")[0]}),
                 dict(type="tool", tool_name="search_documents"), dict(type="max_steps_reached")]
        complete = dict(type="final_answer", answer_phase="complete", content="")
        with self.assertRaisesRegex(bridge.UnfinishedAction, "步数上限"):
            self.run_agent(tools + [dict(complete, accepted_answer="<code>print(c1)</code>")])
        self.assertEqual(self.run_agent(tools + [dict(complete, content="缺少铭牌。")])["answer"], "缺少铭牌。")

    def test_answer_deltas_reset_and_final_replacement(self):
        self.trace = []
        skill = dict(type="tool", tool_name="read_skill_md",
                     tool_arguments={"skill_name": bridge.package("fixture")[0]})
        search = dict(type="tool", tool_name="search_faultcase")
        delta = dict(type="final_answer", answer_phase="delta", content="草稿")
        complete = dict(type="final_answer", answer_phase="complete", content="")
        result = self.run_agent([skill, delta, search, dict(delta, content="新回答"), complete])
        self.assertEqual(result["answer"], "新回答")
        self.assertEqual([e["event"] for e in self.trace],
                         ["tool", "delta", "reset", "tool", "delta"])
        self.assertEqual([e["text"] for e in self.trace if e["event"] == "delta"], ["草稿", "新回答"])

    def test_parallel_batch_or_no_retrieval(self):
        self.trace = []
        skill = dict(type="tool", tool_name="read_skill_md", tool_arguments={"skill_name": bridge.package("fixture")[0]})
        args = dict(tasks=[["search_faultcase", {}, "a"], ["search_documents", {}, "b"]])
        batch = dict(type="tool", tool_name="parallel_executor", tool_arguments=json.dumps(args))
        complete = dict(type="final_answer", answer_phase="complete", content="H-01")
        self.assertEqual(self.run_agent([skill, batch, complete])["answer"], "H-01")
        self.assertEqual([e["tool"] for e in self.trace], ["read_skill_md", "search_faultcase", "search_documents"])
        previous = [dict(role="user", content="工单？"), dict(role="assistant", content="H-01")]
        self.assertTrue(self.run_agent([complete], previous)["context_only"])
        for events in [[complete], [batch, complete], [skill, batch]]:
            with self.assertRaises(ValueError):
                self.run_agent(events)
        for tasks in [[], [["search_documents", {}], ["unexpected", {}]], [["search_faultcase"]],
                      [["search_documents", {}], ["search_faultcase", {}, "b"]]]:
            self.trace.clear()
            with self.assertRaisesRegex(bridge.NexentResponseError, "并行工具"):
                self.run_agent([skill, dict(batch, tool_arguments=dict(tasks=tasks)), complete], previous)
            self.assertEqual(len(self.trace), 1)
