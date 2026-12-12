import copy
import shutil
import tempfile
import unittest
from pathlib import Path

from data_pipeline.parsers import sections, tables
from evidence.bundle import active, build, load, save
from evidence.demo import PUBLIC, FIXTURE, run
from evidence.review import assess
from evidence.tools import EvidenceTools


def review(bundle, device="P-07", candidate="B", **facts):
    return assess(bundle, device, candidate, "温升告警",
                  dict({"scenario": "fixture", "records_complete": True, "environment": "dry"}, **facts),
                  dict(object_type="Switchboard", version="T1", item="candidate_review"))


class ParserTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "data"
        shutil.copytree(FIXTURE.parent, self.folder)
        self.path = self.folder / "manifest.json"
        self.config = load(self.path)

    def edit(self, asset_id, **kwargs):
        spec = next(a for a in self.config["assets"] if a["asset_id"] == asset_id)
        spec.update(kwargs)
        save(self.path, self.config)

    def test_section_path_line_numbers(self):
        text = "# 一\n## 二\n内容\n## 三\n更多"
        items = list(sections(text, "document"))
        self.assertEqual(items[0][0], {"section": "一 / 二", "line_start": 2, "line_end": 3})
        self.assertEqual(items[1][0]["section"], "一 / 三")

    def test_csv_quoted_cells(self):
        text = '型号,修订版,原件,单位,脚注\nM,R2,A,件,"a,b"'
        loc, _, fields = next(tables(text, "configuration"))
        self.assertEqual((loc["columns"]["原件"], fields["unit"], fields["footnote"]), ("C2", "件", "a,b"))

    def test_reject_inconsistent_columns(self):
        with self.assertRaises(ValueError):
            list(tables("型号,修订版,原件\nM,R2", "configuration"))

    def test_unchanged_rebuild_is_idempotent(self):
        pack = build(self.path)
        self.assertEqual(pack, build(self.path, previous=pack))

    def test_revisions_retain_old_citations_but_search_current_only(self):
        old = build(self.path)
        file = self.folder / "D1.md"
        file.write_text(file.read_text(encoding="utf-8").replace("温升", "新现象"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "版本"):
            build(self.path, previous=old)
        self.edit("D1", version="2")
        new = build(self.path, previous=old)
        self.assertIn(active(old, "fault")[0], new["evidence"])
        self.assertNotEqual(active(old, "fault")[0]["evidence_id"], active(new, "fault")[0]["evidence_id"])
        self.assertEqual(EvidenceTools(new).search_documents("温升")["status"], "not_found")

    def test_domain_separation(self):
        with self.assertRaises(ValueError):
            build(PUBLIC, previous=build(FIXTURE))
        self.edit("D1", use="unknown")
        with self.assertRaises(ValueError):
            build(self.path)

    def test_reject_path_outside_folder(self):
        self.edit("D1", file="../unrelated.md")
        with self.assertRaisesRegex(ValueError, "路径"):
            build(self.path)

    def test_ambiguous_alias(self):
        self.config["aliases"]["P-08"].append("Ｐ０７")
        self.edit("D1")
        with self.assertRaisesRegex(ValueError, "歧义"):
            build(self.path)

    def test_duplicate_active_asset(self):
        self.config["assets"].append(copy.deepcopy(self.config["assets"][0]))
        self.edit("D1")
        with self.assertRaises(ValueError):
            build(self.path)

    def test_ocr_hash_and_region(self):
        self.edit("D2", ocr="plate-08.ocr.json")
        with self.assertRaisesRegex(ValueError, "哈希"):
            build(self.path)
        self.edit("D2", ocr="plate-07.ocr.json")
        path = self.folder / "plate-07.ocr.json"
        sidecar = load(path)
        sidecar["lines"][0]["box"][2] = 9999
        save(path, sidecar)
        with self.assertRaisesRegex(ValueError, "越界"):
            build(self.path)

    def test_ocr_original_and_corrected(self):
        e = next(e for e in active(build(FIXTURE), "plate") if e["fields"].get("device") == "P-07")
        self.assertEqual(e["locator"]["ocr_text"], "DEVICE P-e7")
        self.assertEqual(e["locator"]["corrected"], "DEVICE P-07")

    def test_uncertain_revision_never_accepted(self):
        path = self.folder / "plate-07.ocr.json"
        sidecar = load(path)
        sidecar["lines"][3]["confidence"] = 0.4
        save(path, sidecar)
        answer = review(build(self.path))
        self.assertEqual(answer["status"], "pending")
        self.assertIn("revision", answer["missing_fields"])

    def test_unreviewed_fitment_retrievable_but_cannot_support(self):
        self.edit("D4", review_status="pending")
        pack = build(self.path)
        self.assertEqual(EvidenceTools(pack).search_documents(roles=["fitment"])["status"], "pending")
        self.assertIn("fitment_evidence", review(pack)["missing_fields"])

    def test_direction_not_reversible(self):
        path = self.folder / "D4.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("A,B,", "B,A,"), encoding="utf-8")
        self.assertIn("fitment_evidence", review(build(self.path))["missing_fields"])

    def test_multiple_configurations_do_not_infer_part(self):
        with (self.folder / "D3.csv").open("a", encoding="utf-8") as f:
            f.write("\nM,R2,C,1,件,第二种原件\n")
        self.assertIn("original_part", review(build(self.path))["missing_fields"])

    def test_different_revision_is_excluded_if_valid_alternative_exists(self):
        with (self.folder / "D4.csv").open("a", encoding="utf-8") as f:
            f.write("\nA,B,M,R1,environment=dry,旧版\n")
        answer = review(build(self.path))
        self.assertEqual(answer["status"], "supported")
        self.assertEqual(len(answer["data"]["excluded"]), 1)

    def test_standard_version_must_agree(self):
        self.edit("D5", version="T2")
        with self.assertRaisesRegex(ValueError, "版次"):
            build(self.path)


class ToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = build(FIXTURE)
        cls.public = build(PUBLIC)
        cls.tools = EvidenceTools(cls.public)

    def test_real_cross_document_reference(self):
        records = self.tools.search_documents("Columbia")["evidence"]
        self.assertEqual({r["asset_id"] for r in records}, {"N1", "N2"})
        dev = next(e for e in self.public["entities"] if e["name"] == "COL-MSB")
        self.assertEqual(set(dev["evidence_ids"]), {e["evidence_id"] for e in records})
        self.assertEqual(records[-1]["locator"]["page"], 17)

    def test_explicit_empty_allowlist(self):
        self.assertFalse(self.tools.search_documents(asset_ids=[])["evidence"])
        self.assertFalse(self.tools.search_documents(roles=[])["evidence"])

    def test_field_filter_and_limits(self):
        r = self.tools.search_documents(missing_fields=["unit_id", "revision"])
        self.assertEqual(r["missing_fields"], ["revision"])
        self.assertEqual(r["status"], "pending")
        with self.assertRaises(ValueError):
            self.tools.search_documents(limit=0)

    def test_fault_card_preserves_differences(self):
        card = review(self.fixture)["data"]["history"][0]
        self.assertEqual(card["differences"], {"device": "P-01", "revision": "R1"})
        self.assertIn("model", card["similarities"])

    def test_no_history_as_substitute(self):
        answer = review(build(FIXTURE, exclude=["D4"]))
        self.assertEqual(answer["status"], "pending")
        self.assertIn("fitment_evidence", answer["missing_fields"])
        self.assertEqual(len(answer["data"]["path"]), 2)

    def test_path_direction_and_refs(self):
        answer = review(self.fixture, "Ｐ０７")
        self.assertEqual(answer["status"], "supported")
        path = answer["data"]["path"]
        self.assertEqual([r["target"] for r in path], ["M", "A", "B"])
        for edge in path:
            self.assertTrue(set(edge["evidence_ids"]) <= {e["evidence_id"] for e in answer["evidence"]})
        self.assertEqual(path[2]["matched"]["environment"], "dry")

    def test_missing_and_wrong_revisions(self):
        self.assertIn("revision", review(self.fixture, "九号柜")["missing_fields"])
        self.assertEqual(review(self.fixture, "八号柜")["status"], "conflict")
        self.assertIn("nameplate", review(self.fixture, "陌生设备")["missing_fields"])

    def test_no_missing_inputs_or_scope_bypass(self):
        self.assertEqual(review(self.fixture, candidate="")["status"], "pending")
        self.assertEqual(review(self.fixture, scenario="other")["status"], "pending")
        self.assertEqual(review(self.fixture, environment=None)["status"], "pending")
        self.assertEqual(review(self.fixture, environment="wet")["status"], "conflict")
        self.assertEqual(review(self.fixture, records_complete=False)["status"], "conflict")

    def check(self, **facts):
        return self.tools.check_standard("SwitchboardBreaker", "2024-10-01", "nameplate", facts)

    def test_scope_and_requirements_are_distinct(self):
        self.assertEqual(self.check()["status"], "pending")
        self.assertEqual(self.check(subchapter_j_applicable=False)["status"], "not_applicable")
        facts = dict(subchapter_j_applicable=True, function_shown=True, load_shown=True)
        self.assertEqual(self.check(**facts)["missing_fields"], ["setting_shown"])
        self.assertEqual(self.check(**facts, setting_shown=False)["status"], "conflict")
        self.assertEqual(self.check(**facts, setting_shown=True)["status"], "applicable")
        self.assertEqual(self.check(**facts, setting_shown=1)["status"], "conflict")

    def test_unknown_edition_not_substituted(self):
        r = self.tools.check_standard("SwitchboardBreaker", "2026", "nameplate")
        self.assertEqual(r["status"], "pending")
        self.assertFalse(r["evidence"])
        self.assertEqual(self.tools.check_standard(item="absent")["status"], "pending")

    def test_dangling_edges(self):
        for pack in (self.fixture, self.public):
            nodes = {e["entity_id"] for e in pack["entities"]}
            ids = {e["evidence_id"] for e in active(pack)}
            for rel in pack["relations"]:
                self.assertTrue({rel["source_entity_id"], rel["target_entity_id"]} <= nodes)
                self.assertTrue(rel["evidence_ids"] and set(rel["evidence_ids"]) <= ids)
                self.assertIsNone(rel["ontology_version"])

    def test_demo_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            for group in run(folder).values():
                self.assertGreater(group["cases"], 0)
                self.assertEqual(group["passed"], group["cases"])
                self.assertEqual(group["covered"], group["claims"])
