"""Read-only Nexent adapter. Use a short-lived session for one explicit request."""
from html import unescape
import json
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from mcp_server.domains import ROOT, load_scope
from scripts.deploy_review import TOOLS, api, package

from .providers import prompt


# The platform may mark an unexecuted code action as the accepted summary.
# Validate only Nexent answers. Do not run, strip or reinterpret generated calls.
_NAMES = "|".join(sorted(TOOLS | {"read_skill_md", "parallel_executor", "final_answer", "query_graph"}))
_ACTION = re.compile(
    rf"(?<![a-z0-9_])(?:{_NAMES})\s*\(|"
    rf"""["'](?:name|tool_name)["']\s*:\s*["'](?:{_NAMES})["']|"""
    r"<(?:tool_call|tool_calls|function_call|code_action|think)\b|"
    r"^\s*<code\b[^>]*>\s*(?:print\s*\(|\w+\s*=)",
    re.IGNORECASE,
)


def is_action(text):
    return bool(_ACTION.search(unescape(text)))


_CALL_PREFIXES = {name[:n] for name in _NAMES.split("|") for n in range(1, len(name) + 1)}
_PARTIAL_TAG = re.compile(r"<[a-z_]*$|&(?:#x?[0-9a-f]*|[a-z]*)$", re.I)
_PARTIAL_CALL = re.compile(r"([a-z_]+)\s*$", re.I)
_PARTIAL_JSON = re.compile(r"""[{"']\s*["']?(?:[a-z_]*|(?:name|tool_name)["']\s*:?\s*["']?[a-z_]*)$""", re.I)


def pending_action(text):
    """Hold ambiguous control prefixes until another delta disambiguates them."""
    tail = unescape(text[-128:])
    word = _PARTIAL_CALL.search(tail)
    return bool(_PARTIAL_TAG.search(tail) or _PARTIAL_JSON.search(tail)
                or (word and word[1].lower() in _CALL_PREFIXES)
                or re.match(r"^\s*<code\b[^>]*>\s*(?:\w+\s*)?$", tail, re.I))


class NexentResponseError(ValueError):
    """Only fixed public explanations may be exposed to clients."""


class UnfinishedAction(NexentResponseError):
    def __init__(self, limit):
        reason = "Nexent 已达到检索步数上限" if limit else "Nexent 返回了工具指令"
        super().__init__(reason + "，未生成有效答复。本轮未保存。请指定设备、工单或资料编号后重试。")


class RunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: Literal["fixture", "public"]
    context: str = Field(default="", max_length=24000)
    question: str = Field(min_length=1, max_length=1200, pattern=r"\S")
    email: str = Field(min_length=1, max_length=200)
    password: SecretStr = Field(min_length=1, max_length=512)


class Ask(RunInput):
    consent: Literal[True]


def parallel_tools(args):
    """Nexent serializes tasks as [tool, kwargs, optional_label] tuples."""
    if isinstance(args, str):
        args = json.loads(args)
    tasks = args.get("tasks") if isinstance(args, dict) else None
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("Missing parallel tasks")
    width = len(tasks[0]) if isinstance(tasks[0], list) else 0
    for task in tasks:
        if (not isinstance(task, list) or width not in (2, 3) or len(task) != width
                or not isinstance(task[0], str) or task[0] not in TOOLS
                or not isinstance(task[1], dict)
                or (len(task) == 3 and not isinstance(task[2], str))):
            raise ValueError("Unexpected parallel task")
    return [task[0] for task in tasks]


def agent_id(client, domain, skill):
    name = "evo_" + skill.replace("-", "_")
    agent, = [a for a in api(client, "agent/list") if a.get("name") == name]
    draft = int(agent["agent_id"])
    item, = [s for s in api(client, "skills")["skills"] if s["name"] == skill]
    tools = [t for t in api(client, "tool/list") if t.get("source") == "mcp"
             and t.get("usage") == "evograph-" + domain and t.get("origin_name") in TOOLS]
    ids = sorted(int(t.get("tool_id") or t["id"]) for t in tools)
    info = api(client, "agent/search_info", json={"agent_id": draft, "version_no": 0})
    info = info.get("data") or info
    if (len(set(ids)) != 3 or {t["origin_name"] for t in tools} != TOOLS
            or sorted(int(t["tool_id"]) for t in info["tools"] if t["enabled"]) != ids
            or [int(s["skill_id"]) for s in info["skills"] if s["enabled"]] != [int(item["skill_id"])]):
        raise ValueError("Unexpected bindings")
    return draft


def events(lines):
    block = []
    for line in lines:
        if line.startswith("data:"):
            data = line[5:].strip()
            if not block and data == "[DONE]":
                yield None  # Explicit transport completion, distinct from EOF.
                return
            if not data and not block:
                continue
            block.append(data)
            try:
                body = json.loads("\n".join(block))
            except ValueError:
                continue
            block.clear()
            yield body["data"] if isinstance(body.get("data"), dict) else body
        elif not line and block:
            raise ValueError("Invalid SSE")
    if block:
        raise ValueError("Truncated SSE")


def ask(body, emit, *, history=None, question=None):
    skill = package(body.domain)[0]
    answer = ""
    loaded = called = finished = limit = False
    sent = 0
    blocked = False

    def reset_answer():
        nonlocal answer, finished, sent, blocked
        answer = ""
        finished = False
        blocked = False
        if sent:
            emit({"event": "reset"})
            sent = 0

    with httpx.Client(base_url="http://localhost:3000/api/", trust_env=False, timeout=150) as client:
        api(client, "user/signin", json={"email": body.email, "password": body.password.get_secret_value()})
        try:
            aid = agent_id(client, body.domain, skill)
            query = prompt(question or body.question, body.context)
            guidance = (
                "遵守已绑定 Skill。检索到相关原文后及时总结，最多一次定向补检。"
                "未指定设备时只列可追溯的资料线索和需要用户补充的条件，不假设现场事实或条款适用。"
                "最终答复请用自然语言，保留完整证据编号和出处，不得输出内部工具调用代码。"
            )
            payload = dict(agent_id=aid, history=history or [], is_debug=True, enable_plan=False,
                           query=guidance + "\n\n" + query)
            with client.stream("POST", "agent/run", json=payload) as response:
                response.raise_for_status()
                for event in events(response.iter_lines()):
                    if event is None:
                        finished = True
                        break
                    kind = event.get("type")
                    if kind == "max_steps_reached":
                        limit = True
                        reset_answer()
                    if kind == "error":
                        raise ValueError("Failed run")
                    if kind == "tool":
                        reset_answer()
                        name = event["tool_name"]
                        if name == "read_skill_md":
                            args = event.get("tool_arguments")
                            if isinstance(args, str):
                                args = json.loads(args)
                            loaded = args.get("skill_name") == skill
                            if not loaded:
                                raise ValueError("Wrong skill")
                        elif loaded and name == "parallel_executor":
                            try:
                                names = parallel_tools(event.get("tool_arguments"))
                            except ValueError:
                                raise NexentResponseError(
                                    "Nexent 的并行工具请求未通过校验，本轮未保存。请缩小检索范围后重试。"
                                ) from None
                            for tool in names:
                                emit(dict(event="tool", tool=tool, state="called", parallel=True))
                            called = True
                            continue
                        elif name in TOOLS and loaded:
                            called = True
                        else:
                            raise ValueError("Unexpected tool")
                        emit({"event": "tool", "tool": name, "state": "called"})
                    if kind == "final_answer":
                        chunk = event.get("content") or ""
                        phase = event.get("answer_phase")
                        if phase == "complete":
                            # Nexent may send an empty trailer after streaming the body.
                            # A rewritten or explicitly accepted answer supersedes deltas.
                            accepted = event.get("accepted_answer") or ""
                            if accepted.strip() or chunk.strip():
                                answer = accepted if accepted.strip() else chunk
                            blocked = False
                            finished = True
                        elif phase in (None, "delta"):
                            if finished:
                                raise ValueError("Answer delta after completion")
                            updated = answer + chunk
                            # Stop forwarding once a fragment starts an internal
                            # action. A later complete event may still replace it.
                            if not blocked and chunk and is_action(updated):
                                blocked = True
                                if sent:
                                    emit({"event": "reset"})
                                    sent = 0
                            answer = updated
                            if chunk and not blocked and not pending_action(answer):
                                emit({"event": "delta", "text": answer[sent:]})
                                sent = len(answer)
                        else:
                            raise ValueError("Unknown answer phase")
        finally:
            client.post("user/logout")
    # Check the authoritative message after all deltas and possible rewrites.
    # This also applies to a follow-up with no new tool events.
    if is_action(answer) or (limit and not answer.strip()):
        raise UnfinishedAction(limit)
    if history and not called and finished and answer.strip():
        # A conversational follow-up has no new retrieval or verified citations.
        return {"answer": answer, "context_only": True, "evidence": []}
    if not (loaded and called and finished and answer.strip()):
        raise ValueError("Incomplete run")
    # Link only exact in-scope IDs. A match does not attest to the model's interpretation.
    cited = set(re.findall(r"(?<![a-zA-Z0-9])ev-[a-f0-9]{24}(?![a-zA-Z0-9])", answer))
    pack = load_scope((ROOT / f"docs/run/{body.domain}.json").read_bytes(), body.domain)
    evidence = [e for e in pack["evidence"] if e["evidence_id"] in cited]
    return {"answer": answer, "skill": skill, "evidence": evidence}
