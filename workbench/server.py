"""Loopback workspace. Public exhibits, fixture decisions and operator review stay separate."""
import asyncio
import json
import re
import secrets
from functools import lru_cache
from getpass import getuser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import httpx
from dotenv import dotenv_values
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from decision_ui.engine import ROOT, reader, run
from decision_ui.server import HERE as SANDBOX, create_app as sandbox_app
from evolution.service import Evolution
from mcp_server.baseline import connect_test_db
from mcp_server.trial import store_for
from scripts import ict_marine, skill_showcase
from scripts.check_handoff import decision, receipts
from scripts.trial_operator import operate

from .bridge import Ask, ask
from .routes import mount

HERE = Path(__file__).parent


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=400, pattern=r"\S")


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal: str = Field(pattern="^[0-9a-f]{64}$")
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")
    token: SecretStr = Field(min_length=1, max_length=100)


def parse(text):
    """Conservative extraction for just the P-07 / B fixture, never assume a missing fact."""
    q = re.sub(r"\s+", "", text.upper()).replace("－", "-")
    devices = re.findall(r"P-?\d+|[一二三四五六七八九十]+号柜", q)
    parts = re.findall(r"(?:候选件?|部件|备件|零件)([A-Z]\d*)", q)
    if (not devices or set(devices) - {"P-07", "P07", "七号柜"}
            or set(parts) - {"B"} or not re.search(r"(?<![A-Z0-9])B(?![A-Z0-9])", q)
            or not re.search("候选|适配|替代|替换|列入|复核|可用", q)):
        raise HTTPException(422, "本地图谱只核验 P-07 与候选件 B。请参考示例，其他问题可使用 Nexent 问答。")
    environments, completeness = set(), set()
    for phrase in re.split(r"[,，。、；;？！?!]|且|并且", q):
        if re.search("不确定|不明|未知|是否|假如|未确认|不知|可能|并非|并不|不是|未必|不算|不太|或者|还是", phrase):
            continue
        if re.fullmatch(r"(?:P-?07|七号柜)?(?:的)?(?:在|处于)?(?:现场)?(?:环境|工况)?(?:为|是|已确认)?(?:干燥|潮湿|湿润)(?:环境|工况)?(?:下)?", phrase):
            environments.add("dry" if "干燥" in phrase else "wet")
        if re.fullmatch(r"(?:资料|记录|材料|档案)(?:已|确认|均)?(?:完整|齐全|齐备|不全|不完整|不齐全|缺失|有缺失)", phrase):
            completeness.add(not re.search("不|缺", phrase))
    env = environments.pop() if len(environments) == 1 else None
    complete = completeness.pop() if len(completeness) == 1 else None
    if "干燥" in q and re.search("湿润|潮湿", q):
        env = None
    if "环境未知" in q or "环境未确认" in q:
        env = None
    if re.search("(?:资料|记录|材料|档案)(?:未知|未确认|不明)", q):
        complete = None
    if re.search("不全|不完整|不齐|缺失", q) and complete:
        complete = None
    return dict(environment=env, records_complete=complete)


def stream(work, error):
    async def generate():
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()

        def emit(event):
            loop.call_soon_threadsafe(queue.put_nowait, event)

        def worker():
            try:
                emit({"event": "result", "value": work(emit)})
            except Exception:
                emit({"event": "error", "message": error})

        job = asyncio.create_task(asyncio.to_thread(worker))
        try:
            while True:
                event = await queue.get()
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if event["event"] in ("result", "error"):
                    break
        finally:
            await job
    return StreamingResponse(generate(), media_type="application/x-ndjson")


def proposal(review=None):
    _, trials, pid = receipts()
    edge, = trials[1]["result"]["paths"]
    expected = edge[-1]
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        store = store_for(driver, "proposer")
        current = operate(store, pid, "show", getuser())
        data = current["data"]
        if (data["proposal_id"] != pid or data["evidence_ids"] != expected["evidence_ids"]
                or [c["relation_id"] for c in data["changes"]] != [expected["relation_id"]]):
            raise HTTPException(409, "提案与存档路径不一致。")
        ontology = Evolution(store, "fixture").ontology()
        decision(current, ontology, expected["relation_id"])
        if review:
            if review.proposal != pid or current["state"] != "pending":
                raise HTTPException(409, "原提案或审核状态已变化，请刷新。")
            operate(store, pid, review.decision, getuser(), review.reason.strip())
            current = operate(store, pid, "show", getuser())
            decision(current, ontology, expected["relation_id"])
        return dict(id=pid, state=current["state"], base=data["base_version"],
                    version=data["snapshot_version"], evidence=data["evidence_ids"],
                    changes=data["changes"], review=current["review"])


@lru_cache(maxsize=1)
def marine():
    with TemporaryDirectory() as temp:
        out = Path(temp) / "marine"
        ict_marine.export(out)
        return (out / "index.html").read_bytes()


def create_app(db=ROOT / "build/decision-ui.sqlite", connect=reader, *, review_token=None):
    app = sandbox_app(db, connect, home=HERE / "index.html")

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "请检查输入、授权选项及必填项。"}, status_code=422)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "仅允许本机同源请求"}, status_code=403)
        try:
            response = await call_next(request)
        except Exception:
            return JSONResponse({"detail": "数据不可用，请检查本机服务、快照及回执。"}, status_code=503)
        if request.url.path in ("/marine", "/skills"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; img-src data:; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
        if request.url.path == "/":
            response.headers["Content-Security-Policy"] += "; img-src 'self' data:; media-src 'self' blob:"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/desk.css")
    def css():
        return FileResponse(HERE / "desk.css", media_type="text/css")

    @app.get("/desk.js")
    def js():
        return FileResponse(HERE / "desk.js", media_type="text/javascript")

    @app.get("/plate/{asset_id}")
    def plate(asset_id: Literal["D2", "D2-08", "D2-09"]):
        suffix = {"D2": "07", "D2-08": "08", "D2-09": "09"}[asset_id]
        image = (ROOT / f"examples/fixture/plate-{suffix}.png").read_bytes()
        bundle = json.loads((ROOT / "docs/run/fixture.json").read_bytes())
        asset, = [a for a in bundle["assets"] if a["asset_id"] == asset_id]
        if sha256(image).hexdigest() != asset["content_hash"]:
            raise HTTPException(409, "铭牌文件与证据不一致。")
        return Response(image, media_type="image/png")

    @app.get("/favicon.ico")
    def icon():
        return Response(status_code=204)

    @app.get("/sandbox")
    def sandbox():
        return FileResponse(SANDBOX / "index.html")

    @app.get("/marine")
    def gallery():
        return HTMLResponse(marine())

    @app.get("/skills")
    def skills():
        return HTMLResponse(skill_showcase.render(skill_showcase.build()))

    @app.get("/api/status")
    def status():
        try:
            with httpx.Client(trust_env=False, timeout=2) as c:
                online = c.get("http://localhost:3000/").status_code < 400
        except httpx.HTTPError:
            online = False
        return {"workbench": True, "nexent_web": online}

    @app.post("/api/query")
    def query(body: Question):
        facts = parse(body.question)

        def check(emit):
            def notify(step, tool, state):
                emit(dict(event="tool", step=step, tool=tool, state=state))
            with connect() as (graph, stamp):
                plan = run(graph, stamp, secrets.token_hex(16), facts, notify=notify)
            return plan
        return stream(check, "图谱核验中断，请检查 Neo4j 连接、模拟快照及读库版本。")

    @app.post("/api/nexent")
    def nexent(body: Ask):
        return stream(lambda emit: ask(body, emit), "未取得完整回答，请检查 Nexent 登录、Skill 绑定及 MCP 服务。")

    @app.get("/api/proposal")
    def state():
        return dict(proposal(), enabled=bool(review_token))

    @app.post("/api/proposal")
    def decide(body: Review):
        if not review_token or not secrets.compare_digest(review_token.encode(), body.token.get_secret_value().encode()):
            raise HTTPException(403, "未开启审核或口令无效。")
        return proposal(body)

    mount(app, HERE, stream)
    return app
