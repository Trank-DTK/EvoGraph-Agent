"""Exercise A2 traversal and the local sandbox without a running database."""
import json
import sqlite3
import tempfile
import unittest
from collections import defaultdict
from contextlib import closing, contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from decision_ui.engine import ROOT, run, verify
from decision_ui.server import create_app
from graph_reasoning.query import GraphTools, FITMENT

DRY = dict(environment="dry", records_complete=True)


class SandboxTests(unittest.TestCase):
    def setUp(self):
        store = MagicMock()
        bundle = json.loads((ROOT / "docs/run/fixture.json").read_text(encoding="utf8"))
        self.graph = GraphTools(store, bundle, allowed_relations=FITMENT)
        self.edges = defaultdict(list)
        for row in self.graph.claims.values():
            if row["type"] in FITMENT:
                self.edges[row["source_entity_id"]].append((row, "v2"))
        self.query = store.driver.session.return_value.__enter__.return_value.execute_read
        self.query.return_value = (dict(version=2, ontology="v2"), self.edges, None)
        self.stamp = dict(scope="reader", dataset="fixture", snapshot="pack", skill_version="skill",
                          graph_version=2, graph_digest="edges", ontology_version="v2", ontology_digest="onto")

    def plan(self, facts=DRY, parent=None):
        return run(self.graph, self.stamp, "a", facts, parent)

    def test_reuse_and_full_replay(self):
        with patch.object(self.graph.tools, "search_faultcase", wraps=self.graph.tools.search_faultcase) as h:
            h.__name__ = "search_faultcase"
            dry = self.plan()
            unknown = self.plan(dict(DRY, environment=None), dry)
            h.assert_called_once()
        self.assertEqual(dry["status"], "supported")
        self.assertEqual(unknown["status"], "pending")
        self.assertEqual(unknown["missing_fields"], ["environment"])
        self.assertEqual(unknown["counts"], dict(reuse=2, run=3, skip=0))
        self.assertEqual(len(unknown["dependencies"]["relation_ids"]), 2)
        self.assertLess(len(unknown["dependencies"]["path_evidence_ids"]),
                        len(dry["dependencies"]["path_evidence_ids"]))
        self.assertEqual(unknown["steps"]["supplement"]["action"], "run")
        self.assertEqual(dry["steps"]["supplement"]["action"], "skip")
        for plan in (dry, unknown, self.plan(dict(DRY, environment="wet"), dry)):
            replay = verify(self.graph, self.stamp, plan)
            self.assertTrue(replay["matched"])
            self.assertEqual(replay["counts"]["reuse"], 0)
        self.assertEqual(plan["status"], "conflict")

    def test_standard_edit_preserves_path(self):
        dry = self.plan()
        for value, expected in [(None, "pending"), (False, "conflict")]:
            new = self.plan(dict(DRY, records_complete=value), dry)
            self.assertEqual(new["status"], expected)
            self.assertEqual(new["steps"]["path"]["action"], "reuse")
            self.assertEqual(new["steps"]["standard"]["action"], "run")
            self.assertTrue(verify(self.graph, self.stamp, new)["matched"])

    def test_no_reuse_if_incomplete_or_different_scope(self):
        original = self.plan()
        bad = deepcopy(original)
        del bad["steps"]["path"]
        for old in [bad, dict(original, task_id="other"), dict(original, checksum="invalid"),
                    dict(original, dependencies={}), dict(original, steps=None)]:
            self.assertEqual(self.plan(parent=old)["counts"]["reuse"], 0)
        for field in self.stamp:
            old = dict(original, knowledge=dict(self.stamp, **{field:"changed"}))
            self.assertEqual(self.plan(parent=old)["counts"]["reuse"], 0, field)

    def test_updated_graph_cannot_reuse_removed_claim(self):
        dry = self.plan()
        self.stamp = dict(self.stamp, graph_version=3)
        self.edges[self.graph._resolve("A")[0]] = []
        new = self.plan(parent=dry)
        self.assertEqual(new["status"], "pending")
        self.assertEqual(new["counts"]["reuse"], 0)
        self.assertNotIn(dry["path"][-1]["relation_id"], new["dependencies"]["relation_ids"])
        self.assertFalse(verify(self.graph, self.stamp, dry)["matched"])

    def test_missing_relation_ids_in_sqlite_forces_full_recompute(self):
        @contextmanager
        def connect():
            yield self.graph, self.stamp

        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "plans.sqlite"
            with TestClient(create_app(db, connect), base_url="http://127.0.0.1",
                            headers={"X-EvoGraph": "sandbox"}) as client:
                parent = client.post("/api/tasks", json=dict(DRY, name="缺失关系")).json()
                del parent["dependencies"]["relation_ids"]
                with closing(sqlite3.connect(db)) as conn, conn:
                    conn.execute("UPDATE plans SET body=? WHERE id=?",
                                 (json.dumps(parent), parent["plan_id"]))
                route = "/api/tasks/" + parent["task_id"] + "/"
                self.assertFalse(client.post(route + parent["plan_id"] + "/verify").json()["matched"])
                for facts in [DRY, dict(DRY, environment=None)]:
                    with self.subTest(facts=facts):
                        new = client.post(route + parent["plan_id"] + "/copy", json=facts).json()
                        replay = client.post(route + new["plan_id"] + "/verify").json()
                        self.assertEqual(new["counts"]["reuse"], 0)
                        self.assertTrue(replay["matched"])
                        self.assertEqual(new["dependencies"], replay["result"]["dependencies"])

    def test_dependencies_must_match_step_results(self):
        for facts in [DRY, dict(DRY, environment=None)]:
            parent = self.plan(facts)
            for key in parent["dependencies"]:
                for change in ("missing", "empty", "wrong"):
                    with self.subTest(facts=facts, field=key, change=change):
                        bad = deepcopy(parent)
                        if change == "missing":
                            del bad["dependencies"][key]
                        else:
                            bad["dependencies"][key] = [] if change == "empty" else ["wrong"]
                        new = self.plan(facts, bad)
                        self.assertEqual(new["counts"]["reuse"], 0)
                        self.assertEqual(new["assessment"], parent["assessment"])

    def check_damaged_display(self, field, value):
        @contextmanager
        def connect():
            yield self.graph, self.stamp

        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "plans.sqlite"
            with TestClient(create_app(db, connect), base_url="http://127.0.0.1",
                            headers={"X-EvoGraph": "sandbox"}) as client:
                plan = client.post("/api/tasks", json=dict(DRY, environment=None, name="展示字段")).json()
                url = "/api/tasks/{task_id}/{plan_id}/verify".format(**plan)
                self.assertTrue(client.post(url).json()["matched"])
                for row in (dict(plan, **{field: value}), {k: v for k, v in plan.items() if k != field}):
                    with self.subTest(field=field, missing=field not in row):
                        with closing(sqlite3.connect(db)) as conn, conn:
                            conn.execute("UPDATE plans SET body=? WHERE id=?", (json.dumps(row), plan["plan_id"]))
                        result = client.post(url).json()
                        self.assertFalse(result["matched"])
                        self.assertTrue(result["same_version"])
                        self.assertEqual(result["result"]["status"], "pending")
                        self.assertEqual(result["result"]["missing_fields"], ["environment"])

    def test_verify_detects_damaged_display_status(self):
        self.check_damaged_display("status", "supported")

    def test_verify_detects_damaged_display_missing_fields(self):
        self.check_damaged_display("missing_fields", [])

    def test_local_api_immutable_branches(self):
        @contextmanager
        def connect():
            yield self.graph, self.stamp

        with tempfile.TemporaryDirectory() as folder:
            app = create_app(Path(folder) / "plans.sqlite", connect)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                route = "/api/tasks"
                self.assertEqual(client.get(route).status_code, 403)
                client.headers["X-EvoGraph"] = "sandbox"
                self.assertEqual(client.get(route, headers={"Host": "external"}).status_code, 400)
                first = client.post(route, json=dict(DRY, name="演示")).json()
                task = route + "/" + first["task_id"]
                branch = task + "/" + first["plan_id"]
                self.assertEqual(client.post(branch+"/copy", json=dict(DRY, scope="public")).status_code, 422)
                copied = client.post(branch+"/copy", json=dict(DRY, environment=None)).json()
                self.assertNotEqual(first["decision_id"], copied["decision_id"])
                self.assertEqual(copied["parent_id"], first["plan_id"])
                self.assertTrue(client.post(branch+"/verify").json()["matched"])
                self.assertEqual(client.get(task).json(), [first, copied])
                self.assertEqual(client.post(route+"/other/"+first["plan_id"]+"/copy",
                                             json=DRY).status_code, 404)
