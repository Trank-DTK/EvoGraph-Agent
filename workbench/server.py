"""Loopback workspace. Public exhibits, fixture decisions and operator review stay separate."""
import asyncio
import json
import re
import secrets
import unicodedata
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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from decision_ui.engine import ROOT, reader, run
from decision_ui.server import HERE as SANDBOX, create_app as sandbox_app
from evolution.service import Evolution
from mcp_server.baseline import connect_test_db
from mcp_server.trial import store_for
from scripts import ict_marine, skill_showcase
from scripts.check_handoff import decision, receipts
from scripts.trial_operator import operate

from . import approvals, conversations
from .accounts import Accounts
from .network import network
from .bridge import Ask, NexentResponseError, ask
from .providers import IncompleteCompletion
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


# This router has exactly one directed substitution. Match the whole request
# rather than inferring the original and candidate from an isolated part name.
_CANDIDATE = r"(?:候选件?|部件|备件|零件)?B"
_ORIGINAL = r"(?:原件|原部件|原配件|部件|零件)?A"
_MODAL = r"(?:能否|能不能|能|是否可以|是否可|是否能|是否|可以|可不可以|可)?"
_ACTION = r"(?:替代|替换|代替|取代)"
_INTENT = re.compile(
    rf"(?:请问|请核验|请复核)?(?:"
    rf"{_CANDIDATE}{_MODAL}(?:列入候选件?|作为候选件?|适配|可用|使用|{_ACTION}{_ORIGINAL})"
    rf"|{_MODAL}(?:使用|用|拿){_CANDIDATE}{_ACTION}{_ORIGINAL}"
    rf"|{_ORIGINAL}{_MODAL}(?:由|被){_CANDIDATE}{_ACTION}"
    rf"|{_MODAL}(?:将|把){_ORIGINAL}(?:换成|替换为){_CANDIDATE}"
    rf"|{_MODAL}(?:使用|列入候选){_CANDIDATE}"
    rf")(?:吗|呢)?"
)
_ENV = re.compile(r"(?:的)?(?:在|处于)?(?:现场)?(?:环境|工况)?(?:为|是|已确认)?"
                  r"(干燥|潮湿|湿润)(?:环境|工况)?(?:下)?")
_RECORDS = re.compile(r"(?:资料|记录|材料|档案)(?:已|确认|均)?"
                      r"(完整|齐全|齐备|不全|不完整|不齐全|缺失|有缺失)")


def parse(text):
    """Only accept unambiguous assertions. An unresolved mention vetoes earlier facts."""
    q = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).upper())
    devices = re.findall(r"P-?\d+|[一二三四五六七八九十]+号柜", q)
    if not devices or set(devices) - {"P-07", "P07", "七号柜"}:
        raise HTTPException(422, "本地图谱只核验 P-07。请明确设备编号。")
    q = re.sub(r"^(?:P-?07|七号柜)(?:配电柜)?", "", q)
    environments, completeness = set(), set()
    intents = 0
    for clause, mark in re.findall(r"([^,。、;?!]+)(\??)", q):
        # Apply a question mark to the whole conjunction before splitting facts.
        for phrase in re.split("并且|且", clause):
            if not phrase or phrase in ("温升告警", "出现温升告警"):
                continue
            if _INTENT.fullmatch(phrase):
                intents += 1
                continue
            if re.search(r"[A-Z]|原件|候选|替代|替换|互换|代替|取代|适配", phrase):
                raise HTTPException(422, "请明确方向。仅支持原件 A、候选件 B，例如“B 能否替代 A？”")
            env = _ENV.fullmatch(phrase)
            records = _RECORDS.fullmatch(phrase)
            if env and not mark:
                environments.add("dry" if env[1] == "干燥" else "wet")
            elif records and not mark:
                completeness.add(records[1] in ("完整", "齐全", "齐备"))
            else:
                # A correction can be scoped to one fact or withdraw both.
                about_env = re.search("环境|工况|干燥|潮湿|湿润", phrase)
                about_records = re.search("资料|记录|材料|档案|完整|齐全|齐备|不全|缺失", phrase)
                if about_env or not about_records:
                    environments.add(None)
                if about_records or not about_env:
                    completeness.add(None)
    if intents != 1:
        raise HTTPException(422, "请只提一个适配问题，例如“P-07，B 能否列入候选？”")
    return dict(environment=environments.pop() if len(environments) == 1 else None,
                records_complete=completeness.pop() if len(completeness) == 1 else None)


def stream(work, error):
    async def generate():
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()

        def emit(event):
            loop.call_soon_threadsafe(queue.put_nowait, event)

        def worker():
            try:
                emit({"event": "result", "value": work(emit)})
            except (IncompleteCompletion, NexentResponseError) as exc:
                emit({"event": "error", "message": str(exc)})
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


def proposal(review=None, *, actor=None):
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
            operate(store, pid, review.decision, actor or getuser(), review.reason.strip())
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
    private = ROOT / "private" if db.parent == ROOT / "build" else db.parent
    store = Accounts(private / (db.stem + "-users.sqlite"))
    store.mount(app)
    approvals.mount(app, store)
    conversations.mount(app, store, stream)

    @app.get("/approvals.js")
    def approval_script():
        return FileResponse(HERE / "approvals.js", media_type="text/javascript")

    @app.get("/approvals.css")
    def approval_styles():
        return FileResponse(HERE / "approvals.css", media_type="text/css")

    @app.get("/login")
    def login():
        return FileResponse(HERE / "login.html")

    @app.get("/login.js")
    def login_js():
        return FileResponse(HERE / "login.js", media_type="text/javascript")

    @app.get("/chat.css")
    def chat_style():
        return FileResponse(HERE / "chat.css", media_type="text/css")

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "请检查输入格式及必填项。"}, status_code=422)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "仅允许本机同源请求"}, status_code=403)
        path = request.url.path
        public = {"/login", "/login.js", "/desk.css", "/chat.css", "/favicon.ico",
                  "/api/status", "/api/auth/register", "/api/auth/login"}
        actor = store.current(request)
        if path not in public:
            if not actor:
                if path.startswith("/api/"):
                    return JSONResponse({"detail": "请先登录工作台。"}, status_code=401)
                return RedirectResponse("/login", status_code=303, headers={"Cache-Control": "no-store"})
            if request.headers.get("X-Account", actor.uid) != actor.uid:
                return JSONResponse({"detail": "账号已切换，请刷新页面。"}, status_code=401)
            request.state.actor = actor
            request.state.plans = private / (db.stem + "-" + actor.uid + ".sqlite")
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

    @app.get("/api/marine-network")
    def marine_network():
        return network()

    @app.get("/network.js")
    def network_js():
        return FileResponse(HERE / "network.js", media_type="text/javascript")

    @app.get("/network.css")
    def network_css():
        return FileResponse(HERE / "network.css", media_type="text/css")

    @app.get("/workspace.css")
    def workspace_css():
        return FileResponse(HERE / "workspace.css", media_type="text/css")

    @app.get("/workspace.js")
    def workspace_js():
        return FileResponse(HERE / "workspace.js", media_type="text/javascript")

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

    @app.post("/api/fitment")
    def fitment(body: Question, request: Request):
        from scripts.fitment import check
        facts = parse(body.question)
        profile = store.profile(request.state.actor)
        if not profile["password"]:
            raise HTTPException(409, "请先在用户配置中绑定本机 Nexent 账号。")

        def compare(emit):
            with connect() as (graph, stamp):
                local = run(graph, stamp, secrets.token_hex(16), facts)
            if request.headers.get("X-Plan-Checksum") != local["checksum"]:
                raise NexentResponseError("本地核验结果已变化，请重新核验后再对照。")
            return check(profile, local, emit)
        return stream(compare, "未完成一致性核对。请检查 Nexent 草稿、工具调用及证据。保留原本地结果。")

    @app.post("/api/nexent")
    def nexent(body: Ask):
        return stream(lambda emit: ask(body, emit), "未取得完整回答，请检查 Nexent 登录、Skill 绑定及 MCP 服务。")

    @app.get("/api/proposal")
    def state():
        return dict(proposal(), enabled=bool(review_token))

    @app.post("/api/proposal")
    def decide(body: Review, request: Request):
        if not review_token or not secrets.compare_digest(review_token.encode(), body.token.get_secret_value().encode()):
            raise HTTPException(403, "未开启审核或口令无效。")
        return proposal(body, actor=request.state.actor.name)

    mount(app, HERE, stream)
    return app
