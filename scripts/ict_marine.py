"""Build an isolated public exhibition graph. Never write to the published graph."""
import argparse
import base64
import csv
import io
import json
from collections import Counter
from pathlib import Path

from data_pipeline.parsers import sha, standards
from evidence.bundle import build as build_bundle, uid
from evidence.tools import EvidenceTools
from scripts.c1_review import N4_SHA, REVIEW, reviewed_sources

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "ict-marine"
VERSION = "digest-1"
LOCK = {
    "cases.csv": "9a26619e71373fe6539657f68d4cfb4ef7d5e9765f3bc047d5a4ccbf8427b0f5",
    "sections.json": "5c491ef9368e9439169e0b4b280e0ee8394e841f39e1851cf2274f7e24bcbcdc",
    "sources.json": "35fca68557056effe43e98c41fe79163d86180ff1cea47029560407946c7269e",
    "photos.json": "4bb8d95a23a5011145fbb04e0987f80786ecc81859e9bc85926d508eba731147",
}
# Column, relationship, target type and source location on the case's first page.
COLUMNS = {
    "vessel": ("NAMES_VESSEL", "VesselName", "title"),
    "category": ("CLASSIFIED_AS", "CasualtyType", "category heading"),
    "group": ("INVOLVES_GROUPS", "VesselGroups", "VESSEL GROUP(S)"),
    "location": ("OCCURRED_AT", "Location", "LOCATION"),
    "date": ("OCCURRED_ON", "EventDate", "CASUALTY DATE(S)"),
    "report": ("DOCUMENTED_IN", "Report", "REPORT NUMBER"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_data(root):
    files = {}
    for file, expected in LOCK.items():
        raw = (root / file).read_bytes().replace(b"\r\n", b"\n")
        require(sha(raw) == expected, "snapshot mismatch: " + file)
        files[file] = raw.decode("utf8")
    cases = list(csv.DictReader(io.StringIO(files["cases.csv"]), strict=True))
    return cases, json.loads(files["photos.json"]), json.loads(files["sources.json"]), files["sections.json"]


def photo_bytes(root, photo):
    raw = (root / "images" / photo["file"]).read_bytes()
    require(sha(raw) == photo["sha256"], "photo mismatch: " + photo["file"])
    return raw


def build(root=DATA):
    cases, photos, sources, cards = read_data(root)
    records, nodes, edges = {}, {}, {}
    versions = {k: VERSION for k in sources}
    versions["part111.xml"] = "2024-10-01"

    def evidence(asset, loc, label, fields, role="document", modality="text"):
        version = versions[asset]
        key = uid("ev", "public", asset, version, loc)
        require(key not in records, "duplicate locator")
        url = sources[asset]["url"]
        if "page" in loc:
            require(0 < loc["page"] <= sources[asset]["pages"], "page out of range")
            url += "#page=" + str(loc["page"])
        records[key] = dict(evidence_id=key, asset_id=asset, asset_version=version,
                            source_uri=url, dataset="public", modality=modality, locator=loc,
                            role=role, excerpt=label, fields=fields,
                            review_status="pending" if role == "standard" else "source_checked")
        return key

    def node(kind, label, eid):
        key = uid("ent", "ict", kind, label)
        obj = nodes.setdefault(key, dict(entity_id=key, type=kind, name=label, evidence_ids=[]))
        if eid not in obj["evidence_ids"]:
            obj["evidence_ids"].append(eid)
        return key

    def link(case, kind, target, label, eid):
        left, right = node("Investigation", case, eid), node(target, label, eid)
        key = uid("rel", left, kind, right)
        require(key not in edges, "duplicate relationship")
        edges[key] = dict(relation_id=key, source_entity_id=left, target_entity_id=right,
                          type=kind, status="candidate", ontology_version=None, conditions={}, evidence_ids=[eid])

    index = {}
    for line, row in enumerate(cases, 2):
        case = row["case_id"]
        require(case not in index and all(row[k] for k in COLUMNS), "incomplete or duplicate case")
        index[case] = row
        for col, (kind, target, label) in COLUMNS.items():
            value = row[col]
            fields = {col: value, "investigation": case}
            if col == "vessel":
                fields.update(device=value, symptom=row["category"], reference=case)
            loc = dict(page=int(row["page"]), field=label, investigation=case, row=line, column=col)
            eid = evidence(row["source"], loc, value, fields, "fault" if col == "vessel" else "document")
            link(case, kind, target, value, eid)
        if row["finding"]:
            loc = dict(page=int(row["finding_page"]), field="PROBABLE CAUSE", investigation=case,
                       row=line, column="finding")
            evidence(row["source"], loc, row["finding"], dict(investigation=case, topic=row["topic"]))
    seen = set()
    for photo in photos:
        case = photo["case_id"]
        require(photo["sha256"] not in seen and case in index and index[case]["source"] == photo["source"],
                "duplicate or unlinked image")
        seen.add(photo["sha256"])
        photo_bytes(root, photo)
        loc = dict(page=photo["page"], box_pt=photo["box_pt"], investigation=case, file=photo["file"])
        eid = evidence(photo["source"], loc, photo["title"], dict(investigation=case), modality="image")
        link(case, "HAS_PHOTO", "Photograph", photo["file"], eid)
    for loc, label, card in standards(cards, "2024-10-01"):
        loc["xpath"] = card["source_xpath"]
        eid = evidence("part111.xml", loc, label, card, "standard")
        node("RegulatorySection", card["clause"], eid)
    return dict(schema="ict-marine/1", dataset="public", aliases={}, active_versions=versions, sources=sources,
                cases=cases, photos=photos, sections=json.loads(cards), evidence=list(records.values()),
                entities=list(nodes.values()), relations=list(edges.values()))


def verify(pack):
    # Rebuild from pinned inputs. Matching references inside a modified export are insufficient.
    for field, expected in build().items():
        require(json.dumps(pack.get(field), sort_keys=True) == json.dumps(expected, sort_keys=True),
                "ICT snapshot mismatch: " + field)
    return check_graph(pack)


def check_graph(pack):
    tools = EvidenceTools(pack)
    records = {e["evidence_id"]: e for e in pack["evidence"]}
    nodes = {n["entity_id"]: n for n in pack["entities"]}
    rows = {r["case_id"]: r for r in pack["cases"]}
    images = {p["file"]: p for p in pack["photos"]}
    actual = set()
    for edge in pack["relations"]:
        left = nodes[edge["source_entity_id"]]
        right = nodes[edge["target_entity_id"]]
        eid, = edge["evidence_ids"]
        src = records[eid]
        case = left["name"]
        loc = src["locator"]
        require(left["type"] == "Investigation" and case == loc["investigation"] and
                eid in left["evidence_ids"] and eid in right["evidence_ids"] and
                src["asset_id"] == rows[case]["source"] and edge["status"] == "candidate",
                "source binding mismatch")
        if edge["type"] == "HAS_PHOTO":
            image = images[loc["file"]]
            require(image["case_id"] == case and image["page"] == loc["page"]
                    and right["name"] == image["file"], "wrong photo")
        else:
            col = loc["column"]
            kind, target, label = COLUMNS[col]
            require((kind, target, label) == (edge["type"], right["type"], loc["field"])
                    and right["name"] == rows[case][col] == src["excerpt"]
                    and loc["page"] == int(rows[case]["page"]), "wrong case field")
        actual.add((case, edge["type"], right["name"]))
    expected = {(k, spec[0], r[col]) for k, r in rows.items() for col, spec in COLUMNS.items()}
    expected.update((p["case_id"], "HAS_PHOTO", p["file"]) for p in images.values())
    require(expected == actual and len(actual) == len(pack["relations"]), "incomplete relationship set")
    for case, row in rows.items():
        result = tools.search_faultcase(device=row["vessel"])
        require(case in {e["fields"]["investigation"] for e in result["evidence"]}, "missing vessel")
        found = tools.search_documents(question=case, roles=["fault"], limit=1)
        require(found["evidence"][0]["fields"]["investigation"] == case, "wrong investigation")
    for c in pack["sections"]:
        response = tools.check_standard(c["object_type"], c["version"], c["item"], {}, c["standard_id"])
        require(response["status"] == "pending" and len(response["evidence"]) == 1
                and response["evidence"][0]["fields"]["clause"] == c["clause"], "section scope")
    return dict(cases=len(rows), photos=len(images), sections=len(pack["sections"]), evidence=len(records),
                entities=len(nodes), candidate_edges=len(actual), case_lookups=2 * len(rows),
                topics=dict(Counter(r["topic"] for r in rows.values())))


def previous_cases(pack):
    previous = {}
    current = {c["case_id"]: c["vessel"] for c in pack["cases"]}
    for folder in ("public", "public-marine"):
        original = (reviewed_sources(ROOT) if folder == "public" else
                    build_bundle(ROOT / "examples" / folder / "manifest.json"))
        origins = {a["asset_id"]: a["origin"] for a in original["assets"]}
        for record in original["evidence"]:
            if record["role"] != "fault":
                continue
            f = record["fields"]
            name = original["aliases"][f["device"]][0]
            key = origins[record["asset_id"]]
            require(key not in previous and current.get(key, name) == name, "conflicting investigation identity")
            previous[key] = dict(case_id=key, vessel=name, symptom=f["symptom"], finding=f["cause"],
                                 url=record["source_uri"], evidence_id=record["evidence_id"], linked=key in current)
    return previous


def export(destination):
    pack = build()
    counts = check_graph(pack)
    template = (DATA / "viewer.html").read_text(encoding="utf8")
    previous = previous_cases(pack)
    counts.update(previous=len(previous), overlap=sum(r["linked"] for r in previous.values()))
    counts["unique_cases"] = counts["cases"] + len(previous) - counts["overlap"]
    view = {k: pack[k] for k in ("cases", "sections", "photos", "sources")}
    view["counts"] = counts
    view["previous"] = previous
    n4 = (ROOT / "examples/public-linked/N4-columbia-figure6.jpg").read_bytes()
    require(sha(n4) == N4_SHA, "N4 mismatch")
    view["n4_review"] = REVIEW
    view["n4"] = base64.b64encode(n4).decode()
    view["pictures"] = {p["file"]: base64.b64encode(photo_bytes(DATA, p)).decode() for p in pack["photos"]}
    html = template.replace("/*DATA*/null", json.dumps(view, ensure_ascii=False).replace("<", "\\u003c"))
    destination.mkdir(parents=True, exist_ok=False)
    for name, data in (("graph", pack), ("metrics", counts), ("previous", previous)):
        (destination / (name + ".json")).write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    (destination / "index.html").write_bytes(html.encode())
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    print(json.dumps(export(parser.parse_args().out), ensure_ascii=False))
