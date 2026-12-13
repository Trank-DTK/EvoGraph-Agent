"""Reference routing for A2. The server binds a single authorized bundle to GraphTools."""
from evidence.tools import result
from .query import FITMENT
from .snapshot import require, text


def _supplement(tools, device, candidate, graph):
    """Retrieve leads once. A required condition is not an observed device fact."""
    gaps = set(graph["missing_fields"])
    code = tools.device_code(device)
    plates = sorted({r["asset_id"] for r in tools.records if r["role"] == "plate"
                     and tools.device_code(r["fields"].get("device")) == code})
    if gaps.intersection({"revision", "model", "published_model", "plate_review"}):
        return dict(asset_ids=plates, roles=["plate"],
                    missing_fields=sorted(gaps & {"revision", "model"}) or ["model"])
    if "configuration" in gaps:
        return dict(roles=["configuration"], missing_fields=["part"])
    if "fitment_evidence" in gaps:
        return dict(question=candidate, roles=["fitment"], missing_fields=["candidate"])
    if gaps and not gaps.intersection({"active_snapshot", "verified_evidence", "edge_budget",
                                       "path_budget", "hop_limit", "target", "start",
                                       "start_entity_id", "target_entity_id", "ontology_version"}):
        return dict(question=code, roles=["document", "observation"], missing_fields=sorted(gaps))
    return None


def retrieve(graph, *, question="", device="", symptom="", candidate="", facts=None, standard=None):
    """Structured slots are supplied by the caller. Return a trace, never an inferred approval."""
    require(all(isinstance(v, str) for v in (question, device, symptom, candidate)),
            "Expected text inputs")
    require(facts is None or isinstance(facts, dict), "Expected a facts object")
    require(standard is None or (isinstance(standard, dict) and
            set(standard) <= {"standard_id", "version", "object_type", "item"} and
            all(isinstance(v, str) for v in standard.values())), "Invalid standard parameters")
    tools = graph.tools
    calls, evidence, warnings = [], [], []

    def run(method, **inputs):
        reply = method(**inputs)
        calls.append(dict(tool=method.__name__, status=reply["status"],
                          evidence_ids=[e["evidence_id"] for e in reply["evidence"]]))
        evidence.extend(reply["evidence"])
        warnings.extend(reply["warnings"])
        return reply

    def finish(route, status, data, missing=()):
        return result(status, dict(data, route=route, calls=calls, dataset=graph.dataset),
                      evidence, warnings, missing)

    if not text(candidate):
        if standard is not None:
            reply = run(tools.check_standard, **standard, facts=facts)
            route = "standard"
        elif text(symptom) or any(k in question for k in ("历史", "工单", "故障案例")):
            require(text(device) or text(symptom), "Supply device or symptom for history")
            reply = run(tools.search_faultcase, device=device, symptom=symptom)
            route = "history"
        else:
            require(text(question) or text(device), "Supply a question or device")
            reply = run(tools.search_documents, question=question.strip() or device)
            route = "documents"
        return finish(route, reply["status"], {"items": reply["data"]}, reply["missing_fields"])

    if not text(device):
        return finish("review", "pending", {}, ["device"])
    history = run(tools.search_faultcase, device=device, symptom=symptom)
    answer = run(graph.query_graph, start=device, target=candidate,
                 relations=list(FITMENT), facts=facts)
    data = dict(history=history["data"], graph=answer["data"], graph_status=answer["status"])
    gaps = set(answer["missing_fields"])
    def supplement():
        if answer["status"] in ("pending", "not_found"):
            query = _supplement(tools, device, candidate, answer)
            if query:
                data["supplement"] = run(tools.search_documents, **query)["data"]
                warnings.append("补检只提供复核线索，缺失条件或未发布的关系不能据此补齐")
    # A shorter route to the original part cannot establish a substitution.
    complete = any(tuple(edge["type"] for edge in path) == FITMENT
                   for path in answer["data"]["paths"])
    if answer["status"] == "ok" and not complete:
        gaps.add("fitment_evidence")
    ready = complete and answer["status"] == "ok"
    if not ready and not gaps and answer["status"] != "conflict":
        gaps.add("published_path")
    if not standard:
        supplement()
        status = "conflict" if answer["status"] == "conflict" else "pending"
        return finish("review", status, data, gaps or (["standard"] if ready else []))
    check = run(tools.check_standard, **standard, facts=facts)
    data["standard"] = {"status": check["status"], "clauses": check["data"]}
    if check["status"] == "not_applicable":
        gaps.add("applicable_clause")
    gaps.update(check["missing_fields"])
    # An explicit conflict survives missing facts. A clause alone cannot prove a path.
    status = "pending"
    if "conflict" in (answer["status"], check["status"]):
        status = "conflict"
    elif ready and check["status"] == "applicable" and not gaps:
        status = "supported"
    if status == "pending":
        supplement()
    return finish("review", status, data, gaps)
