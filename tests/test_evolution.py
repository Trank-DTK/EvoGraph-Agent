"""B2 tests use independent namespaces on the same opt-in database as B1."""
import copy
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from evidence.bundle import load
from evolution.inference import empty_schema, infer, resolve_term
from evolution.service import Evolution
from graph_reasoning.store import GraphStore


RUN = Path(__file__).resolve().parents[1] / "docs" / "run"
SAMPLES = ["D1", "D2", "D2-08", "D3"]
KIND = "CONDITIONAL_ALTERNATIVE"


def samples():
    bundle = load(RUN / "fixture.json")
    nodes = {e["entity_id"]: e for e in bundle["entities"]}
    return [dict(r, source=nodes[r["source_entity_id"]], target=nodes[r["target_entity_id"]])
            for r in bundle["relations"]]


class InferenceTests(unittest.TestCase):
    def test_explicit_synonyms_only(self):
        rows = samples()
        self.assertEqual(resolve_term("七号柜", rows), {"classification": "synonym", "canonical": "P-07"})
        self.assertEqual(resolve_term("P-07", rows)["classification"], "exact")
        self.assertEqual(resolve_term("七号", rows)["classification"], "unknown")
        device = next(r["source"] for r in rows if r["source"]["name"] == "P-08")
        device["aliases"].append("七号柜")
        with self.assertRaises(ValueError):
            resolve_term("七号柜", rows)

    def test_initial_and_compatible_values(self):
        rows = [r for r in samples() if r["type"] != KIND]
        base, changes = infer(empty_schema(), rows)
        self.assertEqual(len(base["relation_types"]), 4)
        self.assertEqual(len(base["entity_types"]), 4)
        self.assertTrue(all(d["evidence_ids"] for d in changes))
        self.assertEqual(infer(base, list(reversed(rows))), (base, []))

    def test_relation_then_condition_then_instance(self):
        row = next(r for r in samples() if r["type"] == KIND)
        old = copy.deepcopy(row)
        del old["conditions"]["environment"]
        base, _ = infer(empty_schema(), [old])
        after, changes = infer(base, [row])
        self.assertEqual([c["op"] for c in changes], ["add_condition"])
        self.assertNotIn("environment", base["relation_types"][KIND]["conditions"])
        row["conditions"]["environment"] = "other"
        self.assertEqual(infer(after, [row]), (after, []))

    def test_conflicts_are_not_silent_schema_changes(self):
        row = next(r for r in samples() if r["type"] == KIND)
        base, _ = infer(empty_schema(), [row])
        for invalid in (dict(row, conditions={"revision": False}),
                        dict(row, target={"type": "Device"}), dict(row, evidence_ids=[])):
            with self.assertRaises(ValueError):
                infer(base, [invalid])


@unittest.skipUnless(os.getenv("B1_TEST_URI"), "Requires an isolated Neo4j test database")
class EvolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from neo4j import GraphDatabase
        password = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
        cls.driver = GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth)
        cls.addClassCleanup(cls.driver.close)
        cls.database = os.getenv("B1_TEST_DATABASE", "neo4j")
        Evolution(GraphStore(cls.driver, cls.database), "fixture").init_schema()

    def setUp(self):
        self.g = GraphStore(self.driver, self.database, "test_" + uuid4().hex)
        self.proposer = Evolution(self.g, "fixture")
        self.reviewer = Evolution(self.g, "fixture", role="reviewer", actor="test-review")
        self.publisher = Evolution(self.g, "fixture", role="publisher", actor="test-publish")
        self.g.ingest(load(RUN / "before.json"))

    def propose(self, assets=SAMPLES, version="v0"):
        reply = self.proposer.propose_ontology_update(assets, version)
        self.assertEqual(set(reply), {"status", "data", "evidence", "warnings", "missing_fields"})
        return reply["data"]["proposal_id"]

    def approval(self, pid, decision="approve"):
        return self.reviewer.review(pid, decision, "test only")["review_record_id"]

    def apply(self, pid, version="v0"):
        return self.publisher.apply_ontology_update(pid, version, self.approval(pid))["data"]

    def test_version_diff_review_and_lookup(self):
        pid = self.propose()
        self.assertEqual(pid, self.propose(list(reversed(SAMPLES))))
        self.assertFalse(self.g.facts("fixture")["relations"])
        self.assertEqual(self.apply(pid)["ontology_version"], "v1")
        self.g.ingest(load(RUN / "fixture.json"), 1)
        self.assertFalse(self.g.facts("fixture")["relations"])
        self.assertEqual(self.apply(self.propose(SAMPLES, "v1"), "v1")["ontology_version"], "v1")
        upgrade = self.propose(["D4"], "v1")
        self.assertFalse(self.g.facts("fixture", kind=KIND)["relations"])
        self.assertEqual(self.apply(upgrade, "v1")["ontology_version"], "v2")
        v1, v2 = self.proposer.ontology("v1"), self.proposer.ontology()
        self.assertNotIn(KIND, v1["schema"]["relation_types"])
        self.assertEqual([d["name"] for d in v2["changes"]], [KIND])
        self.assertEqual(len(self.g.facts("fixture")["relations"]), 8)
        self.assertEqual(len(self.g.facts("fixture", version=1)["relations"]), 7)
        edge, = self.g.facts("fixture", kind=KIND)["relations"]
        self.assertEqual(edge["evidence"][0]["asset_id"], "D4")
        self.assertEqual(edge["proposal_id"], upgrade)
        self.assertEqual(self.proposer.proposal(upgrade)["review"]["review_record_id"], edge["review_record_id"])
        self.assertEqual(self.proposer.propose_ontology_update(["D4"], "v2")["status"], "no_change")
        self.assertEqual(self.proposer.propose_ontology_update(["absent"], "v2")["status"], "pending")

    def test_d4_already_expressible(self):
        self.g.ingest(load(RUN / "fixture.json"), 1)
        self.apply(self.propose(SAMPLES + ["D4"]))
        self.g.ingest(load(RUN / "before.json"), 2)
        self.g.ingest(load(RUN / "fixture.json"), 3)
        reply = self.proposer.propose_ontology_update(["D4"], "v1")
        self.assertEqual(reply["status"], "instance_only")
        self.assertEqual(reply["data"]["changes"], [])
        self.assertEqual(self.apply(reply["data"]["proposal_id"], "v1")["ontology_version"], "v1")

    def test_reviewer_cannot_publish_or_replay_own_approval(self):
        pid = self.propose()
        rid = self.approval(pid)
        same_actor = Evolution(self.g, "fixture", role="publisher", actor=self.reviewer.actor)
        with self.assertRaises(PermissionError):
            same_actor.apply_ontology_update(pid, "v0", rid)
        self.assertFalse(self.g.facts("fixture")["relations"])
        receipt = self.publisher.apply_ontology_update(pid, "v0", rid)["data"]
        with self.assertRaises(PermissionError):
            same_actor.apply_ontology_update(pid, "v0", rid)
        self.assertEqual(self.proposer.proposal(pid)["receipt"], receipt)

    def test_no_approval_rejected_and_immutable(self):
        pid = self.propose()
        self.assertEqual(self.publisher.apply_ontology_update(pid, "v0", "fake")["status"], "pending")
        rid = self.approval(pid, "reject")
        self.assertEqual(self.publisher.apply_ontology_update(pid, "v0", rid)["status"], "rejected")
        with self.assertRaises(ValueError):
            self.approval(pid)
        self.assertFalse(self.g.facts("fixture")["relations"])
        # Neither proposing nor rejecting a draft should take over the B1 domain.
        rid = self.g.inspect("fixture")["relations"][0]["relation_id"]
        self.g.publish_baseline("fixture", 1, [rid], reviewer="baseline",
                                reason="test baseline", ontology_version="test-v1")
        self.assertEqual(len(self.g.facts("fixture")["relations"]), 1)

    def test_overlapping_reviews_do_not_reuse_approval(self):
        first = self.propose(["D1"])
        self.apply(first)
        larger = self.propose(["D2", "D3"], "v1")
        small = self.propose(["D3"], "v1")
        review = self.approval(larger)
        self.apply(small, "v1")
        self.assertEqual(self.publisher.apply_ontology_update(larger, "v1", review)["status"], "stale")

    def test_same_base_changed_facts_invalidate_approval(self):
        self.apply(self.propose())
        self.g.ingest(load(RUN / "fixture.json"), 1)
        first = self.propose(["D1"], "v1")
        all_old = self.propose(SAMPLES, "v1")
        review = self.approval(all_old)
        self.apply(first, "v1")
        self.assertEqual(self.publisher.apply_ontology_update(all_old, "v1", review)["status"], "stale")
        self.assertEqual(self.proposer.ontology()["version"], "v1")

    def test_wrong_role_record_or_domain(self):
        pid = self.propose()
        rid = self.approval(pid)
        with self.assertRaises(PermissionError):
            self.proposer.review(pid, "approve", "fake")
        with self.assertRaises(PermissionError):
            self.proposer.apply_ontology_update(pid, "v0", rid)
        with self.assertRaises(PermissionError):
            self.publisher.apply_ontology_update(pid, "v0", "wrong")
        with self.assertRaises(ValueError):
            Evolution(self.g, "public").proposal(pid)
        self.assertFalse(self.g.facts("fixture")["relations"])
        self.apply(pid)
        with self.assertRaisesRegex(ValueError, "ontology review"):
            self.g.publish_baseline("fixture", 1, ["fake"], reviewer="x", reason="x", ontology_version="v1")

    def test_stale_snapshot(self):
        pid = self.propose()
        rid = self.approval(pid)
        self.g.ingest(load(RUN / "fixture.json"), 1)
        self.assertEqual(self.publisher.apply_ontology_update(pid, "v0", rid)["status"], "stale")
        self.assertFalse(self.g.facts("fixture")["relations"])

    def test_preexisting_baseline_requires_coverage(self):
        rid = self.g.inspect("fixture", kind="HAS_MODEL")["relations"][0]["relation_id"]
        self.g.publish_baseline("fixture", 1, [rid], reviewer="baseline",
                                reason="test", ontology_version="baseline")
        self.assertEqual(self.proposer.propose_ontology_update(["D1"], "v0")["status"], "pending")
        receipt = self.apply(self.propose())
        self.assertNotIn(rid, receipt["affected_ids"])
        self.assertEqual(len(self.g.facts("fixture")["relations"]), 7)

    def test_competing_proposals(self):
        other = self.propose(["D1"])
        rid = self.approval(other)
        self.apply(self.propose())
        self.assertEqual(self.publisher.apply_ontology_update(other, "v0", rid)["status"], "stale")
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.propose()

    def test_concurrent_idempotent_publish(self):
        pid = self.propose()
        rid = self.approval(pid)
        def run(_):
            return self.publisher.apply_ontology_update(pid, "v0", rid)["data"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(run, (1, 2)))
        self.assertEqual(sorted(r["replayed"] for r in replies), [False, True])
        self.assertEqual(self.proposer.ontology()["version"], "v1")
        self.assertEqual(len(self.g.facts("fixture")["relations"]), 7)

    def test_transaction_rolls_back(self):
        pid = self.propose()
        rid = self.approval(pid)
        write = self.publisher._commit

        def fail(*args):
            write(*args)
            raise RuntimeError("simulated failure after updates")

        with patch.object(self.publisher, "_commit", side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.publisher.apply_ontology_update(pid, "v0", rid)
        self.assertEqual(self.proposer.proposal(pid)["state"], "approved")
        self.assertFalse(self.g.facts("fixture")["relations"])
        with self.assertRaises(ValueError):
            self.proposer.ontology("v1")
        self.assertFalse(self.apply(pid)["replayed"])
