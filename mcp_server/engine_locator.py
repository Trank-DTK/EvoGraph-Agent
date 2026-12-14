"""Nexent locator service. Never expose passages, filenames or section titles."""
import argparse
import json
from secrets import token_urlsafe
from typing import Annotated
from uuid import uuid4

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field
from starlette.middleware import Middleware
import uvicorn

from mcp_server.engine_library import EngineLibrary
from mcp_server.server import BearerAuth, ROOT
from workbench.skill_hub import check

TOKEN = ROOT / "private/engine-mcp.token"
SERVICE = "evograph-engine"
PORT = 8006


def locations(library, query):
    result = check(library, query)
    sources = []
    for hit in result["evidence"]:
        if hit["match"] != "excerpt":
            continue
        loc = hit["locator"]
        sources.append(dict(evidence_id=hit["evidence_id"], asset_id=hit["asset_id"],
                            asset_version=hit["asset_version"], line=loc["line"], column=loc["column"]))
        if len(sources) >= result["maximum"]:
            break
    return dict(status="ok" if sources else "insufficient_evidence", split="train",
                review_status="unreviewed", evidence=sources)


def create_app(library, token, audit):
    if len(token) < 32 or not library.summary()["ready"]:
        raise ValueError("Missing engine index or token")
    mcp = FastMCP(SERVICE, mask_error_details=True)

    @mcp.tool(annotations={"readOnlyHint": True, "destructiveHint": False})
    def search_engine_documents(query: Annotated[str, Field(min_length=2, max_length=100)]) -> dict:
        """在轮机训练集按空格分隔的关键词定位正文。只返回已核对的坐标，不能推断原文内容。"""
        try:
            result = locations(library, query)
        except Exception:
            raise ToolError("关键词无效或资料校验失败，请在本机核对。") from None
        result["request_id"] = "req-" + uuid4().hex[:16]
        audit.parent.mkdir(parents=True, exist_ok=True)
        with audit.open("a", encoding="utf8") as f:
            f.write(json.dumps(result) + "\n")
        return result

    return mcp.http_app(path="/mcp", stateless_http=True, json_response=True,
                        middleware=[Middleware(BearerAuth, token=token)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    TOKEN.parent.mkdir(exist_ok=True)
    if not TOKEN.exists():
        with TOKEN.open("x", encoding="ascii") as f:
            f.write(token_urlsafe(36))
    app = create_app(EngineLibrary(), TOKEN.read_text("ascii").strip(), ROOT / "logs/engine-locations.jsonl")
    uvicorn.run(app, host=args.host, port=PORT, access_log=False)
