"""Check private HTML cell coordinates via in-process MCP, with no external model or server."""
from html import unescape
import json
import re
from pathlib import Path
import secrets
import tempfile

from starlette.testclient import TestClient

from mcp_server.documents import Documents
from mcp_server.server import create_app
from scripts.check_documents import CASES
from scripts.check_mcp import ROOT, require, rpc

# Asset, literal phrase, table, row, logical column, column span, source line, source column.
PROBES = [
    ("md-2727ec507207efef", "气缸与活塞", 1, 2, 1, 1, 21, 57),
    ("md-6baa0f99ed80e7b1", "18.2", 1, 2, 1, 1, 59, 137),
    ("md-735ce8e375b186fe", "动作类", 1, 2, 1, 1, 7, 43),
    ("md-69f91dcaf6b26454", "基本事件", 1, 2, 2, 1, 128, 71),
    ("md-69f91dcaf6b26454", "第2部分", 6, 1, 3, 2, 1462, 37),
    ("md-69f91dcaf6b26454", "°C", 33, 7, 6, 1, 2160, 624),
    ("md-69f91dcaf6b26454", "5*", 69, 6, 1, 1, 7675, 349),
]


def check(folder):
    docs = Documents(folder)
    require(not docs.rejected_tables, "Malformed tables found")
    require(set(docs.tables) == {p[0] for p in PROBES}, "Table sources changed")
    total = 0
    cells = []
    for asset, (name, version, entries) in docs.tables.items():
        require(version == CASES[asset][0], "Source version changed")
        lines = (folder / name).read_text(encoding="utf-8-sig").splitlines()
        total += len({e.table for e in entries})
        text = "\n".join(lines)
        starts = [0] + [m.end() for m in re.finditer("\n", text)]
        # Independent check for these pinned files, including cells crossing a source line.
        raw_cells = re.finditer(r"<td\b[^>]*>(.*?)</td>", text, re.S)
        for e, raw in zip(entries, raw_cells, strict=True):
            require(starts[e.line-1] + e.column - 1 == raw.start()
                    and unescape(raw[1]).strip() == e.text, f"Source cell mismatch at {e.line}:{e.column}")
        cells.extend(entries)
    require(total == 106 and len(cells) == 6737, "Unexpected table inventory")
    token = secrets.token_hex(32)
    hits = []
    with tempfile.TemporaryDirectory() as temp:
        log = Path(temp) / "audit.jsonl"
        with TestClient(create_app(folder, token, log)) as client:
            client.headers.update({"Authorization": "Bearer " + token, "Accept": "application/json, text/event-stream"})
            for asset, term, table, row, col, width, line, column in PROBES:
                params = dict(query=term, table_only=True, asset_ids=[asset], limit=1)
                out = rpc(client, "tools/call", dict(name="search_documents", arguments=params))["structuredContent"]
                hit, = out["evidence"]
                expected = dict(table=table, row=row, col=col, colspan=width, rowspan=1, line=line, column=column)
                require(hit["asset_id"] == asset and hit["asset_version"] == CASES[asset][0]
                        and term in hit["excerpt"] and all(hit["locator"][k] == v for k, v in expected.items()),
                        "Unexpected table match")
                hits.append(dict(expected, asset_id=asset, asset_version=hit["asset_version"],
                                 evidence_id=hit["evidence_id"]))
        events = [json.loads(line) for line in log.read_text(encoding="utf8").splitlines()]
        require([e["sources"] for e in events] == [[hit] for hit in hits], "Audit mismatch")
    return dict(tables=total, cells=len(cells), empty=sum(not e.text for e in cells),
                merged=sum(e.rowspan * e.colspan > 1 for e in cells),
                positions=sum(e.rowspan * e.colspan for e in cells), probes=hits)


if __name__ == "__main__":
    print(json.dumps(check(ROOT / "data/documents"), indent=2))
