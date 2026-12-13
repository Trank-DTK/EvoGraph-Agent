"""Single-user local API. Only the server chooses the graph, data scope and cache."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .engine import ROOT, reader, run, verify

HERE = Path(__file__).parent


class Conditions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment: Literal["dry", "wet"] | None
    records_complete: StrictBool | None


class Create(Conditions):
    name: str = Field(min_length=1, max_length=40, pattern=r"\S")
    example: StrictBool = False


def create_app(db=ROOT / "build/decision-ui.sqlite", connect=reader, *, home=HERE / "index.html"):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS plans (id TEXT PRIMARY KEY, task TEXT, name TEXT, body TEXT)")

    @app.middleware("http")
    async def local(request: Request, call_next):
        if request.url.path.startswith("/api/") and request.headers.get("X-EvoGraph") != "sandbox":
            return JSONResponse({"detail": "仅限本机沙盘调用"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.get("/")
    def page():
        return FileResponse(home)

    @app.get("/app.js")
    def script():
        return FileResponse(HERE / "app.js", media_type="text/javascript")

    @app.get("/style.css")
    def style():
        return FileResponse(HERE / "style.css")

    @app.get("/api/tasks")
    def tasks():
        with closing(sqlite3.connect(db)) as conn:
            rows = conn.execute("SELECT task,name,count(*) FROM plans GROUP BY task,name ORDER BY max(rowid) DESC")
            return [dict(id=k, name=n, total=t) for k, n, t in rows]

    @app.get("/api/tasks/{task}")
    def history(task: str):
        with closing(sqlite3.connect(db)) as conn:
            rows = conn.execute("SELECT body FROM plans WHERE task=? ORDER BY rowid", (task,))
            return [json.loads(row[0]) for row in rows]

    def lookup(task, key):
        with closing(sqlite3.connect(db)) as conn:
            row = conn.execute("SELECT name,body FROM plans WHERE task=? AND id=?", (task, key)).fetchone()
        if not row:
            raise HTTPException(404, "方案不属于当前任务")
        return row[0], json.loads(row[1])

    def save(task, name, plans):
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.executemany("INSERT INTO plans VALUES (?,?,?,?)",
                             [(p["plan_id"], task, name, json.dumps(p)) for p in plans])
        return plans[-1]

    @app.post("/api/tasks")
    def create(body: Create):
        task = uuid4().hex
        facts = body.model_dump(include=set(Conditions.model_fields))
        with connect() as (graph, stamp):
            plans = [run(graph, stamp, task, facts)]
            if body.example:
                plans.append(run(graph, stamp, task, dict(facts, environment=None), plans[0]))
        return save(task, body.name.strip(), plans)

    @app.post("/api/tasks/{task}/{key}/copy")
    def copy(task: str, key: str, body: Conditions):
        name, parent = lookup(task, key)
        with connect() as (graph, stamp):
            plan = run(graph, stamp, task, body.model_dump(), parent)
        return save(task, name, [plan])

    @app.post("/api/tasks/{task}/{key}/verify")
    def check(task: str, key: str):
        _, parent = lookup(task, key)
        with connect() as (graph, stamp):
            return verify(graph, stamp, parent)

    return app
