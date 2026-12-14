"""Read-only projection of the pinned maritime archive for the interactive network."""
from functools import lru_cache

from scripts import ict_marine


@lru_cache(maxsize=1)
def network():
    # build() checks the pinned data and image digests. Never mix in the P-07
    # fixture or infer regulatory applicability from a shared keyword.
    pack = ict_marine.build()
    ict_marine.check_graph(pack)
    cases = {c["case_id"]: c for c in pack["cases"]}
    photos = {p["file"]: p for p in pack["photos"]}
    sections = {s["clause"]: s for s in pack["sections"]}
    nodes = []
    for entity in pack["entities"]:
        kind, key = entity["type"], entity["name"]
        info = {}
        if kind == "Investigation":
            c = cases[key]
            info = {"船名": c["vessel"], "调查编号": key, "主题": c["topic"],
                    "事发日期": c["date"], "事故类别": c["category"], "报告": c["report"]}
            if c["finding"]:
                info["调查摘编"] = c["finding"]
        elif kind == "Photograph":
            info = {"图片标题": photos[key]["title"], "调查编号": photos[key]["case_id"]}
        elif kind == "RegulatorySection":
            s = sections[key]
            info = {"条款": s["title"], "标准": s["standard_id"], "版本": s["version"], "适用性": "待复核"}
        nodes.append(dict(id=entity["entity_id"], kind=kind, name=key, info=info,
                          refs=entity["evidence_ids"]))
    links = [dict(source=e["source_entity_id"], target=e["target_entity_id"], kind=e["type"],
                  status=e["status"], refs=e["evidence_ids"]) for e in pack["relations"]]
    refs = {r["evidence_id"]: dict(url=r["source_uri"], excerpt=r["excerpt"],
                                   page=r["locator"].get("page"), asset=r["asset_id"])
            for r in pack["evidence"]}
    return {"nodes": nodes, "links": links, "refs": refs}
