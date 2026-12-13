
import unittest
from unittest.mock import patch

from evidence.bundle import load
from evidence.crosscheck import DOCS, ROOT, RUN, audit, check_graph, check_trace, evolution
from evidence.lineage import verified_index
from evidence.review import assess
from mcp_server.domains import skill_config


class CrossCheckTests(unittest.TestCase):
    def setUp(self):
        self.pack = load(RUN / "fixture.json")
        self.sample = load(RUN / "b3-graph.json")["fixture"]
        self.edges = self.sample["output"]["data"]["paths"][0]

    def test_replay(self):
        report = audit()
        self.assertEqual(report["review_comparison"]["test-06"]["status"], "conflict")
        self.assertEqual(report["graph_archive"]["public"]["checked_edges"], 1)
        self.assertEqual(report["COL-MSB"]["missing_roles"], ["configuration", "fitment", "plate"])

    def test_domain_templates(self):
        template = load(ROOT / "skills/maintenance-review/config.json")
        self.assertEqual(template["relations"], skill_config("public")["relations"])
        self.assertEqual(skill_config("fixture")["max_hops"], 3)
        self.assertFalse(set(template["relations"]) & set(skill_config("fixture")["relations"]))

    def test_trace_digest(self):
        trace = load(DOCS / "review-traces.json")[0]
        raw = (RUN / (trace["dataset"] + ".json")).read_bytes()
        with self.assertRaisesRegex(ValueError, "snapshot mismatch"):
            check_trace(trace, raw + b" ")

    def test_mixed_domain(self):
        self.sample["output"]["data"]["dataset"] = "public"
        with self.assertRaisesRegex(ValueError, "scope"):
            check_graph(self.pack, self.sample)

    def test_old_evidence(self):
        self.sample["output"]["evidence"][0]["asset_version"] = "retired"
        with self.assertRaisesRegex(ValueError, "stale"):
            check_graph(self.pack, self.sample)

    def test_wrong_edge(self):
        self.edges[0]["evidence_ids"] = self.edges[1]["evidence_ids"]
        with self.assertRaisesRegex(ValueError, "citation"):
            check_graph(self.pack, self.sample)

    def test_unpublished(self):
        self.edges[2]["status"] = "candidate"
        with self.assertRaisesRegex(ValueError, "publication"):
            check_graph(self.pack, self.sample)

    def test_unknown_environment(self):
        self.sample["inputs"]["facts"] = {}
        with self.assertRaisesRegex(ValueError, "independent"):
            check_graph(self.pack, self.sample)

    def test_review_reference(self):
        data = load(RUN / "b2-evolution.json")
        data["steps"][-1]["receipt"]["review_record_id"] = "other"
        with self.assertRaisesRegex(ValueError, "approval"):
            evolution(data, self.pack)


class ArchiveRegressionTests(unittest.TestCase):
    """Mutate copies at the audit boundary, never the checked-in snapshots."""

    def setUp(self):
        self.pack = load(RUN / "fixture.json")
        self.graph = load(RUN / "b3-graph.json")
        self.b2 = load(RUN / "b2-evolution.json")
        self.steps = self.b2["steps"]
        self.sample = self.graph["fixture"]

    def reject_archive(self, filename, modified, reason):
        def read(path):
            return modified if path == RUN / filename else load(path)

        with patch("evidence.crosscheck.load", side_effect=read):
            with self.assertRaisesRegex(ValueError, reason):
                audit()

    def test_independent_model_and_revision(self):
        for key, value in (("model", "M2"), ("revision", "R3")):
            with self.subTest(key=key):
                self.sample["inputs"]["facts"] = {"environment": "dry", key: value}
                self.reject_archive("b3-graph.json", self.graph, "nameplate")

    def test_mixed_revision_despite_valid_edge_and_matched_fields(self):
        data = self.sample["output"]["data"]
        alternate = data["excluded"].pop()
        for k in ("reason", "missing_fields", "conflicts"):
            alternate.pop(k)
        alternate["matched"]["revision"] = "R3"
        data["paths"][0][1] = alternate
        self.reject_archive("b3-graph.json", self.graph, "path condition")

    def test_assess_reports_independent_conflicts(self):
        args = load(RUN / "cases/test-02.json")["inputs"]
        args["facts"].update(model="M2", revision="R3")
        answer = assess(self.pack, **args)
        self.assertEqual(answer["status"], "conflict")
        self.assertEqual({c["field"]: (c["expected"], c["actual"]) for c in answer["data"]["conflicts"]},
                         {"model": ("M", "M2"), "revision": ("R2", "R3")})
        self.assertFalse(answer["data"]["path"])
        self.assertEqual(args["facts"]["revision"], "R3")

    def test_valid_id_from_wrong_source(self):
        self.steps[-1]["changes"][0]["evidence_ids"] = self.steps[0]["changes"][0]["evidence_ids"]
        self.reject_archive("b2-evolution.json", self.b2, "change source")

    def test_reviewer_cannot_publish_any_step(self):
        for step in self.steps:
            with self.subTest(step=step["classification"], snapshot=step["snapshot"]):
                receipt = step["receipt"]
                old = receipt["publisher"]
                receipt["publisher"] = step["review"]["reviewer"]
                try:
                    self.reject_archive("b2-evolution.json", self.b2, "separation")
                finally:
                    receipt["publisher"] = old

    def test_fault_text_must_support_fields(self):
        fault = next(e for e in self.pack["evidence"] if e["asset_id"] == "D1")
        fault["excerpt"] = "无关文本"
        with self.assertRaises(ValueError):
            verified_index(self.pack)
        args = load(RUN / "cases/test-02.json")["inputs"]
        self.assertEqual(assess(self.pack, **args)["missing_fields"], ["snapshot_review"])

    def test_reparsed_fault_field_mismatch(self):
        fault = next(e for e in self.pack["evidence"] if e["asset_id"] == "D1")
        fault["excerpt"] = fault["excerpt"].replace("P-01", "P-07")
        with self.assertRaisesRegex(ValueError, "fault text"):
            verified_index(self.pack)

    def test_normalized_input_agrees_without_mutation(self):
        args = load(RUN / "cases/test-02.json")["inputs"]
        args["facts"].update(model=" ｍ ", revision="r2")
        self.sample["inputs"]["facts"] = args["facts"]
        self.assertEqual(check_graph(self.pack, self.sample)["checked_edges"], 3)
        self.assertEqual(assess(self.pack, **args)["status"], "supported")
        self.assertEqual(args["facts"]["revision"], "r2")

    def test_matched_must_agree_with_derived_model(self):
        self.sample["output"]["data"]["paths"][0][1]["matched"]["model"] = "M2"
        with self.assertRaisesRegex(ValueError, "unmatched constraint"):
            check_graph(self.pack, self.sample)

    def test_receipt_and_change_require_same_snapshot_relations(self):
        self.steps[-1]["receipt"]["affected_ids"] = self.steps[0]["receipt"]["affected_ids"]
        self.reject_archive("b2-evolution.json", self.b2, "affected relations")

    def test_receipt_snapshot_mismatch(self):
        self.steps[1]["receipt"]["snapshot_version"] = 1
        with self.assertRaisesRegex(ValueError, "receipt snapshot"):
            evolution(self.b2, self.pack)

    def test_partial_citations_do_not_prove_plate(self):
        change = next(c for c in self.steps[0]["changes"] if c["name"] == "HAS_MODEL")
        change["evidence_ids"].pop()
        with self.assertRaisesRegex(ValueError, "change source"):
            evolution(self.b2, self.pack)

    def test_wrong_relation_and_matching_citations(self):
        first, second = self.steps[0]["changes"][2:4]
        first.update(relation_id=second["relation_id"], evidence_ids=second["evidence_ids"])
        with self.assertRaisesRegex(ValueError, "change definition"):
            evolution(self.b2, self.pack)

    def test_blank_or_equivalent_principals(self):
        step = self.steps[1]
        equivalent = "  " + step["review"]["reviewer"].upper() + "  "
        for obj, key, value in [(step["review"], "reviewer", "  "),
                                (step["receipt"], "publisher", None),
                                (step["receipt"], "publisher", equivalent)]:
            with self.subTest(key=key, value=value), patch.dict(obj, {key: value}):
                with self.assertRaisesRegex(ValueError, "separation"):
                    evolution(self.b2, self.pack)

    def test_release_lookup_must_match_checked_relation(self):
        self.b2["after"]["A CONDITIONAL_ALTERNATIVE"][0]["evidence_ids"] = (
            self.steps[0]["changes"][0]["evidence_ids"])
        with self.assertRaisesRegex(ValueError, "release lookup"):
            evolution(self.b2, self.pack)

    def test_original_archive_unchanged(self):
        self.assertEqual(audit(), load(RUN / "c-crosscheck.json"))
