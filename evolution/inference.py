"""Deterministic schema induction from B1's checked, directed claims."""
from copy import deepcopy

from evidence.bundle import alias_index, norm
from graph_reasoning.snapshot import digest, require


def empty_schema():
    return {"entity_types": [], "relation_types": {}}


def _device_index(rows):
    aliases = {}
    for row in rows:
        for endpoint in (row["source"], row["target"]):
            if endpoint["type"] == "Device":
                aliases[endpoint["name"]] = endpoint["aliases"]
    return alias_index(aliases)


def resolve_term(term, rows):
    """Only explicit, unambiguous C aliases count as synonyms."""
    key = norm(term)
    canonical = _device_index(rows).get(key)
    if canonical is None:
        return {"classification": "unknown", "canonical": None}
    return {"classification": "synonym" if key != canonical else "exact", "canonical": canonical}


def condition_type(value):
    # An observed value (e.g. R2 or dry) is a fact, never a universal restriction.
    names = {bool: "boolean", str: "string", int: "integer", float: "number"}
    require(type(value) in names and str(value).strip(), "Invalid condition value")
    return names[type(value)]


def infer(base, rows):
    """Return additive changes only. Incompatible meanings always need clarification."""
    schema = deepcopy(base)
    definitions = schema["relation_types"]
    changes = []
    for row in sorted(rows, key=lambda r: r["relation_id"]):
        kind = row["type"]
        start, end = row["source"]["type"], row["target"]["type"]
        refs = {"relation_id": row["relation_id"], "evidence_ids": row["evidence_ids"]}
        require(refs["evidence_ids"], "Missing evidence")
        for name in (start, end):
            if name not in schema["entity_types"]:
                schema["entity_types"].append(name)
                changes.append(dict(op="add_entity_type", name=name, **refs))
        fields = {k: condition_type(v) for k, v in sorted(row["conditions"].items())}
        if kind not in definitions:
            rule = dict(source=start, target=end, conditions=fields)
            definitions[kind] = rule
            changes.append(dict(op="add_relation_type", name=kind, rule=deepcopy(rule), **refs))
            continue
        rule = definitions[kind]
        require((rule["source"], rule["target"]) == (start, end),
                "Endpoint conflict: " + kind)
        for name, value_type in fields.items():
            known = rule["conditions"].get(name)
            require(known in (None, value_type), "Condition type conflict: " + name)
            if known is None:
                rule["conditions"][name] = value_type
                changes.append(dict(op="add_condition", relation=kind, name=name,
                                    value_type=value_type, **refs))
    schema["entity_types"].sort()
    return schema, changes


def plan(snapshot, base, asset_ids):
    """Review whole claims. Do not turn a partial citation into a verified claim."""
    wanted = set(asset_ids)
    evidence = {}
    selected = []
    seen = set()
    for row in snapshot["relations"]:
        asset_set = {e["asset_id"] for e in row["evidence"]}
        if not asset_set & wanted:
            continue
        seen.update(asset_set)
        if row["status"] == "candidate" or not base["relation_types"]:
            selected.append(row)
            for e in row["evidence"]:
                evidence[e["evidence_id"]] = e
    if wanted - seen:
        return "pending", {}, [], sorted(wanted - seen)
    if not base["relation_types"]:
        selected_ids = {r["relation_id"] for r in selected}
        uncovered = [r["relation_id"] for r in snapshot["relations"]
                     if r["status"] == "published" and r["relation_id"] not in selected_ids]
        if uncovered:
            return "pending", {}, [], ["Include published baseline facts: " + ", ".join(uncovered)]
    if not selected:
        return "no_change", {}, [], []
    citations = [evidence[k] for k in sorted(evidence)]
    try:
        after, changes = infer(base, selected)
        aliases = _device_index(selected)
    except ValueError as exc:
        return "pending", {}, citations, [str(exc)]
    facts = []
    for row in selected:
        fact = {k: row[k] for k in ("relation_id", "type", "conditions", "evidence_ids", "status",
                                    "source_entity_id", "target_entity_id")}
        fact.update(source_name=row["source"]["name"], target_name=row["target"]["name"])
        facts.append(fact)
    synonyms = {name: code for name, code in aliases.items() if name != code}
    draft = dict(classification="schema_change" if changes else "instance_only",
                 changes=changes, schema=after, facts=facts, aliases=synonyms,
                 evidence_ids=sorted(evidence), evidence_digest=digest(citations))
    return "proposed" if changes else "instance_only", draft, citations, []
