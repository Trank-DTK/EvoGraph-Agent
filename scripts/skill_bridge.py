"""#21 fixture handoff. The archive, live reader and fresh pending proposal are separate runs."""
import argparse
from inspect import signature
import json
from pathlib import Path

from evidence.bundle import load
from evidence.coordination import ALT, execute, export_revision, feedback, suggest
from evidence.crosscheck import RUN
from evidence.release import validate_binding
from evidence.sandbox import Session
from evidence.task import simulated
from evidence.tools import EvidenceTools
from evidence.workbench import fixture
from graph_reasoning.query import FITMENT, GraphTools
from graph_reasoning.snapshot import digest, require
from mcp_server.domains import ROOT, skill_config

ARCHIVE = RUN / "b-minimal-evolution.json"


def plan_event(event, pack, schema, previous):
    """Only the B team's pinned simulation can supply a D4 update in this demo."""
    require(event["dataset"] == "fixture" and event["event_id"] == digest(
        {k: v for k, v in event.items() if k != "event_id"}), "invalid event")
    if event["kind"] == "fact":
        require(event["before"] == event["after"], "contradictory fact versions")
        return dict(state="no_schema_change", steps=[])
    if event["kind"] != "ontology":
        return dict(state="manual_scope", steps=[])
    refs = event.get("refs")
    kinds = refs.get("type") if isinstance(refs, dict) else None
    if (not isinstance(kinds, list) or not kinds
            or not all(isinstance(kind, str) and kind.strip() for kind in kinds)):
        return dict(state="manual_scope", steps=[])
    if ALT in kinds:
        archive = load(ARCHIVE)
        row = archive["published"]
        require(archive["simulated_reviews"] is True and event == row["event"]
                and row["review"]["decision"] == "approve" and row["review"]["separated"] is True
                and row["snapshot"] == 2 and row["ontology"] == event["after"] == "v2"
                and event["before"] == "v1" and event["refs"]["type"] == [ALT]
                and event["scope"] == dict(model="M", revision="R2", environment="dry", candidate="B"),
                "unexpected publication or conditions")
    return suggest(event, pack, schema, previous)


def inspect_reader(graph, config, inputs):
    """Execute the fixed Skill calls against local implementations, never a Nexent draft."""
    scope = skill_config("fixture")
    require(config in (scope, dict(scope, relations=list(FITMENT[:2]))), "unsupported skill")
    tools = graph.tools
    history = tools.search_faultcase(device=inputs["device"], symptom=inputs["symptom"])
    result = graph.query_graph(inputs["device"], inputs["candidate"], facts=inputs["facts"],
                               relations=config["relations"], max_hops=config["max_hops"])
    data = result["data"]
    require(data["dataset"] == "fixture" and data["snapshot_version"] == 2
            and data["ontology_version"] == "v2", "wrong reader scope")
    path = data["paths"][0] if data["paths"] else data["partial_path"]
    checks = []
    for edge in path:
        ids = edge["evidence_ids"]
        assets = sorted({graph.evidence[i]["asset_id"] for i in ids})
        found = tools.search_documents(asset_ids=assets, limit=100)
        require(ids and set(ids) <= {e["evidence_id"] for e in found["evidence"]}, "source mismatch")
        checks.append(dict(tool="search_documents", asset_ids=assets, evidence_ids=ids))
    standard = tools.check_standard(**inputs["standard"], facts=inputs["facts"])
    require(history["status"] == "ok" and standard["status"] == "applicable"
            and standard["evidence"], "history or standard mismatch")
    return dict(graph_status=result["status"], history=history["status"], source_checks=checks,
                standard=standard["status"], missing_fields=result["missing_fields"])


def submit_gap(proposer, response, pack, base, inputs):
    """Only the isolated knowledge-evolution side may create a pending #19 request."""
    if response["state"] in ("retrieve", "retry", "clarify", "no_structural_gap"):
        return dict(state=response["state"], submitted=False)
    require(response["state"] == "pending" and response["destination"] == "knowledge-evolution"
            and response["reason"] == "unexpressed_claim", "not a structural request")
    plan = response["draft"]
    validate_binding(plan, pack, base, "v1", inputs)
    original = Session(pack, "v1").decide(**inputs)
    require(response == feedback(pack, base, skill_config("fixture"), original),
            "request not bound to execution")
    saved = proposer.propose_compared_update(["D4"], "v1", bundle=pack, standard=inputs["standard"],
                                             facts=inputs["facts"])["data"]
    require(saved.get("proposal_id") and saved["state"] == "pending"
            and saved["dataset"] == "fixture" and saved["snapshot_version"] == 2
            and saved["base_version"] == "v1" and saved["changes"] == plan["selected"]["diff"]
            and saved["evidence_ids"] == plan["evidence"]
            and saved["comparison"]["selected"] == "edge", "comparison mismatch")
    entry = proposer.proposal(saved["proposal_id"])
    require(entry["state"] == "pending" and entry["review"] is None and entry["receipt"] is None,
            "expected an unreviewed proposal")
    return dict(state="pending", submitted=True, selection="edge", review=False, publication=False)


def live(driver, pack, schemas, inputs, revision, reverse):
    from evolution.service import Evolution
    from mcp_server.trial import store_for
    from scripts.prepare_trial import prepare_trial

    reader = store_for(driver, "reader")
    head = reader.facts("fixture")
    graph = GraphTools(reader, pack, allowed_relations=FITMENT)
    old, new = revision["rollback"], revision["config"]
    before, after, restored = [inspect_reader(graph, c, inputs) for c in (old, new, old)]
    require(head == reader.facts("fixture") and before == restored
            and before["graph_status"] == "pending" and after["graph_status"] == "ok"
            and [s["asset_ids"] for s in before["source_checks"]] == [["D2"], ["D3"]]
            and after["source_checks"][:-1] == before["source_checks"]
            and after["source_checks"][-1]["asset_ids"] == ["D4"], "reader replay mismatch")

    # Generates a random namespace; never load the integration machine's proposer.
    fresh = prepare_trial(driver, "proposer")
    service = Evolution(fresh, "fixture")
    initial = fresh.facts("fixture")
    require(len(initial["relations"]) == 7 and service.ontology()["schema"] == schemas["v1"],
            "unexpected initial schema")
    submission = submit_gap(service, reverse, pack, schemas["v1"], inputs)
    require(initial == fresh.facts("fixture") and service.ontology()["version"] == "v1",
            "pending request must not publish facts")
    return dict(reader=dict(before=before, after=after, rollback_matches=True),
                fresh_namespace=dict(submission=submission, ontology="v1", published_edges=7))


def demo(driver=None):
    _, pack, schemas, inputs = fixture()
    archive = load(ARCHIVE)
    event = archive["published"]["event"]
    config = skill_config("fixture")
    previous = dict(config, relations=list(FITMENT[:2]))
    patch = plan_event(event, pack, schemas["v2"], previous)
    require(patch["state"] == "pending" and set(patch["tools"]) == {
        "query_graph", "search_documents", "search_faultcase", "check_standard"}, "tool scope")
    signature(GraphTools.query_graph).bind(None, inputs["device"], inputs["candidate"],
                                           facts=inputs["facts"], **patch["arguments"])
    signature(EvidenceTools.search_documents).bind(None, asset_ids=["D4"], limit=100)
    signature(EvidenceTools.search_faultcase).bind(None, device=inputs["device"], symptom=inputs["symptom"])
    signature(EvidenceTools.check_standard).bind(None, **inputs["standard"], facts=inputs["facts"])
    approval = dict(proposer="sim-author", reviewer="sim-reviewer", approved=True,
                    proposal_id=patch["proposal"]["proposal_id"], patch_id=patch["patch_id"])
    revision = export_revision(event, pack, schemas["v2"], previous, patch, approval)
    scenario = simulated("applied")
    before, after = [execute(pack, scenario, inputs, c) for c in (previous, revision["config"])]
    gap = Session(pack, "v1").decide(**inputs)
    reverse = feedback(pack, schemas["v1"], config, gap)
    require(reverse["state"] == "pending", "expected structural gap")
    draft = reverse["draft"]
    controls = {f: feedback(pack, schemas["v1"], config, gap, failure=f)["state"]
                for f in ("missing_source", "timeout", "misread")}
    return dict(dataset="fixture", case="test-02", model_calls=0, nexent_deployed=False,
                skill_review="simulated", archived_event=event["event_id"],
                fact_event=plan_event(archive["instance_only"]["event"], pack, schemas["v2"], previous),
                patch_id=patch["patch_id"], steps=patch["steps"], tools=patch["tools"],
                skill_versions={k: v["version"] for k, v in patch["dependencies"].items()},
                config=revision["config"], rollback=revision["rollback"],
                local_replay=dict(before=before, after=after),
                feedback=dict(reason=reverse["reason"], destination=reverse["destination"],
                              execution=reverse["execution"], evidence=draft["evidence"],
                              required=draft["selected"]["option"], controls=controls),
                neo4j=live(driver, pack, schemas, inputs, revision, reverse) if driver is not None else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-db", action="store_true", help="Use the isolated reader and a fresh pending space")
    parser.add_argument("--out", type=Path, help="New local JSON report (never overwritten)")
    args = parser.parse_args()
    if args.out and args.out.exists():
        parser.error("Choose a new report path")
    if args.test_db:
        from dotenv import dotenv_values
        from mcp_server.baseline import connect_test_db
        with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
            result = demo(driver)
    else:
        result = demo()
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with args.out.open("x", encoding="utf8") as stream:
            stream.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
