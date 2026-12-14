"""Build the local, read-only marine engine library from All_data.zip."""
import argparse
import hashlib
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from mcp_server.documents import normalize, read_passages
from mcp_server.engine_library import DATABASE, SPLITS


def build(archive: Path, target: Path = DATABASE):
    """Read members in memory. Never extract paths or overwrite a working index on error."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if archive.resolve() == target.resolve():
        raise ValueError("输入和输出不能相同")
    counts = dict.fromkeys(SPLITS, 0)
    size = total = 0
    with archive.open("rb") as stream, tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        dest = Path(tmp) / "library.sqlite"
        # Chinese Windows ZIP tools often omit the UTF-8 flag. ZIP still honors it when set.
        with ZipFile(stream, metadata_encoding="gb18030") as z, closing(sqlite3.connect(dest)) as db, db:
            db.executescript("""
                CREATE TABLE source (sha256 TEXT, passages INTEGER);
                CREATE TABLE docs (asset TEXT PRIMARY KEY, split TEXT, filename TEXT,
                                   version TEXT, title_key TEXT);
                CREATE TABLE originals (asset TEXT PRIMARY KEY, raw BLOB);
                CREATE TABLE passages (asset TEXT, line INTEGER, col INTEGER, section TEXT,
                                       text TEXT, normalized TEXT, section_key TEXT,
                                       PRIMARY KEY (asset,line,col));
            """)
            for info in sorted(z.infolist(), key=lambda f: f.filename):
                if info.is_dir() or not info.filename.lower().endswith(".md"):
                    continue
                parts = info.filename.replace("\\", "/").split("/")
                if parts[:1] == ["All_data"]:
                    parts = parts[1:]
                if len(parts) != 2 or parts[0] not in SPLITS or ":" in parts[1]:
                    raise ValueError(f"无法识别分组或文件名 {info.filename}")
                split, name = parts
                size += info.file_size
                if info.file_size > 2_000_000 or size > 100_000_000 or sum(counts.values()) >= 10000:
                    raise ValueError("超出本地资料库导入上限")
                raw = z.read(info)
                rows = list(read_passages(Path(name), raw))
                if not rows:
                    raise ValueError(f"没有可检索正文 {name}")
                first = rows[0]
                # The existing Markdown adapter identifies an asset by its base name.
                if db.execute("SELECT 1 FROM docs WHERE asset=?", (first.asset,)).fetchone():
                    raise ValueError(f"存在重名资料，不能合并分组 {name}")
                db.execute("INSERT INTO docs VALUES(?,?,?,?,?)",
                           (first.asset, split, name, first.version, normalize(name[:-3])))
                db.execute("INSERT INTO originals VALUES(?,?)", (first.asset, raw))
                db.executemany("INSERT INTO passages VALUES(?,?,?,?,?,?,?)",
                               ((p.asset, p.line, p.column, p.section, p.text, p.normalized,
                                 normalize(p.section)) for p in rows))
                counts[split] += 1
                total += len(rows)
            if not all(counts.values()):
                raise ValueError("需要 train、val、test 三个分组的 Markdown 文件")
            db.execute("INSERT INTO source VALUES(?,?)", (checksum, total))
        dest.replace(target)
    return {"sha256": checksum, "documents": sum(counts.values()), "splits": counts, "passages": total}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(build(parser.parse_args().archive))
