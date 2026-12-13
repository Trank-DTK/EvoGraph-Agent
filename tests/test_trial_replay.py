"""No database or Nexent credentials needed for replay checks."""
from copy import deepcopy
import json
import unittest

from scripts.check_trial_replay import REPORT, integration_summary, verify


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads(REPORT.read_bytes())

    def test_comparison_uses_only_archived_evidence(self):
        result = verify(self.report)
        self.assertTrue(result["simulation_matches"])
        self.assertEqual(result["evidence_count"], 5)
        self.assertNotIn("publication_verified", result)

    def test_reject_changed_evidence_and_claims_of_live_approval(self):
        for path, value in (
            (("real_approval",), True),
            (("nexent_original_logs_verified",), True),
            (("fixture_sha256",), "0"*64),
            (("path", 1, "evidence_ids"), self.report["excluded_R3"]),
            (("excluded_R3",), self.report["path"][1]["evidence_ids"]),
            (("edge_publication_versions", 0), "v2"),
            (("review_replay", "public", 1), "ok"),
            (("mcp_local", "reader", "status", 1), "ok"),
            (("proposer", "state"), "applied"),
            (("automated_fixture_lifecycle", "stages", 1, "edges"), 8),
            (("automated_fixture_lifecycle", "reviewer_publish_blocked"), False),
            (("automated_fixture_rejection", "cases", "dry"), "ok"),
            (("unit_and_integration_tests", "skipped"), 1),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                report = deepcopy(self.report)
                target = report
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                verify(report)

    def test_only_integrated_proposal_counts_for_publication(self):
        control = self.report["separate_simulation"]
        for actual in self.report["automated_fixture_lifecycle"]["stages"] + [self.report["automated_fixture_rejection"]]:
            with self.subTest(state=actual["state"]):
                summary = integration_summary([], [], actual, control)
                self.assertEqual(summary["publication_verified"], actual["state"] == "applied")
                self.assertEqual(summary["separate_simulation"]["state"], "simulation")
