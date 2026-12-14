"""Small synthetic split archive, no machine-local documents or remote services required."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from mcp_server.engine_library import EngineLibrary
from mcp_server.server import create_app as create_mcp
from scripts.import_engine import build
from workbench.server import create_app


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.zip = self.root / "sample.zip"
        self.library = EngineLibrary(self.root / "index.sqlite")
        with ZipFile(self.zip, "w") as z:
            for split in ("train", "val", "test"):
                z.writestr(f"All_data/{split}/机组{split}.md",
                           "# 档案\r\n\r\n" + "甲" * 350 + "温度异常 " + split + "\n其他温度记录")
        build(self.zip, self.library.path)

    def test_locations_and_version(self):
        item, = self.library.search("温度 异常")["evidence"]
        loc = item["locator"]
        self.assertEqual((loc["line"], loc["column"], loc["split"]), (3, 1, "train"))
        self.assertEqual(item["review_status"], "unreviewed")
        lines = self.library.original(item["asset_id"], item["asset_version"], "train")
        self.assertTrue(lines[2].startswith(item["excerpt"]))
        with self.assertRaises(LookupError):
            self.library.original(item["asset_id"], "stale-version", "train")
        build(self.zip, self.library.path)
        self.assertEqual(self.library.search("温度 异常")["evidence"], [item])

    def test_splits_and_paging(self):
        self.assertEqual(self.library.summary()["splits"], {"train": 1, "val": 1, "test": 1})
        self.assertEqual(self.library.search("机组test")["total"], 0)
        self.assertEqual(self.library.search("机组test", "test")["evidence"][0]["match"], "metadata")
        self.assertEqual(self.library.search("温度", "all")["total"], 3)
        pages = [self.library.search("温度", "all", 1, i)["evidence"][0] for i in range(3)]
        self.assertEqual(len({e["asset_id"] for e in pages}), 3)
        with self.assertRaises(ValueError):
            self.library.search("!!")

    def test_invalid_import_preserves_index(self):
        before = self.library.summary()
        with ZipFile(self.zip, "a") as z:
            z.writestr("All_data/train/../other.md", "无效目录")
        with self.assertRaises(ValueError):
            build(self.zip, self.library.path)
        self.assertEqual(self.library.summary(), before)
        self.assertFalse((self.root / "other.md").exists())

    def test_workbench(self):
        with patch("workbench.routes.EngineLibrary", return_value=self.library):
            app = create_app(self.root / "desk.sqlite")
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-EvoGraph": "sandbox"}) as c:
            base = "/api/engine-library"
            query = {"query": "温度"}
            self.assertEqual(c.get(base).status_code, 401)
            self.assertEqual(c.post(base + "/search", json=query).status_code, 401)
            c.post("/api/auth/register", json={"username": "tester", "password": "test-local"})
            self.assertEqual(c.get(base).json()["documents"], 3)
            e, = c.post(base + "/search", json=query).json()["evidence"]
            path = base + "/train/" + e["asset_id"] + "/" + e["asset_version"]
            self.assertIn("温度异常", c.get(path).json()["lines"][2])
            self.assertEqual(c.get(path.replace("/train/", "/val/")).status_code, 404)
            self.assertEqual(c.post(base + "/search", json=dict(query, split="bad")).status_code, 422)
            self.assertEqual(c.get("/api/threads").json(), [])
            c.post("/api/logout")
            self.assertEqual(c.get(path).status_code, 401)

    def test_mcp_opt_in_and_audit(self):
        (self.root / "base.md").write_text("原有资料", encoding="utf8")
        audit = self.root / "audit.jsonl"
        for enabled in (False, True):
            app = create_mcp(self.root, "t"*40, audit, engine_library=self.library if enabled else None)
            with TestClient(app, headers={"Authorization": "Bearer " + "t"*40,
                                          "Accept": "application/json, text/event-stream"}) as c:
                def rpc(method, params):
                    return c.post("/mcp", json=dict(jsonrpc="2.0", id=1, method=method,
                                                    params=params)).json()["result"]
                tools = {t["name"] for t in rpc("tools/list", {})["tools"]}
                self.assertIn("search_documents", tools)
                self.assertEqual("search_engine_documents" in tools, enabled)
                if enabled:
                    r = rpc("tools/call", {"name": "search_engine_documents",
                                           "arguments": {"query": "温度"}})["structuredContent"]
                    self.assertEqual([e["locator"]["split"] for e in r["evidence"]], ["train"])
                    self.assertEqual(json.loads(audit.read_text())["request_id"], r["request_id"])
                    self.assertNotIn("温度", audit.read_text())
