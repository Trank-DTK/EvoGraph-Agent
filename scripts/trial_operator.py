"""Trusted local test operator only. Never register this module as an agent tool."""
import argparse
from getpass import getuser
import json

from dotenv import dotenv_values

from evolution.service import Evolution
from graph_reasoning.query import FITMENT, GraphTools
from mcp_server.baseline import connect_test_db
from mcp_server.domains import ROOT
from mcp_server.graph import require
from mcp_server.trial import RAW, store_for


def operate(store, proposal_id, action, actor, reason=None):
    require(store.namespace.startswith("a3_proposer_"))
    service = Evolution(store, "fixture")
    saved = service.proposal(proposal_id)
    data = saved["data"]
    require(data["dataset"] == "fixture" and data["asset_ids"] == ["D4"]
            and data["snapshot_version"] == 2 and data["base_version"] == "v1")
    if action == "show":
        return saved
    if action == "check":
        graph = GraphTools(store, json.loads(RAW), allowed_relations=FITMENT)
        return dict(state=saved["state"], old=store.facts("fixture", source="P-07", kind="HAS_MODEL"),
                    new=graph.query_graph("七号柜", "B", facts={"environment": "dry"}))
    if action in ("approve", "reject"):
        require(reason and reason.strip())
        reviewer = Evolution(store, "fixture", role="reviewer", actor=actor)
        return reviewer.review(proposal_id, action, reason)
    require(action == "publish")
    review = saved["review"]
    require(review and review["decision"] == "approve" and review["reviewer"] != actor)
    publisher = Evolution(store, "fixture", role="publisher", actor=actor)
    return publisher.apply_ontology_update(proposal_id, data["base_version"], review["review_record_id"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["show", "check", "approve", "reject", "publish"])
    parser.add_argument("proposal_id")
    parser.add_argument("--reason")
    args = parser.parse_args()
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        output = operate(store_for(driver, "proposer"), args.proposal_id, args.action, getuser(), args.reason)
        print(json.dumps(output, ensure_ascii=False, indent=2))
