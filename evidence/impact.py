"""Offline impact analysis and reproducible review report."""
import argparse
import json
from pathlib import Path

from .bundle import load, norm
from .crosscheck import audit
from .innovation import RUN, demo
from .lineage import verified_index


def _devices(pack, relation):
    """Walk only the upstream fitment chain, respecting model and revision."""
    nodes = {e["entity_id"]: e["name"] for e in pack["entities"]}
    upstream = {"CONDITIONAL_ALTERNATIVE": "CONFIGURED_WITH", "CONFIGURED_WITH": "HAS_MODEL"}
    devices = set()

    def walk(edge, scope):
        scope = dict(scope)
        for field in ("revision", "model"):
            value = edge["conditions"].get(field)
            if field == "model" and edge["type"] == "HAS_MODEL":
                value = nodes[edge["target_entity_id"]]
            if value:
                if field in scope and scope[field] != norm(value):
                    return
                scope[field] = norm(value)
        if edge["type"] == "HAS_MODEL":
            devices.add(nodes[edge["source_entity_id"]])
        elif edge["type"] in upstream:
            for parent in pack["relations"]:
                if (parent["type"] == upstream[edge["type"]] and
                        parent["target_entity_id"] == edge["source_entity_id"]):
                    walk(parent, scope)

    walk(relation, {})
    return sorted(devices)


def impact(before, after):
    if before["dataset"] != after["dataset"]:
        raise ValueError("cross-domain comparison")
    packs = (before, after)
    refs = [verified_index(p) for p in packs]
    changed = {i for i in refs[0].keys() | refs[1].keys() if refs[0].get(i) != refs[1].get(i)}

    def compare(field, key):
        indexes = [{key(r): r for r in p[field]} for p in packs]
        for name in sorted(indexes[0].keys() | indexes[1].keys()):
            old, new = (idx.get(name) for idx in indexes)
            if old == new and changed.isdisjoint(old["evidence_ids"]):
                continue
            change = "added" if not old else "removed" if not new else "updated"
            row = dict(key=name, change=change, before_ids=(old or {}).get("evidence_ids", []),
                       after_ids=(new or {}).get("evidence_ids", []))
            if field == "relations":
                row["type"] = (new or old)["type"]
                for side, pack, edge in zip(("before", "after"), packs, (old, new)):
                    row[side + "_devices"] = _devices(pack, edge) if edge else []
            yield row

    return dict(dataset=after["dataset"], requires_review=True, changed_evidence=sorted(changed),
                relations=list(compare("relations", lambda r: r["relation_id"])),
                clauses=list(compare("standard_mappings", lambda r: tuple(
                    r[k] for k in ("issuer", "standard_id", "version", "clause", "object_type", "item")))))


def render():
    audit()
    delta = impact(load(RUN / "before.json"), load(RUN / "fixture.json"))
    report = demo(RUN.parent / "trial-traces.json")

    def block(value):
        return "\n".join("    " + line for line in json.dumps(
            value, indent=2, ensure_ascii=False).splitlines())

    lines = ["# C 组证据复核报告", "", "仅使用模拟案例。离线复核不表示实际批准、发布或设备适用。",
             "", "## 快照 1 → 2", "", "设备按型号与版次回溯，仅表示需要复核的范围。环境仍须单独确认。",
             "", block(delta), "", "## 结构变更候选", ""]
    for item in report["changes"]["candidates"]:
        lines.append("- {} · {} · {}".format(item["classification"], item["relation"]["type"],
                                           item["relation"]["relation_id"]))
    lines += ["", "## 案例一览", "", "| 案例 | 结果 | 标准 | 缺口 | 跳数 |",
              "|---|---|---|---|---:|"]
    for name, c in report["cases"].items():
        lines.append("| {} | {} | {} | {} | {} |".format(
            name, c["status"], c["standard"], ", ".join(c["missing_fields"]) or "—", len(c["path"])))
    sources = {}
    for name, c in report["cases"].items():
        lines += ["", "## " + name, "", block(c["scope"]), ""]
        for edge in c["path"]:
            lines += ["- {} → {} · {} · {}".format(edge["source"], edge["target"], edge["type"],
                                                   ", ".join(edge["evidence_ids"])),
                      "", block(edge["matched"]), ""]
        lines += ["条款、排除项、冲突与补检", "", block(
            {k: c[k] for k in ("clause_ids", "excluded", "conflicts", "follow_up")}), ""]
        for eid, citation in c["citations"].items():
            if sources.setdefault(eid, citation) != citation:
                raise ValueError("citation changed across cases")
        lines.append("本案全部引用 " + ", ".join(c["citations"]))
    lines += ["", "## 来源索引", ""]
    for eid, source in sorted(sources.items()):
        lines += ["### " + eid, "", block(source), ""]
    lines += ["## 平台独立记录", "", "两次运行分别核对，不推断同一提案已发布。", "",
              block(report["separate_trial_runs"]), ""]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    body = render()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(body)
