"""Opt-in local browser regression. Requires Node, Playwright and Microsoft Edge."""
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
from zipfile import ZipFile

import uvicorn

from mcp_server.engine_library import EngineLibrary
from scripts.import_engine import build
from tests import test_decision_ui
from workbench import accounts, bridge, illustrations, providers, server


@unittest.skipUnless(os.environ.get("EVOGRAPH_BROWSER_TEST") == "1", "opt-in Edge integration test")
class WorkspaceBrowser(unittest.TestCase):
    def test_workspace(self):
        fake = test_decision_ui.SandboxTests()
        fake.setUp()

        @contextmanager
        def connect():
            yield fake.graph, fake.stamp

        env = {"CHAT_MODEL": "qa", "CHAT_API_BASE_URL": "http://localhost:1234"}
        sample = "**结论**\n|型号|修订|\n|---|---|\n|A|R2|\n<script>alert(42)</script>"
        final = ("**修订后的完整答案**\n|来源|结论|\n|---|---|\n|D1|已核对|\n"
                 "> 保留完整证据编号")

        def answer(slot, content, *, history=None, config=None, emit=None):
            if "配图验证" in content:
                emit({"event": "delta", "text": "正在核对案例"})
                return "**案例一：Columbia**\n正文" if "首轮" in content else "船舶主机"
            if "流式验证" in content:
                for part in ("第一段流式正文。", "第二段流式正文。"):
                    emit({"event": "delta", "text": part})
                    time.sleep(0.8)
                return final
            return sample

        evidence = {"asset_id": "D1", "evidence_id": "ev-da0cb0499c086f9f45e476ff",
                    "source_uri": "examples/fixture/D1.md", "excerpt": "历史工单摘录",
                    "locator": {"section": "工单", "line_start": 1, "line_end": 2}}

        def nexent(body, emit, *, history=None, question=None):
            emit({"event": "tool", "tool": "search_faultcase", "state": "called"})
            return {"answer": "证据 " + evidence["evidence_id"], "skill": "maintenance-review-fixture-2ddb8771",
                    "evidence": [evidence]}

        def candidates(source, term):
            return [("https://example.org/test.gif", term, "https://example.org/")]

        def preview(item):
            return dict(preview="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==",
                        image=item[0], title=item[1], source=item[2])

        with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock, \
                patch.object(illustrations, "candidates", side_effect=candidates), \
                patch.object(illustrations, "preview", side_effect=preview), \
                patch.object(providers, "settings", return_value=env), \
                patch.object(providers, "call", side_effect=answer), \
                patch.object(accounts, "verify_nexent"), \
                patch.object(bridge, "ask", side_effect=nexent):
            sock.bind(("127.0.0.1", 0))
            archive = Path(tmp) / "documents.zip"
            library = EngineLibrary(Path(tmp) / "engine.sqlite")
            with ZipFile(archive, "w") as z:
                for i in range(4):
                    z.writestr(f"train/记录{i}.md", "# 温度\n排气温度记录 <b>文本</b>")
                for split in ("test", "val"):
                    z.writestr(f"{split}/样本{split}.md", "排气温度 不应被检索")
            build(archive, library.path)
            with patch("workbench.routes.EngineLibrary", return_value=library):
                app = server.create_app(Path(tmp) / "test.sqlite", connect)
            host = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
            worker = Thread(target=host.run, kwargs={"sockets": [sock]})
            worker.start()
            try:
                for _ in range(200):
                    if host.started or not worker.is_alive():
                        break
                    time.sleep(0.05)
                self.assertTrue(host.started)
                subprocess.run(["node", str(Path(__file__).with_suffix(".cjs")),
                                str(sock.getsockname()[1]), str(Path(tmp) / "thread.html")],
                               check=True, timeout=90)
            finally:
                host.should_exit = True
                worker.join()
