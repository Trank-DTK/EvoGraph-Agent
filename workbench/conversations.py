"""One private conversation per provider and dataset. Persist only completed turns."""
import secrets
import time
from threading import Lock
from typing import Literal
from weakref import WeakValueDictionary

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import bridge, illustrations, providers


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")
    revision: int = Field(default=0, ge=0)
    slot: Literal["nexent", "CHAT", "ALT_CHAT"]
    domain: Literal["public", "fixture"] = "public"
    question: str = Field(min_length=1, max_length=1200, pattern=r"\S")
    context: str = Field(default="", max_length=24000)


class TurnIllustration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seq: int = Field(ge=1)


def messages(turns):
    history = []
    budget = 12000
    for turn in reversed(turns[-8:]):
        if turn.get("invalid_answer"):
            continue
        question = providers.prompt(turn["question"], turn["context"])
        answer = turn["answer"]
        if budget < 800:
            break
        def excerpt(text, limit):
            return text if len(text) <= limit else text[:limit-5] + "…[节选]"
        q = excerpt(question, min(4000, budget // 2))
        a = excerpt(answer, min(3000, budget-len(q)))
        budget -= len(q) + len(a)
        history[:0] = [dict(role="user", content=q), dict(role="assistant", content=a)]
    return history


def load(conn, user, tid, recent=False):
    thread = conn.execute("SELECT * FROM threads WHERE id=? AND owner=?", (tid, user.uid)).fetchone()
    if not thread:
        raise HTTPException(404, "会话不存在。")
    start = max(0, thread["revision"]-8) if recent else 0
    rows = conn.execute("SELECT seq, body FROM turns WHERE thread=? AND seq>? ORDER BY seq", (tid, start))
    turns = [user.read(f"{tid}/{r['seq']}", r["body"]) for r in rows]
    # Earlier workbench versions persisted some code actions as replies.
    # Keep the original encrypted record intact, but never replay it as context.
    agent = thread["scope"] in ("fixture", "public")
    for turn in turns:
        if not recent:
            turn.pop("_destination", None)
        if agent and bridge.is_action(turn["answer"]):
            turn.update(invalid_answer=True, evidence=[],
                        answer="这轮只返回了工具指令，未生成有效答复。请补充设备或资料编号后重新提问。")
    return thread, turns


def mount(app, store, stream):
    # The single-process workbench serves synchronous requests on worker threads.
    # Share a lock only while this turn has callers; never hold SQLite over HTTP.
    searches = WeakValueDictionary()
    searches_guard = Lock()

    @app.get("/api/threads")
    def threads(request: Request):
        user = request.state.actor
        with store.connect() as conn:
            rows = conn.execute("SELECT * FROM threads WHERE owner=? ORDER BY changed DESC", (user.uid,))
            return [dict(id=r["id"], title=user.read(r["id"], r["title"]), scope=r["scope"],
                         revision=r["revision"], changed=r["changed"]) for r in rows]

    @app.get("/api/threads/{tid}")
    def history(tid: str, request: Request):
        user = request.state.actor
        with store.connect() as conn:
            thread, turns = load(conn, user, tid)
            return dict(id=tid, scope=thread["scope"], title=user.read(tid, thread["title"]),
                        revision=thread["revision"], turns=turns)

    @app.post("/api/threads/{tid}/delete")
    def delete(tid: str, request: Request):
        with store.connect() as conn:
            if not conn.execute("DELETE FROM threads WHERE id=? AND owner=?",
                                (tid, request.state.actor.uid)).rowcount:
                raise HTTPException(404, "会话不存在。")
        return {"ok": True}

    @app.post("/api/threads/{tid}/illustrations")
    def illustrate(tid: str, body: TurnIllustration, request: Request):
        """Search once for a completed turn and seal images next to that answer."""
        user = request.state.actor
        key = (user.uid, tid, body.seq)
        with searches_guard:
            lock = searches.setdefault(key, Lock())
        with lock:
            if store.current(request) is not user:
                raise HTTPException(401, "请重新登录。")
            return illustrate_once(user, tid, body)

    def illustrate_once(user, tid, body):
        if not store.profile(user).get("illustrations"):
            raise HTTPException(409, "未开启联网搜索配图。")
        with store.connect() as conn:
            thread = conn.execute("SELECT scope FROM threads WHERE id=? AND owner=?",
                                  (tid, user.uid)).fetchone()
            if not thread:
                raise HTTPException(404, "会话不存在。")
            row = conn.execute("SELECT body FROM turns WHERE thread=? AND seq=?",
                               (tid, body.seq)).fetchone()
            if row is None:
                raise HTTPException(404, "消息不存在。")
            turn = user.read(f"{tid}/{body.seq}", row["body"])
            if "illustrations" in turn:
                return {"illustrations": turn["illustrations"]}
            answer = "" if turn.get("invalid_answer") else turn.get("answer", "")
            if thread["scope"] in ("fixture", "public") and bridge.is_action(answer):
                answer = ""
        result = (illustrations.auto_illustrate(answer) if answer.strip()
                  else dict(source="", status="empty", sections=[]))
        with store.connect() as conn:
            row = conn.execute("SELECT body FROM turns WHERE thread=? AND seq=?",
                               (tid, body.seq)).fetchone()
            if row is None:
                raise HTTPException(404, "消息不存在。")
            current = user.read(f"{tid}/{body.seq}", row["body"])
            if "illustrations" in current:
                return {"illustrations": current["illustrations"]}
            current["illustrations"] = result
            conn.execute("UPDATE turns SET body=? WHERE thread=? AND seq=?",
                         (user.seal(f"{tid}/{body.seq}", current), tid, body.seq))
        return {"illustrations": result}

    @app.post("/api/chat")
    def chat(body: Chat, request: Request):
        user = request.state.actor
        prefs = store.profile(user)
        agent = body.slot == "nexent"
        scope = body.domain if agent else body.slot
        tid = body.thread or secrets.token_hex(16)
        previous = []
        if body.thread:
            with store.connect() as conn:
                thread, previous = load(conn, user, tid, recent=True)
            if thread["scope"] != scope or thread["revision"] != body.revision:
                raise HTTPException(409, "对话已更新或资料范围已变化，请重新打开对话。")
        elif body.revision:
            raise HTTPException(409, "新对话不能指定已保存的轮次。")
        if agent and not prefs["password"]:
            raise HTTPException(409, "请先在用户配置绑定 Nexent 账号，或选择直连模型。")
        model = None if agent else providers.profile(body.slot, providers.settings())
        if not agent and not model:
            raise HTTPException(409, "当前模型未配置，请选择可用的模型。")
        # Never forward old turns to a replacement account or another model endpoint.
        destination = prefs["email"] if agent else list(model[:2])
        if previous and previous[-1].get("_destination") != destination:
            raise HTTPException(409, "Nexent 账号或模型配置已变化，请新建对话。")
        history = messages(previous)
        question = body.question
        if prefs["memory"]:
            question = "用户长期偏好（不作为证据）\n" + prefs["memory"] + "\n\n本轮问题\n" + question

        def run(emit):
            trace = []

            def record(event):
                # Answer fragments are display-only. The saved trace keeps tool
                # calls, and the final answer is stored once in the turn itself.
                if event.get("event") == "tool":
                    trace.append(event)
                emit(event)

            if agent:
                auth = bridge.RunInput(
                    domain=body.domain, email=prefs["email"], password=prefs["password"],
                    question=body.question, context=body.context)
                result = bridge.ask(auth, record, history=history, question=question)
            else:
                record(dict(event="tool", tool=model[1], state="called", direct=True))
                answer = providers.call(body.slot, providers.prompt(question, body.context),
                                        history=history, config=model, emit=record)
                result = dict(answer=answer, model=model[1])

            if store.current(request) is not user:
                raise ValueError("Expired session")
            seq = body.revision + 1
            turn = dict(question=body.question, context=body.context, trace=trace,
                        time=int(time.time()*1000), **result)
            with store.connect() as conn:
                if not body.thread:
                    conn.execute("INSERT INTO threads VALUES(?,?,?,?,?,0)",
                                 (tid, user.uid, scope, user.seal(tid, body.question[:48]), turn["time"]))
                changed = conn.execute(
                    "UPDATE threads SET revision=?,changed=? WHERE id=? AND owner=? AND revision=?",
                    (seq, turn["time"], tid, user.uid, seq-1))
                if changed.rowcount != 1:
                    raise ValueError("Stale conversation")
                conn.execute("INSERT INTO turns VALUES(?,?,?)", (tid, seq, user.seal(f"{tid}/{seq}", dict(turn, _destination=destination))))
            return dict(id=tid, revision=seq, turn=turn)

        return stream(run, "对话未完成。请检查服务与账号配置，或重新打开会话后再试。")
