"""Local full-text lookup. Reuse private Markdown evidence coordinates and IDs."""
import sqlite3
from contextlib import closing
from pathlib import Path

from .documents import Passage, normalize

DATABASE = Path(__file__).resolve().parents[1] / "data_local" / "engine.sqlite"
SPLITS = ("train", "val", "test")


class EngineLibrary:
    def __init__(self, path=DATABASE):
        self.path = path

    def connect(self):
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        return closing(db)

    def summary(self):
        if not self.path.is_file():
            return {"ready": False}
        with self.connect() as db:
            counts = dict(db.execute("SELECT split, count(*) FROM docs GROUP BY split"))
            return dict(ready=True, documents=sum(counts.values()), splits=counts,
                        **db.execute("SELECT * FROM source").fetchone())

    def original(self, asset, version, split):
        with self.connect() as db:
            row = db.execute("""SELECT raw FROM originals JOIN docs USING(asset)
                                WHERE asset=? AND version=? AND split=?""",
                             (asset, version, split)).fetchone()
        if row is None:
            raise LookupError("资料版本已变更，请重新检索。")
        return row["raw"].decode("utf-8-sig").splitlines()

    def search(self, query, split="train", limit=10, offset=0):
        terms = list(dict.fromkeys(filter(None, map(normalize, query.split()))))
        if len(normalize(query)) < 2 or len(query) > 100 or len(terms) > 6:
            raise ValueError("请输入 2 至 100 个有效字符，最多 6 个关键词。")
        if split not in (*SPLITS, "all") or not 1 <= limit <= 20 or offset < 0:
            raise ValueError("分组或分页参数无效。")
        # Rank a matching passage above a filename-only hit. Each document gets one result.
        params = {f"t{i}": t for i, t in enumerate(terms)}
        tests = [f"instr(normalized,:{k})>0" for k in params]
        where = " AND ".join(f"({test} OR instr(title_key,:{k}) OR instr(section_key,:{k}))"
                             for k, test in zip(params, tests))
        score = " + ".join(f"({test})" for test in tests)
        title = " + ".join(f"(instr(title_key,:{k})>0)" for k in params)
        sql = f"""
            WITH ranked AS (
                SELECT p.rowid AS pid, asset, ({score}) AS hits, ({title}) AS title_hits,
                       row_number() OVER (PARTITION BY asset ORDER BY ({score}) DESC, line, col) AS rn
                FROM docs JOIN passages p USING(asset)
                WHERE (:split='all' OR split=:split) AND {where}
            )
            SELECT p.*, d.filename, d.version, d.split, hits, title_hits, count(*) OVER () AS total
            FROM ranked r JOIN passages p ON p.rowid=r.pid JOIN docs d ON d.asset=p.asset
            WHERE rn=1 ORDER BY hits DESC, title_hits DESC, d.filename LIMIT :limit OFFSET :offset
        """
        with self.connect() as db:
            rows = db.execute(sql, dict(params, split=split, limit=limit, offset=offset)).fetchall()
        evidence = []
        for r in rows:
            item = Passage(r["asset"], r["version"], r["filename"], r["section"], r["line"],
                           r["col"], r["text"], r["normalized"]).evidence()
            item["locator"]["split"] = r["split"]
            item["match"] = "excerpt" if r["hits"] == len(terms) else "metadata"
            evidence.append(item)
        return {"total": rows[0]["total"] if rows else 0, "evidence": evidence}
