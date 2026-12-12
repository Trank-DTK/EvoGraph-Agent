"""B3 reproducible Neo4j acceptance run. Only built-in test records are approved."""
import json
import os
from pathlib import Path
from uuid import uuid4

from evidence.bundle import load
from evolution.service import Evolution
from .query import FITMENT, GraphTools
from .retrieval import retrieve
from .snapshot import require
from .store import GraphStore


RUN = Path(__file__).resolve().parents[1] / "docs" / "run"


def _publish(store, dataset, assets, base):
    tools = Evolution(store, dataset)
    draft = tools.propose_ontology_update(assets, base)
    pid = draft["data"]["proposal_id"]
    reviewer = Evolution(store, dataset, role="reviewer", actor="b3-test-review")
    decision = reviewer.review(pid, "approve", "Isolated B3 replay only")
    publisher = Evolution(store, dataset, role="publisher", actor="b3-test-publisher")
    reply = publisher.apply_ontology_update(pid, base, decision["review_record_id"])
    require(reply["status"] == "applied", "Fixture publication failed")


def run(driver, database="neo4j"):
    store = GraphStore(driver, database, "b3demo_" + uuid4().hex)
    Evolution(store, "fixture").init_schema()
    samples = ["D1", "D2", "D2-08", "D3"]
    public = load(RUN / "public.json")
    store.ingest(public)
    _publish(store, "public", ["N1", "N2", "N3"], "v0")
    pub = GraphTools(store, public, allowed_relations=["HAS_HISTORY", "HAS_UNIT"])
    public_input = {"start": "Columbia", "target": "10", "relations": ["HAS_UNIT"], "max_hops": 1}
    public_answer = pub.query_graph(**public_input)
    require(public_answer["status"] == "ok" and public_answer["evidence"][0]["asset_id"] == "N2",
            "Missing public citation")
    before = load(RUN / "before.json")
    store.ingest(before)
    _publish(store, "fixture", samples, "v0")
    tools = GraphTools(store, before, allowed_relations=FITMENT)
    cases = []
    test_input = dict(start="七号柜", target="B", relations=list(FITMENT),
                      max_hops=3, facts={"environment": "dry"})
    for index in range(1, 7):
        if index == 2:
            bundle = load(RUN / "fixture.json")
            store.ingest(bundle, 1)
            _publish(store, "fixture", samples, "v1")
            tools = GraphTools(store, bundle, allowed_relations=FITMENT)
            blocked = tools.query_graph(**test_input)
            require(blocked["status"] == "pending" and not blocked["data"]["paths"],
                    "Unpublished D4 was visible")
            _publish(store, "fixture", ["D4"], "v1")
        case = load(RUN / "cases" / f"test-{index:02d}.json")
        reply = retrieve(tools, **case["inputs"])
        graph = reply["data"]["graph"]
        best = graph["paths"][0] if graph["paths"] else graph["partial_path"]
        require(reply["status"] == case["expected"]
                and reply["missing_fields"] == case["expected_missing"]
                and len(best) == case["expected_hops"], "Unexpected result for " + case["case"])
        cases.append(dict(case=case["case"], inputs=case["inputs"], status=reply["status"],
                          missing_fields=reply["missing_fields"], hops=len(best),
                          excluded=graph["excluded"], calls=reply["data"]["calls"]))
    answer = tools.query_graph(**test_input)
    require([e["type"] for e in answer["data"]["paths"][0]] == list(FITMENT),
            "Unexpected relation sequence")
    return dict(server=driver.get_server_info().agent, namespace=store.namespace, simulated_reviews=True,
                public=dict(inputs=public_input, output=public_answer),
                fixture=dict(inputs=test_input, before_approval=blocked["status"], output=answer),
                reviews=cases)


if __name__ == "__main__":
    from neo4j import GraphDatabase

    if not os.getenv("B1_TEST_URI"):
        raise SystemExit("Set B1_TEST_URI to a dedicated test instance")
    password = os.getenv("B1_TEST_PASSWORD")
    auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
    with GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth) as driver:
        print(json.dumps(run(driver, os.getenv("B1_TEST_DATABASE", "neo4j")),
                         ensure_ascii=False, indent=2))
