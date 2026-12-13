
"""Offline comparison of the team's archived traces. No live service calls."""
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp_server.domains import load_scope, skill_config
from .bundle import active, checked, load
from .demo import run
from .tools import EvidenceTools

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
RUN = DOCS / "run"


def require(ok, context):
    if not ok:
        raise ValueError(context)


def index(pack):
    rows = [e for e in active(pack) if checked(e)]
    by_id = {e["evidence_id"]: e for e in rows}
    require(len(rows) == len(by_id), "duplicate evidence")
    return by_id


def check_trace(trace, raw):
    domain = trace["dataset"]
    pack = load_scope(raw, domain)
    refs = index(pack)
    require(sha256(raw).hexdigest() == trace["snapshot"], "snapshot mismatch")
    public = domain == "public"
    asset = "S1" if public else "D1"
    require(trace["expected_asset"] == asset and trace["version"] == pack["active_versions"][asset],
            "unexpected asset or edition")
    expected = ([("check_standard", "pending"), ("search_documents", "not_found")] if public
                else [("search_faultcase", "ok"), ("search_documents", "ok")])
    calls = trace["calls"]
    require([(c["tool"], c["status"]) for c in calls] == expected, "tool sequence")
    require(len({c["request_id"] for c in calls if c["request_id"]}) == 2, "request ids")
    for call in calls:
        ids = call["evidence_ids"]
        require(bool(ids) == (call["status"] != "not_found"), "unexpected empty response")
        require(all(i in refs and refs[i]["asset_id"] == asset for i in ids), "trace source")
    if public:
        response = EvidenceTools(pack).check_standard("SwitchboardBreaker", trace["version"],
                                                     "nameplate", {}, "46 CFR")
        require(response["status"] == "pending" and
                response["missing_fields"] == [trace["follow_up_field"]] and
                set(calls[0]["evidence_ids"]) == {e["evidence_id"] for e in response["evidence"]},
                "unknown scope must stay pending")
    return {"run_id": trace["run_id"], "requests": [c["request_id"] for c in calls],
            "statuses": [c["status"] for c in calls]}


def check_graph(pack, sample):
    out = sample["output"]
    data = out["data"]
    domain = pack["dataset"]
    require(out["status"] == "ok" and data["dataset"] == domain, "graph scope")
    refs = index(pack)
    returned = {e["evidence_id"]: e for e in out["evidence"]}
    require(len(returned) == len(out["evidence"]) and
            all(refs.get(i) == e for i, e in returned.items()), "stale or altered evidence")
    relations = {r["relation_id"]: r for r in pack["relations"]}
    names = {e["entity_id"]: e["name"] for e in pack["entities"]}
    request = sample["inputs"]
    require(data["paths"], "no published path")
    chains = []
    for path in data["paths"]:
        require(0 < len(path) <= request["max_hops"], "hop count")
        require(path[0]["source"] == EvidenceTools(pack).device_code(request["start"])
                and path[-1]["target"] == request["target"], "query endpoints")
        for a, b in zip(path, path[1:]):
            require(a["target_entity_id"] == b["source_entity_id"], "disconnected path")
        chains.append([edge["relation_id"] for edge in path])
    edges = [edge for path in data["paths"] for edge in path]
    for edge in edges + data["excluded"]:
        rel = relations[edge["relation_id"]]
        require(edge["status"] == "published" and edge["ontology_version"] == data["ontology_version"]
                and edge["type"] in request["relations"], "publication or relation scope")
        for key in ("source_entity_id", "target_entity_id", "type", "conditions"):
            require(edge[key] == rel[key], "relation mismatch: " + key)
        for end in ("source", "target"):
            require(names[edge[end + "_entity_id"]] == edge[end], "entity mismatch")
        ids = set(edge["evidence_ids"])
        require(ids and ids == set(rel["evidence_ids"]) and ids <= returned.keys(), "edge citation")
        if edge in edges:
            require(all(edge["matched"].get(k) == v for k, v in rel["conditions"].items()),
                    "unmatched constraint")
            for key, value in rel["conditions"].items():
                if key not in ("model", "revision"):
                    require(request.get("facts", {}).get(key) == value, "missing independent fact")
    return {"version": data["ontology_version"], "chains": chains,
            "excluded": len(data["excluded"]), "checked_edges": len(edges)}


def compare_reviews(reviews, folder):
    require(sorted(x["case"] for x in reviews) == ["test-%02d" % n for n in range(1, 7)],
            "review coverage")
    result = {}
    for row in reviews:
        name = row["case"]
        case = load(folder / "cases" / (name + ".json"))
        answer = case["output"]
        require(case["passed"] and case["inputs"] == row["inputs"], name + " input")
        require(answer["status"] == row["status"] and
                sorted(answer["missing_fields"]) == sorted(row["missing_fields"]) and
                len(answer["data"]["path"]) == row["hops"], name + " decision")
        pack = load(folder / ("before.json" if name == "test-01" else "fixture.json"))
        refs = index(pack)
        require(all(i in refs for call in row["calls"] for i in call["evidence_ids"]), name + " source")
        graph = [c for c in row["calls"] if c["tool"] == "query_graph"]
        standards = [c for c in row["calls"] if c["tool"] == "check_standard"]
        if row["hops"] == 3:
            require(len(standards) == 1 and standards[0]["status"] == answer["data"]["standard"]["status"]
                    and set(standards[0]["evidence_ids"]) == {
                        i for clause in answer["data"]["standard"]["clauses"] for i in clause["evidence_ids"]
                    }, name + " clause")
        require(len(graph) == 1 and all(set(edge["evidence_ids"]) <= set(graph[0]["evidence_ids"])
                for edge in answer["data"]["path"]), name + " path citations")
        require(sum(c["tool"] == "search_documents" for c in row["calls"]) <= 1, name + " retries")
        result[name] = {"status": row["status"], "hops": row["hops"], "missing": row["missing_fields"]}
    return result


def evolution(record, pack):
    require(record["dataset"] == "fixture" and record["simulated_reviews"] is True, "review domain")
    refs = index(pack)
    versions = {}
    for step in record["steps"]:
        approval, receipt = step["review"], step["receipt"]
        require(approval["decision"] == "approve" and all(approval[k] == receipt[k]
                for k in ("proposal_id", "review_record_id")), "approval mismatch")
        if step["classification"] != "schema_change":
            continue
        version = receipt["ontology_version"]
        require(version not in versions and version in record["schemas"], "duplicate or absent version")
        for change in step["changes"]:
            require(change["evidence_ids"] and set(change["evidence_ids"]) <= refs.keys(), "change source")
        versions[version] = [c["name"] for c in step["changes"]]
    key = "A CONDITIONAL_ALTERNATIVE"
    require(not record["before_d4_approval"][key] and record["after"][key] and
            not record["historical_snapshot_1"][key], "D4 release boundary")
    return versions


def audit():
    graph = load(RUN / "b3-graph.json")
    traces = load(DOCS / "review-traces.json")
    require(sorted(t["dataset"] for t in traces) == ["fixture", "public"], "trace coverage")
    report = {"mode": "offline_archive_comparison", "platform_archive": {},
              "graph_archive": {}, "graph_reviews_simulated": graph["simulated_reviews"]}
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        report["local_replay"] = run(folder)
        for domain, metrics in report["local_replay"].items():
            require(metrics["passed"] == metrics["cases"], domain + " local replay")
        require(load(folder / "before.json") == load(RUN / "before.json"), "before mismatch")
        for t in traces:
            domain = t["dataset"]
            raw = (RUN / (domain + ".json")).read_bytes()
            pack = load_scope(raw, domain)
            require(pack == load(folder / (domain + ".json")), "rebuild mismatch: " + domain)
            require(skill_config(domain)["max_retries"] == 1, "retry policy")
            report["platform_archive"][domain] = check_trace(t, raw)
            report["graph_archive"][domain] = check_graph(pack, graph[domain])
        report["review_comparison"] = compare_reviews(graph["reviews"], folder)
        report["simulated_schema_changes"] = evolution(load(RUN / "b2-evolution.json"),
                                                        load(folder / "fixture.json"))
        public = load(folder / "public.json")
        rows = [e for e in active(public) if e["fields"].get("device") == "COL-MSB" and checked(e)]
        require({e["fields"]["unit_id"] for e in rows if e["asset_id"] == "N2"
                 and e["locator"]["page"] == 17 and e["locator"]["figure"] == "6"} == {"10", "12"},
                "Columbia figure reference")
        report["COL-MSB"] = {"sources": [
            {k: e[k] for k in ("asset_id", "asset_version", "evidence_id", "source_uri", "locator")}
            for e in rows],
                             "modalities": sorted({e["modality"] for e in rows}),
                             "missing_roles": sorted({"plate", "configuration", "fitment"} -
                                                     {e["role"] for e in rows})}
    return report


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
