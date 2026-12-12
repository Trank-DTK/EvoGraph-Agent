"""Local evidence pre-check. Does not publish or simulate a graph release."""
from .bundle import checked, norm
from .tools import EvidenceTools, compare, result

LABELS = {"supported": "有资料支持列为候选", "conflict": "与适用条件冲突", "pending": "证据不足"}


def assess(bundle, device, candidate="", symptom="", facts=None, standard=None):
    tools = EvidenceTools(bundle)
    code, target = tools.device_code(device), norm(candidate)
    facts = facts or {}
    if not isinstance(facts, dict):
        raise ValueError("facts 须为对象")
    evidence = {e["evidence_id"]: e for e in tools.records}
    selected = {e["asset_id"] for e in tools.records if e["role"] == "plate"
                and tools.device_code(e["fields"].get("device")) == code and code}
    plates = [e for e in tools.records if e["asset_id"] in selected]
    missing, conflicts, excluded, path = [], [], [], []
    warnings = ["仅供授权人员复核资料，不授权任何维修操作"]
    if bundle["dataset"] == "fixture":
        warnings.append("本次输入为虚构测试样例，不可用于真实设备")
    refs = list(plates)
    conditions = {}
    for key in ("device", "model", "revision"):
        values = [(tools.device_code(e["fields"][key]) if key == "device"
                   else norm(e["fields"][key])) for e in plates
                  if checked(e) and e["fields"].get(key)]
        if not values:
            missing.append(key if key != "device" or not code else "nameplate")
        elif len(set(values)) > 1:
            conflicts.append({"field": key, "values": sorted(set(values))})
        else:
            conditions[key] = values[0]
    if not target:
        missing.append("candidate")
    if any(not checked(e) for e in plates if e["fields"]):
        missing.append("plate_review")
    history = tools.search_faultcase(device=device, symptom=symptom,
                                     model=conditions.get("model"), revision=conditions.get("revision"))
    refs.extend(history["evidence"])
    warnings.extend(history["warnings"])
    entities = {x["entity_id"]: x["name"] for x in bundle["entities"]}
    relations = bundle["relations"]

    def outgoing(kind, start, end=None):
        return [r for r in relations if r["type"] == kind and entities[r["source_entity_id"]] == start
                and (end is None or entities[r["target_entity_id"]] == end)]

    def include(rel):
        refs.extend(evidence[eid] for eid in rel["evidence_ids"])

    def use(rel, matched):
        include(rel)
        path.append(dict(relation_id=rel["relation_id"], type=rel["type"],
                         source=entities[rel["source_entity_id"]], target=entities[rel["target_entity_id"]],
                         conditions=rel["conditions"], matched=matched, evidence_ids=rel["evidence_ids"]))

    if not missing and not conflicts:
        model, revision = conditions["model"], conditions["revision"]
        starts = [r for r in outgoing("HAS_MODEL", code, model)
                  if r["conditions"]["revision"] == revision]
        configs = [r for r in outgoing("CONFIGURED_WITH", model)
                   if r["conditions"]["revision"] == revision]
        if len(starts) != 1:
            missing.append("verified_plate")
        else:
            use(starts[0], {"revision": revision})
            if len(configs) != 1:
                missing.append("configuration" if not configs else "original_part")
                for r in configs:
                    include(r)
            else:
                use(configs[0], {"revision": revision})
                part = path[-1]["target"]
                possible = outgoing("CONDITIONAL_ALTERNATIVE", part, target)
                accepted, uncertain = [], []
                actual = dict(facts, model=model, revision=revision)
                for rel in possible:
                    include(rel)
                    absent, differences, matched = compare(rel["conditions"], actual)
                    if differences:
                        excluded.append(dict(relation_id=rel["relation_id"], conflicts=differences,
                                             evidence_ids=rel["evidence_ids"]))
                    elif absent:
                        uncertain.extend(absent)
                    else:
                        accepted.append((rel, matched))
                if accepted:
                    use(*accepted[0])
                elif uncertain:
                    missing.extend(uncertain)
                elif excluded:
                    conflicts.extend(excluded)
                else:
                    missing.append("fitment_evidence")
                    # One targeted lookup for incomplete, unreviewed or reversed rows.
                    retry = tools.search_documents(target, roles=["fitment"], missing_fields=["candidate"])
                    refs.extend(retry["evidence"])
                    warnings.extend(retry["warnings"])
                    warnings.append("补检后未找到方向和条件可核对的适配记录")
    standard = standard or {}
    check = tools.check_standard(facts=facts, **standard)
    refs.extend(check["evidence"])
    warnings.extend(check["warnings"])
    missing.extend(check["missing_fields"])
    if check["status"] == "conflict":
        conflicts.extend(c for c in check["data"] if c["status"] == "conflict")
    elif check["status"] == "not_applicable":
        missing.append("applicable_clause")
    status = "conflict" if conflicts else "pending"
    if len(path) == 3 and check["status"] == "applicable" and not conflicts and not missing:
        status = "supported"
    data = dict(judgment=LABELS[status], scope=dict(conditions, device=code, candidate=target),
                history=history["data"], path=path, excluded=excluded, conflicts=conflicts,
                standard=dict(status=check["status"], clauses=check["data"]),
                source="local_evidence_only", dataset=bundle["dataset"])
    return result(status, data, refs, warnings, missing)
