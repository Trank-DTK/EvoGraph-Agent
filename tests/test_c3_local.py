"""Synthetic local-only summaries. No field receipts, database or model required."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.c3_handoff import FILES, GUIDE, RUN, archive, load, run
from scripts.c3_local import verify_local


def sample(ref):
    old = load(RUN / "Neo4j-trial-dc345d0.json")
    edges = load(RUN / "b3-graph.json")["fixture"]["output"]["data"]["paths"][0]
    reviews = ref["baseline"]["review"]
    calls = {}
    for row in reviews:
        calls[row["dataset"]] = [dict(c) for c in row["calls"]]
    for row in ref["baseline"]["trials"]:
        calls[row["role"]] = [dict(tool=row["tools"][-1], status=row["status"], evidence_ids=row["evidence_ids"])]
    for n, call in enumerate([c for rows in calls.values() for c in rows], 1):
        call.update(request_id=f"req-{n:016x}", missing_fields=["subchapter_j_applicable"] if n <= 2 else [])
    keys = "source target type relation_id conditions evidence_ids published_ontology_version".split()
    return dict(scope="Independent local Neo4j and MCP only", replay_commit=GUIDE,
        local_skill_packages={r["dataset"]: r["skill"] for r in reviews},
        public_sha256=reviews[0]["snapshot"], fixture_sha256=reviews[1]["snapshot"], snapshot_version=2,
        original_integration=dict(status="not_verified", publication_verified=None, published_by_this_run=False),
        nexent=dict(new_dialogues=0, model_calls=0, new_debug_ids=[], handoff_verified=False),
        local_mcp_calls=calls, audit_matches_reference_fields=True, published_graphs_unchanged=True,
        proposal_reviewed=False, proposal_published=False, proposer=old["proposer"],
        separate_simulation=old["separate_simulation"], temporary_services_stopped=True,
        temporary_config_removed=True, tests=dict(ran=190, failed=0, errors=0, skipped=0),
        separate_automated_publication_test=dict(real_approval=False, same_test_actor_rejected=True,
            existing_graphs_unchanged=True, old_relation_preserved=["P-07", "M"],
            stages=old["automated_fixture_lifecycle"]["stages"]),
        path=[{k: e[k] for k in keys} for e in edges], path_evidence_count=5,
        source_checks=dict(
            S1=dict(clauses=["111.30-15(a)", "111.30-15(b)"], supplements=1, unresolved=["subchapter_j_applicable"]),
            D1=dict(work_order="H-01", device="P-01", symptom="温升告警"),
            D2=dict(device="P-07", model="M", revision="R2", image_hash_matches_ocr=True),
            D3=dict(row=2, part="A", revision="R2", excluded_R3=old["excluded_R3"][0]),
            D4=dict(row=2, source="A", target="B", conditions=dict(edges[-1]["conditions"]))))


class LocalB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = archive()

    def setUp(self):
        self.doc = sample(self.ref)

    def test_separate_and_minimal(self):
        with TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "b.json", Path(tmp) / "out"
            self.doc["ignored"] = "PRIVATE_VALUE"
            src.write_text(json.dumps(self.doc), encoding="utf-8-sig")
            result = run([], out, src)
            self.assertEqual(result["missing"], list(FILES))
            self.assertFalse(result["received"])
            self.assertFalse(result["replay_ids"])
            self.assertEqual(result["local_b"]["calls"], 6)
            self.assertIsNone(result["local_b"]["publication_verified"])
            for file in out.iterdir():
                body = file.read_text(encoding="utf8")
                self.assertNotIn("PRIVATE_VALUE", body)
                self.assertNotIn("req-0000000000000001", body)
                self.assertIn("190", body)

    def test_reject_platform_claims(self):
        self.doc["nexent"]["new_dialogues"] = 4
        with self.assertRaises(ValueError):
            verify_local(self.doc, self.ref, GUIDE)

    def test_local_skill_edition(self):
        for domain in ("public", "fixture"):
            doc = sample(self.ref)
            doc["local_skill_packages"][domain] = f"maintenance-review-{domain}-deadbeef"
            with self.subTest(domain=domain), self.assertRaisesRegex(ValueError, domain + ".*Skill"):
                verify_local(doc, self.ref, GUIDE)

    def test_reject_bad_snapshots_or_counts(self):
        for key, wrong in (("public_sha256", self.doc["fixture_sha256"]), ("replay_commit", "other"),
                           ("snapshot_version", 2.0), ("path_evidence_count", 6)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_local(dict(self.doc, **{key: wrong}), self.ref, GUIDE)

    def test_reject_source_substitution(self):
        self.doc["path"][1]["evidence_ids"] = [self.ref["independent"]["excluded_R3"]]
        with self.assertRaises(ValueError):
            verify_local(self.doc, self.ref, GUIDE)

    def test_reject_reused_requests(self):
        self.doc["local_mcp_calls"]["reader"][0]["request_id"] = self.ref["requests"][0]
        with self.assertRaises(ValueError):
            verify_local(self.doc, self.ref, GUIDE)

    def test_reject_same_actor(self):
        self.doc["separate_automated_publication_test"]["same_test_actor_rejected"] = False
        with self.assertRaises(ValueError):
            verify_local(self.doc, self.ref, GUIDE)

    def test_reject_wrong_result(self):
        self.doc["separate_simulation"]["cases"]["wet"] = "ok"
        with self.assertRaises(ValueError):
            verify_local(self.doc, self.ref, GUIDE)

    def test_reject_extra_supplement(self):
        calls = self.doc["local_mcp_calls"]["public"]
        calls.append(calls[-1])
        with self.assertRaises(ValueError):
            verify_local(self.doc, self.ref, GUIDE)
