"""Offline tests for the read-only workbench Skill. No personal accounts or data."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import HTTPException
from fastapi.testclient import TestClient

from mcp_server.engine_library import EngineLibrary
from scripts.import_engine import build
from workbench import skill_hub
from workbench.server import create_app


class SkillHubTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = EngineLibrary(self.root / "engine.sqlite")
        archive = self.root / "sources.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("train/记录.md", "# 运行\n" + "甲"*260 + "乙"*180 + "温度异常")
            z.writestr("train/温度.md", "# 日志\n本段只含标题匹配")
            for i in range(8):
                z.writestr(f"train/机组{i}.md", f"# 运行\n排气压力{i}")
            for split in ("val", "test"):
                z.writestr(f"{split}/{split}.md", "温度异常 分组隔离")
        build(archive, self.library.path)

    def test_located_and_metadata(self):
        data = skill_hub.check(self.library, "温度")
        self.assertEqual(data["total"], 2)
        text, meta = data["evidence"]
        self.assertEqual((text["match"], meta["match"]), ("excerpt", "metadata"))
        self.assertEqual(text["locator"]["column"], 261)
        self.assertEqual(text["locator"]["line"], 2)
        self.assertEqual(text["review_status"], "unreviewed")
        self.assertEqual(data["source"], self.library.summary()["sha256"])
        self.assertEqual(len(data["elapsed_ms"]), 3)
        self.assertTrue(all(n >= 0 for n in data["elapsed_ms"]))

    def test_limit_and_scope(self):
        data = skill_hub.check(self.library, "压力")
        self.assertEqual((data["total"], len(data["evidence"])), (8, 6))
        self.assertEqual(skill_hub.check(self.library, "分组隔离")["evidence"], [])
        self.assertTrue(all(e["locator"]["split"] == "train" for e in data["evidence"]))

    def test_tamper_rejected(self):
        with closing(sqlite3.connect(self.library.path)) as db:
            db.execute("UPDATE passages SET text='篡改后的摘录'")
            db.commit()
        with self.assertRaises(HTTPException) as err:
            skill_hub.check(self.library, "温度")
        self.assertEqual(err.exception.status_code, 409)

    def test_stale_source_and_config(self):
        info = dict(self.library.summary(), sha256="stale")
        with patch.object(self.library, "summary", return_value=info), self.assertRaises(HTTPException) as err:
            skill_hub.check(self.library, "压力")
        self.assertEqual(err.exception.status_code, 409)
        skill = skill_hub.manifest("engine-evidence")
        skill["config"]["split"] = "test"
        with patch.object(skill_hub, "manifest", return_value=skill), self.assertRaises(HTTPException) as err:
            skill_hub.check(self.library, "压力")
        self.assertEqual(err.exception.status_code, 409)

    def test_auth_and_no_chat_side_effects(self):
        with patch("workbench.routes.EngineLibrary", return_value=self.library):
            app = create_app(self.root / "desk.sqlite")
        url = "/api/skill-hub"
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-EvoGraph": "sandbox"}) as client:
            def check(**data):
                return client.post(url + "/check", json=data)
            self.assertEqual(client.get(url).status_code, 401)
            self.assertEqual(check(query="温度").status_code, 401)
            client.post("/api/auth/register", json=dict(username="tester", password="test-local"))
            catalog = client.get(url).json()
            self.assertEqual(len(catalog["skills"]), 3)
            self.assertTrue(catalog["packages"]["public"].startswith("maintenance-review-public-"))
            self.assertNotIn("search_engine_documents", catalog["tools"])
            self.assertEqual(check(query="压力", split="all").status_code, 422)
            self.assertEqual(check(query="!!").status_code, 422)
            self.assertEqual(check(query="温度").json()["version"], catalog["skills"][0]["version"])
            self.assertEqual(client.get("/api/threads").json(), [])
            self.library.path.unlink()
            self.assertEqual(check(query="温度").status_code, 404)
            self.assertEqual(client.get(url).status_code, 200)
