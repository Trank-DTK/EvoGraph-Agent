
"""Offline demo: python -m evidence.innovation [--trial docs/trial-traces.json]."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from .bundle import load
from .lineage import changes, verified_index
from .review import assess

RUN = Path(__file__).resolve().parents[1] / "docs" / "run"


def verify_trial(records, raw):
    """A's two trial conversations are separate; neither supplies an approval receipt."""
    pack = json.loads(raw)
    refs = verified_index(pack)
    if pack["dataset"] != "fixture" or len(records) != 2:
        raise ValueError("expected two fixture traces")
    relations = {r["relation_id"]: r for r in pack["relations"]}
    names = {e["entity_id"]: e["name"] for e in pack["entities"]}
    report = {}
    for rec in records:
        r = rec["result"]
        tool = r["tool"]
        if (r["dataset"] != "fixture" or sha256(raw).hexdigest() != r["snapshot"]
                or [t for t in rec["tools"] if t not in {"read_skill_md", "read_skill_config"}] != [tool]
                or not rec["run_id"] or not r["request_id"] or tool in report):
            raise ValueError("unexpected trace identity or tool sequence")
        ids = set(r["evidence_ids"])
        if not ids or not ids <= refs.keys() or len(ids) != len(r["evidence_ids"]):
            raise ValueError("unknown or duplicate citation")
        item = dict(run_id=rec["run_id"], request_id=r["request_id"], status=r["status"])
        if tool == "propose_ontology_update":
            if (r["role"] != "proposer" or r["status"] != "proposed" or r["paths"]
                    or r["ontology_version"] is not None or {refs[i]["asset_id"] for i in ids} != {"D4"}):
                raise ValueError("not a pending D4 proposal")
            item.update(approval_verified=False, evidence_ids=sorted(ids))
        elif tool == "query_graph":
            if (r["role"] != "reader" or r["status"] != "ok" or r["ontology_version"] != "v2"
                    or len(r["paths"]) != 1 or len(r["paths"][0]) != 3):
                raise ValueError("unexpected graph response")
            used = set()
            expected = [("HAS_MODEL", "P-07", "M"), ("CONFIGURED_WITH", "M", "A"),
                        ("CONDITIONAL_ALTERNATIVE", "A", "B")]
            for edge, (kind, start, end) in zip(r["paths"][0], expected):
                rel = relations[edge["relation_id"]]
                if (rel["type"] != kind or edge["type"] != kind
                        or names[rel["source_entity_id"]] != start or names[rel["target_entity_id"]] != end
                        or sorted(edge["evidence_ids"]) != sorted(rel["evidence_ids"])
                        or rel["conditions"].get("revision") != "R2"):
                    raise ValueError("wrong direction, revision or source")
                used.update(edge["evidence_ids"])
            if (len(used) != 5 or not used <= ids or len(ids - used) != 1
                    or any(refs[i]["asset_id"] != "D3" or refs[i]["fields"]["revision"] != "R3"
                           for i in ids - used)):
                raise ValueError("path and non-path evidence mismatch")
            item.update(path_ids=sorted(used), outside_path=sorted(ids - used))
        else:
            raise ValueError("unexpected tool")
        report[tool] = item
    for field in ("run_id", "request_id"):
        if len({r[field] for r in report.values()}) != 2:
            raise ValueError("trace identifiers must differ")
    return report


def demo(trial=None):
    before, current = (load(RUN / name) for name in ("before.json", "fixture.json"))
    schema = load(RUN / "b2-evolution.json")["schemas"]["v1"]
    report = {"dataset": "fixture", "publication": "not_performed",
              "changes": changes(before, current, schema, "v1"), "cases": {}}
    for file in sorted((RUN / "cases").glob("test-*.json")):
        case = load(file)
        pack = before if case["case"] == "test-01" else current
        reply = assess(pack, **case["inputs"])
        data = reply["data"]
        if reply["status"] != case["expected"]:
            raise ValueError(case["case"] + " regression")
        report["cases"][case["case"]] = dict(
            status=reply["status"], scope=data["scope"], missing_fields=reply["missing_fields"],
            follow_up=data["follow_up"], path=data["path"], excluded=data["excluded"],
            conflicts=data["conflicts"], standard=data["standard"]["status"],
            clause_ids=[i for c in data["standard"]["clauses"] for i in c["evidence_ids"]],
            citations={e["evidence_id"]: {k: e[k] for k in ("asset_id", "asset_version", "source_uri",
                       "review_status", "locator", "excerpt")} for e in reply["evidence"]})
    if trial:
        report["separate_trial_runs"] = verify_trial(load(trial), (RUN / "fixture.json").read_bytes())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    body = json.dumps(demo(args.trial), indent=2, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(body + "\n")
    else:
        print(body)
