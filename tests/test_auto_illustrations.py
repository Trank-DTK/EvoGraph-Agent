"""Preference-gated automatic illustrations. No network, model or paid calls."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient

from workbench import illustrations, providers
from workbench.server import create_app

USER = dict(username="illus-user", password="local-test-pass")
IMG = dict(preview="data:image/jpeg;base64,AA==", title="参考图",
           image="https://example.org/a.jpg", source="https://example.org/page")
RESULT = dict(source="commons", status="ok",
              sections=[dict(index=1, term="Columbia", images=[IMG])])


class IllustrationPreferenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "private.sqlite"
        self.c = self.client(create_app(self.db))
        config = patch.object(providers, "settings", return_value={
            "CHAT_API_BASE_URL": "http://localhost:1234", "CHAT_MODEL": "local"})
        config.start()
        self.addCleanup(config.stop)
        r = self.c.post("/api/auth/register", json=USER)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["illustrations"], False)

    def client(self, app):
        client = TestClient(app, base_url="http://127.0.0.1", headers={"X-EvoGraph": "sandbox"})
        self.addCleanup(client.close)
        return client

    def set_pref(self, value):
        r = self.c.post("/api/account", json=dict(action="keep", email="", password="",
                                                  memory="", illustrations=value))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["illustrations"], value)

    def test_preference_saved_and_survives_login(self):
        self.set_pref(True)
        self.c.post("/api/logout")
        self.assertEqual(self.c.post("/api/auth/login", json=USER).json()["illustrations"], True)
        self.assertEqual(self.c.get("/api/account").json()["illustrations"], True)

    def chat(self, answer="# Columbia 事故\n起火记录与现场照片。"):
        with patch.object(providers, "call", return_value=answer):
            r = self.c.post("/api/chat", json=dict(slot="CHAT", question="介绍事故",
                                                   context="attachment-secret"))
        self.assertEqual(r.status_code, 200)
        value = json.loads(r.text.splitlines()[-1])["value"]
        return value["id"], value["revision"]

    def test_disabled_by_default_never_searches(self):
        tid, seq = self.chat()
        with patch("workbench.conversations.illustrations.auto_illustrate") as search:
            r = self.c.post(f"/api/threads/{tid}/illustrations", json={"seq": seq})
            self.assertEqual(r.status_code, 409)
            search.assert_not_called()

    def test_search_runs_once_and_is_saved_with_turn(self):
        self.set_pref(True)
        tid, seq = self.chat()
        with patch("workbench.conversations.illustrations.auto_illustrate",
                   return_value=RESULT) as search:
            first = self.c.post(f"/api/threads/{tid}/illustrations", json={"seq": seq})
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.json()["illustrations"], RESULT)
            # Only the saved answer is passed on; never the question or attachment text.
            search.assert_called_once_with("# Columbia 事故\n起火记录与现场照片。")
            again = self.c.post(f"/api/threads/{tid}/illustrations", json={"seq": seq})
            self.assertEqual(again.json()["illustrations"], RESULT)
            self.assertEqual(search.call_count, 1)
        thread = self.c.get(f"/api/threads/{tid}").json()
        self.assertEqual(thread["turns"][0]["illustrations"], RESULT)
        self.assertNotIn("attachment-secret",
                         json.dumps(thread["turns"][0]["illustrations"], ensure_ascii=False))

    def test_concurrent_requests_share_one_search(self):
        self.set_pref(True)
        tid, seq = self.chat()
        path = f"/api/threads/{tid}/illustrations"
        started, release, duplicate = Event(), Event(), Event()

        def search(answer):
            if started.is_set():
                duplicate.set()
            started.set()
            self.assertTrue(release.wait(5))
            return RESULT

        with patch.object(illustrations, "auto_illustrate", side_effect=search) as lookup, \
                ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.c.post, path, json={"seq": seq})
            self.assertTrue(started.wait(5))
            second = pool.submit(self.c.post, path, json={"seq": seq})
            duplicate.wait(0.3)
            release.set()
            for future in (first, second):
                self.assertEqual(future.result().json()["illustrations"], RESULT)
            self.assertEqual(lookup.call_count, 1)

    def test_failure_keeps_text_answer(self):
        self.set_pref(True)
        tid, seq = self.chat()
        failed = dict(source="commons", status="unavailable", sections=[])
        with patch("workbench.conversations.illustrations.auto_illustrate", return_value=failed):
            r = self.c.post(f"/api/threads/{tid}/illustrations", json={"seq": seq})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["illustrations"]["status"], "unavailable")
        turn = self.c.get(f"/api/threads/{tid}").json()["turns"][0]
        self.assertIn("Columbia", turn["answer"])
        self.assertEqual(turn["illustrations"]["sections"], [])

    def test_unknown_thread_or_turn(self):
        self.set_pref(True)
        self.assertEqual(self.c.post("/api/threads/" + "a" * 32 + "/illustrations",
                                     json={"seq": 1}).status_code, 404)
        tid, seq = self.chat()
        self.assertEqual(self.c.post(f"/api/threads/{tid}/illustrations",
                                     json={"seq": seq + 5}).status_code, 404)
        self.assertEqual(self.c.post(f"/api/threads/{tid}/illustrations",
                                     json={"seq": 0}).status_code, 422)

    def test_manual_tab_removed_and_switch_present(self):
        html = self.c.get("/").text
        self.assertNotIn("imagesPanel", html)
        self.assertNotIn('data-panel="imagesPanel"', html)
        self.assertIn('data-panel="runPanel"', html)
        self.assertIn('data-panel="parsePanel"', html)
        self.assertIn('id="illustrations"', html)
        self.assertIn("联网搜索配图", html)


class AutoSearchTests(unittest.TestCase):
    def test_sections_match_rendering_order(self):
        answer = "开场白\n# 案例一\n内容\n## 案例二\n内容\n### 细节\n更多"
        self.assertEqual([s["index"] for s in illustrations.sections(answer)], [0, 1, 2, 3])
        self.assertEqual([s["heading"] for s in illustrations.sections(answer)],
                         ["", "案例一", "案例二", "细节"])
        self.assertEqual(illustrations.sections("# 标题\n正文")[0]["heading"], "标题")
        fenced = "# 标题\n```\n# 代码注释不是小标题\n```\n正文"
        self.assertEqual([s["index"] for s in illustrations.sections(fenced)], [0])

    def test_terms_are_short_public_keywords(self):
        self.assertEqual(illustrations.search_term(dict(heading="Columbia 事故", lines=[])),
                         "Columbia 事故")
        term = illustrations.search_term(dict(heading="联系 user@example.com https://x.test 案例",
                                             lines=[]))
        self.assertNotIn("@", term)
        self.assertNotIn("http", term)
        self.assertEqual(term, "")  # No public topic in this line.
        self.assertEqual(illustrations.search_term(dict(heading="内部工单 H-01", lines=[])), "")
        self.assertEqual(illustrations.search_term(dict(heading="密钥与凭据", lines=[])), "")
        self.assertLessEqual(len(illustrations.search_term(dict(heading="案" * 200, lines=[]))), 80)

    def test_only_fixed_topics_leave_the_process(self):
        with patch.object(illustrations, "candidates", return_value=[]) as lookup:
            for text in ("H-01 维修联系人测试甲 13800000000", "测试甲 设备编号00023",
                         "### H-01 维修联系人测试甲 13800000000\n正文",
                         "维修记录\nH-01 维修联系人测试甲 13800000000",
                         "## 内部工单 Columbia\n正文", "## Columbia 联系人 13800000000\n正文"):
                illustrations.auto_illustrate(text, "commons")
            lookup.assert_not_called()
            for text in ("Columbia 主配电板事故", "Columbia 主配电板事故\nH-01 联系人测试甲",
                         "## Columbia 事故（测试甲）\n正文"):
                lookup.reset_mock()
                illustrations.auto_illustrate(text, "commons")
                lookup.assert_called_once_with("commons", "intitle:switchboard ship")
            lookup.reset_mock()
            illustrations.auto_illustrate("## Columbia 事故（测试甲）\n正文", "tavily")
            lookup.assert_called_once_with("tavily", "Columbia 事故")

    def test_bold_case_headings_and_single_line(self):
        self.assertEqual(illustrations.sections("船舶主机")[0]["lines"], ["船舶主机"])
        text = "**案例一：Columbia**\n第一段\n**案例二：Argo Commodore**\n第二段"
        self.assertEqual([s["heading"] for s in illustrations.sections(text)],
                         ["案例一：Columbia", "案例二：Argo Commodore"])

    def test_groups_by_section_and_stops_at_limit(self):
        calls = []

        def found(source, term):
            calls.append(term)
            return [("https://example.org/" + term + ".jpg", term, "https://example.org/p")]

        answer = "# Columbia 事故\n正文\n# Argo Commodore 事故\n正文\n# 第三段\n正文"
        with patch.object(illustrations, "candidates", side_effect=found), \
                patch.object(illustrations, "preview", return_value=dict(IMG, title="图")), \
                patch.object(illustrations, "auto_source", return_value="commons"):
            result = illustrations.auto_illustrate(answer)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["source"], "commons")
        self.assertEqual(calls, ["intitle:switchboard ship", 'intitle:"ship" "engine room"'])
        self.assertEqual([s["term"] for s in result["sections"]], ["Columbia 事故", "Argo Commodore 事故"])
        self.assertEqual([g["index"] for g in result["sections"]], [0, 1])
        self.assertLessEqual(sum(len(g["images"]) for g in result["sections"]), 3)

    def test_sensitive_or_empty_answer_never_searches(self):
        with patch.object(illustrations, "candidates") as search:
            for answer in ("", "# 内部工单 H-01\n内容", "附件中的密码与凭据"):
                result = illustrations.auto_illustrate(answer)
                self.assertEqual(result["status"], "empty")
            search.assert_not_called()

    def test_candidate_failure_is_unavailable(self):
        with patch.object(illustrations, "candidates", side_effect=RuntimeError("offline")), \
                patch.object(illustrations, "auto_source", return_value="commons"):
            result = illustrations.auto_illustrate("# Columbia 事故\n正文")
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["sections"], [])


if __name__ == "__main__":
    unittest.main()
