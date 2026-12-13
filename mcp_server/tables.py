"""Source coordinates for rectangular HTML tables in private Markdown. No network or rendering."""
from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
import re


@dataclass(frozen=True)
class Cell:
    table: int
    row: int
    col: int
    rowspan: int
    colspan: int
    line: int
    column: int
    text: str

    def evidence(self, name, asset, version):
        key = f"{asset}/{version}/table/{self.table}/{self.row}/{self.col}"
        locator = dict(filename=name, line=self.line, column=self.column, table=self.table,
                       row=self.row, col=self.col, rowspan=self.rowspan, colspan=self.colspan)
        return dict(asset_id=asset, asset_version=version, locator=locator, excerpt=self.text,
                    evidence_id="ev-" + sha256(key.encode()).hexdigest()[:16], review_status="unreviewed")


class TableParser(HTMLParser):
    """Commit cells only after checking the entire table. Retain empty cells for alignment."""

    def __init__(self):
        super().__init__()
        self.number = self.depth = 0
        self.cells = []
        self.rejected = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            if self.depth > 1:
                self.bad = True
                return
            self.number += 1
            self.bad = self.in_row = False
            self.row = self.width = 0
            self.tag = None
            self.pending = []
            self.until = {}  # last occupied row per column, including rowspan
            return
        if self.depth != 1 or self.bad:
            return
        if tag == "tr":
            self.bad = self.in_row
            self.in_row = True
            self.row += 1
            self.col = 1
        elif tag in ("td", "th"):
            if not self.in_row or self.tag is not None:
                self.bad = True
                return
            spans = {}
            for key, value in attrs:
                if key in ("rowspan", "colspan"):
                    if key in spans or not re.fullmatch(r"[1-9][0-9]{0,2}", value or ""):
                        self.bad = True
                        return
                    spans[key] = int(value)
            height, width = spans.get("rowspan", 1), spans.get("colspan", 1)
            while self.until.get(self.col, 0) >= self.row:
                self.col += 1
            columns = range(self.col, self.col + width)
            if self.col + width > 1025 or any(self.until.get(i, 0) >= self.row for i in columns):
                self.bad = True
                return
            for i in columns:
                self.until[i] = self.row + height - 1
            line, offset = self.getpos()
            self.origin = (self.number, self.row, self.col, height, width, line, offset + 1)
            self.tag, self.parts = tag, []
            self.col += width
        elif tag == "br" and self.tag:
            self.parts.append("\n")
        elif tag not in ("thead", "tbody", "tfoot", "b", "strong", "em", "i", "span", "sup", "sub"):
            self.bad = True

    def handle_data(self, data):
        if self.depth == 1 and not self.bad and self.tag:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "table":
            self.depth -= 1
            if not self.depth:
                if self.bad or self.in_row or not self.pending or max(self.until.values()) > self.row:
                    self.rejected.append(self.number)
                else:
                    self.cells.extend(self.pending)
        elif self.depth == 1 and not self.bad:
            if tag in ("td", "th"):
                if self.tag != tag:
                    self.bad = True
                    return
                self.pending.append(Cell(*self.origin, "".join(self.parts).strip()))
                self.tag = None
            elif tag == "tr":
                if self.row == 1:
                    self.width = len(self.until)
                self.bad = (not self.in_row or self.tag is not None or not self.width
                            or len(self.until) != self.width or min(self.until.values()) < self.row)
                self.in_row = False

    def close(self):
        super().close()
        if self.depth:
            self.rejected.append(self.number)
