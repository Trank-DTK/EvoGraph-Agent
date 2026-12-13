"""Issue 19. Synthetic approvals only, in a newly created fixture namespace."""
import json
import os
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from evidence.bundle import load
from graph_reasoning.query import FITMENT, GraphTools
from graph_reasoning.snapshot import require
from graph_reasoning.store import GraphStore
from .service import Evolution


RUN = Path(__file__).resolve().parents[1] / "docs" / "run"
INITIAL = ["D1", "D2", "D2-08", "D3"]


def _counterexample(context):
    option = deepcopy(context["claim"])
    del option["conditions"]["revision"]
    return [dict(option, form="edge")]


def _simulated_judge(context):
    """Deterministic callback to exercise the protocol, not independent model evidence."""
    expected, option = context["claim"], context["option"]
    answers = {}
    for field in context["items"]:
        a, b = (x[field] if field in x else x["conditions"][field] for x in (expected, option))
        answers[field] = dict(valid=a == b, reason=f"模拟核验 {field}：候选 {b}，来源 {a}")
    return answers


def run(driver, database="neo4j"):
    store = GraphStore(driver, database, "comparison_" + uuid4().hex)
    proposer = Evolution(store, "fixture")
    reviewer = Evolution(store, "fixture", role="reviewer", actor="sim-review")
    publisher = Evolution(store, "fixture", role="publisher", actor="sim-release")
    proposer.init_schema()
    before, pack = load(RUN / "before.json"), load(RUN / "fixture.json")
    case = load(RUN / "cases/test-02.json")["inputs"]
    params = dict(bundle=pack, standard=case["standard"], facts=case["facts"])
    graph = GraphTools(store, pack, allowed_relations=FITMENT)

    def baseline(version):
        data = proposer.propose_ontology_update(INITIAL, version)["data"]
        pid = data["proposal_id"]
        review = reviewer.review(pid, "approve", "Fixture baseline in new test namespace")
        out = publisher.apply_ontology_update(pid, version, review["review_record_id"])
        require(out["status"] == "applied", "Baseline failed")

    def lookup():
        model, = store.facts("fixture", source="P-07", kind="HAS_MODEL")["relations"]
        results = dict(model=model["target"]["name"])
        for env in ("dry", "wet", None):
            answer = graph.query_graph("P-07", "B", facts={"environment": env} if env else {})
            results[env or "missing"] = answer["status"]
        return results

    def publish(reply, version):
        data = reply["data"]
        pid = data["proposal_id"]
        require(data["state"] == "pending", "Expected a fresh proposal")
        pending = publisher.apply_ontology_update(pid, version, "unapproved")
        require(pending["status"] == "pending", "Unapproved publication")
        prior = lookup()
        require(prior == dict(model="M", dry="pending", wet="pending", missing="pending"), "Premature D4")
        review = reviewer.review(pid, "approve", "模拟核对 D4 第 2 行 A → B，限定 M、R2、dry，TEST-01 T1")
        args = (pid, version, review["review_record_id"])
        require(lookup() == prior, "Approval alone changed the graph")
        applied = publisher.apply_ontology_update(*args)
        require(applied["status"] == "applied", "Expected publication")
        event = proposer.publication_event(pid)
        replay = publisher.apply_ontology_update(*args)
        require(replay["data"]["replayed"] and proposer.publication_event(pid) == event, "Replay mismatch")
        after = lookup()
        require(after == dict(model="M", dry="ok", wet="conflict", missing="pending"), "Unexpected lookup")
        return dict(snapshot=data["snapshot_version"], classification=data["classification"],
                    ontology=applied["data"]["ontology_version"], changes=data["changes"],
                    review=dict(decision=review["decision"], reason=review["reason"],
                                separated=review["reviewer"] != applied["data"]["publisher"]),
                    before=prior, after=after, event=event, replay_same_event=True)

    store.ingest(before)
    baseline("v0")
    store.ingest(pack, 1)
    baseline("v1")
    reply = proposer.propose_compared_update(["D4"], "v1", **params, generate=_counterexample,
                                             judge=_simulated_judge)
    report = reply["data"]["comparison"]
    require(report["selected"] == "edge", "No selected edge")
    del report["inputs"]["draft_id"]  # Never export the internal draft identifier.
    published = publish(reply, "v1")
    # Reintroduce D4 into a fresh snapshot once the same structure is already available.
    store.ingest(before, 2)
    store.ingest(pack, 3)
    baseline("v2")
    compatible = proposer.propose_compared_update(["D4"], "v2", **params)
    require(compatible["status"] == "instance_only", "Unnecessary expansion")
    instance = publish(compatible, "v2")
    return dict(dataset="fixture", simulated_reviews=True, model_calls=0, semantic_source="simulated_callback",
                server=driver.get_server_info().agent, candidates=len(report["candidates"]),
                eligible=sum(not c["rejected"] for c in report["candidates"]),
                comparison=report, published=published, instance_only=instance)


if __name__ == "__main__":
    from neo4j import GraphDatabase

    if not os.getenv("B1_TEST_URI"):
        raise SystemExit("Set B1_TEST_URI to an isolated test instance")
    password = os.getenv("B1_TEST_PASSWORD")
    auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
    with GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth) as driver:
        print(json.dumps(run(driver, os.getenv("B1_TEST_DATABASE", "neo4j")), ensure_ascii=False, indent=2))
