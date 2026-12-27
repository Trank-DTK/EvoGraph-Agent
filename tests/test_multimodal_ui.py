"""Regression tests use fake models/HTTP and synthetic attachments. No external requests."""
import json
import socket
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import httpx
import pypdfium2 as pdfium
from fastapi.testclient import TestClient
from PIL import Image

from workbench import illustrations, media, providers
from workbench.server import create_app


def image():
    buf = BytesIO()
    Image.new("RGB", (320, 240), "white").save(buf, "PNG")
    return buf.getvalue()


def word(xml):
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = TestClient(create_app(Path(temp.name) / "ui.db"), base_url="http://127.0.0.1",
                            headers={"X-EvoGraph": "sandbox"})
        self.addCleanup(self.c.close)
        self.assertEqual(self.c.post("/api/auth/register", json={
            "username": "media-test", "password": "local-test-pass"}).status_code, 200)

    def upload(self, ext, raw, **headers):
        return self.c.post("/api/media/" + ext, content=raw, headers=headers)

    def test_markdown_and_docx(self):
        self.assertEqual(self.upload("md", "资料".encode()).json()["text"], "资料")
        xml = """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
        <w:body><w:p><w:r><w:t>设备</w:t></w:r></w:p><w:tbl><w:tr>
        <w:tc><w:p><w:r><w:t>编号</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>P-07</w:t></w:r></w:p></w:tc>
        </w:tr></w:tbl></w:body></w:document>"""
        self.assertEqual(self.upload("docx", word(xml)).json()["text"], "设备\n[表格第 1 行] 编号 | P-07")
        self.assertEqual(self.upload("docx", word('<!DOCTYPE a><a/>')).status_code, 422)

    @patch("workbench.media.ocr", return_value="模拟铭牌")
    def test_pdf(self, ocr):
        with pdfium.PdfDocument.new() as pdf:
            pdf.new_page(300, 200).close()
            file = BytesIO()
            pdf.save(file)
        result = self.upload("pdf", file.getvalue()).json()
        self.assertEqual(result["text"], "[第 1 页]\n模拟铭牌")
        ocr.assert_called_once()

    def test_formats_and_limits(self):
        for ext in ("jpg", "pdf", "docx", "md"):
            self.assertEqual(self.upload(ext, b"\x00fake").status_code, 422)
        self.assertEqual(self.upload("exe", b"fake").status_code, 415)
        self.assertEqual(self.upload("md", b"").status_code, 413)
        with patch.object(media, "MAX_UPLOAD", 2):
            self.assertEqual(self.upload("md", b"abc").status_code, 413)
        self.assertEqual(self.upload("md", b"a"*17000).json()["text"], "a"*16000)
        self.assertEqual(self.upload("md", b"a", Origin="https://example.org").status_code, 403)

    @patch("workbench.media.describe")
    @patch("workbench.media.ocr", return_value="")
    def test_local_image_manual_description(self, ocr, model):
        out = self.upload("png", image()).json()
        self.assertTrue(out["previews"][0].startswith("data:image/jpeg"))
        self.assertFalse(out["text"])
        model.assert_not_called()
        raw = (media.ROOT/"examples/fixture/plate-07.png").read_bytes()
        self.assertIn("P-07", self.upload("png", raw).json()["text"])
        ocr.assert_called_once()

    @patch("workbench.media.describe", return_value="识别")
    def test_media_consent_and_scope(self, model):
        self.assertEqual(self.upload("png?mode=vision", image()).status_code, 403)
        headers = {"X-Media-Consent": "yes"}
        self.assertEqual(self.upload("md?mode=vision", b"test", **headers).status_code, 422)
        model.assert_not_called()
        self.assertEqual(self.upload("png?mode=vision", image(), **headers).json()["text"], "识别")
        with patch.object(media, "ffmpeg", return_value=[image()]):
            out = self.upload("mp4?mode=video", b"raw", **headers).json()
            self.assertEqual(out["text"], "识别")
            model.assert_called_with("VIDEO", "video/mp4", b"raw")
            with patch.object(media, "ocr", return_value="船") as ocr:
                self.assertEqual(self.upload("mp4", b"raw").json()["text"], "[约 0 秒] 船")
                ocr.assert_called_once()

    @patch("workbench.media.ffmpeg", return_value=b"\x00"*16000)
    @patch("workbench.media.call", return_value="语音")
    def test_voice_override(self, call, decode):
        out = self.upload("weba?mode=asr", b"test", **{"X-Media-Consent":"yes"})
        self.assertEqual(out.json()["text"], "语音")
        self.assertTrue(call.call_args.args[1].startswith(b"RIFF"))

    @patch("workbench.providers.settings", return_value={
        "CHAT_API_BASE_URL": "https://example.org/v1", "CHAT_API_KEY": "secret-value", "CHAT_MODEL": "model",
        "TAVILY_API_KEY": "secret-value"})
    def test_profiles_and_direct(self, env):
        public = self.c.get("/api/providers")
        self.assertNotIn("secret-value", public.text)
        self.assertNotIn("example.org", public.text)
        self.assertTrue(public.json()["tavily"])
        body = dict(slot="CHAT", question="问题", context="附件", consent=True)
        with patch.object(providers, "call", return_value="回答") as call:
            for extra in (dict(consent=False), dict(url="fake"), dict(context="a"*24001)):
                self.assertEqual(self.c.post("/api/direct", json=body | extra).status_code, 422)
            call.assert_not_called()
            rows = list(self.c.post("/api/direct", json=body).iter_lines())
            self.assertEqual(json.loads(rows[-1])["value"]["answer"], "回答")
            self.assertIn("附件", call.call_args.args[1])

    def test_docx_separators_and_style_runs(self):
        xml = """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body>
            <w:p>
              <w:pPr><w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs></w:pPr>
              <w:r><w:t>P-</w:t></w:r>
              <w:r><w:rPr><w:b/></w:rPr><w:t>07</w:t><w:tab/><w:t>15</w:t></w:r>
              <w:r><w:br/><w:t>20</w:t><w:cr/><w:t>25</w:t></w:r>
            </w:p>
            <w:p><w:r><w:t>电流</w:t></w:r></w:p>
            <w:tbl><w:tr>
              <w:tc><w:p><w:r><w:t>10</w:t></w:r></w:p>
                    <w:p><w:r><w:t>20</w:t></w:r></w:p></w:tc>
              <w:tc><w:p><w:r><w:t>A</w:t><w:tab/><w:t>B</w:t><w:br/><w:t>C</w:t></w:r></w:p></w:tc>
            </w:tr></w:tbl>
          </w:body></w:document>"""
        result = self.upload("docx", word(xml))
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["text"], "P-07\t15\n20\n25\n电流\n[表格第 1 行] 10\n20 | A\tB\nC")

    def test_completion_status_for_direct_and_media(self):
        env = {f"{slot}_{key}": value for slot in ("CHAT", "VISION", "VIDEO")
               for key, value in (("API_BASE_URL", "https://example.org/v1"),
                                  ("MODEL", "example"), ("API_KEY", "test-secret"))}
        factory = httpx.Client
        partial = "已核对，仍需补充的证据有"

        def reply(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            if json.loads(request.content).get("stream"):
                events = [{"choices": [{"delta": {"content": text}, "finish_reason": None}]}]
                if reason is not None:
                    events.append({"choices": [{"delta": {}, "finish_reason": reason}]})
                body = "".join("data: " + json.dumps(e) + "\n\n" for e in events)
                return httpx.Response(200, text=body + "data: [DONE]\n\n",
                                      headers={"content-type": "text/event-stream"})
            choice = {"finish_reason": reason, "message": {"content": text}}
            return httpx.Response(200, json={"choices": [choice]})

        with patch.object(providers, "settings", return_value=env), \
                patch.object(httpx, "Client", side_effect=lambda **kw: factory(
                    transport=httpx.MockTransport(reply), **kw)), \
                patch.object(media, "ffmpeg", return_value=[image()]):
            for reason in ("length", "content_filter", "tool_calls", None, "stop"):
                ok = reason == "stop"
                text = "完整结果" if ok else partial
                with self.subTest(reason=reason, endpoint="direct"):
                    response = self.c.post("/api/direct", json=dict(slot="CHAT", question="核验", consent=True))
                    rows = [json.loads(line) for line in response.iter_lines()]
                    if ok:
                        self.assertEqual([r["event"] for r in rows], ["tool", "delta", "result"])
                        self.assertEqual(rows[-1]["value"]["answer"], text)
                    else:
                        self.assertEqual([r["event"] for r in rows], ["tool", "delta", "error"])
                        self.assertEqual(rows[1]["text"], partial)
                        self.assertIn("未完成", rows[-1]["message"])
                for endpoint in ("png?mode=vision", "mp4?mode=video"):
                    with self.subTest(reason=reason, endpoint=endpoint):
                        response = self.upload(endpoint, image(), **{"X-Media-Consent": "yes"})
                        if ok:
                            self.assertEqual(response.status_code, 200)
                            self.assertEqual(response.json()["text"], text)
                        else:
                            self.assertEqual(response.status_code, 502)
                            self.assertIn("未完成", response.json()["detail"])
                            self.assertNotIn(partial, response.text)

    def test_non_public_fetch(self):
        for url in ("file:///test", "https://127.0.0.1", "https://user@host.example",
                    "https://host.example:1234", "http://host.example", "https://[::1]/"):
            with self.assertRaises(ValueError):
                illustrations.fetch(url, False)
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "198.18.0.1"):
            with patch.object(socket, "getaddrinfo", return_value=[(None,None,None,None,(ip,443))]):
                with self.assertRaises(ValueError):
                    illustrations.fetch("https://public.example/", False)

    @patch("workbench.illustrations.fetch")
    def test_page_and_preview(self, fetch):
        page = "https://example.org/p/"
        def fake(url, is_image):
            if is_image:
                return image(), url
            return b'<img src="pic.png" alt="ship"><img src="pic.png">', page
        fetch.side_effect = fake
        request = dict(source="page", term=page, consent=True)
        self.assertEqual(self.c.post("/api/illustrations", json=request | dict(consent=False)).status_code, 422)
        fetch.assert_not_called()
        items = self.c.post("/api/illustrations", json=request).json()["images"]
        self.assertEqual([i["image"] for i in items], [page+"pic.png"])
        self.assertEqual(items[0]["source"], page)
        self.assertTrue(items[0]["preview"].startswith("data:image/jpeg"))

    @patch("workbench.illustrations.settings",return_value={"TAVILY_API_KEY":"test"})
    def test_tavily(self, settings):
        def fake(request):
            self.assertEqual(request.url.host, "api.tavily.com")
            self.assertEqual(json.loads(request.content)["query"], "ship")
            self.assertEqual(request.headers["Authorization"], "Bearer test")
            return httpx.Response(200,json={"images":[{"url":"https://example.org/ship.png","description":"船"}]})
        client = httpx.Client
        with patch.object(httpx, "Client", side_effect=lambda **kw:client(transport=httpx.MockTransport(fake),**kw)):
            rows = illustrations.candidates("tavily","ship")
            self.assertEqual(rows[0][1],"船")
