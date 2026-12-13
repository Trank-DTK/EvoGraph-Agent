import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from evidence.bundle import load
from evidence.crosscheck import RUN, audit, check_graph, compare_reviews
from evidence.impact import impact, render
from evidence.locations import arguments, locations, scan
from evidence.review import assess
from evidence.tools import EvidenceTools, result
from graph_reasoning.retrieval import retrieve
from mcp_server.documents import Documents


class Alignment(unittest.TestCase):
    def setUp(self):
        self.pack = load(RUN / "fixture.json")
        self.archive = load(RUN / "b3-graph.json")
        self.sample = self.archive["fixture"]
        self.data = self.sample["output"]["data"]

    def test_snapshot(self):
        for value in (1, True, 2.0, None):
            self.data["snapshot_version"] = value
            with self.assertRaisesRegex(ValueError, "snapshot"):
                check_graph(self.pack, self.sample)

    def test_publication(self):
        edges = self.data["paths"][0] + self.data["excluded"]
        for edge in edges:
            with self.subTest(edge=edge["type"]):
                version = edge["published_ontology_version"]
                edge["published_ontology_version"] = "v2" if version == "v1" else "v1"
                with self.assertRaisesRegex(ValueError, "publication"):
                    check_graph(self.pack, self.sample)
                edge["published_ontology_version"] = version

    def test_history(self):
        reviews = self.archive["reviews"]
        call = next(r for r in reviews if r["case"] == "test-02")["calls"][0]
        call["evidence_ids"] = [e["evidence_id"] for e in self.pack["evidence"] if e["asset_id"] == "D4"]
        with self.assertRaisesRegex(ValueError, "history"):
            compare_reviews(reviews, RUN)

    def test_history_status(self):
        self.archive["reviews"][0]["calls"][0]["status"] = "not_found"
        with self.assertRaisesRegex(ValueError, "history"):
            compare_reviews(self.archive["reviews"], RUN)

    def test_normal_archive(self):
        self.assertEqual(audit(), load(RUN / "c-crosscheck.json"))

    def test_combined_decisions(self):
        class Pending:
            dataset = "fixture"
            tools = EvidenceTools(self.pack)

            def query_graph(self, **kwargs):
                return result("pending", {"paths": []}, missing=["environment"])

        inputs = load(RUN / "cases/test-05.json")["inputs"]
        for complete, decision, clause, retries in [(False, "conflict", "conflict", 0),
                                                     (True, "pending", "applicable", 1)]:
            inputs["facts"]["records_complete"] = complete
            local = assess(self.pack, **inputs)
            graph = retrieve(Pending(), **inputs)
            for reply in (local, graph):
                self.assertEqual(reply["status"], decision)
                self.assertEqual(reply["missing_fields"], ["environment"])
                self.assertEqual(reply["data"]["standard"]["status"], clause)
            self.assertEqual(graph["data"]["graph_status"], "pending")
            self.assertEqual(sum(c["tool"] == "search_documents" for c in graph["data"]["calls"]), retries)
            self.assertEqual(int(bool(local["data"]["follow_up"])), retries)

    def test_impact_and_retirement(self):
        old = load(RUN / "before.json")
        added, = impact(old, self.pack)["relations"]
        self.assertEqual(added["after_devices"], ["P-07"])
        removed, = impact(self.pack, old)["relations"]
        self.assertEqual(removed["change"], "removed")
        self.assertEqual(removed["before_devices"], ["P-07"])
        self.assertEqual(impact(self.pack, self.pack)["relations"], [])

    def test_wrong_domain(self):
        with self.assertRaises(ValueError):
            impact(self.pack, load(RUN / "public.json"))

    def test_render(self):
        report = render()
        for label in ("test-06", "P-07", "schema_change", "fixture://", "request_id"):
            self.assertIn(label, report)

    def test_fixture_search(self):
        found = EvidenceTools(self.pack).search_documents(**arguments(8002, "P-07"))
        envelope = dict(structuredContent=found, _meta=dict(request_id="demo"))
        self.assertEqual(locations(8002, envelope)["request_id"], "demo")
        with self.assertRaises(ValueError):
            locations(8001, envelope)


class SourceLocations(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "sample.md"
        self.path.write_text('# 样例\n模拟资料\n![示意](https://example.invalid/a.png)\n'
                             '<table><tr><th rowspan="2">型号</th><th colspan="2">描述</th></tr>\n'
                             '<tr><td>M</td><td>R2</td></tr></table>', encoding="utf8")

    def test_spans(self):
        rows = scan(self.path)
        self.assertTrue(all(r["review_status"] == "unreviewed" for r in rows))
        cells = [r["locator"] for r in rows if r["kind"] == "cell"]
        self.assertEqual([c["grid_column"] for c in cells], [1, 2, 2, 3])
        self.assertEqual((cells[0]["rowspan"], cells[1]["colspan"]), (2, 2))
        self.assertEqual(cells[2]["line"], 5)
        image, = [r for r in rows if r["kind"] == "image"]
        self.assertEqual(image["locator"]["section"], "样例")
        self.assertEqual(image["locator"]["line"], 3)

    def test_invalid_table(self):
        self.path.write_text('<table><tr><td rowspan="2">A</td></tr></table>', encoding="utf8")
        with self.assertRaises(ValueError):
            scan(self.path)

    def test_documents(self):
        docs = Documents(self.path.parent)
        reply = docs.search(**arguments(8000, "模拟资料"))
        hit, = locations(8000, reply)["leads"]
        self.assertEqual(hit["evidence_id"], scan(self.path)[0]["evidence_id"])
        hit["review_status"] = "reviewed"
        with self.assertRaises(ValueError):
            locations(8000, reply)
        empty = docs.search(**arguments(8000, "模拟资料", []))
        self.assertEqual(locations(8000, empty)["status"], "insufficient_evidence")
        self.assertEqual(empty["missing_fields"], ["asset_ids"])
