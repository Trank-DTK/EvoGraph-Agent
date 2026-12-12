"""Replay B2 on fictional fixtures in a fresh test namespace. Never approves user proposals."""
import json
import os
from pathlib import Path
from uuid import uuid4

from evidence.bundle import load
from graph_reasoning.snapshot import require
from graph_reasoning.store import GraphStore
from .service import Evolution


def run(driver, database="neo4j"):
    folder = Path(__file__).resolve().parents[1] / "docs" / "run"
    store = GraphStore(driver, database, "demo_" + uuid4().hex)
    tools = Evolution(store, "fixture")
    review = Evolution(store, "fixture", role="reviewer", actor="fixture-review-simulation")
    release = Evolution(store, "fixture", role="publisher", actor="fixture-publish-simulation")
    tools.init_schema()
    steps = []
    samples = ["D1", "D2", "D2-08", "D3"]

    def publish(assets, base, reason):
        reply = tools.propose_ontology_update(assets, base)
        data = reply["data"]
        pid = data["proposal_id"]
        require(pid is not None, "Expected a test proposal")
        decision = review.review(pid, "approve", reason)
        args = (pid, base, decision["review_record_id"])
        receipt = release.apply_ontology_update(*args)
        repeat = release.apply_ontology_update(*args)
        require(receipt["status"] == "applied" and repeat["data"]["replayed"], "Replay failed")
        saved = tools.proposal(pid)
        steps.append(dict(classification=data["classification"], snapshot=data["snapshot_version"],
                          assets=assets, changes=data["changes"], review=saved["review"],
                          receipt=saved["receipt"], replayed=repeat["data"]["replayed"]))

    def lookup(version=None):
        def matches(source, kind):
            rows = store.facts("fixture", version=version, source=source, kind=kind)["relations"]
            return [dict(source=r["source"]["name"], target=r["target"]["name"],
                         relation_id=r["relation_id"], conditions=r["conditions"],
                         evidence_ids=r["evidence_ids"]) for r in rows]
        return {"P-07 HAS_MODEL": matches("P-07", "HAS_MODEL"),
                "A CONDITIONAL_ALTERNATIVE": matches("A", "CONDITIONAL_ALTERNATIVE")}

    store.ingest(load(folder / "before.json"))
    publish(samples, "v0", "模拟复核初始样例及方向，确认四种关系")
    initial = lookup()
    delta = store.ingest(load(folder / "fixture.json"), 1)["delta"]
    publish(samples, "v1", "模拟复核新快照中的原有七条事实")
    pending = lookup()
    publish(["D4"], "v1", "模拟复核 D4 第 2 行的方向、型号、修订版和环境")
    current, history = lookup(), lookup(1)
    require(initial == pending == history, "Old queries changed")
    require(initial["P-07 HAS_MODEL"] == current["P-07 HAS_MODEL"] and initial["P-07 HAS_MODEL"],
            "Original fact missing")
    require(not initial["A CONDITIONAL_ALTERNATIVE"] and
            [r["relation_id"] for r in current["A CONDITIONAL_ALTERNATIVE"]] == delta["added"],
            "Updated relation did not match D4")
    edge, = store.facts("fixture", kind="CONDITIONAL_ALTERNATIVE")["relations"]
    return dict(dataset="fixture", simulated_reviews=True, namespace=store.namespace,
                server=driver.get_server_info().agent, steps=steps,
                schemas={v: tools.ontology(v)["schema"] for v in ("v1", "v2")},
                before=initial, before_d4_approval=pending, after=current,
                historical_snapshot_1=history, new_evidence=edge["evidence"])


if __name__ == "__main__":
    from neo4j import GraphDatabase

    password = os.getenv("B1_TEST_PASSWORD")
    auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
    if not os.getenv("B1_TEST_URI"):
        raise SystemExit("Set B1_TEST_URI to an isolated test instance")
    with GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth) as driver:
        print(json.dumps(run(driver, os.getenv("B1_TEST_DATABASE", "neo4j")),
                         ensure_ascii=False, indent=2))
