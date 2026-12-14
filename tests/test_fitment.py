"""Local fixture checks, no platform account or database required."""
import json
import unittest
from unittest.mock import patch

import httpx

from scripts import fitment
from tests import test_accounts_chat as accounts
from tests import test_decision_ui as sandbox


class FitmentTests(unittest.TestCase):
    def setUp(self):
        self.source = sandbox.SandboxTests()
        self.source.setUp()

    def events(self, plan):
        calls = [("read_skill_md", {"skill_name": "demo"}), *fitment.steps(plan["assumptions"])]
        answer = dict(graph_status=plan["steps"]["path"]["result"]["status"],
                      standard_status=plan["steps"]["standard"]["result"]["status"],
                      path_evidence_ids=[x for edge in plan["path"] for x in edge["evidence_ids"]])
        return [dict(type="tool", tool_name=t, tool_arguments=a) for t, a in calls] + [
            dict(type="final_answer", answer_phase="delta", content=json.dumps(answer)),
            dict(type="final_answer", answer_phase="complete", content="")]

    def call(self, plan, events):
        def respond(req):
            return httpx.Response(200, text="".join("data: " + json.dumps(e) + "\n\n" for e in events))
        with httpx.Client(base_url="http://test", transport=httpx.MockTransport(respond)) as client:
            with patch.object(fitment, "draft", return_value=("demo", 1)):
                return fitment.execute(client, plan, lambda e: None)

    def test_states_and_unknown_fields(self):
        for env, complete, state in [("dry", True, "supported"), (None, True, "pending"),
                                     ("wet", True, "conflict"), ("dry", False, "conflict"),
                                     ("dry", None, "pending")]:
            with self.subTest(env=env, complete=complete):
                plan = self.source.plan(dict(environment=env, records_complete=complete))
                events = self.events(plan)
                self.assertEqual(events[2]["tool_arguments"].get("facts", {}), {} if env is None else {"environment": env})
                facts = events[6]["tool_arguments"]["facts"]
                self.assertEqual("records_complete" in facts, complete is not None)
                self.assertEqual(self.call(plan, events)["status"], state)

    def test_optional_config_is_scoped(self):
        plan = self.source.plan()
        events = self.events(plan)
        events.insert(1, dict(type="tool", tool_name="read_skill_config", tool_arguments={"skill_name": "demo"}))
        self.assertEqual(self.call(plan, events)["status"], "supported")
        events[1]["tool_arguments"]["skill_name"] = "other"
        with self.assertRaises(ValueError):
            self.call(plan, events)

    def test_reject_modified_inputs_or_answer(self):
        plan = self.source.plan()
        for key in ("environment", "source", "answer", "skill", "truncated", "missing"):
            events = self.events(plan)
            if key == "environment":
                events[2]["tool_arguments"]["facts"]["environment"] = "wet"
            elif key == "source":
                events[3]["tool_arguments"]["asset_ids"] = ["D2-08"]
            elif key == "answer":
                events[-1]["accepted_answer"] = "{}"
            elif key == "skill":
                events[0]["tool_arguments"]["skill_name"] = "foreign"
            elif key == "truncated":
                events.pop()
            else:
                events.pop(4)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.call(plan, events)

    def test_account_and_stale_plan(self):
        account = accounts.AccountTests()
        self.addCleanup(account.doCleanups)
        account.setUp()
        client = account.c
        body = dict(question="P-07 环境干燥，资料完整，B 能否列入候选？")
        self.assertEqual(client.post("/api/fitment", json=body).status_code, 401)
        account.register()
        self.assertEqual(client.post("/api/fitment", json=body).status_code, 409)
        with patch.object(accounts.accounts, "verify_nexent"):
            client.post("/api/account", json=accounts.BIND).raise_for_status()
        plan = json.loads(client.post("/api/query", json=body).text.splitlines()[-1])["value"]
        with patch.object(fitment, "check", return_value={"status": "supported"}) as check:
            self.assertIn("error", client.post("/api/fitment", json=body).text)
            check.assert_not_called()
            headers = {"X-Plan-Checksum": plan["checksum"]}
            response = client.post("/api/fitment", json=body, headers=headers)
            self.assertIn("supported", response.text)
            self.assertNotIn(accounts.BIND["password"], response.text)
            check.assert_called_once()
