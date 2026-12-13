"""Offline #9 acceptance artifacts. Use --handoff only with a redacted A3 export."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp_server.domains import skill_config
from .bundle import load
from .board import page
from .coordination import execute, export_revision, feedback, suggest
from .crosscheck import RUN
from .ledger import Ledger
from .release import change_event, compare_d4, receipt_event
from .sandbox import Session
from .task import Task, benchmark, simulated
from .workbench import fixture


def history_examples(pack, inputs, folder):
    task = Task(pack, simulated("applied"))
    a = task.run(inputs)
    b = task.run(parent=a["plan_id"], edits={"candidate": "C"})
    c = task.run(parent=a["plan_id"], edits={"device": "P-08", "candidate": "C", "facts": inputs["facts"]})
    reports = dict(A=a, B=b, C=c)
    aliases = {v["report_id"]: k for k, v in reports.items()}
    ledger = Ledger(folder / "demo.sqlite")
    try:
        for report in reports.values():
            ledger.save(report)
        effective = datetime.now(timezone.utc)
        old_id = a["decision"]["record"]["assessment"]["data"]["path"][-1]["evidence_ids"][0]
        def make(kind, scope, refs):
            return change_event("fixture", kind, "1", "withdrawn" if kind == "asset" else "2", effective.isoformat(),
                                scope=scope, refs=refs, source="synthetic-" + kind)

        examples = [
            (make("asset", {}, {"evidence": [old_id]}), ["A"]),
            (make("restriction", dict(device="P-07", model="M", revision="R2"), {}), ["A", "B"]),
            (make("fact", dict(device="P-99"), {}), [])]
        rows = []
        for event, expected in examples:
            hits = ledger.ingest(event, effective.isoformat())
            actual = sorted(aliases[n["report"]] for n in hits)
            rows.append(dict(event=event, expected=expected, actual=actual,
                             false_positives=sorted(set(actual) - set(expected)),
                             false_negatives=sorted(set(expected) - set(actual)),
                             reasons=[n["reasons"] for n in hits],
                             duplicate_notices=len(ledger.ingest(event, effective.isoformat()))))
        # Explicitly remove D4 from the active evidence and check graph visibility too.
        task.refresh(simulated("pending"), examples[0][0], withdrawn_assets=["D4"])
        eid = examples[0][0]["event_id"]
        auth = dict(operator="fixture-operator", approved=True, event=eid,
                    report=a["report_id"], reason="模拟旧证据撤换后重新核验")
        review = ledger.recheck(eid, a["report_id"], auth, task)
        return dict(events=rows, reports=reports, authorized_recheck=review)
    finally:
        ledger.close()


def run(summary=None, iterations=15):
    _, pack, schemas, args = fixture()
    base, updated = schemas["v1"], schemas["v2"]
    pending, applied = simulated("pending"), simulated("applied")
    selection = compare_d4(pack, base, "v1", args)
    archived = load(RUN / "b2-evolution.json")["steps"][-1]
    event = receipt_event(selection, pack, base, "v1", args, archived)
    config = skill_config("fixture")
    previous = dict(config, relations=config["relations"][:-1])
    patch = suggest(event, pack, updated, previous)
    authorization = dict(proposer="fixture-proposer", reviewer="fixture-reviewer", approved=True,
                         proposal_id=patch["proposal"]["proposal_id"], patch_id=patch["patch_id"])
    revision = export_revision(event, pack, updated, previous, patch, authorization)
    gap = Session(pack, "v1").decide(**args)
    reverse = feedback(pack, base, config, gap)
    task = Task(pack, pending)
    original = task.run(args)
    task.refresh(applied, event)
    dry = task.run(parent=original["plan_id"])
    missing = task.run(parent=dry["plan_id"], edits={"facts": {"environment": None}})
    wet = task.run(parent=dry["plan_id"], edits={"facts": {"environment": "wet"}})
    with TemporaryDirectory() as tmp:
        history = history_examples(pack, args, Path(tmp))
    return dict(mode="offline_fixture", model_calls=0, graph_writes=0,
                imported_handoff=Task(pack, summary).run(args) if summary is not None else None,
                comparison=selection, event=event,
                archived_review=dict(decision=archived["review"]["decision"],
                                     separated=archived["review"]["reviewer"] != archived["receipt"]["publisher"],
                                     simulated=True, new_comparison_approved=False),
                scenarios=dict(before=original, dry=dry, missing=missing, wet=wet),
                benchmark=benchmark(pack, applied, args, iterations),
                skills=dict(diff=patch, revision=revision, feedback=reverse,
                            before=execute(pack, applied, args, previous),
                            after=execute(pack, applied, args, revision["config"])), history=history)


def markdown(out):
    rows = ["# C 组四项创新复跑记录", "", "模拟域离线运行，未调用模型、写图或发布 Skill。", "",
            "## 候选方案", "", "|方案|影响结构数|成本|结果|", "|---|---:|---:|---|"]
    for c in out["comparison"]["candidates"]:
        rows.append("|{}|{}|{}|{}|".format(c["option"]["form"], c["impact"], c["cost"], c["reason"]))
    rows += ["", "推荐有向条件边。规则节点需要额外迁移，漏版次的方案淘汰。归档审批只核对既有变化。",
             "", "## 同一任务下的条件对照", "", "|情景|判断|缺口|复用步骤|重算步骤|",
             "|---|---|---|---|---|"]
    for key, row in out["scenarios"].items():
        groups = [", ".join(s["step"] for s in row["steps"] if s["action"] == a) or "—"
                  for a in ("reuse", "compute")]
        rows.append("|{}|{}|{}|{}|{}|".format(key, row["status"], ", ".join(row["missing"]) or "—", *groups))
    rows += ["", "## 环境从 dry 改为未知", "", "|方式|轮数|复用|重算|单次均值（微秒）|",
             "|---|---:|---:|---:|---:|"]
    for k, v in out["benchmark"].items():
        rows.append(("|" + k + "|{runs}|{reused}|{computed}|{mean_us}|").format(**v))
    rows += ["", "两组均计时决策计算与结果复制，排除会话初始化。逐轮核对完整决策记录。", "",
             "## Skill 变化", ""]
    for key in ("before", "after"):
        v = out["skills"][key]
        rows.append("- {} · {} · 来源回查 {} 次".format(key, v["status"], len(v["source_checks"])))
    rows += ["", "## 历史决策影响", "", "|事件|预期|命中|误报|漏报|重复提示|",
             "|---|---|---|---:|---:|---:|"]
    for e in out["history"]["events"]:
        rows.append("|{}|{}|{}|{}|{}|{}|".format(e["event"]["kind"], ",".join(e["expected"]) or "无",
                    ",".join(e["actual"]) or "无", len(e["false_positives"]), len(e["false_negatives"]),
                    e["duplicate_notices"]))
    r = out["history"]["authorized_recheck"]
    rows += ["", "模拟授权重核，原结论 {}，新结论 {}。待复核不表示原判断错误。".format(
        r["original"]["status"], r["new"]["status"])]
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    options = parser.parse_args()
    output = run(load(options.handoff) if options.handoff else None)
    options.out.mkdir(parents=True, exist_ok=False)
    (options.out / "report.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf8")
    (options.out / "summary.md").write_text(markdown(output), encoding="utf8")
    (options.out / "comparison.html").write_text(page(output), encoding="utf8")
