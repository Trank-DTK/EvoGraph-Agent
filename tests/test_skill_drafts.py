"""No credentials, network or private receipts needed for the #21 adapter checks."""
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts import skill_drafts as drafts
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


class DraftAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        patched = patch.object(drafts, "ROOT", root)
        patched.start()
        self.addCleanup(patched.stop)
        self.logs = root / "logs"
        self.logs.mkdir()
        for name in ("skills/maintenance-review/SKILL.md", "docs/run/fixture.json", "docs/trial-traces.json"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes((ROOT / name).read_bytes())

    def clear_logs(self):
        for path in self.logs.iterdir():
            path.unlink()

    def append_audit(self, key, rows):
        with (self.logs / drafts.AUDITS[key]).open("a", encoding="utf8") as stream:
            for row in rows:
                print(json.dumps(row), file=stream)

    def run_mock(self, record, omit=None):
        def post(*args, **kwargs):
            for key in drafts.AUDITS:
                if key != omit:
                    self.append_audit(key, record[key])
            return Mock(headers={"run_id": record["run_id"]})

        client = Mock()
        client.post.side_effect = post
        parsed = {k: record[k] for k in ("calls", "answer", "errors")}
        with patch.object(drafts, "parse", return_value=parsed), patch("sys.stdout", new=StringIO()):
            result = drafts.run(client, "before", 1)
        client.post.assert_called_once()
        return result

    def test_first_run_and_one_missing_log_only_capture_new_rows(self):
        for existing in (None, "documents", "graph"):
            with self.subTest(existing=existing):
                self.clear_logs()
                if existing:
                    self.append_audit(existing, [{"request_id": "old"}])
                record = sample("before")
                self.assertEqual(self.run_mock(record), record)

    def test_no_new_audit_after_call_fails(self):
        for key in drafts.AUDITS:
            for existing in (False, True):
                with self.subTest(key=key, existing=existing):
                    self.clear_logs()
                    if existing:
                        self.append_audit(key, [{"request_id": "old"}])
                    with self.assertRaisesRegex(ValueError, key):
                        self.run_mock(sample("before"), omit=key)

    def check_cli(self, records):
        for record in records:
            path = self.logs / f"skill-{record['run_id']}.json"
            path.write_text(json.dumps(record), encoding="utf8")
        argv = ["skill_drafts", "--check", *(r["run_id"] for r in records)]
        with patch("sys.argv", argv), patch("sys.stdout", new=StringIO()) as output:
            drafts.main()
        return json.loads(output.getvalue())

    def test_rollback_must_have_independent_mcp_requests(self):
        records = []
        for i, variant in enumerate(("before", "after", "before"), 1):
            record = sample(variant)
            record["run_id"] = f"debug-{i:032x}"
            for j, row in enumerate(record["documents"]):
                row["request_id"] = f"req-{100*i+j:016x}"
            for row in record["graph"]:  # started and end belong to the same request
                row["request_id"] = f"req-{100*i+99:016x}"
            for key in drafts.AUDITS:
                self.append_audit(key, record[key])
            records.append(record)
        summaries = self.check_cli(records)
        self.assertEqual(len(summaries), 3)
        self.assertTrue(all(s["answer_checked"] and s["sequence_matches"] for s in summaries))
        with self.assertRaisesRegex(ValueError, "repeated debug ID"):
            self.check_cli([records[0], records[0]])
        for keys in (("documents", "graph"), ("documents",), ("graph",)):
            with self.subTest(reused=keys):
                rollback = dict(records[2], **{k: records[0][k] for k in keys})
                with self.assertRaisesRegex(ValueError, "request"):
                    self.check_cli([*records[:2], rollback])
        partial = deepcopy(records[2])
        partial["documents"][0] = records[0]["documents"][0]
        with self.assertRaisesRegex(ValueError, "request"):
            self.check_cli([*records[:2], partial])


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
