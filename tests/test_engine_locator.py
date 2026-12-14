import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from fastapi.testclient import TestClient

from mcp_server.engine_library import EngineLibrary
from mcp_server.engine_locator import create_app
from scripts.import_engine import build


class LocatorTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.library = EngineLibrary(root / "engine.sqlite")
        archive = root / "sample.zip"
        with ZipFile(archive, "w") as z:
            for i in range(5):
                z.writestr(f"train/内部{i}.md", "# 保密标题\n排气温度 原文保密")
            for split in ("val", "test"):
                z.writestr(f"{split}/保留{split}.md", "保留分组 排气温度")
        build(archive, self.library.path)
        self.audit = root / "audit.jsonl"
        self.client = self.enterContext(TestClient(create_app(self.library, "a"*40, self.audit)))

    def rpc(self, method, **params):
        response = self.client.post("/mcp", json=dict(jsonrpc="2.0", id=1, method=method, params=params),
                                    headers={"Authorization": "Bearer " + "a"*40,
                                             "Accept": "application/json, text/event-stream"})
        return response.json()["result"]

    def search(self, query, **kw):
        return self.rpc("tools/call", name="search_engine_documents", arguments=dict(query=query, **kw))

    def test_private_scope(self):
        self.assertEqual(self.client.get("/mcp").status_code, 401)
        tools = self.rpc("tools/list")["tools"]
        self.assertEqual([t["name"] for t in tools], ["search_engine_documents"])
        self.assertEqual(list(tools[0]["inputSchema"]["properties"]), ["query"])
        self.assertTrue(self.search("排气温度", split="val")["isError"])
        for term in ("保密标题", "保留分组"):
            result = self.search(term)["structuredContent"]
            self.assertEqual(result["status"], "insufficient_evidence")
            self.assertEqual(result["evidence"], [])

    def test_no_text_and_audit(self):
        full = self.search("排气温度")
        result = full["structuredContent"]
        self.assertEqual(len(result["evidence"]), 3)
        for item in result["evidence"]:
            self.assertEqual(set(item), {"asset_id", "asset_version", "line", "column", "evidence_id"})
            self.assertEqual(item["line"], 2)
        self.assertEqual(json.loads(self.audit.read_text(encoding="utf8")), result)
        for word in ("排气温度", "保密", "内部", "filename", "excerpt"):
            self.assertNotIn(word, json.dumps(full, ensure_ascii=False))

    def test_corrupt_index(self):
        with closing(sqlite3.connect(self.library.path)) as db:
            db.execute("UPDATE passages SET text='错误'")
            db.commit()
        self.assertTrue(self.search("排气温度")["isError"])
        self.assertFalse(self.audit.exists())
