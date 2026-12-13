"""No credentials, network or private receipts needed for the #21 adapter checks."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from scripts.skill_drafts import QUESTION, ROOT, SERVICES, bindings, package, verify


def sample(variant):
    name, _, steps = package(variant)
    calls = [dict(tool="read_skill_md", args=dict(skill_name=name))]
    calls.extend(dict(tool=t, args=a) for t, a in steps)
    raw = (ROOT / "docs/run/fixture.json").read_bytes()
    snapshot = sha256(raw).hexdigest()
    pack = json.loads(raw)
    traces = json.loads((ROOT / "docs/trial-traces.json").read_bytes())
    graph, = [r["result"] for r in traces if r["result"]["role"] == "reader"]
    expected = json.loads((ROOT / "docs/run/a-skill-bridge.json").read_bytes())["neo4j"]["reader"][variant]
    ids = [i for check in expected["source_checks"] for i in check["evidence_ids"]]
    if variant == "before":
        graph["status"], graph["paths"] = "pending", []
        graph["evidence_ids"] = [i for i in graph["evidence_ids"] if i not in
                                 {e["evidence_id"] for e in pack["evidence"] if e["asset_id"] == "D4"}]
    start = {k: graph[k] for k in ("tool", "request_id", "snapshot", "role", "dataset")}
    docs = []
    assets = ["D1"] + [c["asset_ids"][0] for c in expected["source_checks"]] + ["D5"]
    for n, asset in enumerate(assets):
        sources = [{k: e[k] for k in ("asset_id", "asset_version", "evidence_id")}
                   for e in pack["evidence"] if e["asset_id"] == asset]
        docs.append(dict(request_id=f"req-{n:016x}", snapshot=snapshot, sources=sources,
                         tool={"D1": "search_faultcase", "D5": "check_standard"}.get(asset, "search_documents"),
                         status="applicable" if asset == "D5" else "ok"))
    answer = dict(graph_status=expected["graph_status"], standard_status="applicable",
                  path_evidence_ids=ids)
    return dict(run_id="debug-" + "0"*32, variant=variant, question=QUESTION, errors=[],
                answer=json.dumps(answer), calls=calls, documents=docs, graph=[dict(start, status="started"), graph])


class SkillDraftTests(unittest.TestCase):
    def test_both_variants_and_archive(self):
        archive = json.loads((ROOT / "docs/run/a-skill-drafts.json").read_bytes())
        self.assertEqual([r["variant"] for r in archive], ["before", "after", "before"])
        self.assertEqual([r["sequence_matches"] for r in archive], [False, True, True])
        self.assertEqual(len({r["run_id"] for r in archive}), 3)
        for variant in ("before", "after"):
            record = sample(variant)
            result = verify(record, record)
            self.assertTrue(result["sequence_matches"])
            for row in archive:
                if row["variant"] == variant:
                    for key in ("snapshot", "skill", "graph_status", "standard_status", "path_evidence_ids"):
                        self.assertEqual(row[key], result[key])
                    self.assertEqual(set(row["source_calls"]), set(result["source_calls"]))

    def test_duplicate_lookup_remains_a_deviation(self):
        record = sample("before")
        record["calls"].insert(-1, deepcopy(record["calls"][3]))
        record["documents"].insert(-1, dict(record["documents"][1], request_id="req-" + "f"*16))
        result = verify(record, record)
        self.assertTrue(result["answer_checked"])
        self.assertFalse(result["sequence_matches"])
        self.assertEqual(result["source_calls"], ["D2", "D3", "D2"])

    def test_reject_changed_scope_and_nested_write(self):
        for mutation in ("other_skill", "write", "different_facts", "missing_clause"):
            record = sample("after")
            if mutation == "other_skill":
                record["calls"][0]["args"]["skill_name"] = "other"
            elif mutation == "write":
                record["calls"].insert(3, dict(tool="parallel_executor",
                                              args={"tasks": [["apply_ontology_update", {}, "x"]]}))
            elif mutation == "different_facts":
                record["calls"][2]["args"]["facts"]["environment"] = "wet"
            else:
                record["calls"].pop()
            with self.assertRaises(ValueError, msg=mutation):
                verify(record, record)

    def test_reject_modified_or_repeated_audit(self):
        record = sample("after")
        for key in ("graph", "documents"):
            logs = deepcopy(record)
            logs[key].append(logs[key][-1])
            with self.assertRaises(ValueError):
                verify(record, logs)
            logs = deepcopy(record)
            logs[key][-1]["snapshot"] = "stale"
            with self.assertRaises(ValueError):
                verify(logs, logs)

    def test_reject_contradictory_answer_and_missing_evidence(self):
        record = sample("after")
        answer = record["answer"]
        for bad in (answer + " 更正，证据不足", answer.replace('"ok"', '"pending"'),
                    '{"graph_status":"pending",' + answer[1:],
                    json.dumps(dict(json.loads(answer), path_evidence_ids=[]))):
            with self.assertRaises(ValueError):
                verify(dict(record, answer=bad), record)

    def test_binding_requires_exact_services_and_parameters(self):
        _, _, calls = package("before")
        rows = [dict(source="mcp", usage=service, origin_name=tool, tool_id=i,
                     inputs=str(dict.fromkeys(next(a for t, a in calls if t == tool))))
                for i, (tool, service) in enumerate(SERVICES.items())]
        self.assertEqual(bindings(rows, calls), list(range(4)))
        for wrong in (rows[:-1], rows + [rows[-1]], rows[:-1] + [dict(rows[-1], inputs="{}")],
                      rows[:-1] + [dict(rows[-1], usage="evograph-trial-proposer")]):
            with self.assertRaises(ValueError):
                bindings(wrong, calls)
