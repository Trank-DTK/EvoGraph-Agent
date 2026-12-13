"""Offline C3 checks for the four redacted Windows A3 summaries."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from evidence.bundle import load
from evidence.crosscheck import RUN, audit
from scripts.check_trial_replay import verify, require
from scripts.c3_report import render
from scripts.c3_local import verify_local

FILES = ("A-before.json", "A-after.json", "A-handoff.json", "B-replay.json")
GUIDE = "758a7a4d22ad38d3f0f1a960f168f77b71490f0c"
# Full Skill names from docs/review-traces.json at GUIDE. A new edition needs its own baseline.
REVIEW_SKILLS = {
    "public": "maintenance-review-public-0d3c43f2",
    "fixture": "maintenance-review-fixture-2ddb8771",
}


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "重复的 JSON 字段")
    return obj


def collect(folders):
    results, hashes = {}, {}
    for folder in folders:
        require(folder.is_dir(), "交接目录不存在")
        for name in FILES:
            path = folder / name
            if not path.exists():
                continue
            require(name not in results and path.is_file() and not path.is_symlink(), "重复或无效的交接文件")
            raw = path.read_bytes()
            results[name] = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
            hashes[name] = sha256(raw).hexdigest()
    return results, hashes


def graph(row, states):
    state = row["state"]
    require(state in states, "原提案状态或对照身份不符")
    published = state in ("applied", "simulation")
    cases = (dict(dry="ok", wet="conflict", missing="pending") if published
             else dict.fromkeys(("dry", "wet", "missing"), "pending"))
    require(type(row["edges"]) is int and row == dict(state=state, ontology="v2" if published else "v1",
                        edges=8 if published else 7, cases=cases), "本体、关系数或三种条件结果不一致")
    return row


def archive():
    results = audit()["local_replay"]
    require(results == load(RUN / "metrics.json"), "本地指标与归档不一致")
    independent = verify(load(RUN / "Neo4j-trial-dc345d0.json"))
    reviews = {r["dataset"]: r for r in load(RUN.parent / "review-traces.json")}
    require({domain: row.get("skill") for domain, row in reviews.items()} == REVIEW_SKILLS,
            "维修 Skill 归档与手册 758a7a4 不符")
    trials = {t["result"]["role"]: dict(run_id=t["run_id"], tools=t["tools"], **{
        k: t["result"][k] for k in ("role", "request_id", "status", "evidence_ids")})
        for t in load(RUN.parent / "trial-traces.json")}
    baseline = dict(review=[reviews["public"], reviews["fixture"]],
                    trials=[trials["proposer"], trials["reader"]])
    runs = [r["run_id"] for r in baseline["review"] + baseline["trials"]]
    requests = [c["request_id"] for r in baseline["review"] for c in r["calls"]]
    requests.extend(t["request_id"] for t in baseline["trials"])
    historical = load(RUN / "a3-integration.json")
    require(len(set(runs)) == 4 and len(set(requests)) == len(requests), "历史编号重复")
    fixture = load(RUN / "fixture.json")
    sources = {e["evidence_id"]: e for e in fixture["evidence"]}
    path = load(RUN / "Neo4j-trial-dc345d0.json")["path"]
    used = [i for e in path for i in e["evidence_ids"]]
    d2 = {k: v for i in used[:3] for k, v in sources[i]["fields"].items()}
    require(d2 == dict(device="P-07", model="M", revision="R2")
            and sources[used[3]]["locator"]["row"] == 2
            and sources[used[4]]["locator"]["row"] == 2
            and sources[independent["excluded_R3"]]["locator"]["row"] == 3, "原文定位不一致")
    work = sources[reviews["fixture"]["calls"][0]["evidence_ids"][0]]
    require("H-01" in work["excerpt"] and work["fields"]["device"] == "P-01"
            and "温升告警" in work["fields"]["symptom"], "历史工单不匹配")
    used[:3] = [next(i for i in used[:3] if field in sources[i]["fields"])
                for field in ("device", "model", "revision")]
    ref = dict(independent=independent, baseline=baseline, runs=runs, requests=requests,
               metrics=results, historical=historical, path_ids=used)
    integration(historical, ref, ("approved", "applied"), archived=True)
    return ref


def integration(doc, ref, states, *, archived=False):
    # check_trial_replay --integration emits no checked_at. The tracked archive adds it.
    require(archived or "checked_at" not in doc, "历史归档不能代替本轮 A 回执")
    replay_ref = doc["independent_replay"]
    require(replay_ref == ref["independent"] and replay_ref["simulation_matches"] is True
            and type(replay_ref["evidence_count"]) is int, "复跑基线或证据不匹配")
    row = doc["integration"]
    require(row["receipt_ids"] == ref["runs"], "原平台四份回执编号不一致")
    actual = graph(row["proposer"], states)
    graph(row["separate_simulation"], ("simulation",))
    require(row["publication_verified"] is (actual["state"] == "applied"), "发布核验标记矛盾")
    return actual


def identifiers(rows):
    public, fixture = rows["review"]
    proposer, reader = rows["trials"]
    runs = [r["run_id"] for r in (public, fixture, proposer, reader)]
    requests = [c["request_id"] for r in (public, fixture) for c in r["calls"]]
    requests += [proposer["request_id"], reader["request_id"]]
    for ids, pattern in ((runs, r"debug-[a-f0-9]{32}"), (requests, r"req-[a-f0-9]{16}")):
        require(len(set(ids)) == len(ids) and all(re.fullmatch(pattern, key) for key in ids),
                "运行或请求编号重复或格式不符")
    return runs, requests


def same_evidence(row, original):
    ids = row["evidence_ids"]
    return (isinstance(ids, list) and all(isinstance(key, str) for key in ids)
            and sorted(ids) == sorted(original["evidence_ids"]))


def replay(rows, ref):
    graph(rows["proposer"], ("pending",))
    graph(rows["separate_simulation"], ("simulation",))
    runs, requests = identifiers(rows)
    require(set(runs).isdisjoint(ref["runs"]) and set(requests).isdisjoint(ref["requests"]),
            "独立复跑复用了原始编号")
    for row, old in zip(rows["review"], ref["baseline"]["review"]):
        domain = old["dataset"]
        require(row.get("skill") == old["skill"] == REVIEW_SKILLS[domain],
                f"{domain} 维修 Skill 版本与手册 758a7a4 不符")
        require(row["dataset"] == domain and row["snapshot"] == old["snapshot"]
                and row["version"] == old["version"] and row["expected_asset"] == old["expected_asset"],
                "维修核验域、资料版本或快照不符")
        calls = row["calls"]
        if domain == "public":
            require(row["follow_up_field"] == "subchapter_j_applicable" and
                    [c["tool"] for c in calls] == ["check_standard", "search_documents"],
                    "公开核验必须按缺口补检一次")
        else:
            require(sorted(c["tool"] for c in calls) in (["search_faultcase"],
                    ["search_documents", "search_faultcase"]), "工单查询序列不符")
        expected = {c["tool"]: c for c in old["calls"]}
        for call in calls:
            template = expected[call["tool"]]
            require(call["status"] == template["status"] and same_evidence(call, template),
                    "维修引用或状态不符")
    for row, old in zip(rows["trials"], ref["baseline"]["trials"]):
        require(row["role"] == old["role"] and row["status"] == old["status"] and
                same_evidence(row, old), "提案或读图来源不符")
        calls = row["tools"]
        if row["role"] == "proposer":
            require(calls[0] == "read_skill_md" and calls[-1] == "propose_ontology_update"
                    and set(calls[:-1]) <= {"read_skill_md", "read_skill_config"}, "提案调用顺序异常")
        else:
            require(calls == ["query_graph"], "读图调用顺序异常")
    return [rows["review"][i]["calls"][0]["request_id"] for i in range(2)] + runs[2:]


def evaluate(files, ref):
    before, after, handoff, new = FILES
    out = dict(missing=[f for f in FILES if f not in files], original={}, replay_ids=[], replay_graphs={},
               manual_review_required=True)
    if before in files:
        out["original"]["before"] = integration(files[before], ref, ("approved", "applied"))
    if after in files:
        out["original"]["after"] = integration(files[after], ref, ("applied",))
    if handoff in files:
        row = files[handoff]
        require(all(row[k] == v for k, v in ref["baseline"].items()), "原回执与归档调用记录不符")
        graph(row["separate_simulation"], ("simulation",))
        out["original"]["handoff"] = graph(row["proposer"], ("applied",))
    if new in files:
        out["replay_ids"] = replay(files[new], ref)
        out["replay_graphs"] = {k: files[new][k] for k in ("proposer", "separate_simulation")}
    complete = len(out["original"]) == 3
    out["publication"] = ("到场时已发布，完成复查" if complete and
                          out["original"]["before"]["state"] == "applied" else
                          "批准后发布，摘要一致" if complete else "待补原提案回执")
    out["independent"] = "B-replay 单文件内四条复跑记录核验一致" if out["replay_ids"] else "未收到独立复跑回执"
    return out


def run(folders, destination, local_b=None):
    ref = archive()
    files, hashes = collect(folders)
    result = evaluate(files, ref)
    if local_b is not None:
        require(local_b.is_file() and not local_b.is_symlink(), "B 本机摘要路径无效")
        raw = local_b.read_bytes()
        doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
        info = verify_local(doc, ref, GUIDE)
        if FILES[3] in files:
            local_ids = {c["request_id"] for calls in doc["local_mcp_calls"].values() for c in calls}
            require(local_ids.isdisjoint(identifiers(files[FILES[3]])[1]), "平台复用了本机请求编号")
        result["local_b"] = dict(info, sha256=sha256(raw).hexdigest())
    result.update(guide=GUIDE, checked_at=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
                  metrics=ref["metrics"], historical_checked_at=ref["historical"]["checked_at"],
                  historical=ref["historical"]["integration"]["proposer"],
                  historical_control=ref["historical"]["integration"]["separate_simulation"],
                  local_simulation=ref["independent"], path_ids=ref["path_ids"], received=hashes)
    md, html = render(result)
    destination.mkdir(parents=True, exist_ok=False)
    for name, body in (("report.json", json.dumps(result, ensure_ascii=False, indent=2)),
                       ("receipt.md", md), ("comparison.html", html)):
        (destination / name).write_text(body, encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipts", type=Path, action="append", default=[])
    parser.add_argument("--local-b", type=Path, help="B 本机 Neo4j/MCP 摘要，单独核对")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run(args.receipts, args.out, args.local_b)
    except FileExistsError:
        parser.exit(1, "输出目录已存在，请另选新目录。\n")
    except (KeyError, IndexError, TypeError, AttributeError, OSError, UnicodeError, json.JSONDecodeError):
        parser.exit(1, "无法读取或解析交接输入，检查文件名、编码和字段。\n")
    except ValueError as exc:
        parser.exit(1, "核验未通过：" + str(exc) + "\n")
    print(result["publication"], result["independent"], "仍需人工核对")
    if "local_b" in result:
        print("B 本机 Neo4j/MCP 摘要一致，不计入平台回执")
    if result["missing"]:
        print("待补", ", ".join(result["missing"]))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
