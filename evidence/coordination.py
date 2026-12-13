"""Fixture Skill maintenance. Never grant the read-only Skill a mutation tool."""
from copy import deepcopy
from pathlib import Path

from graph_reasoning.snapshot import digest, require
from mcp_server.domains import skill_config
from .bundle import load
from .proposals import reviewed_config, skill_plan
from .release import compare_d4
from .task import Task
from .tools import EvidenceTools

SKILLS = Path(__file__).resolve().parents[1] / "skills"
ALT = "CONDITIONAL_ALTERNATIVE"


def catalog():
    items = {}
    for name, purpose, tools in [
        ("maintenance-review", "核对铭牌、配置、适配与条款",
         ["search_faultcase", "query_graph", "search_documents", "check_standard"]),
        ("knowledge-evolution", "从证据提出待审结构变化", ["propose_ontology_update"])]:
        folder = SKILLS / name
        text = (folder / "SKILL.md").read_text(encoding="utf8")
        config = skill_config("fixture") if name == "maintenance-review" else load(folder / "config.json")
        require(config["dataset"] == "fixture" and all(t in text for t in tools), "skill mismatch")
        items[name] = dict(dataset="fixture", version=digest([config, text]), purpose=purpose,
                           types=["Device", "Model", "Part"], relations=skill_config("fixture")["relations"],
                           fields=["model", "revision", "environment"], constraints=["directed", "review_required"],
                           tools=tools, assets=config.get("asset_ids", config.get("update_asset_ids")))
    return items


def suggest(event, pack, schema, config):
    require(event["dataset"] == pack["dataset"] == "fixture" and event["event_id"] ==
            digest({k: v for k, v in event.items() if k != "event_id"}), "event domain or digest")
    refs = event["refs"]
    kinds = set(refs.get("type", []))
    if ALT not in kinds:
        known = {"HAS_HISTORY", "HISTORICAL_PART", "HAS_UNIT"}
        return dict(state="unrelated" if kinds and kinds <= known else "manual_scope", steps=[])
    plan = skill_plan(pack, schema, config)
    require(ALT in plan["add"] and not plan["requests"] and
            sorted(refs["relation"]) == plan["dependencies"][ALT], "no matching reviewed change")
    cited = sorted({i for r in pack["relations"] if r["type"] == ALT for i in r["evidence_ids"]})
    require(cited == sorted(refs["evidence"]), "wrong source")
    after = skill_config("fixture")
    manifest = catalog()
    patch = dict(state="pending", event=event["event_id"], proposal=plan, dependencies=manifest,
                 before=deepcopy(config), after=after, steps=[
                     dict(skill="knowledge-evolution", step="recheck_mapping", reason="D4 已可表达"),
                     dict(skill="maintenance-review", step="query_graph", reason="追加第三跳白名单"),
                     dict(skill="maintenance-review", step="search_documents", reason="回查 D4 同版来源")],
                 tools=manifest["maintenance-review"]["tools"],
                 arguments=dict(relations=after["relations"], max_hops=3))
    return dict(patch, patch_id=digest(patch))


def export_revision(event, pack, schema, config, patch, approval):
    # Only emit this exact whitelisted delta. Extra tools, parameters or missing checks are forbidden.
    expected = suggest(event, pack, schema, config)
    require(expected["state"] == "pending" and digest(expected) == digest(patch)
            and approval.get("patch_id") == expected["patch_id"], "invalid skill diff")
    updated = reviewed_config(pack, schema, config, patch["proposal"], approval)
    return dict(target="local_fixture", version=digest(updated), config=updated, rollback=deepcopy(config),
                previous=digest(config), approval=deepcopy(approval), nexent_deployed=False)


def execute(pack, summary, inputs, config):
    report = Task(pack, summary, skill=config).run(inputs)
    data = report["decision"]["record"]["assessment"]["data"]
    tools = EvidenceTools(pack)
    calls = []
    lookup = {e["evidence_id"]: e["asset_id"] for e in pack["evidence"]}
    for edge in data["path"]:
        ids = edge["evidence_ids"]
        assets = sorted({lookup[i] for i in ids})
        answer = tools.search_documents(asset_ids=assets, limit=100)
        require(set(ids) <= {e["evidence_id"] for e in answer["evidence"]}, "citation not found")
        calls.append(dict(tool="search_documents", asset_ids=assets, evidence_ids=ids))
    return dict(status=report["status"], steps=report["steps"], source_checks=calls,
                skill_version=report["skill_version"], inputs=inputs)


def feedback(pack, schema, config, result, failure=None):
    if failure in ("missing_source", "timeout", "misread"):
        return dict(state={"missing_source": "retrieve", "timeout": "retry", "misread": "clarify"}[failure])
    require(failure is None, "unclassified failure")
    request = skill_plan(pack, schema, config, execution=result)
    for gap in request["requests"]:
        if gap["execution_id"] and gap["relation"] == ALT:
            args = result["record"]["inputs"]
            proposal = compare_d4(pack, schema, result["record"]["ontology_version"], args)
            return dict(state=proposal["status"], destination="knowledge-evolution",
                        reason=gap["reason"], execution=gap["execution_id"], draft=proposal)
    return dict(state="no_structural_gap")
