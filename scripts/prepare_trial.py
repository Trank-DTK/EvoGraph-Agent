"""Create fresh fictional namespaces. Never review any existing or user-generated proposal."""
from contextlib import ExitStack
import argparse
import json
import secrets
from uuid import uuid4

from dotenv import dotenv_values
from starlette.testclient import TestClient

from evolution.service import Evolution
from graph_reasoning.query import FITMENT, GraphTools
from graph_reasoning.store import GraphStore
from mcp_server.baseline import connect_test_db
from mcp_server.domains import ROOT
from mcp_server.graph import create_graph_apps, require
from mcp_server.trial import EvolutionAdapter, RAW, STATE, store_for


def prepare_trial(driver, role, database="neo4j"):
    with ExitStack() as stack:
        return _prepare(driver, role, database, stack)


def _prepare(driver, role, database, stack):
    require(role in ("reader", "proposer"))
    store = GraphStore(driver, database, "a3_" + role + "_" + uuid4().hex)
    draft = Evolution(store, "fixture")
    reviewer = Evolution(store, "fixture", role="reviewer", actor="offline-simulation")
    draft.init_schema()
    cfg = json.loads((ROOT / "skills/knowledge-evolution/config.json").read_text(encoding="utf8"))
    initial = cfg["initial_asset_ids"]
    require(initial == ["D1", "D2", "D2-08", "D3"] and cfg["update_asset_ids"] == ["D4"])
    require(cfg["dataset"] == "fixture" and cfg["human_review_required"] is True)
    bundle = json.loads(RAW)
    store.ingest(json.loads((ROOT / "docs/run/before.json").read_bytes()))
    pid = draft.propose_ontology_update(initial, "v0")["data"]["proposal_id"]
    decision = reviewer.review(pid, "approve", "Simulated baseline in newly created fixture")
    publisher = Evolution(store, "fixture", role="publisher", actor="offline-test-publisher")
    first = publisher.apply_ontology_update(pid, "v0", decision["review_record_id"])
    require(first["data"]["ontology_version"] == "v1")
    store.ingest(bundle, expected_version=1)
    # Only the local in-process test client can reach the publisher. No TCP listener.
    adapter = EvolutionAdapter(store, RAW, "fixture")
    keys = {r: secrets.token_hex(32) for r in ("proposer", "publisher")}
    apps = create_graph_apps(RAW, "fixture", adapter, {r: ("simulation-" + r, k) for r, k in keys.items()},
                             ROOT / "logs/offline-trial.jsonl")

    clients = {r: stack.enter_context(TestClient(app)) for r, app in apps.items()}

    def call(r, name, **params):
        response = clients[r].post("/mcp", headers={"Authorization": "Bearer " + keys[r],
                "Accept": "application/json, text/event-stream"}, json={
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": name, "arguments": params}})
        reply = response.json()["result"]
        require(not reply["isError"])
        return reply["structuredContent"]

    def simulate(assets, expected, version):
        proposal = call("proposer", "propose_ontology_update", asset_ids=assets, base_version="v1")
        require(proposal["status"] == expected)
        args = dict(proposal_id=proposal["data"]["proposal_id"], base_version="v1")
        pending = call("publisher", "apply_ontology_update", review_record_id="not-approved", **args)
        require(pending["status"] == "pending" and not pending["data"]["affected_ids"])
        review = reviewer.review(args["proposal_id"], "approve", "Synthetic isolated fixture only")
        args["review_record_id"] = review["review_record_id"]
        out = call("publisher", "apply_ontology_update", **args)
        require(out["status"] == "applied" and out["data"]["ontology_version"] == version)
        replay = call("publisher", "apply_ontology_update", **args)
        require(replay["status"] == "applied" and replay["data"]["replayed"])
        return out["data"]["affected_ids"]

    require(len(simulate(initial, "instance_only", "v1")) == 7)
    graph = GraphTools(store, bundle, allowed_relations=FITMENT)
    query = dict(start="七号柜", target="B", facts={"environment": "dry"})
    require(graph.query_graph(**query)["status"] == "pending")
    if role == "reader":
        require(len(simulate(["D4"], "proposed", "v2")) == 1)
        result = graph.query_graph(**query)
        require(result["status"] == "ok" and len(result["data"]["paths"][0]) == 3)
        require(store.facts("fixture", source="P-07", kind="HAS_MODEL")["relations"][0]["target"]["name"] == "M")
    return store


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true", required=True)
    parser.parse_args()
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        if not STATE.exists():
            state = {role: prepare_trial(driver, role).namespace for role in ("proposer", "reader")}
            STATE.parent.mkdir(parents=True, exist_ok=True)
            with STATE.open("x", encoding="utf8") as f:
                json.dump(state, f)
        for r in ("proposer", "reader"):
            s = store_for(driver, r)
            print(r, Evolution(s, "fixture").ontology()["version"], len(s.facts("fixture")["relations"]))
