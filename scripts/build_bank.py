#!/usr/bin/env python3
"""Assemble the final unified question bank from semantic merge decisions.

Input (written by the model, not inferred):
  data/work/merge/*.jsonl  one JSON object per standard question:
      {"m": ["Rxxx:01", ...], "q": "标准问法"（可选，缺省取首个成员）,
       "t": "topic.code"（可选，缺省取首个成员）, "c": "上下文"（可选）,
       "why": "合并理由", "rel": ["Q000012", ...]（可选，最终回填）}
  data/work/relations.jsonl （可选）{"from": "Q000001", "to": ["Q000005"]}

All atoms not listed in a decision become singleton standard questions.
Question IDs are assigned in file order after the whole input is read.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/work"
OUTPUT = ROOT / "output"


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atoms", type=Path, default=WORK / "atomic_questions.jsonl")
    parser.add_argument("--merge-dir", type=Path, default=WORK / "merge")
    parser.add_argument("--relations", type=Path, default=WORK / "relations.jsonl")
    parser.add_argument("--bank", type=Path, default=OUTPUT / "question_bank.json")
    args = parser.parse_args()

    catalog = json.loads((WORK / "topic_catalog.json").read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "data/prepared/manifest.json").read_text(encoding="utf-8"))
    atoms = load_jsonl(args.atoms)
    atom_by_id = {a["atom_id"]: a for a in atoms}
    if len(atom_by_id) != len(atoms):
        raise SystemExit("duplicate atom_id in atomic_questions.jsonl")

    decisions = []
    for path in sorted(args.merge_dir.glob("*.jsonl")):
        decisions.extend(load_jsonl(path))
    claimed, errors = set(), []
    for d in decisions:
        members = d.get("m") or []
        if not members:
            errors.append(f"empty decision: {d}")
        for aid in members:
            if aid not in atom_by_id:
                errors.append(f"unknown atom {aid}")
            elif aid in claimed:
                errors.append(f"atom claimed twice: {aid}")
            claimed.add(aid)
            if not d.get("why"):
                errors.append(f"missing merge rationale for {members[0]}")
    if errors:
        for e in errors[:20]:
            print("ERROR", e)
        raise SystemExit(f"{len(errors)} errors; not writing bank")

    orphans = [a["atom_id"] for a in atoms if a["atom_id"] not in claimed]
    for aid in orphans:
        decisions.append({"m": [aid], "why": "单一原子题，无合并"})

    questions = []
    qid_by_atom = {}
    for number, d in enumerate(decisions, 1):
        qid = f"Q{number:06d}"
        first = atom_by_id[d["m"][0]]
        topic_code = d.get("t", first["_topic_code"])
        path = catalog.get(topic_code, {}).get("path") if isinstance(catalog.get(topic_code), dict) else catalog.get(topic_code)
        if not path:
            raise SystemExit(f"unknown topic code in decision: {topic_code}")
        directions = []
        for aid in d["m"]:
            for direction in atom_by_id[aid]["directions"]:
                if direction not in directions:
                    directions.append(direction)
        question = {
            "question_id": qid,
            "question": d.get("q") or first["question"],
            "context": d.get("c", first["context"]),
            "topic_path": path,
            "directions": directions,
            "member_atom_ids": d["m"],
            "related_question_ids": d.get("rel", []),
            "merge_rationale": d["why"],
        }
        questions.append(question)
        for aid in d["m"]:
            qid_by_atom[aid] = qid

    # Optional relation file is resolved after IDs exist, so it may use atom ids or Q ids.
    if args.relations.exists():
        by_atom = {q["question_id"]: q for q in questions}
        for row in load_jsonl(args.relations):
            source = row["from"]
            target = row["to"] if isinstance(row["to"], list) else [row["to"]]
            source_q = qid_by_atom.get(source, source)
            if source_q not in by_atom:
                raise SystemExit(f"unknown relation source {source}")
            related = by_atom[source_q]["related_question_ids"]
            for item in target:
                item_q = qid_by_atom.get(item, item)
                if item_q not in by_atom or item_q == source_q:
                    raise SystemExit(f"invalid relation target {item}")
                if item_q not in related:
                    related.append(item_q)

    bank = {
        "schema_version": "1.0",
        "input_fingerprint": manifest["input_fingerprint"],
        "questions": questions,
    }
    args.bank.parent.mkdir(parents=True, exist_ok=True)
    args.bank.write_text(json.dumps(bank, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({
        "standard_questions": len(questions),
        "clusters": sum(1 for d in decisions if len(d["m"]) > 1),
        "merged_atoms": sum(len(d["m"]) for d in decisions if len(d["m"]) > 1),
        "atoms": len(atoms),
        "unclustered_atoms_auto_singleton": len(orphans),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
