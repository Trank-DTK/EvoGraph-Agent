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
from workbench import providers, server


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
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock, \
                patch.object(providers, "settings", return_value=env), \
                patch.object(providers, "call", return_value=sample):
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
