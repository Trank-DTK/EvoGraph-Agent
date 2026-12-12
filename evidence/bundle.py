"""Versioned evidence bundles and C-to-B fact candidates."""
import json
import unicodedata
from pathlib import Path

from data_pipeline.parsers import parse_asset, required, sha

PROFILES = {
    "fixture": ("test_only", "fixture_checked"),
    "public": ("public_excerpt", "source_checked"),
    "local": ("local_only", "reviewed"),
}


def norm(value):
    return unicodedata.normalize("NFKC", value or "").strip().upper()


def uid(prefix, *values):
    raw = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return prefix + "-" + sha(raw.encode())[:24]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def active(bundle, role=None):
    return [e for e in bundle["evidence"] if
            bundle["active_versions"].get(e["asset_id"]) == e["asset_version"]
            and (role is None or e["role"] == role)]


def checked(record):
    return record["review_status"] == PROFILES[record["dataset"]][1]


def alias_index(aliases):
    out = {}
    for code, names in aliases.items():
        if not norm(code) or not isinstance(names, list):
            raise ValueError("设备别名应为编号到数组的映射")
        for name in [code] + names:
            key = norm(name)
            if not key or out.setdefault(key, norm(code)) != norm(code):
                raise ValueError("歧义设备别名 " + key)
    return out


def build(manifest, previous=None, exclude=()):
    """The new manifest is a full snapshot. Omitted assets remain only in history."""
    path = Path(manifest).resolve()
    config = load(path)
    dataset = config["dataset"]
    use, approved = PROFILES[dataset]
    if previous and previous["dataset"] != dataset:
        raise ValueError("不能合并不同数据域")
    previous = previous or {}
    assets = {(a["asset_id"], a["version"]): a for a in previous.get("assets", [])}
    records = {e["evidence_id"]: e for e in previous.get("evidence", [])}
    versions = {}
    specs = config["assets"]
    if set(exclude) - {a["asset_id"] for a in specs}:
        raise ValueError("排除的资料不存在")
    for spec in specs:
        if spec["asset_id"] in exclude:
            continue
        if spec.get("use") != use:
            raise ValueError("资料未确认使用范围或混入其他数据域")
        status = spec.get("review_status", "pending")
        if status not in {"pending", approved}:
            raise ValueError("复核状态不属于当前数据域")
        if status == approved:
            required(spec, ["review_note"])
        asset, parts = parse_asset(path.parent, spec)
        aid, version = asset["asset_id"], asset["version"]
        if aid in versions:
            raise ValueError("同一快照不允许同一资产有多个活动版本 " + aid)
        if (aid, version) in assets and assets[aid, version] != asset:
            raise ValueError("文件、校正或元数据已改变，请更新资产版本 " + aid)
        assets[aid, version] = asset
        versions[aid] = version
        for loc, excerpt, fields in parts:
            eid = uid("ev", dataset, aid, version, loc)
            record = dict(evidence_id=eid, dataset=dataset, asset_id=aid,
                          asset_version=version, source_uri=asset["source_uri"],
                          modality=asset["modality"], role=asset["role"], locator=loc,
                          excerpt=excerpt, fields=fields,
                          review_status="pending" if loc.get("pending") else status)
            if records.setdefault(eid, record) != record:
                raise ValueError("同一证据标识内容冲突，请提升资料版次")
    if not versions:
        raise ValueError("没有活动资产")
    bundle = dict(schema="evograph-c/0.3", dataset=dataset, active_versions=versions,
                  aliases=config.get("aliases", {}), assets=list(assets.values()),
                  evidence=list(records.values()))
    align(bundle)
    return bundle


def align(bundle):
    """Materialize sourced assertions only. Never assign a B-group ontology release."""
    entities, relations, mappings = {}, {}, []
    aliases = alias_index(bundle["aliases"])
    dataset = bundle["dataset"]
    plates = {}

    def entity(kind, name, refs, **properties):
        name = norm(name)
        if kind == "Device":
            name = aliases.get(name, name)
        eid = uid("ent", dataset, kind, name, properties)
        row = entities.setdefault(eid, dict(entity_id=eid, type=kind, name=name,
                                           aliases=sorted(k for k, v in aliases.items()
                                                          if v == name and k != v and kind == "Device"),
                                           properties=properties, evidence_ids=[]))
        row["evidence_ids"] = sorted(set(row["evidence_ids"] + refs))
        return eid

    def edge(left, kind, right, conditions, refs):
        rid = uid("rel", left, kind, right, conditions)
        rel = relations.setdefault(rid, dict(relation_id=rid, type=kind,
            source_entity_id=left, target_entity_id=right, conditions=conditions,
            evidence_ids=[], ontology_version=None, status="candidate"))
        rel["evidence_ids"] = sorted(set(rel["evidence_ids"] + refs))

    for e in active(bundle):
        if not checked(e):
            continue
        role, f, refs = e["role"], e["fields"], [e["evidence_id"]]
        if role == "plate":
            fields = plates.setdefault(e["asset_id"], {})
            for key, value in f.items():
                fields.setdefault(key, []).append((norm(value), refs[0]))
        elif role in ("fault", "observation"):
            if not f.get("device"):
                continue
            dev = entity("Device", f["device"], refs)
            if role == "fault":
                event = entity("FaultCase", e["asset_id"], refs, location=e["locator"])
                edge(dev, "HAS_HISTORY", event, {}, refs)
                if f.get("candidate"):
                    edge(event, "HISTORICAL_PART", entity("Part", f["candidate"], refs), {}, refs)
            elif f.get("unit_id"):
                unit = entity("Unit", f["unit_id"], refs, device_id=dev)
                edge(dev, "HAS_UNIT", unit, {}, refs)
        elif role == "configuration" and all(f.get(k) for k in ("model", "revision", "part")):
            model = entity("Model", f["model"], refs)
            edge(model, "CONFIGURED_WITH", entity("Part", f["part"], refs),
                 {"revision": norm(f["revision"])}, refs)
        elif role == "fitment" and all(f.get(k) for k in
                                       ("part", "candidate", "model", "revision", "restrictions")):
            conditions = dict(f["conditions"], model=norm(f["model"]), revision=norm(f["revision"]))
            edge(entity("Part", f["part"], refs), "CONDITIONAL_ALTERNATIVE",
                 entity("Part", f["candidate"], refs), conditions, refs)
        elif role == "standard":
            mappings.append({**f, "evidence_ids": refs})

    for fields in plates.values():
        if all(len(fields.get(k, [])) == 1 for k in ("device", "model", "revision")):
            device, model, rev = [fields[k][0] for k in ("device", "model", "revision")]
            if all((device[0], model[0], rev[0])):
                edge(entity("Device", device[0], [device[1]]), "HAS_MODEL",
                     entity("Model", model[0], [model[1]]), {"revision": rev[0]},
                     [device[1], model[1], rev[1]])
    bundle.update(entities=list(entities.values()), relations=list(relations.values()),
                  standard_mappings=mappings)
