import copy
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from evidence.bundle import align, build, load, uid
from graph_reasoning.snapshot import changes, prepare
from graph_reasoning.store import GraphStore


ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "docs" / "run"
PUBLIC = ROOT / "examples" / "public" / "manifest.json"
RID = "rel-956745e211f63130bc8ce989"  # COL-MSB -> unit 10, N2 row 2
REVIEW = dict(reviewer="integration-test", reason="test N2 row 2", ontology_version="test-v1")


def extra_source(bundle):
    """Synthetic second citation for one existing HAS_UNIT relation."""
    new = copy.deepcopy(bundle)
    asset = next(a for a in new["assets"] if a["asset_id"] == "N2")
    new["assets"].append(dict(asset, asset_id="test-copy"))
    new["active_versions"]["test-copy"] = asset["version"]
    ev = next(e for e in new["evidence"] if e["asset_id"] == "N2")
    eid = uid("ev", "public", "test-copy", ev["asset_version"], ev["locator"])
    new["evidence"].append(dict(ev, asset_id="test-copy", evidence_id=eid))
    align(new)
    return new


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.public = load(RUN / "public.json")

    def test_reorder_has_no_effect_or_mutation(self):
        original = copy.deepcopy(self.public)
        data = prepare(self.public)
        self.assertEqual(self.public, original)
        for field in ("relations", "evidence", "assets", "entities"):
            self.public[field].reverse()
        self.assertEqual(prepare(self.public), data)

    def test_invalid_or_forged_claims(self):
        for change in (
            lambda x: x.update(schema="unknown"),
            lambda x: x["evidence"][0].update(dataset="fixture"),
            lambda x: x["evidence"][0].update(source_uri="wrong"),
            lambda x: x["evidence"][0].update(locator={}),
            lambda x: x["evidence"][0].update(review_status="pending"),
            lambda x: x["assets"][0].update(use="test_only"),
            lambda x: x["assets"][0].update(review_status="pending"),
            lambda x: x["relations"][0].update(status="published"),
            lambda x: x["relations"][0].update(evidence_ids=["absent"]),
            lambda x: x["relations"][0].update(target_entity_id="absent"),
            lambda x: x["entities"].append(x["entities"][0]),
            lambda x: x["active_versions"].pop("N2"),
        ):
            data = copy.deepcopy(self.public)
            change(data)
            with self.subTest(change=change), self.assertRaises(ValueError):
                prepare(data)

    def test_pending_source_never_materializes(self):
        for e in self.public["evidence"]:
            if e["asset_id"] == "N2":
                e["review_status"] = "pending"
        align(self.public)
        data = prepare(self.public)
        self.assertFalse(any(e["asset_id"] == "N2" for e in data["evidence"]))
        self.assertFalse(any(r["type"] == "HAS_UNIT" for r in data["relations"]))

    def test_c_snapshot_delta(self):
        old, new = [prepare(load(RUN / name)) for name in ("before.json", "fixture.json")]
        delta = changes(old["relations"], new["relations"])
        self.assertEqual(delta, {"added": ["rel-f3517229b65e525a36cb2896"],
                                 "removed": [], "evidence_changed": {}})

    def test_reject_untrusted_namespace(self):
        with self.assertRaises(ValueError):
            GraphStore(None, namespace="x:fixture")


@unittest.skipUnless(os.getenv("B1_TEST_URI"), "Set B1_TEST_URI for isolated Neo4j tests")
class Neo4jTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from neo4j import GraphDatabase
        password = os.getenv("B1_TEST_PASSWORD")
        auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
        cls.driver = GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth)
        cls.addClassCleanup(cls.driver.close)
        cls.database = os.getenv("B1_TEST_DATABASE", "neo4j")
        GraphStore(cls.driver, cls.database).init_schema()

    def setUp(self):
        self.store = GraphStore(self.driver, self.database, "test_" + uuid4().hex)
        self.public = load(RUN / "public.json")
        self.store.ingest(self.public)

    def test_only_reviewed_facts_and_original_evidence(self):
        self.assertEqual(self.store.facts("public")["relations"], [])
        self.assertEqual(len(self.store.inspect("public")["relations"]), 4)
        for _ in range(2):
            self.store.publish_baseline("public", 1, [RID], **REVIEW)
        self.assertTrue(self.store.ingest(self.public)["replayed"])
        self.assertEqual(len(self.store.inspect("public")["relations"]), 4)
        fact, = self.store.facts("public", kind="HAS_UNIT", source="COL-MSB")["relations"]
        self.assertEqual((fact["target"]["name"], fact["relation_id"]), ("10", RID))
        ev, = fact["evidence"]
        self.assertEqual(ev, next(e for e in self.public["evidence"] if e["evidence_id"] in fact["evidence_ids"]))
        self.assertEqual((ev["asset_id"], ev["locator"]["row"], ev["locator"]["page"]), ("N2", 2, 17))
        self.assertEqual(fact["reviewer"], REVIEW["reviewer"])
        self.assertTrue(fact["reviewed_at"])

    def test_failed_batch_rolls_back_and_review_is_immutable(self):
        with self.assertRaises(ValueError):
            self.store.publish_baseline("public", 1, [RID, "unknown"], **REVIEW)
        self.assertFalse(self.store.facts("public")["relations"])
        self.store.publish_baseline("public", 1, [RID], **REVIEW)
        with self.assertRaises(ValueError):
            self.store.publish_baseline("public", 1, [RID], **dict(REVIEW, reviewer="other"))

    def test_evidence_changes_retirement_and_history(self):
        self.store.publish_baseline("public", 1, [RID], **REVIEW)
        new = extra_source(self.public)
        added = self.store.ingest(new, 1)["delta"]["evidence_changed"][RID]["added"]
        self.assertEqual(len(added), 1)
        self.assertFalse(self.store.facts("public")["relations"])
        removed = self.store.ingest(self.public, 2)["delta"]["evidence_changed"][RID]["removed"]
        self.assertEqual(removed, added)
        self.store.publish_baseline("public", 3, [RID], **REVIEW)
        retired = build(PUBLIC, previous=self.public, exclude=["N2"])
        self.assertIn(RID, self.store.ingest(retired, 3)["delta"]["removed"])
        self.assertFalse(self.store.facts("public")["relations"])
        self.assertFalse(self.store.inspect("public", kind="HAS_UNIT")["relations"])
        history = self.store.facts("public", version=1)
        self.assertTrue(history["historical"])
        self.assertEqual(history["relations"][0]["evidence"][0]["asset_id"], "N2")
        with self.assertRaises(ValueError):
            self.store.publish_baseline("public", 3, [RID], **REVIEW)
        with self.assertRaises(ValueError):
            self.store.ingest(self.public, 1)

    def test_asset_version_rewrite_rolls_back(self):
        self.public["evidence"][0]["excerpt"] = "changed without new asset version"
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.store.ingest(self.public, 1)
        self.assertEqual(self.store.inspect("public")["version"], 1)
        with self.assertRaises(ValueError):
            self.store.inspect("public", version=2)

    def test_revised_source_pending_review_removes_current_support(self):
        self.store.publish_baseline("public", 1, [RID], **REVIEW)
        new = copy.deepcopy(self.public)
        new["active_versions"]["N2"] = "extract-2"
        asset = next(a for a in new["assets"] if a["asset_id"] == "N2")
        new["assets"].append(dict(asset, version="extract-2", review_status="pending"))
        for row in self.public["evidence"]:
            if row["asset_id"] == "N2":
                eid = uid("ev", "public", "N2", "extract-2", row["locator"])
                new["evidence"].append(dict(row, asset_version="extract-2",
                                            evidence_id=eid, review_status="pending"))
        align(new)
        self.assertIn(RID, self.store.ingest(new, 1)["delta"]["removed"])
        self.assertFalse(self.store.facts("public")["relations"])
        self.assertFalse(self.store.inspect("public", kind="HAS_UNIT")["relations"])
        old, = self.store.facts("public", version=1)["relations"]
        self.assertEqual(old["evidence"][0]["asset_version"], "extract-1")

    def test_no_claims(self):
        empty = build(PUBLIC, exclude=["N1", "N2", "N3"])
        self.store.ingest(empty, 1)
        self.assertEqual(self.store.inspect("public")["relations"], [])
        self.assertTrue(self.store.ingest(empty)["replayed"])

    def test_scope_and_concurrent_replay(self):
        before = load(RUN / "before.json")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.store.ingest, [before, before]))
        self.assertEqual(sorted(r["replayed"] for r in results), [False, True])
        self.assertEqual(len(self.store.inspect("fixture")["relations"]), 7)
        with self.assertRaises(ValueError):
            self.store.publish_baseline("fixture", 1, [RID], **REVIEW)
        self.store.ingest(load(RUN / "fixture.json"), 1)
        self.assertEqual(len(self.store.inspect("fixture")["relations"]), 8)
        self.assertEqual(self.store.inspect("public")["version"], 1)
        self.assertEqual(self.store.facts("fixture")["relations"], [])
