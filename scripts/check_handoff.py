"""Read-only A3 handoff. Match Nexent receipts, MCP audits and both isolated graphs."""
import argparse
import json
import re

from dotenv import dotenv_values

from evolution.service import Evolution
from graph_reasoning.query import FITMENT, GraphTools
from graph_reasoning.snapshot import digest, prepare
from mcp_server.baseline import connect_test_db
from mcp_server.domains import ROOT
from mcp_server.trial import RAW, store_for
from scripts.check_review import check, require
from scripts.run_trial import D4, verify
from scripts.trial_operator import operate


def trial_record(role, run_id, root=ROOT):
    require(role in ("proposer", "reader") and re.fullmatch(r"debug-[a-f0-9]{32}", run_id),
            "Invalid role or debug run ID")
    logs = root / "logs"
    record = json.loads((logs / f"trial-{run_id}.json").read_bytes())
    event = verify(role, **record)
    key = event["request_id"]
    require(re.fullmatch(r"req-[a-f0-9]{16}", key), "Invalid request ID")
    with (logs / f"trial-{role}.jsonl").open(encoding="utf8") as audit:
        rows = [json.loads(line) for line in audit if line.strip()]
    require([r for r in rows if r.get("request_id") == key] == record["rows"]
            and all(record["rows"][0].get(k) == event[k] for k in ("role", "dataset", "tool", "snapshot")),
            "Trial audit mismatch")
    trace = dict(run_id=run_id, tools=record["calls"], result=event)
    if role == "proposer":
        matches = re.findall(r"proposal_id[^a-f0-9\n]{0,15}([a-f0-9]{64})\b", record["answer"])
        require(len(set(matches)) == 1 and event["evidence_ids"] == [D4], "Ambiguous D4 proposal")
        return trace, matches[0]
    return trace, None


def receipts(runs=None, root=ROOT):
    if runs:
        public, fixture, proposer, reader = runs
    else:
        reviews = {x["dataset"]: x for x in json.loads((root / "docs/review-traces.json").read_bytes())}
        trials = {x["result"]["role"]: x for x in json.loads((root / "docs/trial-traces.json").read_bytes())}
        public, fixture = (reviews[d]["calls"][0]["request_id"] for d in ("public", "fixture"))
        proposer, reader = (trials[r]["run_id"] for r in ("proposer", "reader"))
    review = {d: check(d, key, root) for d, key in (("public", public), ("fixture", fixture))}
    require(all(x.get("skill") for x in review.values()), "Expected two Skill runs")
    proposal, pid = trial_record("proposer", proposer, root)
    graph, _ = trial_record("reader", reader, root)
    if not runs:
        require(review == reviews and {"proposer": proposal, "reader": graph} == trials,
                "Local receipts differ from tracked traces")
    return list(review.values()), [proposal, graph], pid


def decision(saved, ontology, edge_id):
    state, review, receipt = saved["state"], saved["review"], saved["receipt"]
    require(state in ("pending", "approved", "rejected", "applied"), "Unexpected proposal state")
    if state == "pending":
        require(review is None, "Unexpected review")
    else:
        require(review and review["decision"] == ("reject" if state == "rejected" else "approve"),
                "Review decision mismatch")
    if state == "applied":
        require(receipt and receipt == ontology["publication"] and receipt["ontology_version"] == "v2"
                and receipt["proposal_id"] == saved["data"]["proposal_id"]
                and receipt["review_record_id"] == review["review_record_id"]
                and receipt["publisher"] != review["reviewer"] and receipt["affected_ids"] == [edge_id],
                "Publication does not match the independently reviewed D4 proposal")
    else:
        require(receipt is None, "Unexpected publication")
    return state


def inspect_graph(store, reader, pid=None):
    service = Evolution(store, "fixture")
    ontology, head = service.ontology(), store.facts("fixture")
    bundle = json.loads(RAW)
    require(not head["historical"] and head["version"] == 2 and head["digest"] == digest(prepare(bundle)),
            "Unexpected test snapshot")
    expected, = reader["paths"]
    require(expected[-1]["evidence_ids"] == [D4], "D4 must support the final edge")
    edge_id = expected[-1]["relation_id"]
    state = "simulation"
    if pid is not None:
        saved = operate(store, pid, "show", "viewer")
        data = saved["data"]
        require(data["snapshot_digest"] == head["digest"] and data["evidence_ids"] == [D4]
                and [c["relation_id"] for c in data["changes"]] == [edge_id], "Wrong proposal")
        state = decision(saved, ontology, edge_id)
    published = state in ("simulation", "applied")
    version = "v2" if published else "v1"
    edges = {e["relation_id"]: e for e in head["relations"]}
    require(ontology["version"] == version and len(edges) == (8 if published else 7)
            and (edge_id in edges) == published, "Unexpected graph version or D4 visibility")
    if state == "applied":
        require(edges[edge_id]["proposal_id"] == pid and
                edges[edge_id]["review_record_id"] == saved["review"]["review_record_id"],
                "Published edge belongs to a different approval")
    graph = GraphTools(store, bundle, allowed_relations=FITMENT)
    results = {}
    for env, wanted in (("dry", "ok"), ("wet", "conflict"), (None, "pending")):
        out = graph.query_graph("七号柜", "B", facts={"environment": env} if env else {})
        current = out["data"]
        require(current["ontology_version"] == version and current["snapshot_version"] == 2
                and out["status"] == (wanted if published else "pending"), "Graph response mismatch")
        if published and env == "dry":
            path, = current["paths"]
            require([{k: e[k] for k in ("type", "relation_id", "evidence_ids")} for e in path] == expected
                    and [e["published_ontology_version"] for e in path] == ["v1", "v1", "v2"]
                    and {e["evidence_id"] for e in out["evidence"]} == set(reader["evidence_ids"]),
                    "Path or evidence differs from reader trace")
        else:
            require(not current["paths"], "Unexpected complete path")
            if not published or env is None:
                require(out["missing_fields"] == ["environment" if published else "fitment_evidence"],
                        "Incorrect missing field")
            else:
                require(any(e["relation_id"] == edge_id and e["reason"] == "condition_conflict"
                            for e in current["excluded"]), "Conflict must refer to D4")
        results[env or "missing"] = out["status"]
    require(all(edges[e["relation_id"]]["evidence_ids"] == e["evidence_ids"] for e in expected[:2]),
            "Original graph evidence changed")
    return dict(state=state, ontology=version, edges=len(edges), cases=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", nargs=4, metavar=("PUBLIC_REQ", "FIXTURE_REQ", "PROPOSER_RUN", "READER_RUN"))
    parser.add_argument("--proposal-id", action="store_true", help="Print only the local ID after all checks")
    args = parser.parse_args()
    review, trials, pid = receipts(args.runs)
    reader = trials[1]["result"]
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        simulation = inspect_graph(store_for(driver, "reader"), reader)
        actual = inspect_graph(store_for(driver, "proposer"), reader, pid)
    if args.proposal_id:
        print(pid)
        return
    # Select fields explicitly. Local audits can contain additional metadata.
    summary = [dict(run_id=t["run_id"], tools=t["tools"], **{
        k: t["result"][k] for k in ("role", "request_id", "status", "evidence_ids")}) for t in trials]
    print(json.dumps(dict(review=review, trials=summary, proposer=actual, separate_simulation=simulation),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
