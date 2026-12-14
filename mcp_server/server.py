"""Windows HTTP entry point for the read-only EvoGraph tool."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
from typing import Annotated
from uuid import uuid4

from dotenv import dotenv_values
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field
from starlette.datastructures import Headers
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
import uvicorn

from .documents import Documents
from .engine_library import EngineLibrary

ROOT = Path(__file__).resolve().parents[1]


class BearerAuth:
    def __init__(self, app, token):
        self.app = app
        self.expected = ("Bearer " + token).encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            auth = Headers(scope=scope).get("authorization", "").encode()
            if not secrets.compare_digest(auth, self.expected):
                response = JSONResponse({"error": "Unauthorized"}, 401,
                                        headers={"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
        await self.app(scope, receive, send)


def create_app(directory, token, audit, *, engine_library=None):
    if not token or len(token) < 32:
        raise ValueError("请先在本机 .env 配置随机 MCP_TOKEN（至少 32 字符）")
    docs = Documents(directory)
    print(f"Loaded {len(docs.assets)} documents / {len(docs.passages)} passages", flush=True)
    audit.parent.mkdir(exist_ok=True, parents=True)
    mcp = FastMCP("evograph-docs", mask_error_details=True)

    @mcp.tool(annotations={"readOnlyHint": True, "destructiveHint": False})
    def search_documents(
        query: Annotated[str, Field(min_length=2, max_length=100)],
        equipment_id: str | None = None,
        asset_ids: list[str] | None = None,
        limit: Annotated[int, Field(ge=1, le=20)] = 5,
        table_only: bool = False,
    ) -> dict:
        """检索船舶 Markdown 原文。query 用文中短语，不含问句。可按 asset_ids 约束。
        查表时设 table_only=true，按单元格原文短语查找，引用时保留表号、行列和合并范围。
        暂无设备映射，请省略 equipment_id。引用证据时保留文件名、行号和 evidence_id。
        """
        try:
            result = docs.search(query, equipment_id, asset_ids, limit, table_only=table_only)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        record("search_documents", result, table_only)
        return result

    def record(tool, result, table_only=False):
        event = {
            "time": datetime.now(timezone.utc).isoformat(),
            "tool": tool, "request_id": result["request_id"],
            "status": result["status"],
            "sources": [{key: e[key] for key in ("evidence_id", "asset_id", "asset_version")}
                        | {"line": e["locator"]["line"], "column": e["locator"]["column"]}
                        for e in result["evidence"]],
        }
        if table_only:
            event["table_only"] = True
            for item, hit in zip(event["sources"], result["evidence"], strict=True):
                item.update({k: hit["locator"][k] for k in ("table", "row", "col", "rowspan", "colspan")})
        with audit.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event) + "\n")

    if engine_library is not None:
        if not engine_library.summary()["ready"]:
            raise ValueError("请先导入轮机资料库")

        @mcp.tool(annotations={"readOnlyHint": True, "destructiveHint": False})
        def search_engine_documents(
            query: Annotated[str, Field(min_length=2, max_length=100)],
            limit: Annotated[int, Field(ge=1, le=20)] = 5,
        ) -> dict:
            """查本地轮机资料训练集，空格分隔关键词。保留文件名、行号和证据编号，资料未经审核。"""
            try:
                result = engine_library.search(query, limit=limit)
            except ValueError as exc:
                raise ToolError(str(exc)) from exc
            hits = result["evidence"]
            result.update(request_id="req-" + uuid4().hex[:16],
                          status="ok" if hits else "insufficient_evidence",
                          data={"matches": [{"field": "excerpt", "value": e["excerpt"],
                                             "evidence_ids": [e["evidence_id"]]} for e in hits]},
                          missing_fields=[] if hits else ["matching_passage"],
                          warnings=["仅供原文检索。metadata 命中依赖标题或章节，请回查原文。"])
            record("search_engine_documents", result)
            return result

    return mcp.http_app(path="/mcp", stateless_http=True, json_response=True,
                        middleware=[Middleware(BearerAuth, token=token)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--engine-library", action="store_true", help="启用本地轮机资料训练集检索")
    args = parser.parse_args()
    app = create_app(ROOT / "data/documents", dotenv_values(ROOT / ".env").get("MCP_TOKEN"),
                     ROOT / "logs/search.jsonl",
                     engine_library=EngineLibrary() if args.engine_library else None)
    uvicorn.run(app, host=args.host, port=8000, access_log=False)
