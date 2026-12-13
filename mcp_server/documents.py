"""Read-only Markdown adapter for the initial Nexent integration."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
from uuid import uuid4

from .tables import TableParser


def digest(value: str) -> str:
    return sha256(value.encode("utf8")).hexdigest()[:16]


def normalize(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


@dataclass(frozen=True)
class Passage:
    asset: str
    version: str
    filename: str
    section: str
    line: int
    column: int
    text: str
    normalized: str

    def evidence(self):
        return {
            "evidence_id": "ev-" + digest(
                f"{self.asset}/{self.version}/{self.line}/{self.column}/{self.text}"
            ),
            "asset_id": self.asset,
            "asset_version": self.version,
            "locator": {"filename": self.filename, "section": self.section,
                        "line": self.line, "column": self.column},
            "excerpt": self.text,
            "review_status": "unreviewed",
        }


def read_passages(path: Path, raw=None):
    if raw is None:
        raw = path.read_bytes()
    version = sha256(raw).hexdigest()[:16]
    asset = "md-" + digest(path.name)
    headings = {}
    for number, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        heading = re.match(r"^\s*(#{1,6})\s+(.+)", line)
        if heading:
            depth = len(heading[1])
            headings = {k: v for k, v in headings.items() if k < depth}
            headings[depth] = heading[2].strip()[:80]
            continue
        if not line.strip() or line.lstrip().startswith(("![", "<img", "data:")):
            continue
        section = " / ".join(headings.values())
        for start in range(0, len(line), 260):
            text = line[start:start + 360]
            norm = normalize(text)
            if len(norm) >= 2:
                yield Passage(asset, version, path.name, section, number, start + 1, text, norm)
            if start + 360 >= len(line):
                break


class Documents:
    def __init__(self, directory: Path):
        files = sorted(p for p in directory.glob("*.md") if p.is_file() and not p.is_symlink())
        self.passages = []
        self.tables = {}
        self.rejected_tables = {}
        for path in files:
            raw = path.read_bytes()
            self.passages.extend(read_passages(path, raw))
            if b"<table" not in raw.lower():
                continue
            parser = TableParser()
            try:
                parser.feed("\n".join(raw.decode("utf-8-sig").splitlines()))
                parser.close()
            except (AssertionError, ValueError):
                # Unsupported HTML must not prevent ordinary Markdown retrieval.
                self.rejected_tables["md-" + digest(path.name)] = [None]
                continue
            asset = "md-" + digest(path.name)
            if parser.rejected:
                self.rejected_tables[asset] = parser.rejected
            self.tables[asset] = (path.name, sha256(raw).hexdigest()[:16], parser.cells)
        self.assets = {p.asset for p in self.passages} | self.tables.keys() | self.rejected_tables.keys()
        if not self.passages and not self.tables:
            raise ValueError("No searchable Markdown in data/documents")

    def search(self, query, equipment_id=None, asset_ids=None, limit=5, table_only=False):
        # No verified equipment mapping yet. Never widen the scope silently.
        q = query.strip() if table_only else normalize(query)
        if len(q) < 2 or len(query) > 100 or not 1 <= limit <= 20:
            raise ValueError("请提供 2 至 100 个有效字符的关键词，limit 限 1 至 20。")
        scope = self.assets if asset_ids is None else self.assets.intersection(asset_ids)
        hits = []
        if table_only and equipment_id is None:
            # Match literal cell contents, preserving punctuation in model and part numbers.
            hits = [cell.evidence(name, asset, version)
                    for asset, (name, version, cells) in self.tables.items() if asset in scope
                    for cell in cells if q in cell.text][:limit]
        elif equipment_id is None and scope:
            keys = {q[i:i+2] for i in range(len(q) - 1)}
            best = {}
            for p in self.passages:
                if p.asset not in scope:
                    continue
                exact = q in p.normalized
                overlap = sum(key in p.normalized for key in keys)
                if not exact and (overlap < 3 or overlap / len(keys) < 0.65):
                    continue
                score = (exact, overlap, p.normalized.startswith(q), q in normalize(p.section))
                key = (p.asset, p.line)
                if key not in best or best[key][0] < score:
                    best[key] = (score, p)
            hits = [p.evidence() for _, p in sorted(
                best.values(), key=lambda item: item[0], reverse=True
            )[:limit]]
        missing = []
        if equipment_id is not None:
            missing.append("equipment_asset_mapping")
        if not scope:
            missing.append("asset_ids")
        if not hits and not missing:
            missing.append("matching_cell" if table_only else "matching_passage")
        warnings = ["仅为资料原文，适用性未经审核。"] if hits else ["未找到符合范围的证据。"]
        if table_only and scope.intersection(self.rejected_tables):
            warnings.append("部分表格结构异常，已跳过，请核对原件。")
        return {
            "request_id": "req-" + uuid4().hex[:16],
            "status": "ok" if hits else "insufficient_evidence",
            "data": {"matches": [
                {"field": "excerpt", "value": e["excerpt"], "evidence_ids": [e["evidence_id"]]}
                for e in hits
            ]},
            "evidence": hits,
            "warnings": warnings,
            "missing_fields": missing,
        }
