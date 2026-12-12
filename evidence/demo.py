"""Reproducible examples and traceability checks, independent of MCP and Neo4j."""
from pathlib import Path

from .bundle import active, build, checked, save
from .review import assess
from .tools import EvidenceTools

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "examples/public/manifest.json"
FIXTURE = ROOT / "examples/fixture/manifest.json"


def run(out):
    out = Path(out)
    public = build(PUBLIC)
    before = build(FIXTURE, exclude=["D4"])
    after = build(FIXTURE, previous=before)
    for name, pack in (("public", public), ("before", before), ("fixture", after)):
        save(out / (name + ".json"), pack)

    tools = EvidenceTools(public)
    cases = []
    standard = dict(item="nameplate", object_type="SwitchboardBreaker",
                    standard_id="46 CFR", version="2024-10-01")

    def record(key, pack, call, params, expected, claims, missing=(), hops=None):
        response = call(**params)
        params = {k: v for k, v in params.items() if k != "bundle"}
        valid = {e["evidence_id"]: e for e in active(pack) if checked(e) and e["locator"] and e["excerpt"]}
        returned = {e["evidence_id"]: e for e in response["evidence"]}
        checks = []
        for label, aid, field, value in claims:
            ids = [i for i, e in returned.items() if e == valid.get(i) and e["asset_id"] == aid
                   and e["fields"].get(field) == value]
            checks.append(dict(claim=label, asset_id=aid, field=field, expected=value,
                               evidence_ids=ids, covered=bool(ids)))
        ok = (response["status"] == expected and set(missing) <= set(response["missing_fields"])
              and all(c["covered"] for c in checks))
        if hops is not None:
            path = response["data"]["path"]
            ok = ok and len(path) == hops and all(
                r["evidence_ids"] and all(i in valid and i in returned for i in r["evidence_ids"])
                for r in path)
        case = dict(case=key, dataset=pack["dataset"], tool=call.__name__, inputs=params,
                    active_versions=pack["active_versions"], expected=expected,
                    expected_missing=list(missing), expected_hops=hops, actual=response["status"],
                    passed=ok, checks=checks, output=response)
        save(out / "cases" / (key + ".json"), case)
        cases.append(case)

    record("public-01", public, tools.search_faultcase, dict(device="Columbia"), "ok",
           [("主配电板电弧起火", "N1", "fault", "主配电板电弧起火")])
    record("public-02", public, tools.search_documents,
           dict(question="Columbia", roles=["observation"]), "ok",
           [("记录涉及 10 号单元", "N2", "unit_id", "10"), ("记录涉及 12 号单元", "N2", "unit_id", "12")])
    record("public-03", public, tools.check_standard, standard, "pending",
           [("断路器铭牌条款", "S1", "clause", "111.30-15(b)")], ["subchapter_j_applicable"])
    record("public-04", public, tools.search_faultcase, dict(device="Argo Commodore"), "ok",
           [("右舷起动系统短路", "N3", "fault", "右舷推进发动机电气起动系统短路")])
    plate = ("当前修订版 R2", "D2", "revision", "R2")
    original = ("配置原件 A", "D3", "part", "A")
    alternative = ("候选件 B", "D4", "candidate", "B")
    rule = ("模拟复核规则", "D5", "clause", "1")
    for key, bundle, device, facts, expected, missing, hops, claims in [
        ("test-01", before, "P-07", {}, "pending", ["fitment_evidence"], 2, [plate, original]),
        ("test-02", after, "七号柜", {}, "supported", [], 3, [plate, original, alternative, rule]),
        ("test-03", after, "P-08", {}, "conflict", [], 2,
         [("铭牌 R3", "D2-08", "revision", "R3"), ("适配资料 R2", "D4", "revision", "R2")]),
        ("test-04", after, "P-09", {}, "pending", ["revision"], 0,
         [("铭牌型号 M", "D2-09", "model", "M")]),
        ("test-05", after, "P-07", {"environment": None}, "pending", ["environment"], 2,
         [("附加环境条件", "D4", "conditions", {"environment": "dry"})]),
        ("test-06", after, "P-07", {"records_complete": False}, "conflict", [], 3, [rule]),
    ]:
        params = dict(device=device, candidate="B", symptom="温升告警",
                      facts={"environment": "dry", "scenario": "fixture", "records_complete": True, **facts},
                      standard=dict(object_type="Switchboard", item="candidate_review", version="T1"))
        record(key, bundle, assess, dict(bundle=bundle, **params), expected, claims, missing, hops)

    summary = {}
    for pack in (public, after):
        name = pack["dataset"]
        subset = [t for t in cases if t["dataset"] == name]
        claims = [c for t in subset for c in t["checks"]]
        summary[name] = dict(assets=len(pack["active_versions"]), evidence=len(active(pack)),
                             modalities=sorted({e["modality"] for e in active(pack)}),
                             entities=len(pack["entities"]), relation_candidates=len(pack["relations"]),
                             clauses=len(pack["standard_mappings"]), cases=len(subset),
                             passed=sum(t["passed"] for t in subset), claims=len(claims),
                             covered=sum(c["covered"] for c in claims))
    save(out / "metrics.json", summary)
    return summary
