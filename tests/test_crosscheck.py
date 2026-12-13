
import unittest

from evidence.bundle import load
from evidence.crosscheck import DOCS, ROOT, RUN, audit, check_graph, check_trace, evolution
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
