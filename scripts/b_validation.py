"""Offline B1/B2 evaluation. No accounts, database writes or live model calls."""
import argparse
import csv
from copy import deepcopy
from math import isfinite
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from evidence.bundle import build, load, save
from evidence.demo import FIXTURE, PUBLIC, ROOT
from evidence.tools import EvidenceTools
from evolution.comparison import evaluate, prepare_inputs
from evolution.inference import empty_schema
from evolution.service import _draft
from graph_reasoning.snapshot import digest, prepare, require

SPEC = ROOT / "examples/b-validation.json"


def snapshot(pack, version):
    nodes = {e["entity_id"]: e for e in pack["entities"]}
    refs = {e["evidence_id"]: e for e in pack["evidence"]}
    rows = [dict(r, status="candidate", source=nodes[r["source_entity_id"]],
                 target=nodes[r["target_entity_id"]], evidence=[refs[k] for k in r["evidence_ids"]])
            for r in pack["relations"]]
    return dict(dataset=pack["dataset"], version=version, digest=digest(prepare(pack)), relations=rows)


def trial(spec):
    before = build(FIXTURE, exclude=[spec["new_asset"]])
    base = _draft("offline", "v0", empty_schema(), snapshot(before, 1), spec["base_assets"])["data"]["schema"]
    pack = build(FIXTURE, previous=before)
    graph = snapshot(pack, 2)
    draft = _draft("offline", "v1", base, graph, [spec["new_asset"]])

    def controls(context):
        edge = dict(context["claim"], form="edge")
        pool = []
        for name in spec["omit"]:
            candidate = deepcopy(edge)
            del candidate["conditions"][name]
            pool.append(candidate)
        return pool + [dict(edge, direction=edge["direction"][::-1]), dict(edge, evidence_ids=[])]

    inputs = prepare_inputs(draft, base, pack, spec["standard"], spec["facts"], generate=controls)
    return base, graph, draft["data"], inputs


def score(option, truth):
    conditions = option["conditions"]
    require(isinstance(conditions, dict), "Invalid conditions")
    fields = truth["conditions"]
    matched = [k for k, v in fields.items() if conditions.get(k) == v]
    return dict(retained=len(matched), total=len(fields), missing_or_wrong=sorted(set(fields)-set(matched)),
                exact=all(option.get(k) == v for k, v in truth.items()))


def benchmark(spec, repeats=31):
    args = trial(spec)
    times = []
    for _ in range(repeats):
        start = perf_counter_ns()
        report = evaluate(*args)
        times.append(perf_counter_ns() - start)
    candidates = report["candidates"]
    require(report["selected"] == "edge", "No executable edge selected")
    options = dict(zip([c["name"] for c in candidates], args[-1]["options"], strict=True))
    ranked = min(candidates, key=lambda c: (c["impact"], c["cost"], -c["reuse"]))
    # Fix a rule-first enumeration before examining scores for the unranked control.
    order = ["rule", "edge"] + list(options)[2:]
    by_name = {c["name"]: c for c in candidates}
    first = next(name for name in order if not by_name[name]["rejected"])
    arms = {}
    for label, name in (("full", report["selected"]), ("no_filter", ranked["name"]),
                        ("first_valid_rule_first", first)):
        c = by_name[name]
        arms[label] = dict(selected=name, impact=c["impact"], cost=c["cost"],
                           **score(options[name], spec["truth"]))
    return dict(snapshot=args[1]["digest"], v1=args[0], options=options,
                screening=candidates, arms=arms, repeats=repeats,
                evaluate_median_ms=round(median(times)/1e6, 4))


def public_check(case):
    with PUBLIC.with_name("units.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames[1] == "单元", "Unit column moved")
        table = {row["单元"]: f"B{i}" for i, row in enumerate(reader, 2)}
        require(len(table) == reader.line_num - 1, "Duplicate units")
    require(table == case["units"], "Extract differs from source lookup")
    tools = EvidenceTools(build(PUBLIC))
    query = dict(question="Columbia", roles=["observation"])
    start = perf_counter_ns()
    result = tools.search_documents(**query)
    elapsed = perf_counter_ns() - start
    rows = []
    for e in result["evidence"]:
        loc = e["locator"]
        require(e["asset_id"] == "N2" and loc["page"] == case["page"]
                and loc["figure"] == case["figure"], "Incorrect document or location")
        rows.append(dict(unit=e["fields"]["unit_id"], cell=loc["columns"]["单元"],
                         evidence_id=e["evidence_id"]))
    require(result["status"] == "ok" and len(rows) == len(table)
            and {r["unit"]: r["cell"] for r in rows} == table, "Unexpected units")
    return dict(reference_method="AI-assisted source review", reference=case, query=query,
                evidence=rows, search_ms=round(elapsed/1e6, 4), human_ms=None)


def summarize(traces, truth):
    """A trace contains the first submitted draft and each actual revision in order."""
    rows = []
    seen = set()
    for trace in traces:
        key = trace["trace_id"]
        require(isinstance(key, str) and key.strip() and key not in seen, "Missing/duplicate trace ID")
        seen.add(key)
        ms, versions = trace["elapsed_ms"], trace["versions"]
        require(type(ms) in (int, float) and isfinite(ms) and ms > 0, "Invalid duration")
        require(isinstance(versions, list) and versions and trace["asset"] == "D4", "Expected D4 drafts")
        require(isinstance(trace["model"], str) and trace["model"].strip(), "Missing model")
        require(all(isinstance(v, dict) and set(truth) <= v.keys() for v in versions), "Incomplete draft")
        require(all(a != b for a, b in zip(versions, versions[1:])), "Duplicate revision")
        # Compare the proposal fields only. Trace annotations are not edits.
        revisions = sum(any(a[k] != b[k] for k in truth)
                        for a, b in zip(versions, versions[1:]))
        scores = [score(v, truth) for v in versions]
        rows.append(dict(trace_id=key, model=trace["model"], initial=scores[0], final=scores[-1],
                         revisions=revisions, elapsed_ms=ms))
    if not rows:
        return None
    return dict(trials=rows, retained=sum(r["final"]["retained"] for r in rows),
                total=sum(r["final"]["total"] for r in rows),
                revisions=sum(r["revisions"] for r in rows), median_ms=median(r["elapsed_ms"] for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path)
    parser.add_argument("--out", type=Path, default=Path("build/b-validation.json"))
    args = parser.parse_args()
    spec = load(SPEC)
    traces = load(args.traces) if args.traces else []
    require(isinstance(traces, list), "Expected a list of traces")
    report = dict(offline=benchmark(spec), public=public_check(spec["public"]),
                  device=summarize(traces, spec["truth"]))
    save(args.out, report)


if __name__ == "__main__":
    main()
