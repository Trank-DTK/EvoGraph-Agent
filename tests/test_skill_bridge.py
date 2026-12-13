"""Cross-team fixture contracts, no integration credentials required."""
import os
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from evidence.bundle import load
from evidence.coordination import feedback
from evidence.sandbox import Session
from evidence.workbench import fixture
from graph_reasoning.snapshot import digest
from mcp_server.domains import skill_config
from scripts.skill_bridge import ARCHIVE, demo, plan_event, submit_gap


class SkillBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.pack, cls.schemas, cls.inputs = fixture()
        cls.archive = load(ARCHIVE)
        cls.event = cls.archive["published"]["event"]
        cls.config = skill_config("fixture")
        cls.previous = dict(cls.config, relations=cls.config["relations"][:-1])

    def plan(self, event):
        return plan_event(event, self.pack, self.schemas["v2"], self.previous)

    def test_archived_event_produces_reversible_diff(self):
        report = demo()
        self.assertEqual(report["patch_id"], self.plan(self.event)["patch_id"])
        self.assertEqual(report["config"], self.config)
        self.assertEqual(report["rollback"], self.previous)
        self.assertIsNone(report["neo4j"])
        self.assertFalse(report["nexent_deployed"])
        before, after = report["local_replay"].values()
        self.assertEqual((before["status"], after["status"]), ("pending", "supported"))
        self.assertEqual(before["inputs"], after["inputs"])
        self.assertEqual(after["source_checks"][:-1], before["source_checks"])
        self.assertEqual(after["source_checks"][-1]["evidence_ids"], report["feedback"]["evidence"])

    def test_fact_unrelated_and_unknown_do_not_patch(self):
        self.assertEqual(self.plan(self.archive["instance_only"]["event"])["state"], "no_schema_change")
        for kind, status in [("HAS_HISTORY", "unrelated"), ("UNCLASSIFIED", "manual_scope")]:
            event = dict(self.event, refs={"type": [kind]})
            del event["event_id"]
            out = self.plan(dict(event, event_id=digest(event)))
            self.assertEqual(out, dict(state=status, steps=[]))

    def test_missing_or_invalid_relation_types_require_manual_scope(self):
        for refs in ({"relation": ["rel-example"]}, {}, None, {"type": []}, {"type": None},
                     {"type": "HAS_HISTORY"}, {"type": [""]}, {"type": [{}]}):
            with self.subTest(refs=refs):
                event = dict(self.event, refs=refs)
                del event["event_id"]
                self.assertEqual(self.plan(dict(event, event_id=digest(event))),
                                 dict(state="manual_scope", steps=[]))
        with self.assertRaises(ValueError):
            self.plan(dict(self.event, refs={}))

    def test_changed_scope_even_with_new_digest_is_rejected(self):
        for change in [dict(dataset="public"), dict(source="different"), dict(before="v0"),
                       dict(scope=dict(self.event["scope"], revision="R3"))]:
            event = dict(self.event, **change)
            del event["event_id"]
            with self.assertRaises(ValueError):
                self.plan(dict(event, event_id=digest(event)))

    def test_no_proposal_for_nonstructural_failures(self):
        service = Mock()
        gap = Session(self.pack, "v1").decide(**self.inputs)
        for failure, route in [("timeout", "retry"), ("misread", "clarify"), ("missing_source", "retrieve")]:
            reply = feedback(self.pack, self.schemas["v1"], self.config, gap, failure)
            result = submit_gap(service, reply, self.pack, self.schemas["v1"], self.inputs)
            self.assertEqual(result, dict(state=route, submitted=False))
        self.assertFalse(service.mock_calls)

    def test_wrong_execution_or_evidence_never_reaches_proposer(self):
        service = Mock()
        gap = Session(self.pack, "v1").decide(**self.inputs)
        reply = feedback(self.pack, self.schemas["v1"], self.config, gap)
        wrong = deepcopy(reply)
        wrong["draft"]["evidence"] = []
        for change in [wrong, dict(reply, execution="other"), dict(reply, destination="maintenance-review")]:
            with self.assertRaises(ValueError):
                submit_gap(service, change, self.pack, self.schemas["v1"], self.inputs)
        self.assertFalse(service.mock_calls)

    def test_drifted_tool_signature_cannot_pass_preflight(self):
        with patch("scripts.skill_bridge.GraphTools.query_graph", lambda self, start, target: None):
            with self.assertRaises(TypeError):
                demo()


@unittest.skipUnless(os.getenv("B1_TEST_URI"), "Dedicated Neo4j test instance required")
class PendingBridgeTests(unittest.TestCase):
    def test_gap_replay_creates_one_pending_proposal_without_publishing(self):
        from neo4j import GraphDatabase

        from evolution.service import Evolution
        from scripts.prepare_trial import prepare_trial

        _, pack, schemas, inputs = fixture()
        decision = Session(pack, "v1").decide(**inputs)
        gap = feedback(pack, schemas["v1"], skill_config("fixture"), decision)
        password = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
        with GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth) as driver:
            fresh = prepare_trial(driver, "proposer", os.getenv("B1_TEST_DATABASE", "neo4j"))
            service = Evolution(fresh, "fixture")
            head = fresh.facts("fixture")
            with patch.object(service, "proposal", wraps=service.proposal) as saved:
                for _ in range(2):
                    receipt = submit_gap(service, gap, pack, schemas["v1"], inputs)
                    self.assertEqual(receipt["state"], "pending")
                    self.assertFalse(receipt["publication"])
                self.assertEqual(saved.call_count, 2)
                self.assertEqual(saved.call_args_list[0], saved.call_args_list[1])
            self.assertEqual(head, fresh.facts("fixture"))
            self.assertEqual(service.ontology()["version"], "v1")
