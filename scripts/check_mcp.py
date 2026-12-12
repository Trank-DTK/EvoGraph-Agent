"""Exercise the running MCP services from Windows. No external model call."""
import argparse
from pathlib import Path
from ipaddress import IPv4Address
import json

from dotenv import dotenv_values
import httpx

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def rpc(client, method, params):
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1,
                                         "method": method, "params": params})
    response.raise_for_status()
    return response.json()["result"]


def run(host, local):
    require(host.is_private and not host.is_unspecified and not host.is_link_local,
            "Expected the local WSL adapter address")
    import socket
    with socket.socket() as probe:
        probe.bind((str(host), 0))
    env = dotenv_values(ROOT / ".env")
    token = env["MCP_TOKEN" if local else "MCP_PUBLIC_TOKEN"]
    require(token and len(token) >= 32, "Missing token")
    url = f"http://{host}:{8000 if local else 8001}"
    with httpx.Client(base_url=url, trust_env=False, timeout=20) as client:
        require(client.get("/mcp").status_code == 401, "Anonymous access is not blocked")
        client.headers.update({"Authorization": "Bearer " + token,
                               "Accept": "application/json, text/event-stream"})
        rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "EvoGraph", "version": "1"}})
        client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).raise_for_status()
        exposed = {t["name"] for t in rpc(client, "tools/list", {})["tools"]}
        expected = {"search_documents"}
        if not local:
            expected.update({"search_faultcase", "check_standard"})
        require(exposed == expected, "Unexpected tools")

        def call(name, **args):
            return rpc(client, "tools/call", {"name": name, "arguments": args})

        if local:
            result = call("search_documents", query="传统故障诊断法", limit=1)["structuredContent"]
            e = result["evidence"][0]
            require(e["locator"]["line"] == 9 and "经验诊断法" in e["excerpt"], "Unexpected excerpt")
            missing = call("search_documents", query="传统故障诊断法", asset_ids=[])["structuredContent"]
            require(missing["status"] == "insufficient_evidence" and not missing["evidence"], "Scope leak")
            print("Local Markdown: line 9 and missing evidence OK")
            return
        sample = call("search_documents", question="Columbia", roles=["observation"], asset_ids=["N2"])
        rows = sample["structuredContent"]["evidence"]
        reference = json.loads((ROOT / "docs/run/public.json").read_text(encoding="utf-8-sig"))
        require(rows == [e for e in reference["evidence"] if e["asset_id"] == "N2"]
                and len(rows) == 2, "N2 evidence mismatch")
        require(call("search_faultcase", device="Columbia")["structuredContent"]["status"] == "ok",
                "Missing public case")
        rule = call("check_standard", object_type="SwitchboardBreaker", version="2024-10-01",
                    item="nameplate", facts={}, standard_id="46 CFR")["structuredContent"]
        require(rule["status"] == "pending" and "subchapter_j_applicable" in rule["missing_fields"],
                "Unexpected scope check")
        require(call("search_documents", asset_ids=["D4"])["structuredContent"]["status"] == "not_found",
                "Unexpected fixture match")
        invalid = call("search_documents", limit=0)
        require(invalid["isError"] and "req-" in invalid["content"][0]["text"], "Invalid input accepted")
        print("Public: N2, history, pending, not_found, invalid input OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=IPv4Address, required=True, help="Local WSL adapter IPv4")
    parser.add_argument("--local-documents", action="store_true")
    options = parser.parse_args()
    run(options.host, options.local_documents)
