"""Validate local Nexent receipts against MCP events and produce a minimal handoff."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from mcp_server.domains import ROOT, load_scope

CASES = {
    "public": {"asset": "S1", "markers": ["subchapter_j_applicable", "证据不足"]},
    "fixture": {"asset": "D1", "markers": ["H-01", "P-01", "模拟"]},
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(domain, receipt, events, raw):
    case = CASES[domain]
    run = receipt["run_id"]
    require(re.fullmatch(r"debug-[0-9a-f]{32}", run), "Unexpected run ID")
    snapshot = load_scope(raw, domain)
    digest = sha256(raw).hexdigest()
    sources = {e["evidence_id"]: e for e in snapshot["evidence"]
               if e["asset_version"] == snapshot["active_versions"][e["asset_id"]]}
    expected = {eid for eid, e in sources.items() if e["asset_id"] == case["asset"]}
    records = receipt["records"]
    calls = [(e["tool"], e["status"]) for e in records]
    if domain == "public":
        require(calls == [("check_standard", "pending"), ("search_documents", "not_found")],
                "Expected a single follow-up after a pending check")
    else:
        require(sorted(calls) in [[("search_faultcase", "ok")],
                                  [("search_documents", "ok"), ("search_faultcase", "ok")]],
                "Expected one case lookup and at most one document lookup")
    unique = set()
    summary = []
    hits = set()
    for r in records:
        key = r["request_id"]
        require(re.fullmatch(r"req-[a-f0-9]{16}", key) and key not in unique, "Invalid request ID")
        unique.add(key)
        require([e for e in events if e.get("request_id") == key] == [r], "Audit receipt mismatch")
        require(r["snapshot"] == digest, "Snapshot mismatch")
        ids = []
        for item in r["sources"]:
            eid = item["evidence_id"]
            require(eid in expected and item["asset_id"] == sources[eid]["asset_id"]
                    and item["asset_version"] == sources[eid]["asset_version"], "Evidence mismatch")
            ids.append(eid)
        require(bool(ids) == (r["status"] != "not_found"), "Result does not match its sources")
        hits.update(ids)
        summary.append(dict(tool=r["tool"], status=r["status"], request_id=key, evidence_ids=ids))
    answer = receipt["answer"]
    require(expected and hits == expected == set(re.findall(r"ev-[a-zA-Z0-9]+", answer)),
            "Missing or unexpected citation")
    require(all(term in answer for term in case["markers"]), "Missing required case markers")
    if domain == "public":
        require(any(word in answer for word in ("人工", "专业人员")), "Missing referral marker")
    report = dict(dataset=domain, run_id=run, snapshot=digest, calls=summary,
                  expected_asset=case["asset"], version=snapshot["active_versions"][case["asset"]])
    if "skill" in receipt:
        require(re.fullmatch(f"maintenance-review-{domain}-[a-f0-9]{{8}}", receipt["skill"]),
                "Unexpected Skill domain")
        require(Counter(receipt["tool_names"]) == Counter(e["tool"] for e in records),
                "Tool trace mismatch")
        report["skill"] = receipt["skill"]
        if domain == "public":
            require(receipt["targeted"] is True, "Missing targeted search")
            report["follow_up_field"] = "subchapter_j_applicable"
    return report


def check(domain, request_id, root=ROOT):
    require(re.fullmatch(r"req-[0-9a-f]{16}", request_id), "Invalid request ID")
    receipt = json.loads((root / "logs" / f"agent-{request_id}.json").read_text(encoding="utf8"))
    events = [json.loads(line) for line in (root / "logs" / f"{domain}.jsonl").read_text(
        encoding="utf8").splitlines() if line]
    result = verify(domain, receipt, events, (root / "docs/run" / f"{domain}.json").read_bytes())
    require(result["calls"][0]["request_id"] == request_id, "First request mismatch")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("domain", choices=CASES)
    parser.add_argument("request_id")
    args = parser.parse_args()
    print(json.dumps(check(args.domain, args.request_id), indent=2))
