"""Account-bound knowledge approvals in the configured Neo4j proposal namespace."""
from contextlib import contextmanager
from typing import Annotated, Literal

from dotenv import dotenv_values
from fastapi import HTTPException, Path, Request, Response
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from evolution.service import Evolution
from mcp_server.baseline import connect_test_db
from mcp_server.domains import ROOT
from mcp_server.trial import store_for


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    title: str = Field(min_length=1, max_length=100)
    assets: list[Annotated[str, StringConstraints(min_length=1, max_length=160)]] = Field(
        min_length=1, max_length=100)
    version: str = Field(pattern=r"^v[0-9]{1,12}$")
    snapshot: int = Field(gt=0)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=1, max_length=500)


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_id: str = Field(pattern="^[0-9a-f]{64}$")


ProposalId = Annotated[str, Path(pattern="^[0-9a-f]{64}$")]


@contextmanager
def proposal_store():
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        yield store_for(driver, "proposer")


@contextmanager
def access(accounts, user, role="proposer"):
    if role != "proposer" and accounts.approval_role(user) != role:
        raise HTTPException(403, "当前账号没有此操作权限，请联系本机管理员。")
    try:
        with proposal_store() as store:
            yield Evolution(store, "fixture", role=role, actor=user.name)
    except FileNotFoundError:
        raise HTTPException(503, "提案库尚未初始化。请先按本地部署文档初始化 Neo4j 提案库。") from None
    except PermissionError:
        raise HTTPException(403, "审核与发布必须由不同账号完成，请核对审核记录。") from None
    except (Neo4jError, DriverError, OSError):
        raise HTTPException(503, "无法读取提案库，请检查本机 Neo4j 服务及连接配置。") from None
    except (ValueError, KeyError, TypeError) as exc:
        if str(exc) == "Proposal not found in this dataset":
            raise HTTPException(404, "当前提案库中未找到这条提案。") from None
        if str(exc).startswith(("Stale ", "Review is immutable")):
            raise HTTPException(409, "提案状态或资料版本已变化，请刷新后重新核对。") from None
        if str(exc).startswith("Configure B1_TEST_PASSWORD"):
            raise HTTPException(503, "请在本机配置提案库连接凭据 B1_TEST_PASSWORD。") from None
        raise HTTPException(503, "提案库数据校验失败，请核对提案库配置、快照和审核记录。") from None


def dashboard(service):
    store = service.store
    snapshot = store.inspect(service.dataset)
    version, history = service.proposals()
    choices = {}
    active = set()
    for row in snapshot["relations"]:
        if row["status"] != "candidate" and version != "v0":
            continue
        active.add(row["relation_id"])
        for asset in sorted({e["asset_id"] for e in row["evidence"]}):
            choices.setdefault(asset, []).append(dict(source=row["source"]["name"],
                                                     target=row["target"]["name"], kind=row["type"],
                                                     conditions=row["conditions"]))
    items = []
    for entry in history:
        data = entry["data"]
        # A fact-only publication can consume a claim without advancing the ontology.
        stale = entry["state"] in ("pending", "approved") and (
            data["base_version"] != version or data["snapshot_version"] != snapshot["version"]
            or any(f["status"] == "candidate" and f["relation_id"] not in active for f in data["facts"]))
        items.append(dict(id=data["proposal_id"], title=entry["title"], creator=entry["creator"],
                          created=entry["created"], state=entry["state"], stale=stale,
                          version=data["base_version"], snapshot=data["snapshot_version"],
                          assets=data["asset_ids"], facts=data["facts"], changes=data["changes"],
                          evidence=entry["evidence"], review=entry["review"], receipt=entry["receipt"]))
    return dict(version=version, snapshot=snapshot["version"], choices=choices, items=items)


def mount(app, accounts):
    @app.get("/api/proposals")
    def proposals(request: Request, response: Response):
        user = request.state.actor
        response.headers["Cache-Control"] = "no-store"
        with access(accounts, user) as service:
            return dict(dashboard(service), username=user.name, role=accounts.approval_role(user))

    @app.post("/api/proposals")
    def create(body: Submission, request: Request):
        with access(accounts, request.state.actor) as service:
            result = service.submit(body.assets, body.version, snapshot_version=body.snapshot, title=body.title)
            pid = result["data"]["proposal_id"]
            if not pid:
                raise HTTPException(409, "所选资料没有可提交的变更，或缺少必要证据。请刷新并核对资料。")
            return dict(id=pid, state=result["data"]["state"])

    @app.post("/api/proposals/{pid}/review")
    def decide(pid: ProposalId, body: Decision, request: Request):
        with access(accounts, request.state.actor, "reviewer") as service:
            return service.review(pid, body.decision, body.reason)

    @app.post("/api/proposals/{pid}/publish")
    def publish(pid: ProposalId, body: Publication, request: Request):
        with access(accounts, request.state.actor, "publisher") as service:
            entry = service.proposal(pid)
            if not entry["review"] or entry["review"]["review_record_id"] != body.review_id:
                raise HTTPException(409, "审核记录不匹配，请刷新并重新核对。")
            result = service.apply_ontology_update(pid, entry["data"]["base_version"], body.review_id)
            if result["status"] != "applied":
                raise HTTPException(409, "该提案未获批准或依据已变化，无法发布。")
            return result["data"]
