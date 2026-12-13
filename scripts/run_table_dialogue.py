"""Opt-in Nexent draft check. Saves one local receipt per paid call, without retries."""
import argparse
from getpass import getpass
import json
import re

import httpx

from scripts.check_table_runs import ROOT, check, require
from scripts.deploy_review import api


def question(term):
    return (f"请只核对本地表格，符号按字面匹配。调用一次 search_documents，query 为「{term}」"
            "（不含引号），asset_ids 仅含 md-69f91dcaf6b26454，table_only=true，limit=1。"
            "必须给出最终答复。原文用中文引号包裹，证据写完整 evidence_id。"
            "格式为「原文「…」，证据 …，表 T，表内第 R 行第 C 列，源文件第 L 行第 K 列。」"
            "没有证据请明确说明，不作任何设备判断。")


def parse(lines):
    calls, errors, answer = [], [], ""
    for line in lines:
        if not line.startswith("data:") or line[5:].strip() in ("", "[DONE]"):
            continue
        body = json.loads(line[5:])
        event = body["data"] if isinstance(body.get("data"), dict) else body
        kind = event.get("type")
        if kind == "error":
            errors.append(kind)
        elif kind == "tool":
            args = event.get("tool_arguments") or {}
            calls.append(dict(tool=event.get("tool_name"), args=json.loads(args) if isinstance(args, str) else args))
        elif kind == "final_answer":
            part = event.get("content") or ""
            answer = answer + part if event.get("answer_phase") == "delta" else (part or answer)
    return dict(calls=calls, answer=answer, errors=errors)


def run(client, term):
    agents = [a for a in api(client, "agent/list") if a.get("display_name") == "EvoGraph 船舶资料检索"]
    require(len(agents) == 1, "Check the private draft name")
    aid = agents[0]["agent_id"]
    tools = [t for t in api(client, "tool/list") if t.get("source") == "mcp"
             and t.get("usage") == "evograph-docs" and t.get("origin_name") == "search_documents"]
    require(len(tools) == 1 and "table_only" in str(tools[0]["inputs"]), "Refresh document tools first")
    draft = api(client, "agent/search_info", json={"agent_id": aid, "version_no": 0})
    draft = draft.get("data") or draft
    require([t["tool_id"] for t in draft["tools"] if t["enabled"]] == [tools[0]["tool_id"]]
            and not any(s["enabled"] for s in draft.get("skills", [])), "Unexpected draft bindings")
    audit = ROOT / "logs/search.jsonl"
    start = audit.stat().st_size if audit.exists() else 0
    prompt = question(term)
    response = client.post("agent/run", json=dict(agent_id=aid, history=[], query=prompt,
                                                  is_debug=True, enable_plan=False))
    response.raise_for_status()
    rid = response.headers["run_id"]
    require(re.fullmatch("debug-[0-9a-f]{32}", rid), "Expected a debug run")
    record = parse(response.iter_lines())
    with audit.open("rb") as f:
        f.seek(start)
        rows = [json.loads(line) for line in f if line.strip()]
    with (ROOT / f"logs/table-{rid}.json").open("x", encoding="utf8") as f:
        json.dump(dict(run_id=rid, question=prompt, rows=rows, **record), f, ensure_ascii=False, indent=2)
    print(rid)
    require(len(record["calls"]) == 1 and record["calls"][0]["args"].get("query") == term,
            "Tool query differs from the requested symbol")
    report, = check([rid])
    print(json.dumps(report, ensure_ascii=False))
    require(report["answer_status"] == "matched", "No final answer. Receipt preserved.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", choices=["°C", "5*"], required=True, help="Send one paid request")
    args = parser.parse_args()
    with httpx.Client(base_url="http://localhost:3000/api/", trust_env=False, timeout=120) as client:
        api(client, "user/signin", json={"email": input("Nexent email: "), "password": getpass()})
        try:
            run(client, args.run)
        finally:
            client.post("user/logout")
