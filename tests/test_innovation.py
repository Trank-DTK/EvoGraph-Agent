
import unittest
from copy import deepcopy

from evidence.bundle import align, load
from evidence.innovation import RUN, demo, verify_trial
from evidence.lineage import changes
from evidence.review import assess


class InnovationTests(unittest.TestCase):
    def setUp(self):
        self.before = load(RUN / "before.json")
        self.pack = load(RUN / "fixture.json")
        self.schemas = load(RUN / "b2-evolution.json")["schemas"]

    def review(self, key="02"):
        return assess(self.pack, **load(RUN / "cases" / ("test-" + key + ".json"))["inputs"])

    def test_d4_against_two_schemas(self):
        for version, expected in [("v1", "schema_change"), ("v2", "instance_only")]:
            delta = changes(self.before, self.pack, self.schemas[version], version)
            self.assertTrue(delta["requires_review"])
            row, = delta["candidates"]
            self.assertEqual(row["classification"], expected)
            self.assertEqual(row["sources"][0]["locator"]["columns"]["候选件"], "B2")

    def test_incremental_idempotence_and_alias(self):
        old = deepcopy(self.pack)
        self.pack["aliases"]["P-07"].append("柜号七")
        align(self.pack)
        diff = changes(old, self.pack, self.schemas["v2"], "v2")
        self.assertFalse(diff["candidates"])
        self.assertEqual(diff["alias_changes"][0]["current"], "P-07")

    def test_schema_missing_condition(self):
        schema = self.schemas["v2"]
        del schema["relation_types"]["CONDITIONAL_ALTERNATIVE"]["conditions"]["environment"]
        row, = changes(self.before, self.pack, schema, "v2")["candidates"]
        self.assertEqual(row["new_conditions"], ["environment"])

    def test_reversed_endpoint_definition(self):
        schema = self.schemas["v2"]
        schema["relation_types"]["CONDITIONAL_ALTERNATIVE"]["source"] = "Device"
        row, = changes(self.before, self.pack, schema, "v2")["candidates"]
        self.assertEqual(row["classification"], "manual_review")

    def test_invalid_domain(self):
        with self.assertRaises(ValueError):
            changes(load(RUN / "public.json"), self.pack, self.schemas["v1"], "v1")

    def test_wrong_cell(self):
        row = next(e for e in self.pack["evidence"] if e["asset_id"] == "D4")
        row["excerpt"] = "unrelated"
        self.assertEqual(self.review()["missing_fields"], ["snapshot_review"])

    def test_missing_reviewed_source(self):
        self.pack["relations"][-1]["evidence_ids"] = []
        self.assertEqual(self.review()["status"], "pending")

    def test_stale_asset(self):
        self.pack["active_versions"]["D2"] = "other"
        self.assertEqual(self.review()["missing_fields"], ["snapshot_review"])

    def test_observation_not_rule(self):
        result = self.review("05")
        follow = result["data"]["follow_up"]
        self.assertEqual(follow["inputs"]["roles"], ["observation"])
        self.assertEqual(follow["status"], "not_found")
        self.assertEqual(result["missing_fields"], ["environment"])

    def test_missing_revision_not_borrowed(self):
        follow = self.review("04")["data"]["follow_up"]
        self.assertEqual(follow["inputs"]["asset_ids"], ["D2-09"])
        self.assertEqual(follow["evidence_ids"], [])

    def test_no_unnecessary_retries(self):
        for n in ("02", "03", "06"):
            self.assertIsNone(self.review(n)["data"]["follow_up"])

    def test_report_citations(self):
        response = demo()["cases"]["test-02"]
        self.assertEqual(len(response["path"]), 3)
        ids = [eid for edge in response["path"] for eid in edge["evidence_ids"]]
        self.assertEqual(len(ids), 5)
        self.assertTrue(all(response["citations"][i]["locator"] for i in ids + response["clause_ids"]))

    def test_trial_checks(self):
        graph = load(RUN / "b3-graph.json")["fixture"]["output"]
        raw = (RUN / "fixture.json").read_bytes()
        from hashlib import sha256
        path = graph["data"]["paths"][0]
        ids = [e["evidence_id"] for e in graph["evidence"]]
        trial = []
        for tool, role, status, citations, paths, version in [
                ("query_graph", "reader", "ok", ids, [path], "v2"),
                ("propose_ontology_update", "proposer", "proposed", path[-1]["evidence_ids"], [], None)]:
            trial.append(dict(run_id=role, tools=[tool], result=dict(
                request_id=tool, tool=tool, role=role, status=status, dataset="fixture",
                snapshot=sha256(raw).hexdigest(), evidence_ids=citations, paths=paths,
                ontology_version=version)))
        result = verify_trial(trial, raw)
        self.assertFalse(result["propose_ontology_update"]["approval_verified"])
        trial[1]["tools"].append("propose_ontology_update")
        with self.assertRaises(ValueError):
            verify_trial(trial, raw)
        trial[1]["tools"].pop()
        path[0]["evidence_ids"] = ids
        with self.assertRaises(ValueError):
            verify_trial(trial, raw)
