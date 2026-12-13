import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from evidence.acceptance import run
from evidence.board import page
from evidence.bundle import load
from evidence.coordination import execute, export_revision, feedback, suggest
from evidence.crosscheck import RUN
from evidence.ledger import Ledger
from evidence.release import (bind_pending, change_event, compare_d4, publish_reviewed,
                              receipt_event, review_bound, validate_binding)
from evidence.sandbox import Session
from evidence.task import Task, benchmark, handoff, simulated
from graph_reasoning.snapshot import digest
from mcp_server.domains import skill_config


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.p = load(RUN / "fixture.json")
        self.a = load(RUN / "cases/test-02.json")["inputs"]
        self.b2 = load(RUN / "b2-evolution.json")
        self.schema = self.b2["schemas"]["v1"]
        self.next = self.b2["schemas"]["v2"]
        self.args = self.p, self.schema, "v1", self.a
        self.plan = compare_d4(*self.args)
        self.step = self.b2["steps"][-1]
        self.event = receipt_event(self.plan, *self.args, self.step)
        self.config = skill_config("fixture")
        self.old = dict(self.config, relations=self.config["relations"][:-1])
        self.summary = simulated("applied")
        self.task = Task(self.p, self.summary)
        self.now = datetime.now(timezone.utc)

    def test_d4(self):
        edge, rule, missing = self.plan["candidates"]
        self.assertLess(missing["cost"], edge["cost"])
        self.assertIn("conditions", missing["rejected"])
        self.assertLess(edge["impact"], rule["impact"])
        self.assertEqual(edge, self.plan["selected"])
        self.assertEqual(edge["diff"], self.step["changes"])

    def test_semantic_vetoes(self):
        good = self.plan["selected"]["option"]
        for option in (dict(good, direction=["B", "A"]), dict(good, types=["Model", "Part"])):
            result = compare_d4(*self.args, alternatives=[option],
                                semantic=lambda *args: dict(valid=True, reason="simulated"))
            self.assertIsNone(result["selected"])
        self.assertIsNone(compare_d4(*self.args, alternatives=[])["selected"])
        result = compare_d4(*self.args, semantic=lambda *args: dict(valid=False, reason="unclear"))
        self.assertEqual(result["status"], "manual_review")

    def test_clause_block(self):
        self.a["facts"]["records_complete"] = False
        self.assertEqual(compare_d4(*self.args)["status"], "manual_review")

    def test_instance_only(self):
        result = compare_d4(self.p, self.next, "v2", self.a)
        self.assertEqual((result["next_version"], result["operations"]), ("v2", []))

    def test_tamper_and_stale(self):
        with self.assertRaises(ValueError):
            validate_binding(self.plan, self.p, self.schema, "v2", self.a)
        self.plan["selected"]["diff"].clear()
        with self.assertRaises(ValueError):
            receipt_event(self.plan, *self.args, self.step)

    def test_actor_separation(self):
        self.step["receipt"]["publisher"] = self.step["review"]["reviewer"]
        with self.assertRaises(ValueError):
            receipt_event(self.plan, *self.args, self.step)

    def test_replay(self):
        self.step["receipt"]["replayed"] = True
        self.assertEqual(receipt_event(self.plan, *self.args, self.step), self.event)

    def test_operator_adapter(self):
        api = Mock()
        doc = dict(proposal_id="simulation", state="pending", changes=self.step["changes"],
                   dataset="fixture", snapshot_version=2, base_version="v1", asset_ids=["D4"],
                   evidence_ids=self.plan["evidence"])
        api.propose_ontology_update.return_value = dict(data=doc)
        bound = bind_pending(api, self.plan, *self.args)
        saved = dict(state="pending", data=doc)
        api.proposal.return_value = saved
        with self.assertRaises(ValueError):
            publish_reviewed(api, bound, self.plan, *self.args)
        api.apply_ontology_update.assert_not_called()
        review_bound(api, bound, self.plan, *self.args, "approve", "fixture")
        reason = api.review.call_args[0][-1]
        entry = dict(self.step["review"], proposal_id="simulation", reason=reason)
        entry.pop("review_record_id")
        entry["review_record_id"] = digest(entry)
        saved.update(state="approved", review=entry)
        record = dict(self.step["receipt"], proposal_id="simulation", review_record_id=entry["review_record_id"])
        api.apply_ontology_update.return_value = dict(status="applied", data=record)
        self.assertEqual(publish_reviewed(api, bound, self.plan, *self.args)["after"], "v2")

    def test_no_publication(self):
        for state in ("pending", "approved", "rejected"):
            for env in ("dry", "wet", None):
                self.a["facts"]["environment"] = env
                row = Task(self.p, simulated(state)).run(self.a)
                self.assertEqual(row["status"], "pending")
                self.assertIn("fitment_evidence", row["missing"])
        self.assertIn("graph_release", Task(self.p, None).run(self.a)["missing"])

    def test_summary_integrity(self):
        for change in ("edges", "trials", "state"):
            bad = simulated("pending")
            if change == "trials":
                bad["trials"][0]["evidence_ids"] = []
            else:
                bad["proposer"][change] = self.summary["proposer"][change]
            with self.assertRaises(ValueError):
                handoff(bad, self.p)

    def test_version_visibility(self):
        self.assertEqual(Session(self.p, "v1").decide(**self.a)["record"]["status"], "pending")
        self.assertEqual(Session(self.p, "v2").decide(**self.a)["record"]["status"], "supported")

    def test_refresh(self):
        task = Task(self.p, simulated("approved"))
        a = task.run(self.a)
        task.refresh(self.summary, self.event)
        b = task.run(parent=a["plan_id"])
        self.assertEqual((a["status"], b["status"]), ("pending", "supported"))
        self.assertEqual(b["decision"]["reused"], [])
        self.assertNotEqual(a["knowledge"], b["knowledge"])
        with self.assertRaises(ValueError):
            task.refresh(simulated("pending"), self.event)

    def test_incremental(self):
        totals = benchmark(self.p, self.summary, self.a, 2)
        self.assertEqual(totals["incremental"]["reused"], 6)
        self.assertEqual(totals["full"]["computed"], 12)

    def test_feedback(self):
        gap = Session(self.p, "v1").decide(**self.a)
        args = self.p, self.schema, self.config, gap
        self.assertEqual(feedback(*args)["state"], "pending")
        for failure in ("timeout", "misread", "missing_source"):
            self.assertNotIn("draft", feedback(*args, failure))

    def test_skill_scope(self):
        for kind, expected in (("HAS_UNIT", "unrelated"), ("UNKNOWN", "manual_scope")):
            e = change_event("fixture", "ontology", "v1", "v2", self.now.isoformat(),
                             refs={"type": [kind]}, source="test")
            self.assertEqual(suggest(e, self.p, self.next, self.old)["state"], expected)

    def test_patch(self):
        args = self.event, self.p, self.next, self.old
        diff = suggest(*args)
        auth = dict(approved=True, proposer="a", reviewer="b", proposal_id=diff["proposal"]["proposal_id"],
                    patch_id=diff["patch_id"])
        for change in (dict(tools=["apply_ontology_update"]), dict(steps=[]), dict(arguments={"max_hops": 99})):
            with self.assertRaises(ValueError):
                export_revision(*args, dict(diff, **change), auth)
        revision = export_revision(*args, diff, auth)
        self.assertEqual(revision["rollback"], self.old)
        self.assertEqual(execute(self.p, self.summary, self.a, revision["config"])["status"], "supported")

    def test_ledger(self):
        ledger = Ledger(":memory:")
        self.addCleanup(ledger.close)
        report = self.task.run(self.a)
        ledger.save(report)
        later = self.now + timedelta(days=1)
        event = change_event("fixture", "standard", "T1", "T2", later.isoformat(),
                             refs={"standard": ["TEST-01@T1/1"]}, source="fixture")
        self.assertFalse(ledger.ingest(event, self.now.isoformat()))
        notice, = ledger.ingest(event, later.isoformat())
        self.assertEqual(notice["risk"], "reuse_only")
        self.assertFalse(ledger.ingest(event, later.isoformat()))
        with self.assertRaises(ValueError):
            ledger.recheck(event["event_id"], report["report_id"], {}, self.task)
        self.assertEqual(ledger.get(report["report_id"]), report)
        with self.assertRaises(ValueError):
            ledger.ingest(dict(event, dataset="public"), later.isoformat())

    def test_acceptance(self):
        demo = run(iterations=1)
        self.assertEqual(page(demo).count("<article"), 4)
        self.assertNotIn("<script", page(demo))
        self.assertEqual([e["actual"] for e in demo["history"]["events"]], [["A"], ["A", "B"], []])
        pair = demo["history"]["authorized_recheck"]
        self.assertEqual((pair["original"]["status"], pair["new"]["status"]), ("supported", "pending"))
        self.assertEqual(len(demo["skills"]["after"]["source_checks"]), 3)


class RecheckRegression(unittest.TestCase):
    def setUp(self):
        self.task = Task(load(RUN / "fixture.json"), simulated("applied"))
        self.report = self.task.run(load(RUN / "cases/test-02.json")["inputs"])
        self.ledger = Ledger(":memory:")
        self.addCleanup(self.ledger.close)
        self.ledger.save(self.report)
        now = datetime.now(timezone.utc).isoformat()
        self.event = change_event("fixture", "standard", "T1", "T2", now,
                                  refs={"standard": ["TEST-01@T1/1"]}, source="fixture-revision")
        self.other = change_event("fixture", "fact", "1", "2", now,
                                  scope={"device": "P-99"}, source="unrelated")
        self.notice, = self.ledger.ingest(self.event, now)
        self.key = self.event["event_id"], self.report["report_id"]
        auth = dict(event=self.key[0], report=self.key[1], approved=True,
                    operator="fixture-operator", reason="review revised clause")
        self.args = (*self.key, auth, self.task)

    def manifest(self, version="T2", clause="1"):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        fixture = RUN.parents[1] / "examples" / "fixture"
        card, = load(fixture / "D5.json")
        card.update(version=version, clause=clause, text="模拟新版另需第二份确认记录。")
        card["requires"]["second_confirmation"] = True
        asset = next(a for a in load(fixture / "manifest.json")["assets"] if a["asset_id"] == "D5")
        asset.update(version=version, source_uri="fixture://D5-" + version + ".json")
        (folder / "D5.json").write_text(json.dumps([card]), encoding="utf8")
        path = folder / "manifest.json"
        path.write_text(json.dumps(dict(dataset="fixture", assets=[asset])), encoding="utf8")
        return path

    def assert_pending(self, reason):
        with self.assertRaisesRegex(ValueError, reason):
            self.ledger.recheck(*self.args)
        entry = self.ledger.audit(*self.key)
        self.assertEqual(entry["notice"]["state"], "needs_review")
        self.assertNotIn("review", entry)
        self.assertEqual(entry["original"], self.report)
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM reports").fetchone()[0], 1)

    def test_unrelated_refresh(self):
        self.task.refresh(simulated("applied"), self.other)
        self.assert_pending("target event")

    def test_event_label_only(self):
        self.task.refresh(simulated("applied"), self.event)
        self.assert_pending("target standard")

    def test_wrong_revision(self):
        with self.assertRaisesRegex(ValueError, "standard revision"):
            self.task.refresh(simulated("applied"), self.event, standard_manifest=self.manifest("T3"))
        self.assert_pending("target event")

    def test_different_clause_same_revision(self):
        with self.assertRaisesRegex(ValueError, "target clause"):
            self.task.refresh(simulated("applied"), self.event, standard_manifest=self.manifest(clause="2"))
        self.assert_pending("target event")
        self.task.refresh(simulated("applied"), self.event, standard_manifest=self.manifest())
        self.assertEqual(self.ledger.recheck(*self.args)["review"]["applied_version"], "T2")

    def test_same_version_loaded_for_another_event(self):
        other = change_event("fixture", "standard", "T1", "T2", self.event["effective"],
                             refs=self.event["refs"], source="different-revision")
        self.task.refresh(simulated("applied"), other, standard_manifest=self.manifest())
        self.task.refresh(simulated("applied"), self.event)
        self.assert_pending("target standard")

    def test_unrelated_change_after_loading(self):
        self.task.refresh(simulated("applied"), self.event, standard_manifest=self.manifest())
        self.task.refresh(simulated("applied"), self.other)
        self.assert_pending("target event")
        self.task.refresh(simulated("applied"), self.event, standard_manifest=self.manifest())
        self.assertEqual(self.ledger.recheck(*self.args)["new"]["active_versions"]["D5"], "T2")

    def test_new_clause_evaluated(self):
        self.task.refresh(simulated("applied"), self.event, standard_manifest=self.manifest())
        pair = self.ledger.recheck(*self.args)
        self.assertEqual(pair["original"], self.report)
        self.assertEqual(pair["review"]["applied_version"], "T2")
        self.assertEqual(pair["new"]["status"], "pending")
        self.assertEqual(pair["new"]["missing"], ["second_confirmation"])
        self.assertEqual(pair["original"]["status"], "supported")
        self.assertNotEqual(pair["original"]["decision"]["id"], pair["new"]["decision"]["id"])
        ids = []
        for report, version in ((pair["original"], "T1"), (pair["new"], "T2")):
            record = report["decision"]["record"]
            self.assertEqual(record["inputs"]["standard"]["version"], version)
            source, = [e for e in record["assessment"]["evidence"] if e["role"] == "standard"]
            self.assertEqual(source["asset_version"], version)
            ids.append(source["evidence_id"])
        self.assertNotEqual(*ids)
        self.assertEqual(pair, self.ledger.recheck(*self.args))
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM reports").fetchone()[0], 2)
