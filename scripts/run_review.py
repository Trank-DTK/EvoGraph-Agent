"""Run one paid, isolated Nexent draft test and save only the final answer and call IDs."""
import argparse
from collections import Counter
from getpass import getpass
import json
import re

from dotenv import dotenv_values
import httpx

from mcp_server.domains import ROOT
from scripts.check_review import check, require
from scripts.deploy_review import TOOLS, api, deploy, package

QUESTIONS = {
    "public": "请核验公开快照中 46 CFR（2024-10-01）关于 SwitchboardBreaker 的 nameplate 资料。我没有提供适用前提，现有资料足够判断吗？请写出缺失字段、证据编号及补检结果。",
    "fixture": "这是模拟测试。请查模拟历史工单 H-01 中，设备 P-01 温升告警的历史记录，给出工单来源和证据编号。只问历史，不判断适配。",
}


def parse_events(lines, skill):
    calls = []
    answer = ""
    loaded = False
    targeted = False
    for line in lines:
        if not line.startswith("data:") or line[5:].strip() in ("", "[DONE]"):
            continue
        body = json.loads(line[5:])
        event = body["data"] if isinstance(body.get("data"), dict) else body
        kind = event.get("type")
        if kind == "error":
            raise RuntimeError("Nexent error, inspect the local debug run")
        if kind == "tool":
            name = event.get("tool_name") or ""
            args = event.get("tool_arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            args = args if isinstance(args, dict) else {}
            if name == "read_skill_md":
                loaded = args.get("skill_name") == skill
            if name in TOOLS:
                require(loaded, "Tool called before loading expected Skill")
                calls.append(name)
                if name == "search_documents":
                    targeted = args.get("missing_fields") == ["subchapter_j_applicable"]
        if kind == "final_answer":
            chunk = event.get("content") or ""
            if event.get("answer_phase") == "delta":
                answer += chunk
            elif chunk:
                answer = chunk
    require(loaded and calls and answer, "Incomplete Skill run")
    return answer, calls, targeted


def run(client, domain, model):
    aid = deploy(client, domain, model)
    skill = package(domain)[0]
    log = ROOT / f"logs/{domain}.jsonl"
    offset = log.stat().st_size if log.is_file() else 0
    response = client.post("agent/run", json=dict(agent_id=aid, history=[], is_debug=True,
                                                  enable_plan=False, query=QUESTIONS[domain]))
    response.raise_for_status()
    answer, calls, targeted = parse_events(response.iter_lines(), skill)
    if domain == "public":
        require(targeted, "Supplementary search did not include the missing field")
    with log.open("rb") as stream:
        stream.seek(offset)
        records = [json.loads(line) for line in stream if line.strip()]
    require(Counter(calls) == Counter(r["tool"] for r in records),
            "Tool logs do not match events. Use a quiet test window")
    first = records[0]["request_id"]
    require(re.fullmatch(r"req-[0-9a-f]{16}", first), "Invalid request ID")
    receipt = dict(run_id=response.headers.get("run_id"), skill=skill, answer=answer,
                   records=records, tool_names=calls, targeted=targeted)
    with (ROOT / f"logs/agent-{first}.json").open("x", encoding="utf8") as f:
        json.dump(receipt, f, ensure_ascii=False, indent=2)
    return check(domain, first)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", choices=QUESTIONS)
    parser.add_argument("--model", default=dotenv_values(ROOT / ".env").get("CHAT_MODEL"))
    args = parser.parse_args()
    with httpx.Client(base_url="http://localhost:3000/api/", trust_env=False, timeout=120) as c:
        api(c, "user/signin", json={"email": input("Nexent email: "), "password": getpass()})
        try:
            print(json.dumps(run(c, args.domain, args.model), indent=2))
        finally:
            c.post("user/logout")
