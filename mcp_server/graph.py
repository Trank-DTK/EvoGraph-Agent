"""A2 adapter for a trusted B-group backend. No graph is mounted by default."""
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from typing import Annotated, Protocol
from uuid import uuid4

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware as ToolMiddleware
from pydantic import Field, StrictInt, StringConstraints
from starlette.middleware import Middleware

from evidence.bundle import active, checked
from .domains import RELATIONS, load_scope
from .server import BearerAuth

Id = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
HopCount = Annotated[StrictInt, Field(ge=1, le=3)]
AssetList = Annotated[list[Id], Field(min_length=1, max_length=50)]
TOOLS = {"reader": "query_graph", "proposer": "propose_ontology_update",
         "publisher": "apply_ontology_update"}
STATES = {
    "reader": {"ok", "pending", "conflict", "not_found"},
    "proposer": {"proposed", "instance_only", "no_change", "pending"},
    "publisher": {"applied", "rejected", "stale", "pending"},
}


@dataclass(frozen=True)
class Context:
    principal: str
    role: str
    dataset: str
    snapshot: str
    request_id: str


class Backend(Protocol):
    async def query_graph(self, context: Context, **params) -> dict: ...
    async def propose_ontology_update(self, context: Context, **params) -> dict: ...
    async def apply_ontology_update(self, context: Context, **params) -> dict: ...


_current: ContextVar[Context] = ContextVar("graph_request")


class Trace(ToolMiddleware):
    def __init__(self, role, principal, dataset, snapshot, log):
        self.binding = (principal, role, dataset, snapshot)
        self.log = log

    def append(self, context, status, result=None):
        event = dict(time=datetime.now(timezone.utc).isoformat(), request_id=context.request_id,
                     tool=TOOLS[context.role], role=context.role, dataset=context.dataset,
                     snapshot=context.snapshot, status=status)
        if result:
            event["evidence_ids"] = sorted(e["evidence_id"] for e in result["evidence"])
            data = result["data"]
            event["paths"] = [[dict(type=edge["type"], relation_id=edge["relation_id"],
                                    evidence_ids=edge["evidence_ids"]) for edge in path]
                              for path in data.get("paths", [])]
            event["ontology_version"] = data.get("ontology_version")
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event) + "\n")

    async def on_call_tool(self, context, call_next):
        ctx = Context(*self.binding, request_id="req-" + uuid4().hex[:16])
        reset = _current.set(ctx)
        result = None
        status = "error"
        try:
            if context.message.name != TOOLS[ctx.role]:
                status = "denied"
                raise PermissionError
            # Record the attempt before entering a potentially mutating backend.
            self.append(ctx, "started")
            response = await call_next(context)
            result = response.structured_content
            status = result["status"]
            response.meta = {"request_id": ctx.request_id}
            return response
        except Exception:
            raise ToolError(f"图谱请求未通过，请凭编号核对记录 ({ctx.request_id})") from None
        finally:
            _current.reset(reset)
            self.append(ctx, status, result)


def require(ok):
    if not ok:
        raise ValueError("Graph contract mismatch")


def validate(ctx, result, params, index):
    require(set(result) == {"data", "evidence", "warnings", "missing_fields", "status"})
    status, data = result["status"], result["data"]
    require(status in STATES[ctx.role] and isinstance(data, dict))
    require(all(isinstance(result[k], list) for k in ("evidence", "warnings", "missing_fields")))
    ids = set()
    for row in result["evidence"]:
        eid = row["evidence_id"]
        require(eid not in ids and index.get(eid) == row and checked(row))
        ids.add(eid)
    if ctx.role == "reader":
        paths = data["paths"]
        require(isinstance(paths, list) and isinstance(data["excluded"], list))
        if status == "ok" or data["ontology_version"] is not None:
            require(isinstance(data["ontology_version"], str) and data["ontology_version"].strip())
        require(bool(paths) == (status == "ok"))
        for path in paths:
            require(isinstance(path, list) and 1 <= len(path) <= params["max_hops"])
            prev = None
            for edge in path:
                require(edge["type"] in params["relations"] and edge["relation_id"])
                require(edge["source"] and edge["target"] and (prev is None or edge["source"] == prev))
                require(edge["status"] == "published")
                require(edge["ontology_version"] == data["ontology_version"])
                require(isinstance(edge["conditions"], dict) and isinstance(edge["matched"], dict))
                require(isinstance(edge["evidence_ids"], list) and edge["evidence_ids"]
                        and set(edge["evidence_ids"]) <= ids)
                prev = edge["target"]
    elif ctx.role == "proposer":
        require(data["base_version"] == params["base_version"])
        require(bool(data["proposal_id"]) == (status in {"proposed", "instance_only"}))
        require(isinstance(data["changes"], list) and "classification" in data)
        require(isinstance(data["evidence_ids"], list) and set(data["evidence_ids"]) <= ids)
        if status == "instance_only":
            require(data["evidence_ids"] and not data["changes"])
        if status == "proposed":
            require(data["evidence_ids"] and data["changes"])
    else:
        require(data["proposal_id"] == params["proposal_id"])
        require(isinstance(data["replayed"], bool) and isinstance(data["affected_ids"], list))
        if status == "applied":
            require(isinstance(data["ontology_version"], str) and data["ontology_version"].strip())
    return result


def create_graph_apps(raw: bytes, domain: str, backend: Backend, bindings: dict, audit: Path):
    """Build separate ASGI apps. bindings maps selected roles to (service identity, token)."""
    bundle = load_scope(raw, domain)
    index = {e["evidence_id"]: e for e in active(bundle)}
    allowed = frozenset(RELATIONS[domain])
    require(bindings and set(bindings) <= TOOLS.keys())
    identities, tokens = zip(*bindings.values())
    require(all(isinstance(x, str) and x.strip() for x in identities))
    require(len(set(identities)) == len(bindings) and len(set(tokens)) == len(bindings))
    require(all(isinstance(k, str) and k.isascii() and len(k) >= 32 and not any(
        char.isspace() for char in k) for k in tokens))
    audit.parent.mkdir(exist_ok=True, parents=True)

    async def dispatch(**params):
        ctx = _current.get()
        try:
            if ctx.role == "reader":
                rels = params["relations"]
                require(rels and set(rels) <= allowed)
            elif ctx.role == "proposer":
                assets = params["asset_ids"]
                require(len(assets) == len(set(assets)) and set(assets) <= bundle["active_versions"].keys())
            result = await getattr(backend, TOOLS[ctx.role])(ctx, **params)
            return validate(ctx, result, params, index)
        except Exception:
            raise ToolError("Graph request failed") from None

    async def query_graph(start: Id, target: Id | None = None, relations: list[Id] | None = None,
                          max_hops: HopCount = 3, facts: dict[str, bool | str | int | float] | None = None) -> dict:
        """查询已发布的有向路径。调用方提供的条件仍需后端核实。"""
        return await dispatch(start=start, target=target, max_hops=max_hops, facts=facts or {},
                              relations=sorted(allowed) if relations is None else relations)

    async def propose_ontology_update(asset_ids: AssetList, base_version: Id) -> dict:
        """基于活动资料生成待审提案。不得发布。"""
        return await dispatch(asset_ids=asset_ids, base_version=base_version)

    async def apply_ontology_update(proposal_id: Id, base_version: Id, review_record_id: Id) -> dict:
        """由受控发布端引用已有审核记录。后端须在事务内核验权限和版本。"""
        return await dispatch(proposal_id=proposal_id, base_version=base_version,
                              review_record_id=review_record_id)

    handlers = {"reader": query_graph, "proposer": propose_ontology_update,
                "publisher": apply_ontology_update}
    apps = {}
    for role, (principal, token) in bindings.items():
        middleware = Trace(role, principal, domain, sha256(raw).hexdigest(), audit)
        server = FastMCP(f"graph-{domain}-{role}", middleware=[middleware], mask_error_details=True)
        server.tool(handlers[role], annotations={"readOnlyHint": role == "reader",
                                                 "destructiveHint": role == "publisher"})
        apps[role] = server.http_app(path="/mcp", stateless_http=True, json_response=True,
                                     middleware=[Middleware(BearerAuth, token=token)])
    return apps
