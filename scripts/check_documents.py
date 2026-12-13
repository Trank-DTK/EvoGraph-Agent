"""Check nine versioned private Markdown sources locally or via the Windows MCP service."""
import argparse
from hashlib import sha256
from ipaddress import IPv4Address
import json
import re
import socket

from dotenv import dotenv_values
import httpx

from mcp_server.documents import Documents, digest
from scripts.check_mcp import ROOT, require, rpc

# One scoped direct-quotation probe per source. Changes to source bytes require a new review.
CASES = {
    "md-ae8fec59c16c0081": ("219877fb4eb1736b", "雨刮器不动作", 15),
    "md-a112dbc6217f902f": ("ef9970414d54ad97", "气缸套穴蚀", 19),
    "md-2727ec507207efef": ("2acd10ec6b05a057", "冷却系统", 37),
    "md-6baa0f99ed80e7b1": ("3772ad5a5f41c7bb", "气阀漏气", 11),
    "md-dec5042bc37729dd": ("65a1cfe328e6b565", "突然熄火", 5),
    "md-fd06c90f43300135": ("41cb80a95defd9d9", "液压系统工作介质", 55),
    "md-735ce8e375b186fe": ("1ecb36a88304760d", "执行元件", 7),
    "md-69f91dcaf6b26454": ("e0ace6356a072b0b", "传统故障诊断法", 9),
    "md-80a5397c6777016c": ("ed479346164ff2ad", "船舶舵机按驱动动力", 7),
}


def inventory(directory, cases):
    files = {}
    for path in directory.glob("*.md"):
        asset = "md-" + digest(path.name)
        if asset not in cases:
            continue
        require(not path.is_symlink() and path.is_file() and asset not in files, "Invalid local source")
        raw = path.read_bytes()
        version, term, line = cases[asset]
        require(sha256(raw).hexdigest()[:16] == version, f"Version changed for {asset}")
        text = raw.decode("utf-8-sig")
        lines = text.splitlines()
        require(1 <= line <= len(lines) and term in lines[line-1], f"Check reference line for {asset}")
        files[asset] = (path.name, lines[line-1], dict(
            headings=len(re.findall(r"(?m)^[ \t]*#{1,6}[ \t]+", text)),
            html_tables=len(re.findall(r"(?i)<table\b", text)),
            external_images=len(re.findall(r"(?i)!\[[^\]]*\]\(https?://", text)),
            suspect_lines=[i for i, s in enumerate(lines, 1) if re.search(r"[\x80-\x9f\ufffd]", s)]))
    require(files.keys() == cases.keys(), "Missing versioned Markdown sources")
    return files


def check_hit(asset, case, source, reply):
    version, term, line = case
    name, original, info = source
    require(reply["status"] == "ok" and len(reply["evidence"]) == 1, f"No unique hit for {asset}")
    hit = reply["evidence"][0]
    loc = hit["locator"]
    excerpt = hit["excerpt"]
    require(loc["filename"] == name and loc["line"] == line and loc["column"] == 1
            and term in excerpt and original[:360] == excerpt, f"Incorrect source location for {asset}")
    eid = "ev-" + digest(f"{asset}/{version}/{line}/1/{excerpt}")
    require(hit["asset_id"] == asset and hit["asset_version"] == version and hit["evidence_id"] == eid
            and hit["review_status"] == "unreviewed", f"Incorrect evidence metadata for {asset}")
    require(reply["data"]["matches"] == [dict(field="excerpt", value=excerpt, evidence_ids=[eid])],
            "Document response differs from its evidence")
    return dict(asset_id=asset, asset_version=version, evidence_id=eid, line=line, column=1, **info)


def verify(directory, search, cases=CASES, audit=None):
    files = inventory(directory, cases)
    results, requests = [], {}

    def record(reply, expected_sources, status):
        key = reply["request_id"]
        require(re.fullmatch(r"req-[0-9a-f]{16}", key) and key not in requests, "Invalid request ID")
        requests[key] = (expected_sources, status)
        return key

    for asset, case in cases.items():
        reply = search(query=case[1], asset_ids=[asset], limit=1)
        row = check_hit(asset, case, files[asset], reply)
        if audit:
            source = {k: row[k] for k in ("asset_id", "asset_version", "evidence_id", "line", "column")}
            row["request_id"] = record(reply, [source], "ok")
        # An explicit empty allowlist must not silently fall back to all documents.
        denied = search(query=case[1], asset_ids=[], limit=1)
        require(denied["status"] == "insufficient_evidence" and denied["evidence"] == []
                and denied["data"]["matches"] == [] and denied["missing_fields"] == ["asset_ids"],
                "Expected an empty result for an empty asset scope")
        if audit:
            row["empty_scope_request_id"] = record(denied, [], "insufficient_evidence")
        results.append(row)
    if audit:
        with audit.open(encoding="utf8") as stream:
            events = [json.loads(s) for s in stream if s.strip()]
        for key, (sources, status) in requests.items():
            rows = [r for r in events if r.get("request_id") == key]
            require(len(rows) == 1 and rows[0]["tool"] == "search_documents"
                    and rows[0]["status"] == status and rows[0]["sources"] == sources,
                    f"MCP audit mismatch for {key}")
    return dict(mode="mcp" if audit else "offline", verified=len(results),
                empty_scope_checks=len(results), sources=results)


def run(host):
    folder = ROOT / "data/documents"
    if host is None:
        return verify(folder, Documents(folder).search)
    require(host.is_private and not host.is_unspecified and not host.is_link_local, "Expected local address")
    with socket.socket() as probe:
        probe.bind((str(host), 0))
    token = dotenv_values(ROOT / ".env").get("MCP_TOKEN")
    require(token and len(token) >= 32, "Missing local MCP token")
    with httpx.Client(base_url=f"http://{host}:8000", trust_env=False, timeout=15) as client:
        client.headers.update({"Authorization": "Bearer " + token,
                               "Accept": "application/json, text/event-stream"})
        require([t["name"] for t in rpc(client, "tools/list", {})["tools"]] == ["search_documents"],
                "Unexpected document service")

        def search(**kwargs):
            result = rpc(client, "tools/call", dict(name="search_documents", arguments=kwargs))
            require(not result.get("isError"), "Document MCP query failed")
            return result["structuredContent"]

        return verify(folder, search, audit=ROOT / "logs/search.jsonl")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=IPv4Address, help="Local Windows WSL adapter IPv4 for live MCP checks")
    print(json.dumps(run(parser.parse_args().host), indent=2))
