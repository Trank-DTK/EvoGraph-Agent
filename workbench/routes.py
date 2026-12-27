"""Mount local attachment, model and illustration routes in the existing loopback app."""
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from mcp_server.engine_library import EngineLibrary
from . import media, providers, skill_hub
from .illustrations import Illustration, illustrate


class LibraryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=100)
    split: Literal["train", "val", "test", "all"] = "train"
    offset: int = Field(default=0, ge=0, le=10000)


def mount(app, here, stream):
    library = EngineLibrary()

    @app.get("/skill-hub.js")
    def skill_js():
        return FileResponse(here / "skill-hub.js", media_type="text/javascript")

    @app.get("/skill-hub.css")
    def skill_css():
        return FileResponse(here / "skill-hub.css", media_type="text/css")

    @app.get("/api/skill-hub")
    def skill_sources():
        return skill_hub.catalog()

    @app.post("/api/skill-hub/check")
    def skill_check(body: skill_hub.Check):
        return skill_hub.check(library, body.query.strip())

    @app.get("/library.js")
    def library_js():
        return FileResponse(here / "library.js", media_type="text/javascript")

    @app.get("/api/engine-library")
    def library_info():
        return library.summary()

    @app.post("/api/engine-library/search")
    def library_search(body: LibraryQuery):
        if not library.path.is_file():
            raise HTTPException(404, "请先导入轮机资料。")
        try:
            return library.search(body.query, body.split, offset=body.offset)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/api/engine-library/{split}/{asset}/{version}")
    def original(split: Literal["train", "val", "test"], asset: str, version: str):
        try:
            return {"lines": library.original(asset, version, split)}
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from None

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
            text = providers.call(body.slot, providers.prompt(body.question, body.context),
                                  config=cfg, emit=emit)
            return dict(answer=text, model=cfg[1])
        return stream(run, "模型未返回有效回答，请检查本机配置、额度或输入长度。")
