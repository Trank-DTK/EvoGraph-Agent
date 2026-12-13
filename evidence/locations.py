"""Offline source locations. Never fetch images or promote search results."""
import re
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path

from mcp_server.documents import digest, normalize, read_passages
from .bundle import uid


def arguments(port, text, asset_ids=None, limit=5):
    if port not in (8000, 8001, 8002) or not isinstance(text, str):
        raise ValueError("unknown service or invalid query")
    if type(limit) is not int or not 1 <= limit <= (20 if port == 8000 else 100):
        raise ValueError("invalid limit")
    if port == 8000 and (len(normalize(text)) < 2 or len(text) > 100):
        raise ValueError("invalid phrase")
    args = {"query" if port == 8000 else "question": text, "limit": limit}
    if asset_ids is not None:
        if not isinstance(asset_ids, list) or not all(isinstance(i, str) for i in asset_ids):
            raise ValueError("invalid scope")
        args["asset_ids"] = list(asset_ids)
    return args


def locations(port, result):
    """Accept the MCP result envelope. Return retrieval leads only."""
    if result.get("isError") or port not in (8000, 8001, 8002):
        raise ValueError("search failed or unknown service")
    body = result.get("structuredContent", result)
    refs = body["evidence"]
    if port == 8000:
        request = body["request_id"]
        statuses = {"ok", "insufficient_evidence"}
        if any(e["review_status"] != "unreviewed" for e in refs) or body["data"]["matches"] != [
                dict(field="excerpt", value=e["excerpt"], evidence_ids=[e["evidence_id"]]) for e in refs]:
            raise ValueError("unexpected local evidence")
    else:
        request = result["_meta"]["request_id"]
        statuses = {"ok", "pending", "not_found"}
        domain = "public" if port == 8001 else "fixture"
        if (any(e["dataset"] != domain for e in refs) or
                [r["evidence_id"] for r in body["data"]] != [e["evidence_id"] for e in refs]):
            raise ValueError("wrong domain or references")
    status = body["status"]
    if (not request or status not in statuses or (status == "ok" and not refs)
            or (status in {"not_found", "insufficient_evidence"} and refs)):
        raise ValueError("inconsistent search result")
    return dict(port=port, request_id=request, status=status, leads=refs,
                missing_fields=body["missing_fields"], warnings=body["warnings"], retrieval_only=True)


class _Elements(HTMLParser):
    def __init__(self, emit):
        super().__init__()
        self.emit = emit
        self.table = 0
        self.inside = False
        self.cell = None
        self.in_row = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img":
            self.emit("image", self.getpos(), attrs.get("alt") or "", src=attrs.get("src"))
        if tag == "table":
            if self.inside:
                raise ValueError("nested table")
            self.table += 1
            self.inside, self.row, self.until = True, 0, {}
        elif tag == "tr" and self.inside:
            if self.in_row:
                raise ValueError("unclosed row")
            self.row += 1
            self.column, self.in_row = 1, True
        elif tag in ("td", "th") and self.inside:
            if not self.in_row or self.cell:
                raise ValueError("invalid cell")
            height, width = (int(attrs.get(k, "1")) for k in ("rowspan", "colspan"))
            if not (1 <= height <= 1000 and 1 <= width <= 1000):
                raise ValueError("invalid span")
            while self.until.get(self.column, 0) >= self.row:
                self.column += 1
            for col in range(self.column, self.column + width):
                if self.until.get(col, 0) >= self.row:
                    raise ValueError("overlap")
                self.until[col] = self.row + height - 1
            self.cell = dict(table=self.table, row=self.row, grid_column=self.column,
                             rowspan=height, colspan=width, tag=tag)
            self.pos, self.parts = self.getpos(), []
            self.column += width

    def handle_data(self, data):
        if self.cell:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if not self.inside:
            return
        if tag in ("td", "th"):
            if not self.cell or tag != self.cell["tag"]:
                raise ValueError("invalid cell close")
            self.emit("cell", self.pos, "".join(self.parts).strip(), **self.cell)
            self.cell = None
        elif tag in ("tr", "table"):
            if self.cell or (tag == "table" and self.in_row):
                raise ValueError("incomplete row")
            self.in_row = False
            if tag == "table":
                if max(self.until.values(), default=0) > self.row:
                    raise ValueError("span exceeds table")
                self.inside = False


def scan(path):
    path = Path(path)
    if path.suffix.lower() != ".md" or path.is_symlink() or not path.is_file():
        raise ValueError("expected one Markdown file")
    raw = path.read_bytes()
    asset, version = "md-" + digest(path.name), sha256(raw).hexdigest()[:16]
    rows = [dict(p.evidence(), kind="passage") for p in read_passages(path)]
    if path.read_bytes() != raw or any(r["asset_version"] != version for r in rows):
        raise ValueError("source changed")
    sections, headings = {}, {}

    def emit(kind, pos, excerpt, **details):
        line, offset = pos
        loc = dict(filename=path.name, section=sections[line], line=line, column=offset+1, **details)
        rows.append(dict(kind=kind, asset_id=asset, asset_version=version, locator=loc,
                         evidence_id=uid("loc", asset, version, kind, loc),
                         excerpt=excerpt, review_status="unreviewed"))

    parser = _Elements(emit)
    fence = None
    for n, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker or fence:
            if marker:
                if not fence:
                    fence = marker[1]
                elif marker[1].startswith(fence):
                    fence = None
            parser.feed("\n")
            continue
        heading = re.match(r"^\s*(#{1,6})\s+(.+)", line)
        if heading:
            depth = len(heading[1])
            headings = {k: v for k, v in headings.items() if k < depth}
            headings[depth] = heading[2].strip()[:80]
        sections[n] = " / ".join(headings.values())
        for match in re.finditer(r"!\[([^\]]*)\]\(([^()\s]+)\)", line):
            emit("image", (n, match.start()), match[1], src=match[2])
        parser.feed(line + "\n")
    parser.close()
    if parser.inside:
        raise ValueError("incomplete table")
    return sorted(rows, key=lambda r: (r["locator"]["line"], r["locator"]["column"]))
