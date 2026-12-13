"""Local evidence pre-check. Does not publish or simulate a graph release."""
from .bundle import checked, norm
from .lineage import reconcile_plate, verified_index
from .tools import EvidenceTools, compare, result

LABELS = {"supported": "有资料支持列为候选", "conflict": "与适用条件冲突", "pending": "证据不足"}


def assess(bundle, device, candidate="", symptom="", facts=None, standard=None):
    try:
        verified_index(bundle)
    except (ValueError, KeyError, TypeError, AttributeError):
        return result("pending", dict(judgment=LABELS["pending"], scope=dict(device=device, candidate=candidate),
                      history=[], path=[], excluded=[], conflicts=[], standard={"status": "pending", "clauses": []},
                      source="local_evidence_only", dataset=bundle.get("dataset")),
                      warnings=["活动快照与证据不一致，请从原件重新构建并复核"], missing=["snapshot_review"])
    tools = EvidenceTools(bundle)
    facts = {} if facts is None else facts
    trace = _trace(bundle, tools, device, candidate, symptom, facts)
    check = tools.check_standard(facts=facts, **(standard or {}))
    return _combine(bundle, tools, trace, check)


def _trace(bundle, tools, device, candidate, symptom, facts, *, history_lookup=None, visible=None):
    code, target = tools.device_code(device), norm(candidate)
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
    actual, identity_conflicts = reconcile_plate(facts, conditions)
    for conflict in identity_conflicts:
        conflict["evidence_ids"] = [e["evidence_id"] for e in plates
                                    if checked(e) and conflict["field"] in e["fields"]]
    conflicts.extend(identity_conflicts)
    if not target:
        missing.append("candidate")
    if any(not checked(e) for e in plates if e["fields"]):
        missing.append("plate_review")
    history = (history_lookup or tools.search_faultcase)(device=device, symptom=symptom,
                                     model=conditions.get("model"), revision=conditions.get("revision"))
    refs.extend(history["evidence"])
    warnings.extend(history["warnings"])
    entities = {x["entity_id"]: x["name"] for x in bundle["entities"]}
    relations = bundle["relations"]
    if visible is not None:
        relations = [r for r in relations if r["relation_id"] in visible]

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
    return dict(selected=selected, code=code, target=target, conditions=conditions, history=history,
                path=path, excluded=excluded, refs=refs, warnings=warnings, missing=missing,
                conflicts=conflicts)


def _combine(bundle, tools, trace, check):
    # Keep cached technical results independent from clause and follow-up results.
    code, target, conditions = trace["code"], trace["target"], trace["conditions"]
    selected, history, path = trace["selected"], trace["history"], trace["path"]
    excluded = trace["excluded"]
    refs, warnings = list(trace["refs"]), list(trace["warnings"])
    missing, conflicts = list(trace["missing"]), list(trace["conflicts"])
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
    follow_up = None
    if status == "pending":
        follow_up = _supplement(tools, selected, code, target, conditions, missing, path)
        if follow_up:
            refs.extend(follow_up.pop("evidence"))
            warnings.append("补检只提供线索，待复核后再更新证据包")
    data = dict(judgment=LABELS[status], scope=dict(conditions, device=code, candidate=target),
                history=history["data"], path=path, excluded=excluded, conflicts=conflicts,
                standard=dict(status=check["status"], clauses=check["data"]),
                source="local_evidence_only", dataset=bundle["dataset"], follow_up=follow_up)
    return result(status, data, refs, warnings, missing)


def _supplement(tools, plates, device, target, scope, missing, path):
    """Choose at most one gap. Do not infer observations from applicability rules."""
    if not device or not target:
        return None
    if "nameplate" in missing:
        query = dict(question=device, roles=["plate"], missing_fields=["device"])
    elif plates and ("revision" in missing or "model" in missing):
        query = dict(asset_ids=sorted(plates), roles=["plate"],
                     missing_fields=[k for k in ("revision", "model") if k in missing])
    elif "configuration" in missing:
        query = dict(question=scope["model"], roles=["configuration"], missing_fields=["part"])
    elif "fitment_evidence" in missing:
        query = dict(question=target, roles=["fitment"], missing_fields=["candidate"])
    else:
        # Only consider observations explicitly tied to this equipment.
        query = dict(question=device, roles=["observation"], missing_fields=sorted(set(missing)))
    reply = tools.search_documents(**query)
    def relevant(row):
        f = row["fields"]
        if row["role"] == "observation" or (row["role"] == "plate" and f.get("device")):
            return tools.device_code(f["device"]) == device
        if row["role"] == "configuration":
            return all(norm(f.get(k)) == scope[k] for k in ("model", "revision"))
        if row["role"] == "fitment":
            return (norm(f.get("candidate")) == target and norm(f.get("part")) == path[1]["target"]
                    and all(norm(f.get(k)) == scope[k] for k in ("model", "revision")))
        return True
    rows = [e for e in reply["evidence"] if relevant(e)]
    return dict(tool="search_documents", inputs=query, status=reply["status"] if rows else "not_found",
                evidence_ids=[e["evidence_id"] for e in rows], evidence=rows)
