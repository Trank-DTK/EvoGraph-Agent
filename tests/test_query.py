"""Offline routing and traversal checks plus opt-in tests on isolated Neo4j namespaces."""
import asyncio
import copy
import os
import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from evidence.bundle import load
from graph_reasoning.demo import run
from graph_reasoning.query import GraphReader, GraphTools, FITMENT, HISTORY
from graph_reasoning.retrieval import retrieve
from graph_reasoning.store import GraphStore


RUN = Path(__file__).resolve().parents[1] / "docs" / "run"
REVIEW = dict(reviewer="b3-test", reason="test only", ontology_version="test-v1")


class RouterTests(unittest.TestCase):
    def setUp(self):
        # No database driver: a successful direct lookup guarantees no graph read.
        self.public = GraphTools(None, load(RUN / "public.json"))
        self.graph = GraphTools(None, load(RUN / "fixture.json"))

    def test_document_history_and_rule_use_single_tool(self):
        for inputs, expected in [
            ({"question": "Columbia"}, "search_documents"),
            ({"device": "哥伦比亚号主配电板", "question": "历史工单"}, "search_faultcase"),
            ({"standard": load(RUN / "cases/public-03.json")["inputs"]}, "check_standard"),
        ]:
            reply = retrieve(self.public, **inputs)
            self.assertEqual([c["tool"] for c in reply["data"]["calls"]], [expected])
            self.assertTrue(reply["evidence"])
        self.assertEqual(reply["status"], "pending")
        self.assertIn("subchapter_j_applicable", reply["missing_fields"])

    def test_explicit_alias_or_id_only(self):
        root, = self.graph._resolve("七号柜")
        for key in ("P-07", "p07", root):
            self.assertEqual(self.graph._resolve(key), [root])
        self.assertEqual(self.graph._resolve("七号"), [])
        self.assertEqual(self.public._resolve("P-07"), [])
        self.assertEqual(retrieve(self.graph, candidate="B")["missing_fields"], ["device"])

    def test_reject_bad_arguments_before_db(self):
        for args in ({"max_hops": True}, {"max_hops": 0}, {"max_hops": 4},
                     {"relations": []}, {"relations": ["UNLISTED"]},
                     {"facts": []}, {"facts": {"revision": 2}}, {"target": []}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.graph.query_graph("P-07", **args)
        limited = GraphTools(None, load(RUN / "fixture.json"), allowed_relations=["HAS_MODEL"])
        with self.assertRaises(ValueError):
            limited.query_graph("P-07", relations=list(FITMENT))
        with self.assertRaises(TypeError):
            limited.query_graph("P-07", dataset="public")

    def test_ambiguous_plate_never_chosen_automatically(self):
        graph = self.graph
        root, = graph._resolve("P-07")
        original = next(r for r in graph.claims.values() if r["source_entity_id"] == root)
        conflict = dict(original, conditions={"revision": "R3"}, relation_id="different")
        edges = {root: [(original, "v1"), (conflict, "v1")]}
        data = dict(paths=[], excluded=[])
        reply = graph._walk(root, graph._resolve("B")[0], edges, 3, {}, data, True)
        self.assertEqual(reply, ("pending", ["plate_review"]))
        self.assertEqual(len(data["excluded"]), 2)
        self.assertFalse(data["paths"])

    def test_reader_requires_role_dataset_and_original_bytes(self):
        raw = (RUN / "fixture.json").read_bytes()
        reader = GraphReader(None, raw, allowed_relations=FITMENT)
        valid = dict(role="reader", dataset="fixture", snapshot=sha256(raw).hexdigest())
        for wrong in (dict(role="publisher"), dict(dataset="public"),
                      dict(snapshot=sha256(raw + b" ").hexdigest())):
            ctx = SimpleNamespace(**dict(valid, **wrong))
            with self.assertRaises(PermissionError):
                asyncio.run(reader.query_graph(ctx, start="P-07"))

    def test_no_transitive_substitution_or_cycle(self):
        graph = self.graph
        a, b, c = [graph._resolve(n)[0] for n in "ABC"]
        first = next(r for r in graph.claims.values() if r["type"] == FITMENT[-1])
        second = dict(first, source_entity_id=b, target_entity_id=c)
        edges = {a: [(first, "v2")], b: [(second, "v2")]}
        data = dict(paths=[], excluded=[], partial_path=[])
        self.assertEqual(graph._walk(a, c, edges, 3, first["conditions"], data, False)[0],
                         "not_found")
        cyclic = dict(first, target_entity_id=a)
        self.assertEqual(graph._walk(a, c, {a: [(cyclic, "v2")]}, 3, {}, data, False)[0],
                         "not_found")


@unittest.skipUnless(os.getenv("B1_TEST_URI"), "Set B1_TEST_URI to a dedicated Neo4j test instance")
class GraphQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from neo4j import GraphDatabase
        password = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
        cls.driver = GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth)
        cls.addClassCleanup(cls.driver.close)
        cls.database = os.getenv("B1_TEST_DATABASE", "neo4j")
        cls.store = GraphStore(cls.driver, cls.database, "b3test_" + uuid4().hex)
        cls.store.init_schema()
        cls.bundle = load(RUN / "fixture.json")
        cls.store.ingest(cls.bundle)
        cls.store.publish_baseline("fixture", 1, [r["relation_id"] for r in cls.bundle["relations"]],
                                   **REVIEW)
        cls.tools = GraphTools(cls.store, cls.bundle)

    def test_three_hops_use_published_citations(self):
        reply = self.tools.query_graph("七号柜", "B", facts={"environment": "dry"})
        self.assertEqual(reply["status"], "ok")
        path, = reply["data"]["paths"]
        self.assertEqual([e["type"] for e in path], list(FITMENT))
        self.assertEqual([e["target"] for e in path], ["M", "A", "B"])
        self.assertEqual(path[-1]["matched"], {"environment": "dry", "model": "M", "revision": "R2"})
        index = {e["evidence_id"]: e for e in reply["evidence"]}
        for edge, source in zip(path, ("D2", "D3", "D4")):
            self.assertEqual({index[k]["asset_id"] for k in edge["evidence_ids"]}, {source})
            self.assertTrue(all(index[k]["locator"] and index[k]["excerpt"] for k in edge["evidence_ids"]))
        self.assertEqual(reply["data"]["ontology_version"], "test-v1")
        # The unrelated R3 configuration is excluded, not counted as an overall conflict.
        self.assertEqual(reply["data"]["excluded"][0]["conflicts"][0]["expected"], "R3")

    def test_condition_conflicts_and_missing(self):
        for start, facts, status, field in (
            ("P-08", {"environment": "dry"}, "conflict", "revision"),
            ("P-07", {"environment": "wet"}, "conflict", "environment"),
            ("P-07", {"revision": "R3"}, "conflict", "revision"),
            ("P-07", {"model": "M2"}, "conflict", "model"),
            ("P-07", {}, "pending", "environment"),
            ("P-09", {"revision": "R2"}, "pending", "revision"),
        ):
            reply = self.tools.query_graph(start, "B", facts=facts)
            self.assertEqual(reply["status"], status)
            self.assertFalse(reply["data"]["paths"])
            if status == "conflict":
                self.assertIn(field, [x["field"] for e in reply["data"]["excluded"] for x in e["conflicts"]])
            else:
                self.assertIn(field, reply["missing_fields"])

    def test_direction_depth_scope_and_no_guessing(self):
        self.assertEqual(self.tools.query_graph("B", "A")["status"], "not_found")
        self.assertEqual(self.tools.query_graph("unknown", "A")["status"], "not_found")
        truncated = self.tools.query_graph("P07", "B", max_hops=2)
        self.assertEqual(truncated["missing_fields"], ["hop_limit"])
        self.assertEqual(len(truncated["data"]["partial_path"]), 2)
        limited = self.tools.query_graph("P-07", "B", relations=["HAS_MODEL"])
        self.assertFalse(limited["data"]["paths"])
        self.assertEqual(self.tools.query_graph("P-07", max_hops=1)["data"]["paths"][0][0]["target"], "M")
        with patch("graph_reasoning.query.MAX_EDGES", 1):
            self.assertEqual(self.tools.query_graph("P07", "B")["missing_fields"], ["edge_budget"])

    def test_history_does_not_become_compatibility(self):
        only_history = self.tools.query_graph("P-01", "B", relations=list(HISTORY))
        self.assertEqual(only_history["status"], "ok")
        self.assertTrue(any("历史" in w for w in only_history["warnings"]))
        self.assertFalse(self.tools.query_graph("P-01", "B")["data"]["paths"])
        self.assertEqual(retrieve(self.tools, device="P-01", candidate="B")["status"], "pending")

    def test_missing_fact_not_backfilled_from_restriction(self):
        review = retrieve(self.tools, device="P-07", candidate="B")
        self.assertEqual(review["status"], "pending")
        self.assertEqual(review["missing_fields"], ["environment"])
        self.assertEqual([c["tool"] for c in review["data"]["calls"]].count("search_documents"), 1)
        self.assertEqual(retrieve(self.tools, device="P-07", candidate="B",
                                  facts={"environment": "dry"})["missing_fields"], ["standard"])

    def test_withdrawal_and_unpublished_claims(self):
        store = GraphStore(self.driver, self.database, "b3test_" + uuid4().hex)
        store.ingest(self.bundle)
        active = GraphTools(store, self.bundle)
        self.assertFalse(active.query_graph("P-07", "B")["data"]["paths"])
        store.publish_baseline("fixture", 1, [r["relation_id"] for r in self.bundle["relations"]], **REVIEW)
        self.assertEqual(active.query_graph("P-07", "B", facts={"environment": "dry"})["status"], "ok")
        store.ingest(load(RUN / "before.json"), 1)
        stale = active.query_graph("P-07", "B", facts={"environment": "dry"})
        self.assertEqual(stale["missing_fields"], ["active_snapshot"])
        self.assertFalse(stale["evidence"])

    def test_tampered_source_cannot_support_path(self):
        bad = copy.deepcopy(self.bundle)
        bad["evidence"][0]["excerpt"] += "changed"
        stale = GraphTools(self.store, bad).query_graph("P-07")
        self.assertEqual(stale["missing_fields"], ["active_snapshot"])

    def test_damaged_evidence_in_isolated_graph_blocks_publication_result(self):
        store = GraphStore(self.driver, self.database, "b3test_" + uuid4().hex)
        store.ingest(self.bundle)
        store.publish_baseline("fixture", 1, [r["relation_id"] for r in self.bundle["relations"]], **REVIEW)
        with self.driver.session(database=self.database) as session:
            changed = session.run("""
                MATCH (:EvoRevision {key:$key})-[:EVO_INCLUDES]->(c:EvoClaim)
                      -[:EVO_SUPPORTED_BY]->(e:EvoEvidence)
                WHERE c.type='CONDITIONAL_ALTERNATIVE'
                SET e.record='{}' RETURN count(e) AS n
            """, key=store.namespace + ":fixture:1").single()["n"]
        self.assertEqual(changed, 1)
        tools = GraphTools(store, self.bundle)
        answer = tools.query_graph("P-07", "B", facts={"environment": "dry"})
        self.assertEqual(answer["missing_fields"], ["verified_evidence"])
        self.assertFalse(answer["data"]["paths"])
        self.assertFalse(answer["evidence"])

    def test_evolution_and_all_six_reference_reviews(self):
        report = run(self.driver, self.database)
        self.assertEqual(report["fixture"]["before_approval"], "pending")
        graph = report["fixture"]["output"]["data"]
        self.assertEqual(graph["ontology_version"], "v2")
        self.assertEqual([e["published_ontology_version"] for e in graph["paths"][0]], ["v1", "v1", "v2"])
        self.assertEqual(report["public"]["output"]["evidence"][0]["locator"]["page"], 17)
        self.assertEqual([case["status"] for case in report["reviews"]],
                         ["pending", "supported", "conflict", "pending", "pending", "conflict"])
        store = GraphStore(self.driver, self.database, report["namespace"])
        for domain, allowed in (("public", ["HAS_HISTORY", "HAS_UNIT"]), ("fixture", FITMENT)):
            raw = (RUN / (domain + ".json")).read_bytes()
            ctx = SimpleNamespace(role="reader", dataset=domain, snapshot=sha256(raw).hexdigest())
            backend = GraphReader(store, raw, allowed_relations=allowed)
            reply = asyncio.run(backend.query_graph(ctx, **report[domain]["inputs"]))
            self.assertEqual(reply, report[domain]["output"])
            for edge in reply["data"]["paths"][0]:
                self.assertEqual(edge["status"], "published")
                self.assertEqual(edge["ontology_version"], reply["data"]["ontology_version"])
