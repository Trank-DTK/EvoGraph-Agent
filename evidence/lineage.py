
"""Read-only lineage and change hints. B retains approval and publication."""
import csv
import io
import re

from data_pipeline.parsers import LABELS, sections, tables
from .bundle import active, alias_index, align, checked, norm, uid


def reconcile_plate(facts, plate):
    """Keep external facts independent until the observed identity agrees."""
    context = dict(facts)
    conflicts = []
    for key in ("model", "revision"):
        if key not in plate:
            continue
        actual = facts.get(key)
        if actual is not None and actual != "":
            if not isinstance(actual, str) or not actual.strip():
                raise ValueError("invalid " + key)
            if norm(actual) != plate[key]:
                conflicts.append(dict(field=key, expected=plate[key], actual=actual))
                continue
        context[key] = plate[key]
    return context, conflicts


def _check_excerpt(row):
    loc, fields, text = row["locator"], row["fields"], row["excerpt"]
    if row["role"] == "fault":
        parts = list(sections(text, "fault"))
        if len(parts) != 1 or parts[0][2] != fields:
            raise ValueError("fault text disagrees with fields")
    elif row["modality"] == "table":
        cells = loc["cells"]
        headers = sorted(cells, key=lambda k: (len(loc["columns"][k]), loc["columns"][k]))
        raw = io.StringIO()
        csv.writer(raw).writerows([headers, [cells[k] for k in headers]])
        _, excerpt, decoded = next(tables(raw.getvalue(), row["role"]))
        if text != excerpt or fields != decoded:
            raise ValueError("table cells disagree with evidence")
    elif row["role"] == "plate":
        if text != loc.get("corrected", loc["ocr_text"]):
            raise ValueError("plate transcription mismatch")
        pair = re.split(r"[\s：:]+", text.strip(), maxsplit=1)
        labels = {"DEVICE": "device", "MODEL": "model", "REV": "revision", **LABELS}
        key = labels.get(pair[0].upper())
        if fields != ({key: pair[1].strip()} if key and len(pair) == 2 else {}):
            raise ValueError("plate field mismatch")
    elif row["role"] == "standard" and (fields["text"] != text or
            fields["version"] != row["asset_version"] or fields["clause"] != loc["clause"]):
        raise ValueError("clause mismatch")


def verified_index(pack):
    """Check internal consistency. Trust in original files requires rebuilding from a manifest."""
    assets = {(a["asset_id"], a["version"]): a for a in pack["assets"]}
    refs = {}
    for row in active(pack):
        aid, version, loc = row["asset_id"], row["asset_version"], row["locator"]
        source = assets.get((aid, version))
        key = row["evidence_id"]
        if (not source or row["dataset"] != pack["dataset"] or key in refs or not loc
                or not row["excerpt"].strip() or key != uid("ev", pack["dataset"], aid, version, loc)
                or any(row[k] != source[k] for k in ("source_uri", "modality", "role"))
                or row["review_status"] != ("pending" if loc.get("pending")
                                             else source.get("review_status", "pending"))):
            raise ValueError("invalid active evidence: " + key)
        _check_excerpt(row)
        refs[key] = row
    if {r["asset_id"] for r in refs.values()} != set(pack["active_versions"]):
        raise ValueError("incomplete active assets")
    rebuilt = dict(pack)
    align(rebuilt)
    for field in ("entities", "relations", "standard_mappings"):
        if rebuilt[field] != pack[field]:
            raise ValueError("inconsistent " + field)
    return {key: row for key, row in refs.items() if checked(row)}


def changes(before, after, schema, base_version):
    """Classify additions against one published schema. Never apply changes."""
    if before["dataset"] != after["dataset"] or not base_version:
        raise ValueError("expected same domain and explicit ontology version")
    verified_index(before)
    refs = verified_index(after)
    aliases = [alias_index(p["aliases"]) for p in (before, after)]
    old, new = [{r["relation_id"]: r for r in p["relations"]} for p in (before, after)]
    nodes = {n["entity_id"]: n for n in after["entities"]}
    rows = []
    for rid, rel in new.items():
        if old.get(rid) == rel:
            continue
        kind = rel["type"]
        rule = schema["relation_types"].get(kind)
        ends = {k: nodes[rel[k + "_entity_id"]]["type"] for k in ("source", "target")}
        missing = sorted(set(rel["conditions"]) - set(rule["conditions"] if rule else {}))
        new_types = sorted(set(ends.values()) - set(schema["entity_types"]))
        if rule and (set(rule["conditions"]) - set(rel["conditions"]) or
                     any(rule[k] != v for k, v in ends.items()) or
                     any(rule["conditions"].get(k, "string") != "string" for k in rel["conditions"])):
            action = "manual_review"
        elif not rule or missing or new_types:
            action = "schema_change"
        elif rid in old:
            action = "evidence_refresh"
        else:
            action = "instance_only"
        rows.append(dict(classification=action, relation=rel, endpoints=ends, new_types=new_types,
                         new_conditions=missing, sources=[refs[i] for i in rel["evidence_ids"]]))
    return dict(dataset=after["dataset"], base_version=base_version, requires_review=True,
                alias_changes=[dict(alias=k, previous=aliases[0].get(k), current=aliases[1].get(k))
                               for k in sorted(set(aliases[0]) | set(aliases[1]))
                               if aliases[0].get(k) != aliases[1].get(k)],
                retired_relation_ids=sorted(old.keys() - new.keys()), candidates=rows,
                pending_evidence_ids=[e["evidence_id"] for e in active(after) if not checked(e)])
