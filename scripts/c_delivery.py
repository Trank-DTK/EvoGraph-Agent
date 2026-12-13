"""C1 source pointers, C2 cross-team checks and C3 sample metrics. Offline only."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from evidence.bundle import load, uid
from evidence.crosscheck import RUN, audit, require
from evidence.innovation import verify_trial
from evidence.lineage import verified_index
from evidence.review import assess
from evidence.tools import EvidenceTools
from scripts.check_trial_replay import verify
from scripts.c_marine import marine
from scripts.c1_review import BASE, N4_ID, N4_SHA, REVIEW, reviewed_sources

PDF = "https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf"
PDF_SHA = "0e6cc49402cc335425990c8601efd5f4f5f9940ab0b3cb67c04f2265ac560a74"
IMAGE_SHA = N4_SHA
PHOTO = RUN.parents[1] / "examples" / "public-linked" / "N4-columbia-figure6.jpg"


def check_pdf(path):
    require(sha256(path.read_bytes()).hexdigest() == PDF_SHA, "NTSB document hash mismatch")
    from pypdf import PdfReader
    page = PdfReader(path).pages[24]
    objects = page["/Resources"]["/XObject"]
    require(objects.raw_get("/Im9").idnum == 163, "Figure 6 object mismatch")
    image = objects["/Im9"]
    require((image["/Width"], image["/Height"]) == (590, 443)
            and sha256(image.get_data()).hexdigest() == IMAGE_SHA, "Figure 6 mismatch")
    return True


def locate(e):
    return {k: e[k] for k in ("asset_id", "asset_version", "evidence_id", "source_uri", "locator")}


def columbia(pack, pdf=None):
    require(sha256(PHOTO.read_bytes()).hexdigest() == IMAGE_SHA, "N4 image hash mismatch")
    reviewed_sources(RUN.parents[1], pack)
    require("N4" not in pack["active_versions"], "N4 is reference only")
    refs = verified_index(pack)
    device, = [n for n in pack["entities"] if n["type"] == "Device" and n["name"] == "COL-MSB"]
    rows = [refs[i] for i in device["evidence_ids"]]
    narrative, = [r for r in rows if r["asset_id"] == "N1"]
    units = sorted((r for r in rows if r["asset_id"] == "N2"), key=lambda r: r["locator"]["row"])
    require(pack["dataset"] == "public" and len(rows) == 3
            and [r["fields"]["unit_id"] for r in units] == ["10", "12"]
            and all(r["fields"]["device"] == device["name"] for r in rows)
            and all(r["source_uri"] == PDF + "#page=25" and r["locator"]["figure"] == "6"
                    and r["locator"]["page"] == 17 for r in units), "object or figure mismatch")
    loc = dict(pdf_page=25, printed_page=17, figure=6, xobject="/Im9",
               page_points=[612, 792], box_xywh_bottom_left=[164.46, 307.14, 283.3147, 212.4])
    # A linked source must not become a plate, graph assertion or fitment approval.
    photo = dict(asset_id="N4", asset_version=PDF_SHA, modality="image", source_uri=PDF + "#page=25",
                 evidence_id=uid("ev", "public", "N4", PDF_SHA, loc), locator=loc,
                 file=PHOTO.relative_to(RUN.parents[1]).as_posix(), image_verified=True,
                 image_sha256=IMAGE_SHA, pixels=[590, 443], review_status="confirmed_reference_only",
                 review=dict(source=REVIEW, baseline=BASE, account="youta2025711", date="2026-12-13",
                             scope=["image", "caption_correction", "COL-MSB/B2/B3"],
                             object_number=163, spacing_positions=[9, 11], ocr_rerun=False),
                 credit="Courtesy: National Transportation Safety Board",
                 policy="https://www.ntsb.gov/about/policies/pages/policies.aspx",
                 ocr=dict(engine="Windows.Media.Ocr/en-US", dpi=144, region="figure_caption",
                          observed=["8", "9", "IO", "11", "12"], corrected=["8", "9", "10", "11", "12"]),
                 verified_this_run=check_pdf(pdf) if pdf else False)
    require(photo["evidence_id"] == N4_ID, "N4 review locator mismatch")
    return dict(dataset="public", device=device["name"], entity_id=device["entity_id"],
                text=locate(narrative), table=[locate(e) for e in units], photo_reference=photo,
                layout=dict(source_uri=PDF + "#page=21", printed_page=13, figure=5,
                            manufacturer="Federal Pacific Electric Company of New Jersey"),
                authorization="NTSB public image policy; Figure 6 has no third-party credit",
                fitment="pending",
                snapshot_update="on_hold",
                oem_project_use=dict(status="confirmed_by_project_owner",
                                     source="https://github.com/Trank-DTK/EvoGraph-Agent/issues/7"),
                manufacturer_reference=dict(name="Federal Pacific Electric Company of New Jersey",
                                            source="https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf#page=21"),
                outstanding=["OEM configuration match and applicability to COL-MSB"])


def compare_b(report, case, steps):
    comp, pub, instance = report["comparison"], report["published"], report["instance_only"]
    rule = case["data"]["standard"]
    clauses = rule["clauses"]
    require(report["dataset"] == "fixture" and report["simulated_reviews"] is True
            and comp["standard"]["status"] == rule["status"] == "applicable"
            and comp["standard"]["clauses"] == clauses
            and comp["standard"]["evidence_ids"] == [i for c in clauses for i in c["evidence_ids"]],
            "B/C standard mismatch")
    chosen, = [c for c in comp["candidates"] if c["name"] == comp["selected"]]
    require(not chosen["rejected"] and chosen["diff"] == pub["changes"] == steps[-1]["changes"]
            and len(comp["candidates"]) == report["candidates"] == 3
            and sum(not c["rejected"] for c in comp["candidates"]) == report["eligible"] == 2,
            "candidate or schema mismatch")
    require(pub["ontology"] == instance["ontology"] == "v2" and pub["snapshot"] == 2
            and instance["classification"] == "instance_only" and not instance["changes"]
            and pub["review"]["separated"] is True and pub["replay_same_event"] is True
            and pub["after"] == dict(model="M", dry="ok", wet="conflict", missing="pending"),
            "simulation publication mismatch")
    return dict(candidates=3, eligible=2, selected=chosen["name"], schema=pub["changes"],
                model_calls=report["model_calls"], simulation_only=True, after=pub["after"],
                instance_ontology=instance["ontology"])


def decisions(pack, before, comparison):
    expected = [("pending", ["fitment_evidence"]), ("supported", []), ("conflict", []),
                ("pending", ["revision"]), ("pending", ["environment"]), ("conflict", [])]
    result = {}
    for n, (status, gaps) in enumerate(expected, 1):
        key = "test-%02d" % n
        inputs = load(RUN / "cases" / (key + ".json"))["inputs"]
        answer = assess(before if n == 1 else pack, **inputs)
        data = answer["data"]
        require(answer["status"] == comparison[key]["status"] == status
                and answer["missing_fields"] == comparison[key]["missing"] == gaps
                and bool(data["conflicts"]) == (status == "conflict"), "decision mismatch " + key)
        result[key] = dict(status=status, missing=gaps, conflicts=data["conflicts"],
                           standard=data["standard"]["status"],
                           path=[edge["relation_id"] for edge in data["path"]],
                           evidence=[locate(e) for e in answer["evidence"]])
    return result


def check_local_summary(summary, ids, excluded):
    """Cross-check the non-identifying projection exported by PR 27."""
    reference = load(RUN / "Neo4j-trial-dc345d0.json")
    expected = dict(
        baseline="758a7a4d22ad38d3f0f1a960f168f77b71490f0c",
        sha256="32a37de648ecc7aab8a95be9609bfbf5050db0110a04b69b9663884afe6a4340",
        tests=dict(ran=190, failed=0, errors=0, skipped=0),
        calls=6, path_evidence=len(set(ids)), excluded_R3=excluded, proposal=reference["proposer"],
        control=reference["separate_simulation"], platform_dialogues=0,
        publication_verified=None, simulation_only=True)
    require(excluded not in ids and json.dumps(summary, sort_keys=True) == json.dumps(expected, sort_keys=True),
            "B local summary mismatch")
    return summary


def build_report(pdf=None):
    checks = audit()
    public, pack, before = [load(RUN / f) for f in ("public.json", "fixture.json", "before.json")]
    public_tools = EvidenceTools(public)
    s1 = public_tools.check_standard("SwitchboardBreaker", "2024-10-01", "nameplate", {}, "46 CFR")
    require(s1["status"] == "pending" and s1["missing_fields"] == ["subchapter_j_applicable"]
            and {e["fields"]["clause"] for e in s1["evidence"]} == {"111.30-15(a)", "111.30-15(b)"},
            "S1 unknown scope must remain pending")
    original = verify_trial(load(RUN.parent / "trial-traces.json"), (RUN / "fixture.json").read_bytes())
    replay = verify(load(RUN / "Neo4j-trial-dc345d0.json"))
    graph = load(RUN / "b3-graph.json")["fixture"]["output"]["data"]
    local = assess(pack, **load(RUN / "cases/test-02.json")["inputs"])
    edges = graph["paths"][0]
    require([e["published_ontology_version"] for e in edges] == ["v1", "v1", "v2"]
            and len(edges) == len(local["data"]["path"]) == 3, "edge versions")
    for a, b in zip(edges, local["data"]["path"]):
        require(all(a[k] == b[k] for k in ("relation_id", "conditions", "source", "target", "evidence_ids")),
                "B/C edge mismatch")
    refs = verified_index(pack)
    ids = [i for e in edges for i in e["evidence_ids"]]
    require(sorted(ids) == original["query_graph"]["path_ids"]
            and original["query_graph"]["outside_path"] == [replay["excluded_R3"]]
            and [i for e in graph["excluded"] for i in e["evidence_ids"]] == [replay["excluded_R3"]],
            "A/B citation mismatch")
    b = compare_b(load(RUN / "b-minimal-evolution.json"), local, load(RUN / "b2-evolution.json")["steps"])
    return dict(C1=columbia(public, pdf), C2=dict(
        active_versions=dict(public=public["active_versions"], fixture=pack["active_versions"]),
        local=decisions(pack, before, checks["review_comparison"]),
        S1=dict(status=s1["status"], missing=s1["missing_fields"], citations=list(map(locate, s1["evidence"]))),
        B_local=check_local_summary(load(RUN / "c-local-b-summary.json"), ids, replay["excluded_R3"]),
        A_separate_runs=original, B_simulation=b, B_graph_archive=dict(
            snapshot=graph["snapshot_version"], ontology=graph["ontology_version"],
            edges=edges, sources=[locate(refs[i]) for i in ids], excluded=locate(refs[replay["excluded_R3"]]))),
        C3=checks["local_replay"], public_extension=marine())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = build_report(args.pdf)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
