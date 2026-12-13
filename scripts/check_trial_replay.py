"""Compare B's independent fixture replay to repository traces. Optional live checks are read-only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/run/Neo4j-trial-dc345d0.json"
BASE = "dc345d01d6ec1863537fa0697c0d15c3df876836"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(report, root=ROOT):
    """Only compare the recorded simulation. This cannot establish a live approval."""
    raw = (root / "docs/run/fixture.json").read_bytes()
    fixture = json.loads(raw)
    traces = json.loads((root / "docs/trial-traces.json").read_bytes())
    reviews = json.loads((root / "docs/review-traces.json").read_bytes())
    trials = {t["result"]["role"]: t["result"] for t in traces}
    require(report["commit"] == BASE and report["scope"] == "independent local fixture only"
            and report["real_approval"] is False and report["nexent_original_logs_verified"] is False
            and report["handoff"]["status"] == "not_verified", "Unexpected replay scope")
    require(report["fixture_sha256"] == sha256(raw).hexdigest()
            and all(t["snapshot"] == report["fixture_sha256"] for t in trials.values()), "Snapshot mismatch")
    statuses = {r["dataset"]: [c["status"] for c in r["calls"]] for r in reviews}
    require(statuses == report["review_replay"] == {"public": ["pending", "not_found"], "fixture": ["ok", "ok"]},
            "Review sequence mismatch")

    path = report["path"]
    reader = trials["reader"]
    require([path] == reader["paths"] and [e["type"] for e in path] ==
            ["HAS_MODEL", "CONFIGURED_WITH", "CONDITIONAL_ALTERNATIVE"]
            and report["edge_publication_versions"] == ["v1", "v1", "v2"], "Wrong path or edge versions")
    claims = {e["relation_id"]: e for e in fixture["relations"]}
    entities = {e["entity_id"]: e["name"] for e in fixture["entities"]}
    sources = {e["evidence_id"]: e for e in fixture["evidence"]}
    names = ["P-07", "M", "A", "B"]
    for i, edge in enumerate(path):
        claim = claims[edge["relation_id"]]
        require(claim["type"] == edge["type"] and claim["evidence_ids"] == edge["evidence_ids"]
                and entities[claim["source_entity_id"]] == names[i]
                and entities[claim["target_entity_id"]] == names[i+1]
                and claim["conditions"]["revision"] == "R2", "Wrong edge or direction")
    require(claims[path[-1]["relation_id"]]["conditions"] == dict(environment="dry", model="M", revision="R2")
            and path[-1]["evidence_ids"] == trials["proposer"]["evidence_ids"], "D4 mismatch")
    used = [k for edge in path for k in edge["evidence_ids"]]
    excluded, = report["excluded_R3"]
    require(len(set(used)) == 5 and [sources[k]["asset_id"] for k in used] == ["D2"]*3 + ["D3", "D4"]
            and excluded not in used and sources[excluded]["asset_id"] == "D3"
            and sources[excluded]["fields"]["revision"] == "R3"
            and set(reader["evidence_ids"]) == set(used) | {excluded}, "Evidence mismatch")

    before = dict(ontology="v1", edges=7, cases=dict.fromkeys(("dry", "wet", "missing"), "pending"))
    after = dict(ontology="v2", edges=8, cases=dict(dry="ok", wet="conflict", missing="pending"))
    require(report["proposer"] == dict(before, state="pending")
            and report["separate_simulation"] == dict(after, state="simulation"), "Mixed up simulation scopes")
    for role, port, outcomes in (("proposer", 8004, ["proposed"]), ("reader", 8005, list(after["cases"].values()))):
        service = report["mcp_local"][role]
        require(service["tool"] == trials[role]["tool"] and service["port"] == port
                and service["status"] == outcomes and service["audit_matches_reference_fields"] is True,
                "MCP summary mismatch")
    lifecycle = report["automated_fixture_lifecycle"]
    require(lifecycle["stages"] == [dict(before, state="pending"), dict(before, state="approved"),
                                    dict(after, state="applied")]
            and all(lifecycle[k] is True for k in ("unapproved_publish_blocked", "reviewer_publish_blocked",
                                                  "replayed_without_change", "original_P07_M_preserved"))
            and report["automated_fixture_rejection"] == dict(before, state="rejected"), "Lifecycle mismatch")
    require(report["unit_and_integration_tests"] == dict(ran=113, failed=0, errors=0, skipped=0),
            "Unexpected baseline test summary")
    return dict(baseline=BASE, fixture_sha256=report["fixture_sha256"], path=names,
                evidence_count=len(used), excluded_R3=excluded, simulation_matches=True)


def integration(report):
    from dotenv import dotenv_values
    from mcp_server.baseline import connect_test_db
    from mcp_server.trial import store_for
    from scripts.check_handoff import inspect_graph, receipts

    try:
        reviews, trials, pid = receipts()
    except FileNotFoundError as exc:
        raise FileNotFoundError("Original Nexent receipts or audits missing. Use the integration machine "
                                "or omit --integration for archive-only comparison.") from exc
    reader = trials[1]["result"]
    with connect_test_db(dotenv_values(ROOT / ".env")) as driver:
        control = inspect_graph(store_for(driver, "reader"), reader)
        actual = inspect_graph(store_for(driver, "proposer"), reader, pid)
    require(control == report["separate_simulation"], "Control differs from B replay")
    return integration_summary(reviews, trials, actual, control)


def integration_summary(reviews, trials, actual, control):
    # inspect_graph verifies the publication receipt, actors and D4 visibility before this step.
    return dict(receipt_ids=[r["run_id"] for r in reviews + trials],
                proposer=actual, separate_simulation=control, publication_verified=actual["state"] == "applied")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--integration", action="store_true", help="Require original logs and isolated Neo4j")
    args = parser.parse_args()
    report = json.loads(REPORT.read_bytes())
    result = dict(independent_replay=verify(report), integration=None)
    if args.integration:
        result["integration"] = integration(report)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
