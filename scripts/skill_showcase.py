"""Build a portable #21 demonstration from audited fixture records. No live services."""
import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path

from evidence.bundle import load
from evidence.coordination import catalog
from evidence.task import Task, simulated
from evidence.workbench import fixture
from graph_reasoning.snapshot import digest, require
from mcp_server.domains import ROOT
from evidence.crosscheck import RUN
from scripts.skill_bridge import demo

ARCHIVE = RUN / "a-skill-bridge.json"
TEMPLATE = Path(__file__).with_suffix(".html")
# Optional sanitized three-run record from 586903e. No raw answers, log or arbitrary JSON import.
DRAFT_DIGEST = "e6902b90f72f341a300b6e70bd09ab425b3c4d3deeaf3db3c8c5a4556b5bab09"


def _runs(pack, report, inputs):
    summary = simulated("applied")
    conditions = {}
    for name, environment in (("dry", "dry"), ("missing", None), ("wet", "wet")):
        conditions[name] = {}
        for version, key in (("before", "rollback"), ("after", "config")):
            task = Task(pack, summary, skill=report[key])
            case = task.run(dict(inputs, facts=dict(inputs["facts"], environment=environment)))
            path = case["decision"]["record"]["assessment"]["data"]["path"]
            require(case["verified_plate"] == dict(model="M", revision="R2")
                    and [e["target"] for e in path] in (["M", "A"], ["M", "A", "B"]),
                    "unexpected fixture path")
            conditions[name][version] = dict(
                status=case["status"], missing=case["missing"], version=case["skill_version"],
                evidence=[i for e in path for i in e["evidence_ids"]],
                relations=[e["relation_id"] for e in path])
    # An unexpected fixture result must not be presented with the fixed demonstration captions.
    for name, pair in conditions.items():
        expected = {"dry": ("supported", []), "missing": ("pending", ["environment"]),
                    "wet": ("conflict", [])}[name]
        require(pair["before"]["status"] == "pending" and pair["before"]["missing"] == ["fitment_evidence"]
                and (pair["after"]["status"], pair["after"]["missing"]) == expected,
                "scenario no longer matches the demo")
        for version, result in pair.items():
            reference = "after" if version == "after" and name == "dry" else "before"
            checks = report["local_replay"][reference]["source_checks"]
            require(result["evidence"] == [i for row in checks for i in row["evidence_ids"]]
                    and len(result["relations"]) == len(checks), "unexpected path evidence")
    return conditions


def _check_archive(saved, report, runs):
    require({**saved, "neo4j": None} == report, "Skill versions or local replay differ from archive")
    live = saved["neo4j"]
    require(isinstance(live, dict) and live["reader"]["rollback_matches"] is True
            and live["fresh_namespace"] == dict(
        submission=dict(state="pending", submitted=True, selection="edge", review=False, publication=False),
        ontology="v1", published_edges=7), "unexpected rollback or feedback")
    for version, status in (("before", "pending"), ("after", "ok")):
        actual = live["reader"][version]
        local = report["local_replay"][version]
        case = runs["dry"][version]
        require(actual["history"] == "ok" and actual["standard"] == "applicable"
                and actual["graph_status"] == status and actual["missing_fields"] == case["missing"]
                and local["skill_version"] == case["version"] and local["status"] == case["status"]
                and actual["source_checks"] == local["source_checks"]
                and case["evidence"] == [i for row in actual["source_checks"] for i in row["evidence_ids"]],
                "source check mismatch")


def _drafts(path, runs):
    if path is None:
        return []
    rows = load(path)
    require(digest(rows) == DRAFT_DIGEST, "expected the redacted 586903e draft comparison")
    snapshot = sha256((RUN / "fixture.json").read_bytes()).hexdigest()
    for row in rows:
        require(row["snapshot"] == snapshot
                and row["path_evidence_ids"] == runs["dry"][row["variant"]]["evidence"],
                "Nexent evidence differs from the dry fixture")
    return rows


def build(drafts=None):
    _, pack, _, inputs = fixture()
    report = demo()
    runs = _runs(pack, report, inputs)
    _check_archive(load(ARCHIVE), report, runs)
    plate = (ROOT / "examples/fixture/plate-07.png").read_bytes()
    asset, = [a for a in pack["assets"] if a["asset_id"] == "D2"]
    require(asset["content_hash"] == sha256(plate).hexdigest(), "plate digest mismatch")
    sources = []
    for check in report["local_replay"]["after"]["source_checks"]:
        key, = check["asset_ids"]
        refs = [e for e in pack["evidence"] if e["asset_id"] == key
                and e["evidence_id"] in check["evidence_ids"]]
        require(len(refs) == len(check["evidence_ids"]), "missing source")
        sources.append(dict(asset=key, ids=check["evidence_ids"],
                            excerpts=[e["excerpt"] for e in refs], row=refs[0]["locator"].get("row"),
                            cells=list(refs[0]["locator"].get("cells", {}).items())))
    require([s["asset"] for s in sources] == ["D2", "D3", "D4"], "unexpected source order")
    return dict(cases=runs, sources=sources, plate=base64.b64encode(plate).decode("ascii"),
                event=report["archived_event"], patch=report["patch_id"], feedback=report["feedback"],
                steps=report["steps"], skills=catalog(),
                drafts=_drafts(drafts, runs))


def render(data):
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return TEMPLATE.read_text(encoding="utf8").replace("__RECORD__", payload.replace("<", "\\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New .html file")
    parser.add_argument("--drafts", type=Path, help="Optional redacted 586903e comparison")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".html":
        parser.error("Choose an .html output")
    page = render(build(args.drafts))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(page)
    print(args.out)


if __name__ == "__main__":
    main()
