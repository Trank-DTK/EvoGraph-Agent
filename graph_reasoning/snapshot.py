"""Validate a full C snapshot before any Neo4j writes."""
import hashlib
import json
import re
from collections import defaultdict

from data_pipeline.parsers import MODALITIES
from evidence.bundle import PROFILES, active, align, checked, uid


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode("utf8")).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def indexed(rows, *keys):
    result = {}
    require(isinstance(rows, list), "Expected array for " + keys[0])
    for row in rows:
        key = tuple(row[k] for k in keys)
        require(all(map(text, key)), "Empty ID: " + keys[0])
        require(key not in result, "Duplicate ID: " + str(key))
        result[key] = row
    return result


def prepare(bundle):
    """Retain active, checked data only. Reject inconsistent materialized claims."""
    try:
        return _prepare(bundle)
    except (KeyError, AttributeError, TypeError) as exc:
        raise ValueError("Invalid evidence bundle: " + str(exc)) from exc


def _prepare(bundle):
    require(bundle["schema"] == "evograph-c/0.3", "Unknown bundle schema")
    domain = bundle["dataset"]
    require(domain in PROFILES, "Unknown dataset")
    use, approved = PROFILES[domain]
    versions = bundle["active_versions"]
    require(isinstance(versions, dict) and versions, "Expected active_versions")
    assets = indexed(bundle["assets"], "asset_id", "version")
    require(all(pair in assets for pair in versions.items()), "Missing active asset")
    for a in assets.values():
        require(a["use"] == use and text(a["source_uri"]), "Invalid asset scope or source")
        require(a["role"] in MODALITIES and a["modality"] == MODALITIES[a["role"]],
                "Incorrect asset modality")
        require(re.fullmatch(r"[0-9a-f]{64}", a["content_hash"]), "Invalid content hash")
        require(a.get("review_status", "pending") in ("pending", approved), "Wrong asset status")
        if a.get("review_status") == approved:
            require(text(a["review_note"]), "Missing review note")

    indexed(bundle["evidence"], "evidence_id")
    for row in bundle["evidence"]:
        aid, version = row["asset_id"], row["asset_version"]
        asset = assets[aid, version]
        require(row["dataset"] == domain and all(row[k] == asset[k] for k in
                ("source_uri", "role", "modality")), "Evidence source mismatch")
        loc = row["locator"]
        require(isinstance(loc, dict) and loc and text(row["excerpt"]), "Missing locator or excerpt")
        if row["role"] == "standard":
            required = ("clause", "json_pointer")
        elif row["modality"] == "image":
            required = ("image_size", "box", "line")
        elif row["modality"] == "table":
            required = ("row", "columns", "cells")
        else:
            required = ("line_start", "line_end")
        require(all(loc.get(k) for k in required), "Incomplete source locator")
        require(row["evidence_id"] == uid("ev", domain, aid, version, loc), "Evidence ID mismatch")
        require(isinstance(row["fields"], dict), "Missing evidence fields")
        require(row["review_status"] in ("pending", approved), "Wrong evidence status")
        if checked(row):
            require(asset.get("review_status") == approved and not loc.get("pending"),
                    "Unchecked source cannot support a claim")

    # C computes IDs from the dataset, endpoints, conditions and source positions.
    # Re-project instead of trusting caller-provided directions, IDs or review flags.
    projection = dict(bundle)
    align(projection)
    for field, key in (("entities", "entity_id"), ("relations", "relation_id")):
        rows = indexed(bundle[field], key)
        expected = indexed(projection[field], key)
        require(rows == expected, "Inconsistent " + field + " for active checked evidence")
    require(sorted(map(encode, bundle["standard_mappings"])) ==
            sorted(map(encode, projection["standard_mappings"])), "Inconsistent standard mappings")

    by_asset = defaultdict(list)
    evidence = []
    for e in sorted(active(bundle), key=lambda r: r["evidence_id"]):
        by_asset[e["asset_id"]].append(e)
        if checked(e):
            evidence.append(e)
    manifest = []
    for aid, ver in sorted(versions.items()):
        require(by_asset[aid], "No evidence records for " + aid)
        asset = assets[aid, ver]
        manifest.append(dict(asset_id=aid, version=ver, source_uri=asset["source_uri"],
                             content_hash=asset["content_hash"],
                             signature=digest([asset, by_asset[aid]])))
    return dict(dataset=domain, assets=manifest, evidence=evidence,
                entities=sorted(projection["entities"], key=lambda r: r["entity_id"]),
                relations=sorted(projection["relations"], key=lambda r: r["relation_id"]))


def changes(previous, current):
    """Diff source sets even when relation_id stays unchanged."""
    before = {r["relation_id"]: set(r["evidence_ids"]) for r in previous}
    after = {r["relation_id"]: set(r["evidence_ids"]) for r in current}
    updated = {}
    for rid in sorted(before.keys() & after.keys()):
        if before[rid] != after[rid]:
            updated[rid] = dict(added=sorted(after[rid] - before[rid]),
                                removed=sorted(before[rid] - after[rid]))
    return dict(added=sorted(after.keys() - before.keys()),
                removed=sorted(before.keys() - after.keys()), evidence_changed=updated)
