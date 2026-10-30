"""Regression checks for preservation, traceability and coverage failures."""

from pathlib import Path
import tempfile
import unittest

from audit_question_bank import audit_bank, audit_prepared, load_lines
from prepare_model_input import DATASETS, build, write_json, write_jsonl


def entry(post_id="post-1"):
    return {
        "post_id": post_id, "post_url": "https://example.invalid/" + post_id,
        "title": "标题\n含 Markdown **符号**", "author": None, "company": None,
        "position": None, "published_at": None, "source_stage": 1,
        "theory": [{"text": "同一个问题？\n第二行。", "order": 1, "extra": "保留"},
                   {"text": "同一个问题？\n第二行。", "order": 2}],
        "coding": [],
        "projects": [{"name": "项目", "context": "Redis 预扣库存。", "extra": 42,
                      "questions": [{"text": "MySQL 失败怎么办？", "order": 1, "followup_of_order": None},
                                    {"text": "回滚又失败呢？", "order": 2, "followup_of_order": 1}]}],
        "extra_metadata": {"nested": [None, "原样保留"]},
    }


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.raw, self.prepared = self.root / "raw", self.root / "prepared"
        self.raw.mkdir()
        self.inputs = {d: {"schema_version": "1.0", "dataset": d,
                           "entries": [entry()] if d == "agent" else []} for d in DATASETS}
        self.save_inputs()

    def tearDown(self):
        self.temp.cleanup()

    def save_inputs(self):
        for d, value in self.inputs.items():
            write_json(self.raw / (d + ".json"), value)

    def test_lossless_duplicates_context_and_reproducibility(self):
        m1 = build(self.raw, self.prepared, 1000)
        rows = load_lines(self.prepared / "questions.jsonl")
        self.assertEqual(len(rows), 4)
        self.assertNotEqual(rows[0]["raw_id"], rows[1]["raw_id"])
        self.assertEqual(rows[0]["raw"]["text"], rows[1]["raw"]["text"])
        self.assertEqual(rows[-1]["followup_of_raw_ids"], [rows[-2]["raw_id"]])
        self.assertEqual(rows[-1]["project_context"], "Redis 预扣库存。")
        self.assertEqual(audit_prepared(self.raw, self.prepared)[2], [])
        before = {str(p.relative_to(self.prepared)): p.read_bytes() for p in self.prepared.rglob("*") if p.is_file()}
        m2 = build(self.raw, self.prepared, 1000)
        after = {str(p.relative_to(self.prepared)): p.read_bytes() for p in self.prepared.rglob("*") if p.is_file()}
        self.assertEqual(m1, m2)
        self.assertEqual(before, after)

    def test_entry_reordering_preserves_ids(self):
        self.inputs["agent"]["entries"].append(entry("post-2"))
        self.save_inputs()
        build(self.raw, self.prepared)
        before = {(q["post_id"], q["raw"]["order"], q["kind"]): q["raw_id"] for q in load_lines(self.prepared / "questions.jsonl")}
        self.inputs["agent"]["entries"].reverse()
        self.save_inputs()
        build(self.raw, self.prepared)
        after = {(q["post_id"], q["raw"]["order"], q["kind"]): q["raw_id"] for q in load_lines(self.prepared / "questions.jsonl")}
        self.assertEqual(before, after)

    def test_ambiguous_parent_keeps_candidates_and_reports_issue(self):
        project = self.inputs["agent"]["entries"][0]["projects"][0]
        project["questions"].insert(1, {"text": "另一个问题", "order": 1, "followup_of_order": None})
        self.save_inputs()
        manifest = build(self.raw, self.prepared)
        rows = load_lines(self.prepared / "questions.jsonl")
        self.assertEqual(len(rows[-1]["followup_of_raw_ids"]), 2)
        self.assertEqual(manifest["counts"]["issues"], 1)
        self.assertEqual(audit_prepared(self.raw, self.prepared)[2], [])

    def test_source_tamper_and_missing_output_detected(self):
        build(self.raw, self.prepared)
        self.inputs["agent"]["entries"][0]["theory"][0]["text"] = "更改原文"
        self.save_inputs()
        errors = audit_prepared(self.raw, self.prepared)[2]
        self.assertTrue(any("raw source hash" in e for e in errors))
        self.assertTrue(any("raw question changed" in e for e in errors))

    def test_non_generated_output_and_raw_overlap_are_protected(self):
        self.prepared.mkdir()
        keep = self.prepared / "manual.md"
        keep.write_text("keep me")
        with self.assertRaises(ValueError):
            build(self.raw, self.prepared)
        self.assertEqual(keep.read_text(), "keep me")
        with self.assertRaises(ValueError):
            build(self.raw, self.raw / "child")

    def test_post_is_not_split_even_above_character_target(self):
        self.inputs["agent"]["entries"][0]["theory"][0]["text"] = "长问题" * 1000
        self.inputs["backend"]["entries"] = [entry()]
        self.save_inputs()
        manifest = build(self.raw, self.prepared, 1000)
        self.assertEqual(manifest["counts"]["batches"], 1)
        self.assertEqual(audit_prepared(self.raw, self.prepared)[2], [])

    def bank_fixture(self):
        manifest = build(self.raw, self.prepared)
        _, raws, errors = audit_prepared(self.raw, self.prepared)
        self.assertEqual(errors, [])
        atoms, decisions, questions = [], [], []
        for i, raw in enumerate(raws.values(), 1):
            aid = raw["raw_id"] + ":01"
            parent_atoms = [r + ":01" for r in raw["followup_of_raw_ids"]]
            atoms.append({"atom_id": aid, "raw_id": raw["raw_id"], "question": raw["raw"]["text"],
                          "context": raw["project_context"], "topic_path": ["测试主题"],
                          "directions": ["agent"], "evidence": [raw["raw"]["text"]],
                          "followup_of_atom_ids": parent_atoms})
            decisions.append({"raw_id": raw["raw_id"], "status": "included", "atom_ids": [aid], "reason": None})
            questions.append({"question_id": f"Q{i:06d}", "question": raw["raw"]["text"], "context": raw["project_context"],
                              "topic_path": ["测试主题"], "directions": ["agent"], "member_atom_ids": [aid]})
        bank = {"schema_version": "1.0", "input_fingerprint": manifest["input_fingerprint"], "questions": questions}
        return manifest, raws, atoms, decisions, bank

    def run_bank_audit(self, fixture):
        manifest, raws, atoms, decisions, bank = fixture
        ap, dp, bp = self.root / "atoms.jsonl", self.root / "decisions.jsonl", self.root / "bank.json"
        write_jsonl(ap, atoms)
        write_jsonl(dp, decisions)
        write_json(bp, bank)
        return audit_bank(manifest, raws, ap, dp, bp)

    def test_valid_bank_mapping_preserves_source_edges(self):
        errors, mapping, summary = self.run_bank_audit(self.bank_fixture())
        self.assertEqual(errors, [])
        self.assertEqual(len(mapping), 4)
        self.assertEqual(summary["standard_questions"], 4)
        self.assertTrue(mapping[-1]["source_followup_of_raw_ids"])

    def test_missing_source_decision_and_duplicate_membership_fail(self):
        fixture = list(self.bank_fixture())
        fixture[3].pop()
        fixture[4]["questions"][0]["member_atom_ids"].append(fixture[2][1]["atom_id"])
        errors = self.run_bank_audit(fixture)[0]
        self.assertTrue(any("raw_decisions must cover" in e for e in errors))
        self.assertTrue(any("exactly one standard question" in e for e in errors))

    def test_unsupported_followup_and_invented_evidence_fail(self):
        fixture = list(self.bank_fixture())
        fixture[2][0]["evidence"] = ["原文不存在的内容"]
        fixture[2][0]["followup_of_atom_ids"] = [fixture[2][-1]["atom_id"]]
        errors = self.run_bank_audit(fixture)[0]
        self.assertTrue(any("evidence" in e for e in errors))
        self.assertTrue(any("unsupported follow-up" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
