"""Mount local attachment, model and illustration routes in the existing loopback app."""
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from . import media, providers
from .illustrations import Illustration, illustrate


def mount(app, here, stream):
    @app.get("/media.js")
    def media_js():
        return FileResponse(here / "media.js", media_type="text/javascript")

    @app.get("/media.css")
    def media_css():
        return FileResponse(here / "media.css", media_type="text/css")

    @app.get("/api/providers")
    def provider_options():
        return providers.options()

    @app.post("/api/media/{kind}")
    async def upload(kind: str, request: Request, mode: Literal["local", "vision", "video", "asr"] = "local"):
        if mode != "local" and request.headers.get("X-Media-Consent") != "yes":
            raise HTTPException(403, "需先授权将附件发送给所选模型。")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > media.MAX_UPLOAD:
                raise HTTPException(413, "单个附件上限为 20 MiB。")
            data.extend(chunk)
        try:
            return await run_in_threadpool(media.extract, kind, bytes(data), mode)
        except providers.IncompleteCompletion as exc:
            raise HTTPException(502, str(exc)) from None
        except HTTPException:
            raise
        except Exception:
            msg = "请检查格式、文件是否损坏或加密、OCR 语言包和音视频解码支持。"
            if mode != "local":
                msg = "请检查文件、媒体模型的接口地址、密钥和输入格式。"
            raise HTTPException(422, "解析失败。" + msg) from None

    @app.post("/api/illustrations")
    def images(body: Illustration):
        return illustrate(body)

    @app.post("/api/direct")
    def direct(body: providers.Direct):
        def run(emit):
            cfg = providers.profile(body.slot, providers.settings())
            if not cfg:
                raise ValueError("Unconfigured")
            emit(dict(event="tool", tool=cfg[1], state="called"))
            text = providers.call(body.slot, providers.prompt(body.question, body.context), config=cfg)
            return dict(answer=text, model=cfg[1])
        return stream(run, "模型未返回有效回答，请检查本机配置、额度或输入长度。")
