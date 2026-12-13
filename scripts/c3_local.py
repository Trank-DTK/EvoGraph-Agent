"""Validate B's optional offline Neo4j/MCP summary without granting platform credit."""
import json
import re
from hashlib import sha256

from evidence.bundle import load
from evidence.crosscheck import RUN, require


def match(value, expected, label):
    # Compare JSON values without Python's True == 1 or 7.0 == 7 coercions.
    require(json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True), label)


def verify_local(doc, ref, guide):
    require(doc["scope"] == "Independent local Neo4j and MCP only"
            and doc["replay_commit"] == guide, "B 本机范围或复跑版本不符")
    match(doc["snapshot_version"], 2, "资料快照版本不符")
    for review in ref["baseline"]["review"]:
        domain = review["dataset"]
        require(doc["local_skill_packages"].get(domain) == review["skill"],
                f"{domain} 本机维修 Skill 版本与手册 758a7a4 不符")
    for domain in ("public", "fixture"):
        digest = sha256((RUN / (domain + ".json")).read_bytes()).hexdigest()
        require(doc[domain + "_sha256"] == digest, "B 本机快照摘要不符")
    original = doc["original_integration"]
    require(original["status"] == "not_verified" and original["publication_verified"] is None
            and original["published_by_this_run"] is False, "本机结果不能证明原提案已发布")
    match(doc["nexent"], dict(new_dialogues=0, model_calls=0, new_debug_ids=[],
                              handoff_verified=False), "本机记录混入平台结果")
    require(doc["audit_matches_reference_fields"] is True and doc["published_graphs_unchanged"] is True
            and doc["proposal_reviewed"] is False and doc["proposal_published"] is False,
            "本机审核或发布状态矛盾")
    for key in ("temporary_services_stopped", "temporary_config_removed"):
        require(doc[key] is True, "本机收尾记录不完整")

    replay = load(RUN / "Neo4j-trial-dc345d0.json")
    for key in ("proposer", "separate_simulation"):
        match(doc[key], replay[key], "本机提案或读图空间不符")
    auto = doc["separate_automated_publication_test"]
    match(auto["stages"], replay["automated_fixture_lifecycle"]["stages"], "模拟发布阶段不符")
    require(auto["real_approval"] is False and auto["same_test_actor_rejected"] is True
            and auto["existing_graphs_unchanged"] is True and auto["old_relation_preserved"] == ["P-07", "M"],
            "模拟审核分离或旧关系保留异常")

    graph = load(RUN / "b3-graph.json")["fixture"]["output"]["data"]
    keys = ("source", "type", "target", "relation_id", "conditions", "evidence_ids",
            "published_ontology_version")
    edges = [{k: edge[k] for k in keys} for edge in graph["paths"][0]]
    match(doc["path"], edges, "B 本机路径、条件或逐边引用不符")
    ids = [i for edge in edges for i in edge["evidence_ids"]]
    excluded = ref["independent"]["excluded_R3"]
    require(len(set(ids)) == 5 and set(ids) == set(ref["path_ids"]) and excluded not in ids,
            "路径证据或 R3 排除项异常")
    match(doc["path_evidence_count"], len(ids), "路径证据数量不符")
    checks = dict(
        S1=dict(clauses=["111.30-15(a)", "111.30-15(b)"], supplements=1,
                unresolved=["subchapter_j_applicable"]),
        D1=dict(work_order="H-01", device="P-01", symptom="温升告警"),
        D2=dict(device="P-07", model="M", revision="R2", image_hash_matches_ocr=True),
        D3=dict(row=2, part="A", revision="R2", excluded_R3=excluded),
        D4=dict(row=2, source="A", target="B", conditions=edges[-1]["conditions"]))
    match(doc["source_checks"], checks, "S1 或 D1 至 D4 原文定位不符")

    expected = {r["dataset"]: r["calls"] for r in ref["baseline"]["review"]}
    expected.update({r["role"]: [dict(r, tool=r["tools"][-1])] for r in ref["baseline"]["trials"]})
    calls = doc["local_mcp_calls"]
    require(calls.keys() == expected.keys(), "本机调用范围不符")
    requests = set()
    for role, templates in expected.items():
        group = calls[role]
        require(isinstance(group, list) and len(group) == len(templates), "本机调用次数不符")
        for row, target in zip(group, templates):
            rid = row["request_id"]
            require(re.fullmatch(r"req-[0-9a-f]{16}", rid) and rid not in requests
                    and rid not in ref["requests"], "本机请求编号无效或重用")
            requests.add(rid)
            cited = row["evidence_ids"]
            require(row["tool"] == target["tool"] and row["status"] == target["status"]
                    and isinstance(cited, list) and sorted(cited) == sorted(target["evidence_ids"])
                    and row["missing_fields"] == (checks["S1"]["unresolved"] if role == "public" else []),
                    "本机工具、证据或缺证字段不符")
    tests = dict(ran=190, failed=0, errors=0, skipped=0)
    match(doc["tests"], tests, "758a7a4 基线测试统计不符")
    return dict(baseline=guide, tests=tests, calls=len(requests), path_evidence=len(ids),
                excluded_R3=excluded, proposal=doc["proposer"], control=doc["separate_simulation"],
                platform_dialogues=0, publication_verified=None, simulation_only=True)
