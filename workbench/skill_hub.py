"""Run the local, read-only engine Skill and expose versioned Skill sources."""
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from mcp_server.documents import normalize, read_passages
from scripts.deploy_review import TOOLS, package

SKILLS = Path(__file__).resolve().parents[1] / "skills"


class Check(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=100)


def manifest(name):
    folder = SKILLS / name
    text = (folder / "SKILL.md").read_bytes()
    config = (folder / "config.json").read_bytes()
    return dict(name=name, version=sha256(text + b"\0" + config).hexdigest()[:12],
                instructions=text.decode("utf-8-sig"), config=json.loads(config))


def catalog():
    return dict(skills=[manifest(name) for name in
                        ("engine-evidence", "maintenance-review", "knowledge-evolution")],
                packages={domain: package(domain)[0] for domain in ("public", "fixture")},
                tools=sorted(TOOLS))


def verify(library, hits, query, digest):
    """Recover each passage from source bytes, not the search index's text."""
    terms = [normalize(t) for t in query.split()]
    with library.connect() as db:
        if db.execute("SELECT sha256 FROM source").fetchone()[0] != digest:
            raise LookupError
        for hit in hits:
            row = db.execute("""SELECT filename,raw FROM originals JOIN docs USING(asset)
                                WHERE docs.asset=? AND split='train'""", (hit["asset_id"],)).fetchone()
            if row is None:
                raise LookupError
            loc = hit["locator"]
            passage = next((p for p in read_passages(Path(row["filename"]), row["raw"])
                            if (p.line, p.column) == (loc["line"], loc["column"])), None)
            if not passage:
                raise LookupError
            expected = passage.evidence()
            expected["locator"]["split"] = "train"
            expected["match"] = "excerpt" if all(t in passage.normalized for t in terms) else "metadata"
            if hit != expected:
                raise LookupError


def check(library, query):
    start = perf_counter()
    skill = manifest("engine-evidence")
    config = skill["config"]
    limit, maximum = config["limit"], config["max_citations"]
    if (config["dataset"] != "engine" or config["split"] != "train"
            or config["review_status"] != "unreviewed" or not 1 <= maximum <= 3
            or not maximum <= limit <= 10):
        raise HTTPException(409, "轮机 Skill 的范围或引用上限无效。")
    info = library.summary()
    if not info["ready"]:
        raise HTTPException(404, "请先导入本机轮机资料库。")
    prepared = perf_counter()
    try:
        data = library.search(query, split=config["split"], limit=limit)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    searched = perf_counter()
    try:
        verify(library, data["evidence"], query, info["sha256"])
    except (LookupError, UnicodeError):
        raise HTTPException(409, "资料版本或原文定位已变化，请重新检索或重建索引。") from None
    finished = perf_counter()
    return dict(**data, query=query, source=info["sha256"], version=skill["version"],
                train=info["splits"]["train"], limit=limit, maximum=maximum,
                elapsed_ms=[round((end - begin) * 1000, 2) for begin, end in
                            [(start, prepared), (prepared, searched), (searched, finished)]])
