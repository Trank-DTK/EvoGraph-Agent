"""Serve exactly one C-group snapshot per process."""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Annotated, Literal
from uuid import uuid4

from dotenv import dotenv_values
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware as ToolMiddleware
from pydantic import Field, StrictInt
from starlette.middleware import Middleware
import uvicorn

from evidence.semantic import semantic_from_env
from evidence.tools import EvidenceTools
from .server import BearerAuth, ROOT
from .domains import load_scope, PORT


Role = Literal["fault", "document", "observation", "configuration", "fitment", "plate", "standard"]
Limit = Annotated[StrictInt, Field(ge=1, le=100)]
READ = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}



class Audit(ToolMiddleware):
    def __init__(self, path, snapshot):
        self.path = path
        self.snapshot = snapshot

    async def on_call_tool(self, context, call_next):
        request_id = "req-" + uuid4().hex[:16]
        tool = context.message.name
        event = dict(request_id=request_id, time=datetime.now(timezone.utc).isoformat(),
                     tool=tool if tool in {"search_documents", "search_faultcase", "check_standard"} else "unknown",
                     snapshot=self.snapshot, status="error", sources=[])
        try:
            async with asyncio.timeout(15):
                reply = await call_next(context)
            data = reply.structured_content
            event["sources"] = [
                {key: e[key] for key in ("evidence_id", "asset_id", "asset_version")}
                for e in data["evidence"]
            ]
            event["status"] = data["status"]
            reply.meta = {"request_id": request_id}
            return reply
        except Exception as exc:
            event["error_type"] = type(exc).__name__
            reason = "调用超时" if isinstance(exc, TimeoutError) else "调用失败，请检查参数或联系集成负责人"
            raise ToolError(f"{reason} ({request_id})") from None
        finally:
            with self.path.open("a", encoding="utf8") as stream:
                stream.write(json.dumps(event) + "\n")


def create_public(path, token, audit, *, semantic=None):
    return create_scope(path, token, audit, "public", semantic=semantic)


def create_scope(path, token, audit, domain, *, semantic=None):
    if not token or len(token) < 32:
        raise ValueError("Set a separate MCP token in .env")
    raw = path.read_bytes()
    bundle = load_scope(raw, domain)
    tools = EvidenceTools(bundle, semantic=semantic)
    audit.parent.mkdir(exist_ok=True, parents=True)
    mcp = FastMCP("evograph-" + domain, mask_error_details=True,
                  middleware=[Audit(audit, sha256(raw).hexdigest())])

    @mcp.tool(annotations=READ)
    def search_documents(question: str = "", asset_ids: list[str] | None = None,
                         missing_fields: list[str] | None = None, roles: list[Role] | None = None,
                         limit: Limit = 8) -> dict:
        """检索本域资料。按 question 关键词（配置嵌入模型时叠加语义相似度）、asset_ids、待查字段和角色筛选，返回证据和位置。"""
        return tools.search_documents(question, asset_ids, missing_fields, roles, limit)

    @mcp.tool(annotations=READ)
    def search_faultcase(device: str = "", symptom: str = "", aliases: list[str] | None = None,
                         model: str = "", revision: str = "", limit: Limit = 5) -> dict:
        """按设备或现象召回本域故障卡，仅供历史对比。"""
        return tools.search_faultcase(device, symptom, aliases, model, revision, limit)

    @mcp.tool(annotations=READ)
    def check_standard(object_type: str = "", version: str = "", item: str = "",
                       facts: dict[str, str | int | float | bool] | None = None,
                       standard_id: str = "") -> dict:
        """核对选定版次的本域条款和适用前提。facts 只填已知事实，布尔值用 JSON 布尔。"""
        return tools.check_standard(object_type, version, item, facts, standard_id)

    return mcp.http_app(path="/mcp", stateless_http=True, json_response=True,
                        middleware=[Middleware(BearerAuth, token=token)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--domain", choices=PORT, default="public")
    args = parser.parse_args()
    env = dotenv_values(ROOT / ".env")
    tokens = [env[key] for key in ("MCP_TOKEN", "MCP_PUBLIC_TOKEN", "MCP_FIXTURE_TOKEN") if env.get(key)]
    if len(tokens) != len(set(tokens)):
        raise ValueError("Use distinct credentials for separate datasets")
    domain = args.domain
    app = create_scope(ROOT / f"docs/run/{domain}.json", env.get(f"MCP_{domain.upper()}_TOKEN"),
                       ROOT / f"logs/{domain}.jsonl", domain, semantic=semantic_from_env())
    uvicorn.run(app, host=args.host, port=PORT[domain], access_log=False)
