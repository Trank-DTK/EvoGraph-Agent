"""Exercise the signed-in workbench with isolated graphs, without A3 receipts."""
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

import uvicorn
from fastapi.testclient import TestClient
from neo4j import GraphDatabase

from evolution.service import Evolution
from graph_reasoning.store import GraphStore
from mcp_server.trial import RAW, ROOT
from scripts.prepare_trial import prepare_trial
from workbench.accounts import Accounts
from workbench.roles import assign
from workbench.server import create_app

URL = "/api/proposals"
DRAFT = dict(title="核对备件替代条件", assets=["D4"], version="v1", snapshot=2)
APPROVE = dict(decision="approve", reason="已核对型号及修订版")


class Center(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.db = Path(tmp) / "test.sqlite"
        self.app = create_app(self.db)
        self.password = uuid4().hex
        self.accounts = Accounts(self.db.with_name("test-users.sqlite"))
        self.client = self.login("member")

    def login(self, name, role="member"):
        c = self.enterContext(TestClient(self.app, base_url="http://127.0.0.1",
                                         headers={"X-EvoGraph": "sandbox"}))
        self.assertEqual(c.post("/api/auth/register", json=dict(username=name, password=self.password)).status_code, 200)
        if role != "member":
            assign(self.accounts, name, role)
        return c

    def test_access(self):
        path = URL + "/" + "a"*64
        with patch("workbench.approvals.proposal_store", side_effect=FileNotFoundError):
            self.assertIn("未初始化", self.client.get(URL).json()["detail"])
            self.assertEqual(self.client.post(path+"/review", json=APPROVE).status_code, 403)
            self.assertEqual(self.client.post(path+"/publish", json={"review_id": "b"*64}).status_code, 403)
            for invalid in [dict(title="  "), dict(assets=[]), dict(role="publisher"), dict(creator="fake")]:
                self.assertEqual(self.client.post(URL, json=DRAFT | invalid).status_code, 422)
            self.assertEqual(self.client.post(path+"/review", json=APPROVE | {"reason": " "}).status_code, 422)
            self.client.cookies.clear()
            self.assertEqual(self.client.get(URL).status_code, 401)


@unittest.skipUnless(os.getenv("B1_TEST_URI"), "Requires isolated Neo4j")
class GraphCenter(unittest.TestCase):
    login = Center.login

    def setUp(self):
        Center.setUp(self)
        pw = os.getenv("B1_TEST_PASSWORD")
        self.driver = self.enterContext(GraphDatabase.driver(os.environ["B1_TEST_URI"],
                    auth=(os.getenv("B1_TEST_USER", "neo4j"), pw) if pw else None))
        self.database = os.getenv("B1_TEST_DATABASE", "neo4j")
        self.store = prepare_trial(self.driver, "proposer", self.database)
        self.reviewer = self.login("examiner", "reviewer")
        self.publisher = self.login("operator", "publisher")

        @contextmanager
        def connect():
            yield self.store
        self.enterContext(patch("workbench.approvals.proposal_store", connect))
        self.enterContext(patch("workbench.server.receipts", side_effect=AssertionError()))

    def post(self, client, path, body, status=200):
        reply = client.post(path, json=body)
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def test_lifecycle(self):
        state = self.client.get(URL).json()
        self.assertEqual(list(state["choices"]), ["D4"])
        self.assertTrue(all(p["state"] == "applied" for p in state["items"]))
        for invalid in [dict(snapshot=1), dict(version="v0"), dict(assets=["missing"])]:
            self.post(self.client, URL, DRAFT | invalid, 409)
        pid = self.post(self.client, URL, DRAFT)["id"]
        self.assertEqual(self.post(self.reviewer, URL, DRAFT | {"title": "重复提交"})["id"], pid)
        path = URL+"/"+pid
        item = self.client.get(URL).json()["items"][0]
        self.assertEqual((item["creator"], item["title"]), ("member", DRAFT["title"]))
        self.assertEqual(item["evidence"][0]["asset_id"], "D4")
        self.post(self.publisher, path+"/publish", {"review_id": "a"*64}, 409)
        saved = self.post(self.reviewer, path+"/review", APPROVE)
        review = dict(review_id=saved["review_record_id"])
        self.assertEqual(saved["reviewer"], "examiner")
        self.post(self.reviewer, path+"/review", APPROVE | {"decision": "reject"}, 409)
        assign(self.accounts, "examiner", "publisher")
        self.post(self.reviewer, path+"/publish", review, 403)
        self.post(self.publisher, path+"/publish", {"review_id": "a"*64}, 409)
        self.assertFalse(self.post(self.publisher, path+"/publish", review)["replayed"])
        self.assertTrue(self.post(self.publisher, path+"/publish", review)["replayed"])
        state = self.client.get(URL).json()
        self.assertEqual((state["version"], state["choices"]), ("v2", {}))
        self.assertEqual(state["items"][0]["receipt"]["publisher"], "operator")
        self.assertEqual(len(state["items"]), 3)

    def test_reject(self):
        pid = self.post(self.client, URL, DRAFT)["id"]
        path = URL+"/"+pid
        saved = self.post(self.reviewer, path+"/review", APPROVE | dict(decision="reject"))
        self.post(self.publisher, path+"/publish", dict(review_id=saved["review_record_id"]), 409)
        self.assertEqual(self.post(self.client, URL, DRAFT)["state"], "rejected")
        self.assertEqual(self.client.get(URL).json()["items"][0]["state"], "rejected")
        self.post(self.client, URL, DRAFT | {"assets": ["D1", "D4"]}, 409)

    @unittest.skipUnless(os.getenv("EVOGRAPH_BROWSER_TEST") == "1", "opt-in Edge integration test")
    def test_browser_workflow(self):
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        host = uvicorn.Server(uvicorn.Config(self.app, access_log=False, log_level="warning"))
        worker = Thread(target=host.run, kwargs={"sockets": [sock]})
        worker.start()
        try:
            for _ in range(200):
                if host.started or not worker.is_alive():
                    break
                time.sleep(.05)
            self.assertTrue(host.started)
            subprocess.run(["node", str(Path(__file__).with_suffix(".cjs")), str(sock.getsockname()[1])],
                           input=self.password.encode(), check=True, timeout=80)
        finally:
            host.should_exit = True
            worker.join()

    def test_stale_approval(self):
        path = URL + "/" + self.post(self.client, URL, DRAFT)["id"]
        review = self.post(self.reviewer, path+"/review", APPROVE)
        self.store.ingest(json.loads((ROOT / "docs/run/before.json").read_bytes()), 2)
        self.assertTrue(self.client.get(URL).json()["items"][0]["stale"])
        self.post(self.publisher, path+"/publish", {"review_id": review["review_record_id"]}, 409)
        self.assertEqual(Evolution(self.store, "fixture").ontology()["version"], "v1")

    def test_empty(self):
        self.store = GraphStore(self.driver, self.database, "test_" + uuid4().hex)
        Evolution(self.store, "fixture").init_schema()
        self.store.ingest(json.loads(RAW))
        data = self.client.get(URL).json()
        self.assertEqual(data["items"], [])
        self.assertIn("D4", data["choices"])
