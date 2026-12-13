"""Reconcile saved Nexent table conversations with MCP audit rows. No network calls."""
import argparse
import json
import re

from mcp_server.documents import digest
from scripts.check_review import require
from scripts.check_tables import PROBES, ROOT


def verify(receipt, events, expected, term):
    run = receipt["run_id"]
    require(re.fullmatch(r"debug-[0-9a-f]{32}", run), "Malformed run ID")
    require(f"query 为「{term}」" in receipt["question"], "Question and tool input differ")
    args = dict(query=term, asset_ids=[expected["asset_id"]], table_only=True, limit=1)
    require(receipt["calls"] == [dict(tool="search_documents", args=args)]
            and receipt["calls"][0]["args"]["table_only"] is True
            and type(receipt["calls"][0]["args"]["limit"]) is int
            and not receipt["errors"], "Unexpected tool call or runtime error")
    row, = receipt["rows"]
    key = row["request_id"]
    require(re.fullmatch(r"req-[0-9a-f]{16}", key) and [e for e in events if e.get("request_id") == key] == [row],
            "Missing, duplicate or inconsistent MCP record")
    require(row["status"] == "ok" and row["tool"] == "search_documents" and row.get("table_only") is True
            and row["sources"] == [expected], "Wrong source, coordinates or version")
    answer = receipt["answer"].strip()
    if answer:
        # Match the whole answer. Only the known provenance note may follow the citation.
        citation = (rf"原文\s*「{re.escape(term)}」，\s*证据\s*{re.escape(expected['evidence_id'])}，"
                    rf"\s*表\s*{expected['table']}，\s*表内第\s*{expected['row']}\s*行第\s*{expected['col']}\s*列，"
                    rf"\s*源文件第\s*{expected['line']}\s*行第\s*{expected['column']}\s*列。")
        note = (rf"（request_id：{re.escape(key)}；源文件：(?P<name>[^；\r\n]+)；"
                r"命中字段：excerpt，仅命中符号本身，未作任何设备判断。）")
        match = re.fullmatch(citation + rf"(?:\s*{note})?", answer)
        require(match is not None, "Answer does not match the complete citation format")
        if match["name"]:
            require("md-" + digest(match["name"]) == expected["asset_id"], "Wrong source filename")
    return dict(run_id=run, request_id=key, query=term, evidence_id=expected["evidence_id"],
                tool_status="ok", answer_status="matched" if answer else "empty")


def check(run_ids, root=ROOT):
    logs = root / "logs"
    events = [json.loads(s) for s in (logs / "search.jsonl").read_text(encoding="utf8").splitlines() if s]
    archived = json.loads((root / "docs/run/a2-tables.json").read_bytes())["probes"]
    cases = {probe[1]: source for probe, source in zip(PROBES, archived, strict=True)
             if probe[1] in ("°C", "5*")}
    results = []
    for run in run_ids:
        require(re.fullmatch(r"debug-[0-9a-f]{32}", run), "Invalid debug run ID")
        record = json.loads((logs / f"table-{run}.json").read_bytes())
        require(record["run_id"] == run, "Receipt filename mismatch")
        call, = record["calls"]
        term = call["args"]["query"]
        require(term in cases, "Unexpected probe")
        results.append(verify(record, events, cases[term], term))
    require(len({r["request_id"] for r in results}) == len(results), "Repeated request")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="*", help="Local debug IDs in execution order. Defaults to saved examples.")
    args = parser.parse_args()
    if args.runs:
        report = check(args.runs)
    else:
        reference = json.loads((ROOT / "docs/run/a2-table-dialogues.json").read_bytes())
        report = check([item["run_id"] for item in reference])
        require(report == reference, "Saved dialogue summary differs from local receipts")
    print(json.dumps(report, ensure_ascii=False, indent=2))
