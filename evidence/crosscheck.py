
"""Offline comparison of the team's archived traces. No live service calls."""
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from evolution.inference import empty_schema, infer
from graph_reasoning.snapshot import digest, text
from mcp_server.domains import load_scope, skill_config
from .bundle import active, checked, load, norm
from .demo import run
from .review import assess
from .lineage import reconcile_plate, verified_index
from .tools import EvidenceTools, compare

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
RUN = DOCS / "run"


def require(ok, context):
    if not ok:
        raise ValueError(context)


def check_trace(trace, raw):
    domain = trace["dataset"]
    pack = load_scope(raw, domain)
    refs = verified_index(pack)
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


def _check_conditions(path, facts, relations, names):
    """Replay B3 constraints from C's verified relations, not self-reported matches."""
    if facts is None:
        facts = {}
    require(isinstance(facts, dict), "invalid graph facts")
    context = dict(facts)
    for edge in path:
        rel = relations[edge["relation_id"]]
        expected = dict(rel["conditions"])
        if rel["type"] == "HAS_MODEL":
            expected["model"] = names[rel["target_entity_id"]]
            context, conflicts = reconcile_plate(context, expected)
            require(not conflicts, "nameplate conflicts with independent model or revision")
        elif rel["type"] == "CONFIGURED_WITH":
            expected["model"] = names[rel["source_entity_id"]]
        missing, conflicts, matched = compare(expected, context)
        require(not missing, "missing independent fact: " + ", ".join(missing))
        require(not conflicts, "path condition mismatch: " + rel["relation_id"])
        require(edge["matched"] == matched, "unmatched constraint: " + rel["relation_id"])


def check_graph(pack, sample):
    out = sample["output"]
    data = out["data"]
    domain = pack["dataset"]
    require(out["status"] == "ok" and data["dataset"] == domain, "graph scope")
    if domain == "fixture":
        record = load(RUN / "b2-evolution.json")
        evolution(record, pack)
        snapshot = record["steps"][-1]["snapshot"]
        version = record["steps"][-1]["receipt"]["ontology_version"]
        published = {}
        for step in record["steps"]:
            receipt = step["receipt"]
            for rid in receipt["affected_ids"]:
                published.setdefault(rid, receipt["ontology_version"])
    else:
        require(domain == "public", "unknown archive")
        snapshot, version = 1, "v1"
        published = {r["relation_id"]: version for r in pack["relations"]}
    require(type(data.get("snapshot_version")) is int and data["snapshot_version"] == snapshot
            and data.get("ontology_version") == version, "graph snapshot or ontology mismatch")
    refs = verified_index(pack)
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
        rel = relations.get(edge["relation_id"])
        require(rel is not None, "unknown relation")
        require(edge["relation_id"] in published and
                edge.get("published_ontology_version") == published[edge["relation_id"]],
                "relation publication version mismatch")
        require(edge["status"] == "published" and edge["ontology_version"] == data["ontology_version"]
                and edge["type"] in request["relations"], "publication or relation scope")
        for key in ("source_entity_id", "target_entity_id", "type", "conditions"):
            require(edge[key] == rel[key], "relation mismatch: " + key)
        for end in ("source", "target"):
            require(names[edge[end + "_entity_id"]] == edge[end], "entity mismatch")
        ids = set(edge["evidence_ids"])
        require(ids and len(ids) == len(edge["evidence_ids"]) and ids == set(rel["evidence_ids"])
                and ids <= returned.keys(), "edge citation")
    # Excluded rows are counterexamples; never carry their conditions into a valid path.
    for path in data["paths"]:
        _check_conditions(path, request.get("facts"), relations, names)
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
        refs = verified_index(pack)
        require(all(i in refs for call in row["calls"] for i in call["evidence_ids"]), name + " source")
        graph = [c for c in row["calls"] if c["tool"] == "query_graph"]
        history = [c for c in row["calls"] if c["tool"] == "search_faultcase"]
        expected = {i for item in answer["data"]["history"] for i in item["evidence_ids"]}
        require(len(history) == 1 and history[0]["status"] == ("ok" if expected else "not_found")
                and sorted(history[0]["evidence_ids"]) == sorted(expected)
                and all(refs[i]["role"] == "fault" for i in expected), name + " history citations")
        standards = [c for c in row["calls"] if c["tool"] == "check_standard"]
        require(len(standards) <= 1, name + " repeated clause check")
        if row["hops"] == 3 or standards:
            require(len(standards) == 1 and standards[0]["status"] == answer["data"]["standard"]["status"]
                    and set(standards[0]["evidence_ids"]) == {
                        i for clause in answer["data"]["standard"]["clauses"] for i in clause["evidence_ids"]
                    }, name + " clause")
        require(len(graph) == 1 and all(set(edge["evidence_ids"]) <= set(graph[0]["evidence_ids"])
                for edge in answer["data"]["path"]), name + " path citations")
        graph_status = "ok" if row["hops"] == 3 else row["status"]
        require(graph[0]["status"] == graph_status and
                all(refs[i]["role"] in {"plate", "configuration", "fitment"}
                    for i in graph[0]["evidence_ids"]), name + " graph sources")
        supplements = [c for c in row["calls"] if c["tool"] == "search_documents"]
        require(len(supplements) <= 1, name + " retries")
        if supplements:
            follow = assess(pack, **case["inputs"])["data"]["follow_up"]
            require(follow and all(supplements[0][k] == follow[k] for k in ("status", "evidence_ids")),
                    name + " supplement")
        require(len(row["calls"]) == 2 + len(standards) + len(supplements), name + " unexpected tool")
        result[name] = {"status": row["status"], "hops": row["hops"], "missing": row["missing_fields"]}
    return result


def _check_approval(step):
    approval, receipt = step["review"], step["receipt"]
    reviewer, publisher = approval.get("reviewer"), receipt.get("publisher")
    require(text(reviewer) and text(publisher) and norm(reviewer) != norm(publisher),
            "approval requires reviewer/publisher separation")
    require(approval["decision"] == "approve" and all(
        text(approval.get(k)) and approval[k] == receipt.get(k)
        for k in ("proposal_id", "review_record_id")), "approval mismatch")
    signed = {k: v for k, v in approval.items() if k != "review_record_id"}
    require(digest(signed) == approval["review_record_id"], "approval record digest mismatch")
    require(type(step.get("snapshot")) is int and type(receipt.get("snapshot_version")) is int and
            receipt["snapshot_version"] == step["snapshot"], "receipt snapshot mismatch")


def _replay_step(step, snapshot, refs, schema):
    """Rebuild the B2 sample selection from checked sources, independently of the receipt."""
    assets = set(step["assets"])
    require(assets and assets <= snapshot["active_versions"].keys(), "unknown step assets")
    entities = {e["entity_id"]: e for e in snapshot["entities"]}
    selected = {}
    for rel in snapshot["relations"]:
        sources = {refs[i]["asset_id"] for i in rel["evidence_ids"]}
        if sources & assets:
            selected[rel["relation_id"]] = dict(rel, source=entities[rel["source_entity_id"]],
                                                target=entities[rel["target_entity_id"]])
    affected = step["receipt"].get("affected_ids")
    require(selected and isinstance(affected, list) and sorted(affected) == sorted(selected),
            "receipt affected relations mismatch")
    for change in step["changes"]:
        relation = selected.get(change.get("relation_id"))
        ids = change.get("evidence_ids")
        require(relation and isinstance(ids, list) and ids and
                sorted(ids) == sorted(relation["evidence_ids"]), "change source mismatch")

    # A valid ID pair for another relation must not justify the claimed schema operation.
    after, expected = infer(schema, selected.values())

    def canonical(changes):
        return [dict(c, evidence_ids=sorted(c["evidence_ids"])) for c in changes]

    require(canonical(step["changes"]) == canonical(expected), "change definition mismatch")
    require(step["classification"] == ("schema_change" if expected else "instance_only"),
            "change classification mismatch")
    return after


def evolution(record, pack, before=None):
    require(record["dataset"] == "fixture" and record["simulated_reviews"] is True, "review domain")
    snapshots = {1: load(RUN / "before.json") if before is None else before, 2: pack}
    require(all(p["dataset"] == record["dataset"] for p in snapshots.values()), "snapshot domain")
    sources = {n: verified_index(p) for n, p in snapshots.items()}
    # evolution.demo publishes the baseline, revalidates it on snapshot 2, then releases D4.
    require([s["snapshot"] for s in record["steps"]] == [1, 2, 2], "unexpected snapshot sequence")
    schema = empty_schema()
    versions = {}
    proposals = set()
    for step in record["steps"]:
        _check_approval(step)
        receipt = step["receipt"]
        require(receipt["proposal_id"] not in proposals, "duplicate proposal receipt")
        proposals.add(receipt["proposal_id"])
        number = step["snapshot"]
        schema = _replay_step(step, snapshots[number], sources[number], schema)
        version = receipt["ontology_version"]
        if step["classification"] == "schema_change":
            require(version not in versions, "duplicate version")
            versions[version] = [c["name"] for c in step["changes"]]
        require(version == "v%d" % len(versions) and record["schemas"].get(version) == schema,
                "receipt schema mismatch")
    key = "A CONDITIONAL_ALTERNATIVE"
    require(record["before"] == record["before_d4_approval"] == record["historical_snapshot_1"]
            and not record["before"][key] and record["after"][key], "D4 release boundary")
    released = record["steps"][-1]["receipt"]["affected_ids"]
    names = {e["entity_id"]: e["name"] for e in pack["entities"]}
    expected_rows = [
        dict(relation_id=r["relation_id"], source=names[r["source_entity_id"]],
             target=names[r["target_entity_id"]], conditions=r["conditions"], evidence_ids=r["evidence_ids"])
        for r in pack["relations"] if r["relation_id"] in released and r["type"] == "CONDITIONAL_ALTERNATIVE"
    ]
    require(record["after"][key] == expected_rows, "D4 release lookup mismatch")
    require(record["new_evidence"] == [sources[2][i] for row in expected_rows for i in row["evidence_ids"]],
            "D4 release evidence mismatch")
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
                                                        load(folder / "fixture.json"),
                                                        load(folder / "before.json"))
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
