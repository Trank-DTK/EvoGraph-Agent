"""C-side fixture comparison. B2 remains the sole writer and authority for approvals."""
from copy import deepcopy
from datetime import datetime

from graph_reasoning.snapshot import digest, require
from .crosscheck import _check_approval, _replay_step
from .lineage import verified_index
from .proposals import evaluate


def change_event(domain, kind, old, new, effective, *, scope=None, refs=None, source=""):
    require(domain in ("fixture", "public") and kind in
            ("ontology", "asset", "standard", "restriction", "fact"), "invalid change")
    require(datetime.fromisoformat(effective).tzinfo and old and new and source, "change provenance")
    payload = dict(dataset=domain, kind=kind, before=old, after=new, effective=effective,
                   scope=scope or {}, refs=refs or {}, source=source)
    return deepcopy(dict(payload, event_id=digest(payload)))


def compare_d4(pack, schema, version, inputs, *, alternatives=None, semantic=None):
    """Compare a directed edge with a rule node. The latter needs a B2 migration."""
    refs = verified_index(pack)
    require(pack["dataset"] == "fixture", "fixture only")
    edges = [e for e in pack["relations"] if e["type"] == "CONDITIONAL_ALTERNATIVE"
             and {refs[i]["asset_id"] for i in e["evidence_ids"]} == {"D4"}]
    require(len(edges) == 1, "manual review: ambiguous or missing D4")
    edge = edges[0]
    names = {e["entity_id"]: e["name"] for e in pack["entities"]}
    ends = [names[edge[k + "_entity_id"]] for k in ("source", "target")]
    require(ends == ["A", "B"] and edge["conditions"] == dict(model="M", revision="R2", environment="dry"),
            "unexpected fixture statement")
    rank = evaluate(pack, schema, [edge["relation_id"]], standard=inputs["standard"], facts=inputs["facts"])
    canonical = rank["candidates"][0]
    base = dict(dataset="fixture", snapshot=digest(pack), base_version=version, base_schema=digest(schema),
                evidence=edge["evidence_ids"], relation=edge["relation_id"], clauses=rank["clause_ids"],
                requires_review=True, unknown=["production migration cost", "live model quality"])
    if canonical["rejected"]:
        return dict(base, status="manual_review", reasons=canonical["rejected"])
    statement = dict(direction=ends, types=["Part", "Part"], conditions=edge["conditions"])
    if not canonical["operations"]:
        return dict(base, status="instance_only", operations=[], next_version=version)
    if alternatives is None:
        alternatives = [dict(statement, form="edge"), dict(statement, form="rule"),
                        dict(statement, form="edge", conditions=dict(model="M", environment="dry"))]
    results = []
    for option in alternatives:
        why = [key for key in statement if option.get(key) != statement[key]]
        form = option.get("form")
        if form not in ("edge", "rule") or set(option) != set(statement) | {"form"}:
            why.append("unsupported structure")
        if form == "edge":
            diff = canonical["operations"]
        else:
            diff = [dict(op="add_entity_type", name="FitmentRule", fields={
                        k: "string" for k in statement["conditions"]}),
                    dict(op="add_relation_type", name="HAS_RULE", source="Part", target="FitmentRule"),
                    dict(op="add_relation_type", name="ALLOWS", source="FitmentRule", target="Part")]
        # Invalid options have no executable diff.
        reasoning = "离线约束核验：" + ("字段不符 " + ",".join(why) if why else "方向、端点、型号、版次与环境一致")
        if semantic is not None:
            answer = semantic(deepcopy(statement), deepcopy(option))
            require(isinstance(answer.get("reason"), str) and answer["reason"].strip(), "semantic reason")
            reasoning = answer["reason"]
            if answer.get("valid") is not True:
                why.append("semantic review")
        results.append(dict(option=option, reason=reasoning, rejected=why, diff=[] if why else diff,
                            impact=len(diff), cost=len(diff)*2 + len(option.get("conditions") or {}),
                            reuse=2 if form == "edge" else 2/3))
    eligible = [item for item in results if not item["rejected"]]
    selected = min(eligible, key=lambda r: (r["impact"], r["cost"], -r["reuse"]), default=None)
    proposal = dict(base, candidates=results, selected=selected,
                    semantic_source="callback" if semantic else "offline",
                    rationale="先比较改动定义数，再比较成本，最后优先复用现有结构",
                    status="pending" if selected and selected["option"]["form"] == "edge" else "manual_review")
    return deepcopy(dict(proposal, binding=digest(proposal)))


def validate_binding(plan, pack, schema, version, inputs):
    require(plan["status"] == "pending" and plan["binding"] ==
            digest({k: v for k, v in plan.items() if k != "binding"}), "unbound plan")
    rebuilt = compare_d4(pack, schema, version, inputs,
                         alternatives=[c["option"] for c in plan["candidates"]])
    for k in ("base_version", "base_schema", "snapshot", "evidence", "relation", "clauses"):
        require(plan[k] == rebuilt.get(k), "stale proposal")
    require(rebuilt.get("status") == "pending" and plan["selected"] in plan["candidates"]
            and not plan["selected"]["rejected"] and
            plan["selected"]["diff"] == rebuilt["selected"]["diff"]
            and plan["selected"]["option"] == rebuilt["selected"]["option"], "unsafe selection")


def bind_pending(proposer, plan, pack, schema, version, inputs):
    validate_binding(plan, pack, schema, version, inputs)
    draft = proposer.propose_ontology_update(["D4"], version)["data"]
    require(draft.get("state") == "pending" and draft["dataset"] == plan["dataset"]
            and draft["snapshot_version"] == 2 and draft["asset_ids"] == ["D4"]
            and draft["changes"] == plan["selected"]["diff"] and draft["base_version"] == version
            and draft["evidence_ids"] == plan["evidence"], "B2 draft differs")
    return dict(proposal_id=draft["proposal_id"], binding=plan["binding"], state="pending")


def review_bound(reviewer, bound, plan, pack, schema, version, inputs, decision, reason):
    """Only for the trusted human review entry point. Bind the compared diff into the signed reason."""
    validate_binding(plan, pack, schema, version, inputs)
    require(bound["binding"] == plan["binding"] and reason.strip(), "unbound review")
    saved = reviewer.proposal(bound["proposal_id"])
    require(saved["data"]["changes"] == plan["selected"]["diff"]
            and saved["data"]["base_version"] == version and saved["data"]["dataset"] == "fixture"
            and saved["data"]["evidence_ids"] == plan["evidence"], "different draft")
    return reviewer.review(bound["proposal_id"], decision, plan["binding"] + " " + reason)


def receipt_event(plan, pack, schema, version, inputs, step):
    """Accept a trusted B2 step, never a model answer. Replaying produces the same ID."""
    validate_binding(plan, pack, schema, version, inputs)
    _check_approval(step)
    _replay_step(step, pack, verified_index(pack), schema)
    receipt = step["receipt"]
    require(step["changes"] == plan["selected"]["diff"] and step["snapshot"] == 2
            and receipt["ontology_version"] == "v" + str(int(version[1:]) + 1)
            and receipt["affected_ids"] == [plan["relation"]], "wrong publication")
    scope = plan["selected"]["option"]["conditions"]
    return change_event("fixture", "ontology", version, receipt["ontology_version"],
                        receipt["applied_at"], scope=dict(scope, candidate="B"),
                        refs={"relation": [plan["relation"]], "evidence": plan["evidence"],
                              "type": ["CONDITIONAL_ALTERNATIVE"]},
                        source=digest([receipt["proposal_id"], receipt["review_record_id"]]))


def publish_reviewed(publisher, bound, plan, pack, schema, version, inputs):
    """Trusted operator adapter. The B2 transaction enforces current head and idempotence."""
    validate_binding(plan, pack, schema, version, inputs)
    require(bound["binding"] == plan["binding"], "wrong reviewed comparison")
    pid = bound["proposal_id"]
    saved = publisher.proposal(pid)
    data = saved["data"]
    require(saved["state"] in ("approved", "applied") and data["dataset"] == "fixture"
            and data["base_version"] == version and data["snapshot_version"] == 2
            and data["changes"] == plan["selected"]["diff"] and data["evidence_ids"] == plan["evidence"]
            and data["asset_ids"] == ["D4"] and saved["review"]["decision"] == "approve"
            and saved["review"]["reason"].startswith(plan["binding"] + " "),
            "no matching approval")
    outcome = publisher.apply_ontology_update(pid, version, saved["review"]["review_record_id"])
    require(outcome["status"] == "applied", "B2 refused publication")
    step = dict(snapshot=2, review=saved["review"], receipt=outcome["data"], assets=["D4"],
                classification="schema_change", changes=data["changes"])
    return receipt_event(plan, pack, schema, version, inputs, step)
