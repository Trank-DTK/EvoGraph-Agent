"""Read-only, fixed-scope experiment for fixture cases test-02 and test-05."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

from dotenv import dotenv_values

from evidence.semantic import semantic_from_env
from evolution.service import Evolution
from graph_reasoning.query import FITMENT, GraphTools
from graph_reasoning.retrieval import retrieve
from graph_reasoning.snapshot import digest, require
from mcp_server.baseline import connect_test_db
from mcp_server.domains import ROOT, load_scope, skill_config
from mcp_server.trial import store_for

STAGES = ("history", "path", "standard", "supplement", "report")
FIXED = dict(device="P-07", candidate="B", symptom="温升告警",
             standard=dict(standard_id="TEST-01", object_type="Switchboard",
                           item="candidate_review", version="T1"))


def source(driver):
    store = store_for(driver, "reader")
    raw = (ROOT / "docs/run/fixture.json").read_bytes()
    pack = load_scope(raw, "fixture")
    config = skill_config("fixture")
    require(set(FITMENT) <= set(config["relations"]), "unexpected skill scope")
    graph = GraphTools(store, pack, allowed_relations=FITMENT, semantic=semantic_from_env())
    head = store.facts("fixture")
    require(head and head["digest"] == graph.signature, "stale fixture")
    ontology = Evolution(store, "fixture").ontology()
    skill = (ROOT / "skills/maintenance-review/SKILL.md").read_text(encoding="utf8")
    stamp = dict(scope=digest(["fixture", "reader", store.namespace]), dataset="fixture",
                 snapshot=sha256(raw).hexdigest(), graph_version=head["version"],
                 graph_digest=digest(head), ontology_version=ontology["version"],
                 ontology_digest=digest(ontology), skill_version=digest([skill, config]))
    return graph, stamp


@contextmanager
def reader():
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        graph, stamp = source(driver)
        yield graph, stamp
        require(source(driver)[1] == stamp, "knowledge changed during retrieval")


class Steps:
    """Instrument the existing A2 router. Only independent, identical calls are reusable."""

    def __init__(self, graph, previous, reason, notify=None):
        self.notify = notify
        self.graph = graph
        self.dataset = graph.dataset
        self.tools = self
        self.previous = previous
        self.reason = reason
        self.trace = {}

    def call(self, name, method, inputs):
        old = self.previous.get(name)
        reuse = old and old["inputs"] == inputs and name != "supplement"
        if self.notify:
            self.notify(name, method.__name__, "reuse" if reuse else "start")
        result = old["result"] if reuse else method(**inputs)
        if self.notify:
            self.notify(name, method.__name__, result["status"])
        self.trace[name] = dict(tool=method.__name__, inputs=inputs, result=result,
                                upstream=["path", "standard"] if name == "supplement" else [],
                                action="reuse" if reuse else "run",
                                reason="输入和知识版本一致" if reuse else self.reason or
                                ("按缺失字段补检一次" if name == "supplement" else "核验条件已改变"))
        return result

    def search_faultcase(self, **kwargs):
        return self.call("history", self.graph.tools.search_faultcase, kwargs)

    def query_graph(self, **kwargs):
        # The fixture graph uses environment. Record completeness belongs to TEST-01 only.
        kwargs["facts"] = {"environment": kwargs["facts"]["environment"]}
        return self.call("path", self.graph.query_graph, kwargs)

    def check_standard(self, **kwargs):
        kwargs["facts"] = {k: kwargs["facts"][k] for k in ("scenario", "records_complete")}
        return self.call("standard", self.graph.tools.check_standard, kwargs)

    def search_documents(self, **kwargs):
        return self.call("supplement", self.graph.tools.search_documents, kwargs)

    @property
    def records(self):
        return self.graph.tools.records

    def device_code(self, term):
        return self.graph.tools.device_code(term)


def _dependencies(steps):
    """Derive the dependency index from the checksummed tool outputs, including partial paths."""
    graph = steps["path"]["result"]["data"]
    path = next((p for p in graph["paths"] if tuple(e["type"] for e in p) == FITMENT),
                graph["partial_path"])
    results = [steps[k]["result"] for k in ("history", "path", "standard")]
    if steps["supplement"]["action"] != "skip":
        results.append(steps["supplement"]["result"])
    return path, dict(
        relation_ids=[e["relation_id"] for e in path],
        evidence_ids=sorted({e["evidence_id"] for r in results for e in r["evidence"]}),
        path_evidence_ids=sorted({i for e in path for i in e["evidence_ids"]}),
        clauses=[c["card"] for c in steps["standard"]["result"]["data"]],
    )


def _consistent(parent):
    steps = parent.get("steps")
    if (not isinstance(steps, dict) or set(steps) != set(STAGES)
            or digest(steps) != parent.get("checksum")):
        return False
    try:
        for key in ("history", "path", "standard"):
            if not {"inputs", "result", "upstream", "tool"} <= steps[key].keys():
                return False
        path, expected = _dependencies(steps)
        return (path == parent.get("path") and digest(expected) == digest(parent.get("dependencies"))
                and parent["status"] == parent["assessment"]["status"]
                and parent["missing_fields"] == parent["assessment"]["missing_fields"])
    except (AttributeError, KeyError, TypeError):
        return False


def run(graph, stamp, task_id, assumptions, parent=None, full=False, notify=None):
    reason = "全量复算" if full else "首次核验"
    old = {}
    if parent and not full:
        if parent.get("task_id") != task_id or parent.get("knowledge") != stamp:
            reason = "任务、授权范围或知识版本变化"
        elif not _consistent(parent):
            reason = "方案字段缺失或与核验结果不一致"
        else:
            old, reason = parent["steps"], ""
    workflow = Steps(graph, old, reason, notify)
    inputs = dict(FIXED, facts=dict(assumptions, scenario="fixture"))
    answer = retrieve(workflow, **inputs)
    steps = workflow.trace
    if "supplement" not in steps:
        steps["supplement"] = dict(tool="search_documents", inputs={}, action="skip",
                                   upstream=["path", "standard"], reason="没有可补检的缺失字段")
    path, dependencies = _dependencies(steps)
    steps["report"] = dict(tool="retrieve", inputs={k: digest(v.get("result")) for k, v in steps.items()},
                           upstream=list(steps), action="run", reason="汇总本次核验结果并生成独立快照")
    counts = {a: sum(v["action"] == a for v in steps.values()) for a in ("reuse", "run", "skip")}
    return dict(task_id=task_id, plan_id=uuid4().hex, decision_id=uuid4().hex,
                parent_id=parent["plan_id"] if parent else None,
                created_at=datetime.now(timezone.utc).isoformat(), knowledge=stamp,
                assumptions=assumptions, inputs=inputs, steps=steps, counts=counts,
                checksum=digest(steps), assessment=answer, dependencies=dependencies,
                path=path, status=answer["status"], missing_fields=answer["missing_fields"])


def verify(graph, stamp, plan):
    fresh = run(graph, stamp, plan["task_id"], plan["assumptions"], plan, full=True)
    same = stamp == plan.get("knowledge")
    # Include the fields rendered by the comparison cards, not just the nested tool reply.
    fields = ("status", "missing_fields", "path", "inputs", "assessment", "dependencies")
    matched = (same and _consistent(plan)
               and all(key in plan and plan[key] == fresh[key] for key in fields))
    return dict(same_version=same, matched=matched,
                counts=fresh["counts"], result=fresh)
