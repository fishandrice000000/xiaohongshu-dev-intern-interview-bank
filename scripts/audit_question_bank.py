#!/usr/bin/env python3
"""Check prepared-data integrity and, optionally, a model-produced question bank.

Structural checks cannot establish semantic completeness or correct equivalence.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

from prepare_model_input import DATASETS, ROOT, digest, encoded, write_json, write_jsonl

DIRECTIONS = {"agent", "backend", "general"}


def load_lines(path):
    rows = []
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number}: JSON object required")
            rows.append(value)
    return rows


def pointer(value, path):
    for part in path.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def unique_index(rows, field, errors, label):
    index = {}
    for row in rows:
        if not isinstance(row, dict):
            errors.append(f"{label}: each entry must be a JSON object")
            continue
        key = row.get(field)
        if not isinstance(key, str) or not key or key in index:
            errors.append(f"{label}: missing/duplicate {field}: {key!r}")
        else:
            index[key] = row
    return index


def audit_prepared(raw_dir, prepared_dir):
    raw_dir, prepared_dir = Path(raw_dir), Path(prepared_dir)
    errors = []
    manifest = json.loads((prepared_dir / "manifest.json").read_text(encoding="utf-8"))
    raw_inputs = {}
    expected_locations = set()
    expected_sources, expected_projects, expected_posts = set(), set(), set()
    for dataset in DATASETS:
        info = manifest["input_files"][dataset]
        original = (raw_dir / info["name"]).read_bytes()
        if digest(original) != info["sha256"]:
            errors.append(f"raw source hash mismatch: {info['name']}")
        data = json.loads(original)
        raw_inputs[info["name"]] = data
        for ei, entry in enumerate(data["entries"]):
            expected_sources.add((info["name"], f"/entries/{ei}"))
            expected_posts.add(entry["post_id"])
            for kind in ("theory", "coding"):
                expected_locations.update((info["name"], f"/entries/{ei}/{kind}/{qi}")
                                          for qi in range(len(entry[kind])))
            for pi, project in enumerate(entry["projects"]):
                expected_projects.add((info["name"], f"/entries/{ei}/projects/{pi}"))
                expected_locations.update((info["name"], f"/entries/{ei}/projects/{pi}/questions/{qi}")
                                          for qi in range(len(project["questions"])))
    fingerprint = digest(encoded({d: manifest["input_files"][d]["sha256"] for d in DATASETS}).encode("utf-8"))
    if fingerprint != manifest["input_fingerprint"]:
        errors.append("input_fingerprint does not match raw input hashes")
    for relative, expected in manifest["output_sha256"].items():
        p = prepared_dir / relative
        if not p.is_file() or digest(p.read_bytes()) != expected:
            errors.append(f"prepared output hash mismatch: {relative}")

    rows = load_lines(prepared_dir / "questions.jsonl")
    raw_by_id = unique_index(rows, "raw_id", errors, "prepared questions")
    sources = load_lines(prepared_dir / "sources.jsonl")
    projects = load_lines(prepared_dir / "projects.jsonl")
    source_by_id = unique_index(sources, "source_id", errors, "prepared sources")
    project_by_id = unique_index(projects, "project_id", errors, "prepared projects")
    locations = [(q["input_file"], q["json_pointer"]) for q in rows]
    if len(locations) != len(set(locations)) or set(locations) != expected_locations:
        errors.append("raw question locations do not have exact one-to-one coverage")
    if {(s["input_file"], s["json_pointer"]) for s in sources} != expected_sources:
        errors.append("source entry coverage mismatch")
    if {(p["input_file"], p["json_pointer"]) for p in projects} != expected_projects:
        errors.append("project coverage mismatch")
    for source in sources:
        original = pointer(raw_inputs[source["input_file"]], source["json_pointer"])
        if source["metadata"] != {k: v for k, v in original.items() if k not in ("theory", "coding", "projects")}:
            errors.append(f"source metadata changed: {source['source_id']}")
    for project in projects:
        original = pointer(raw_inputs[project["input_file"]], project["json_pointer"])
        if project["metadata"] != {k: v for k, v in original.items() if k != "questions"}:
            errors.append(f"project metadata changed: {project['project_id']}")
    for q in rows:
        original = pointer(raw_inputs[q["input_file"]], q["json_pointer"])
        if original != q["raw"]:
            errors.append(f"raw question changed: {q['raw_id']}")
        if q["source_id"] not in source_by_id or q["raw_id"] not in source_by_id[q["source_id"]]["raw_ids"]:
            errors.append(f"source reference mismatch: {q['raw_id']}")
        p = project_by_id.get(q["project_id"])
        if q["kind"] == "project":
            if not p or q["raw_id"] not in p["raw_ids"] or q["project_name"] != p["name"] or q["project_context"] != p["context"]:
                errors.append(f"project reference/context mismatch: {q['raw_id']}")
            order = original.get("followup_of_order")
            expected = [r for r in p["raw_ids"] if raw_by_id[r]["raw"].get("order") == order] if order is not None else []
            if q["followup_of_raw_ids"] != expected:
                errors.append(f"follow-up reference mismatch: {q['raw_id']}")
    index = json.loads((prepared_dir / "batch_index.json").read_text(encoding="utf-8"))
    covered = [rid for batch in index for rid in batch["raw_ids"]]
    if Counter(covered) != Counter(list(raw_by_id)):
        errors.append("Markdown batch coverage mismatch")
    post_batches = {}
    for i, batch in enumerate(index):
        content = (prepared_dir / batch["file"]).read_text(encoding="utf-8")
        body_ids = re.findall(r"^\*\*`(R[0-9a-f]{12})`\*\*", content, flags=re.MULTILINE)
        if Counter(body_ids) != Counter(batch["raw_ids"]):
            errors.append(f"Markdown question headings mismatch: {batch['file']}")
        if digest(content.encode("utf-8")) != batch["sha256"]:
            errors.append(f"batch hash mismatch: {batch['file']}")
        for post in batch["post_ids"]:
            if post in post_batches:
                errors.append(f"one post split across batches: {post}")
            post_batches[post] = i
    counts = manifest["counts"]
    actual_counts = {"entries": len(sources), "unique_posts": len(expected_posts),
                     "raw_questions": len(rows), "projects": len(projects), "batches": len(index)}
    for key, value in actual_counts.items():
        if counts.get(key) != value:
            errors.append(f"manifest count mismatch: {key}")
    return manifest, raw_by_id, errors


def check_content(item, label, errors):
    if not isinstance(item.get("question"), str) or not item["question"].strip():
        errors.append(f"{label}: missing question text")
    topic = item.get("topic_path")
    if not isinstance(topic, list) or not topic or any(not isinstance(t, str) or not t.strip() for t in topic):
        errors.append(f"{label}: invalid topic_path")
    directions = item.get("directions")
    if not isinstance(directions, list) or not directions or any(d not in DIRECTIONS for d in directions) or len(set(directions)) != len(directions):
        errors.append(f"{label}: invalid directions")
    if "context" not in item or (item["context"] is not None and not isinstance(item["context"], str)):
        errors.append(f"{label}: context must be a string or null")


def audit_bank(manifest, raw_by_id, atoms_path, decisions_path, bank_path):
    errors = []
    atoms = load_lines(atoms_path)
    atom_by_id = unique_index(atoms, "atom_id", errors, "atomic questions")
    decisions = load_lines(decisions_path)
    decision_by_id = unique_index(decisions, "raw_id", errors, "raw decisions")
    if set(decision_by_id) != set(raw_by_id):
        errors.append("raw_decisions must cover every raw_id exactly once, with no unknown IDs")
    for atom in atoms:
        aid, rid = atom.get("atom_id"), atom.get("raw_id")
        check_content(atom, str(aid), errors)
        if rid not in raw_by_id:
            errors.append(f"{aid}: unknown raw_id {rid}")
            continue
        if not re.fullmatch(re.escape(rid) + r":\d{2,}", str(aid)):
            errors.append(f"{aid}: atom_id must be raw_id plus ':01', ':02', ...")
        evidence = atom.get("evidence")
        if not isinstance(evidence, list) or not evidence or any(not isinstance(e, str) or not e or e not in raw_by_id[rid]["raw"]["text"] for e in evidence):
            errors.append(f"{aid}: evidence must contain exact, nonempty excerpts of its own raw text")
        if "followup_of_atom_ids" not in atom or not isinstance(atom["followup_of_atom_ids"], list):
            errors.append(f"{aid}: missing followup_of_atom_ids list")
        else:
            for parent_id in atom["followup_of_atom_ids"]:
                parent = atom_by_id.get(parent_id)
                if not parent or parent_id == aid or parent.get("raw_id") not in raw_by_id[rid]["followup_of_raw_ids"]:
                    errors.append(f"{aid}: unsupported follow-up link to {parent_id}")

    claimed_atoms = []
    for rid, decision in decision_by_id.items():
        ids = decision.get("atom_ids")
        status = decision.get("status")
        if not isinstance(ids, list):
            errors.append(f"{rid}: atom_ids must be a list")
            continue
        claimed_atoms.extend(ids)
        if status == "included":
            if not ids:
                errors.append(f"{rid}: included source has no atomic questions")
        elif status == "non_question":
            if ids or not isinstance(decision.get("reason"), str) or not decision["reason"].strip():
                errors.append(f"{rid}: non_question needs a reason and empty atom_ids")
        else:
            errors.append(f"{rid}: unresolved or unknown decision status {status!r}")
        for aid in ids:
            if aid not in atom_by_id or atom_by_id[aid].get("raw_id") != rid:
                errors.append(f"{rid}: atom ownership mismatch: {aid}")
        raw = raw_by_id.get(rid)
        if raw and raw["raw"].get("followup_of_order") is not None:
            linked = any(atom_by_id.get(aid, {}).get("followup_of_atom_ids") for aid in ids)
            note = decision.get("followup_note")
            if not linked and (decision.get("followup_status") != "source_only" or not isinstance(note, str) or not note.strip()):
                errors.append(f"{rid}: original follow-up must be linked, or explicitly retained as source_only with a note")
    if Counter(claimed_atoms) != Counter(list(atom_by_id)):
        errors.append("raw_decisions must assign each atomic question exactly once")

    bank = json.loads(Path(bank_path).read_text(encoding="utf-8"))
    if bank.get("schema_version") != "1.0":
        errors.append("question_bank schema_version must be '1.0'")
    if bank.get("input_fingerprint") != manifest["input_fingerprint"]:
        errors.append("question_bank input_fingerprint mismatch")
    rows = bank.get("questions")
    if not isinstance(rows, list):
        errors.append("question_bank.questions must be a list")
        rows = []
    bank_by_id = unique_index(rows, "question_id", errors, "question bank")
    membership, atom_to_bank = [], {}
    for qid, question in bank_by_id.items():
        if not re.fullmatch(r"Q\d{6,}", qid):
            errors.append(f"{qid}: question_id must have form Q000001")
        check_content(question, qid, errors)
        members = question.get("member_atom_ids")
        if not isinstance(members, list) or not members:
            errors.append(f"{qid}: nonempty member_atom_ids list required")
            continue
        membership.extend(members)
        for aid in members:
            if aid not in atom_by_id:
                errors.append(f"{qid}: unknown member {aid}")
            atom_to_bank[aid] = qid
        related_ids = question.get("related_question_ids", [])
        if not isinstance(related_ids, list) or any(not isinstance(r, str) for r in related_ids):
            errors.append(f"{qid}: related_question_ids must be a list of IDs")
            related_ids = []
        if len(related_ids) != len(set(related_ids)):
            errors.append(f"{qid}: duplicate related_question_ids")
        for related in related_ids:
            if related not in bank_by_id or related == qid:
                errors.append(f"{qid}: invalid related_question_id {related}")
    if Counter(membership) != Counter(list(atom_by_id)):
        errors.append("question_bank must assign each atomic question to exactly one standard question")

    # Generated mappings preserve original phrasing, source direction, provenance and raw edges.
    mapping = []
    for aid, atom in atom_by_id.items():
        raw = raw_by_id.get(atom.get("raw_id"))
        if not raw or aid not in atom_to_bank:
            continue
        mapping.append({"question_id": atom_to_bank[aid], "atom_id": aid,
                        "raw_id": raw["raw_id"], "source_id": raw["source_id"],
                        "source_dataset": raw["dataset"], "kind": raw["kind"],
                        "post_id": raw["post_id"], "input_file": raw["input_file"],
                        "json_pointer": raw["json_pointer"], "original_text": raw["raw"]["text"],
                        "project_id": raw["project_id"], "project_context": raw["project_context"],
                        "source_followup_of_raw_ids": raw["followup_of_raw_ids"],
                        "followup_of_atom_ids": atom.get("followup_of_atom_ids", [])})
    summary = {"raw_records": len(raw_by_id), "raw_decisions": len(decisions),
               "atomic_questions": len(atoms), "standard_questions": len(rows),
               "non_question_records": sum(d.get("status") == "non_question" for d in decisions),
               "source_only_followups": sum(d.get("followup_status") == "source_only" for d in decisions)}
    return errors, mapping, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--prepared-dir", type=Path, default=ROOT / "data/prepared")
    parser.add_argument("--atoms", type=Path)
    parser.add_argument("--decisions", type=Path)
    parser.add_argument("--bank", type=Path)
    parser.add_argument("--write-mapping", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    final_paths = (args.atoms, args.decisions, args.bank)
    if any(final_paths) and not all(final_paths):
        parser.error("--atoms, --decisions and --bank must be supplied together")
    if args.write_mapping and not all(final_paths):
        parser.error("--write-mapping requires the three final-result inputs")
    protected = {p.resolve() for p in args.input_dir.glob("*.json")}
    protected.update(p.resolve() for p in args.prepared_dir.rglob("*") if p.is_file())
    protected.update(p.resolve() for p in final_paths if p)
    destinations = [p.resolve() for p in (args.report, args.write_mapping) if p]
    if any(p in protected for p in destinations) or len(destinations) != len(set(destinations)):
        parser.error("report/mapping outputs must not overwrite any input file or each other")
    try:
        manifest, raw_by_id, errors = audit_prepared(args.input_dir, args.prepared_dir)
        summary = {"prepared": manifest["counts"]}
        if all(final_paths):
            bank_errors, mapping, bank_summary = audit_bank(manifest, raw_by_id, *final_paths)
            errors.extend(bank_errors)
            summary["bank"] = bank_summary
            if args.write_mapping and not errors:
                args.write_mapping.parent.mkdir(parents=True, exist_ok=True)
                write_jsonl(args.write_mapping, mapping)
        report = {"status": "fail" if errors else "pass", "errors": errors, "summary": summary,
                  "limits": "Structural/source-coverage checks only; semantic correctness requires model review."}
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if errors else 0
    except (ValueError, KeyError, TypeError, OSError) as exc:
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, {"status": "fail", "errors": [str(exc)],
                                     "limits": "Audit could not finish; no validation claim can be made."})
        print(f"Audit failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
