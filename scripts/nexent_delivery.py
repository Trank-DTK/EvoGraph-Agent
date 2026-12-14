"""Prepare a local Nexent export copy. No publishing, imports or model calls."""
from getpass import getpass
from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import ZipFile, ZIP_DEFLATED

import httpx

from mcp_server.domains import ROOT
from scripts.agent_prompts import agent_prompt
from scripts.deploy_review import api, package, TOOLS, LABELS


PORTS = {"evograph-public": 8001, "evograph-fixture": 8002,
         "evograph-trial-reader": 8005, "evograph-engine": 8006}
LABEL = {"engine": "EvoGraph 轮机证据定位", "fitment": "EvoGraph 现场条件核验（模拟）"}
PRIVATE = re.compile(r"(?i)sk-[a-z0-9_-]{12,}|bearer\s+\S+|[\w.+-]+@[\w.-]+\.\w+|"
                     r"(?:\d{1,3}\.){3}\d{1,3}|(?<![a-z])[a-z]:[\\/]|https?://(?![a-z-]+\.invalid:)|"
                     r"api[_-]?key|password|access_token|authorization|-----BEGIN .*PRIVATE KEY")


def encode(value):
    return json.dumps(value, indent=2, ensure_ascii=False).encode()


def pack(files):
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        for path, data in files.items():
            z.writestr(path, data)
    return out.getvalue()


def unpack(data, expected):
    with ZipFile(BytesIO(data)) as z:
        if sorted(z.namelist()) != sorted(expected) or sum(i.file_size for i in z.infolist()) > 4_000_000:
            raise ValueError("Unexpected Nexent package layout")
        return {p: z.read(p) for p in expected}


AGENT_FIELDS = set("""
    enable_context_manager agent_id tenant_id name display_name description author max_steps
    requested_output_tokens is_main_agent provide_run_summary allow_chat_metadata
    allow_mcp_header_passthrough enable_memory enable_protocol_repair_retry verification_config
    context_policy prompt enabled tools managed_agents model_ids model_names business_logic_model_id
    business_logic_model_name skill_names model_params_override greeting_message example_questions
""".split())
TOOL_FIELDS = set("""
    class_name name description description_zh inputs output_type params source usage metadata labels
""".split())


def check_fields(agent, services):
    # Unknown fields may carry credentials even when their values look like ordinary text.
    if set(agent) - AGENT_FIELDS or agent.get("allow_mcp_header_passthrough", False) is not False:
        raise ValueError("Unexpected agent configuration")
    for key, value in agent.items():
        if key == "tools":
            continue
        if key in ("model_names", "model_ids", "skill_names", "managed_agents"):
            if not isinstance(value, list) or any(type(v) not in (int, str) for v in value):
                raise ValueError("Unexpected agent list")
        elif isinstance(value, (dict, list)):
            raise ValueError("Unexpected nested agent configuration")
    for tool in agent["tools"]:
        if set(tool) - TOOL_FIELDS:
            raise ValueError("Unexpected tool configuration")
        for key, value in tool.items():
            if isinstance(value, (list, dict)) and (key != "params" or value):
                raise ValueError("Unexpected nested tool configuration")
    for service in services:
        if set(service) != {"mcp_server_name", "mcp_url"}:
            raise ValueError("Unexpected MCP configuration")


def clean(raw, role, name, expected):
    skill_path = f"skills/{name}.zip"
    files = unpack(raw, ["agent.json", skill_path])
    skill = unpack(files[skill_path], expected)
    if skill != expected:
        raise ValueError("Skill differs from this checkout")
    data = json.loads(files["agent.json"])
    if set(data) != {"agent_id", "agent_info", "mcp_info"}:
        raise ValueError("Unexpected export schema")
    agent, = data["agent_info"].values()
    if list(data["agent_info"]) != [str(data["agent_id"])] or type(data["agent_id"]) is not int:
        raise ValueError("Unexpected agent identifier")
    check_fields(agent, data["mcp_info"])
    if (agent["agent_id"] != data["agent_id"] or agent["skill_names"] != [name]
            or agent["prompt"] != agent_prompt(role, name) or agent["managed_agents"] or not agent["model_names"]):
        raise ValueError("Agent binding mismatch")
    agent.update(tenant_id="local", author=None)
    bindings = {t: "evograph-"+("fixture" if role == "fitment" else role) for t in TOOLS}
    if role == "fitment":
        bindings["query_graph"] = "evograph-trial-reader"
    if role == "engine":
        bindings = {"search_engine_documents": "evograph-engine"}
    tools = agent["tools"]
    if (len(tools) != len(bindings) or {t["name"]: t["usage"] for t in tools} != bindings
            or any(t["source"] != "mcp" or t.get("params") or t.get("metadata") for t in tools)):
        raise ValueError("Tool scope mismatch")
    if sorted(m["mcp_server_name"] for m in data["mcp_info"]) != sorted(set(bindings.values())):
        raise ValueError("MCP scope mismatch")
    for m in data["mcp_info"]:
        service = m["mcp_server_name"]
        m["mcp_url"] = f"http://{service}.invalid:{PORTS[service]}/mcp"
    text = json.dumps(data, ensure_ascii=False)
    if any(PRIVATE.search(s) for s in [text, *(b.decode() for b in skill.values())]):
        raise ValueError("Review export for private fields")
    files["agent.json"] = encode(data)
    files[skill_path] = pack(skill)
    return {"agent.json": files["agent.json"], "nexent.zip": pack(files),
            **{p.split("/")[-1]: b for p, b in skill.items()}}, dict(
                agent=agent["display_name"], models=agent["model_names"], skill=name, tools=bindings)


def diagram(manifest):
    from html import escape
    rows = []
    for role, entry in manifest.items():
        services = sorted(set(entry["tools"].values()))
        cards = []
        for service in services:
            names = [escape(t) for t, s in entry["tools"].items() if s == service]
            cards.append(f'<div><b>{escape(service)} · {PORTS[service]}</b><br>{" · ".join(names)}</div>')
        output = {"public": "公开事故和条款<br>证据编号与位置", "fixture": "模拟设备档案<br>预核验与补证",
                  "fitment": "模拟档案与 Neo4j<br>路径、条款与冲突", "engine": "轮机训练集<br>仅返回编号与坐标"}[role]
        rows.append(f'<tr><td>{escape(entry["agent"])}<br><small>{escape(", ".join(entry["models"]))}</small></td>'
                    f'<td>{escape(entry["skill"])}</td><td>{"".join(cards)}</td><td>{output}</td></tr>')
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>EvoGraph 调用关系图</title>
<style>@page{size:A4 landscape;margin:12mm}body{font:15px/1.55 "Microsoft YaHei",sans-serif;color:#123449;margin:4%}
table{width:100%;table-layout:fixed;border-spacing:0 12px}td,th{padding:12px;text-align:left;overflow-wrap:anywhere}
td{border-block:1px solid #aec7ce;position:relative;background:#f3f8fa}td+td:before{content:"→";position:absolute;left:-7px;color:#087568}
th,b{color:#087568}th:nth-child(3){width:34%}div+div{border-top:1px dashed #aec7ce;margin-top:8px;padding-top:8px}
@media print{body{margin:0;font-size:12px}}</style><h1>EvoGraph · Nexent 智能体调用关系</h1>
<p>每行是一条独立的调用路径。智能体先通过 read_skill_md 加载规则，再按问题选择已绑定工具。</p>
<table><thead><tr><th>智能体与模型</th><th>Skill 实例</th><th>MCP 服务、端口与可用工具</th><th>数据与返回范围</th></tr></thead>
<tbody>""" + "".join(rows) + """</tbody></table><p>现场条件核验由工作台复核工具参数、调用顺序及证据编号。
轮机原文只在本机对照。图中列出配置绑定，单次调用以实际执行记录为准。</p></html>"""


def build(client):
    agents = api(client, "agent/list")
    result = {"README.md": (ROOT / "docs/nexent-delivery.md").read_bytes()}
    manifest = {}
    for role in ("public", "fixture", "fitment", "engine"):
        if role in LABELS:
            name, archive = package(role)
            expected = unpack(archive, [f"{name}/SKILL.md", f"{name}/config.json"])
            label = f"EvoGraph 维修核验 · {LABELS[role]} {name[-8:]}"
        else:
            from scripts import engine_agent, fitment
            name, content = (fitment if role == "fitment" else engine_agent).skill_files()
            expected = {name+"/"+p: b.encode() for p, b in content.items()}
            label = LABEL[role]
        item, = [a for a in agents if a.get("display_name") == label]
        response = client.post("agent/export", json={"agent_id": item["agent_id"]})
        response.raise_for_status()
        files, manifest[role] = clean(response.content, role, name, expected)
        result.update({role+"/"+p: b for p, b in files.items()})
    result["调用关系图.html"] = diagram(manifest).encode()
    result["bindings.json"] = encode(manifest)
    result["SHA256SUMS.txt"] = "".join(f"{sha256(b).hexdigest()}  {p}\n" for p, b in result.items()).encode()
    return pack(result)


if __name__ == "__main__":
    with httpx.Client(base_url="http://localhost:3000/api/", trust_env=False, timeout=60) as c:
        api(c, "user/signin", json=dict(email=input("Nexent email: "), password=getpass()))
        try:
            payload = build(c)
        finally:
            c.post("user/logout")
    target = ROOT / "build/Nexent-config.zip"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(payload)
    print(target, sha256(payload).hexdigest())
