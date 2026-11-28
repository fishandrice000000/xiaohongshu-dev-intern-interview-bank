#!/usr/bin/env python3
"""Shared, deterministic loading helpers for the reading edition.

This module only reads the already-finished question bank / mapping / project
metadata.  It never writes to, or mutates, those inputs.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
BANK_PATH = ROOT / "output" / "question_bank.json"
MAPPING_PATH = ROOT / "output" / "source_mapping.jsonl"
PROJECTS_PATH = ROOT / "data" / "prepared" / "projects.jsonl"
READING_DIR = ROOT / "output" / "reading"

EXCLUDED_PRIMARIES = {
    "LLM",
    "Python",
    "C++",
    "Go",
    "其他",
    "软技能",
    "Rust",
}

FREQ_THRESHOLD = 3


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_space(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(str(text).split())


def load_data() -> dict[str, Any]:
    bank = load_json(BANK_PATH)
    mapping_rows = list(iter_jsonl(MAPPING_PATH))
    project_rows = list(iter_jsonl(PROJECTS_PATH))

    questions: list[dict[str, Any]] = bank["questions"]
    mapping_by_atom = {row["atom_id"]: row for row in mapping_rows}
    mapping_by_question: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in mapping_rows:
        mapping_by_question[row["question_id"]].append(row)

    projects = {row["project_id"]: row for row in project_rows}
    return {
        "bank": bank,
        "questions": questions,
        "mapping_rows": mapping_rows,
        "mapping_by_atom": mapping_by_atom,
        "mapping_by_question": mapping_by_question,
        "projects": projects,
    }


def split_kept(questions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    kept = [q for q in questions if q["topic_path"][0] not in EXCLUDED_PRIMARIES]
    excluded = [q for q in questions if q["topic_path"][0] in EXCLUDED_PRIMARIES]
    return kept, excluded


def compute_frequency(
    questions: Iterable[dict[str, Any]],
    mapping_by_atom: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Return per-question frequency metadata keyed by question_id.

    Frequency is the number of *distinct* post_id values among the atoms that
    were merged into the standard question.  It is deliberately not the number
    of atoms, raw records, or provenance rows.
    """

    result: dict[str, dict[str, Any]] = {}
    for question in questions:
        qid = question["question_id"]
        atom_ids = question["member_atom_ids"]
        post_ids: set[str] = set()
        project_ids: set[str] = set()
        for atom_id in atom_ids:
            row = mapping_by_atom.get(atom_id)
            if row is None:
                raise ValueError(f"missing mapping row for atom {atom_id} ({qid})")
            if row["question_id"] != qid:
                raise ValueError(
                    f"atom {atom_id} maps to {row['question_id']}, expected {qid}"
                )
            post_id = row.get("post_id")
            if post_id:
                post_ids.add(post_id)
            project_id = row.get("project_id")
            if project_id:
                project_ids.add(project_id)
        if not post_ids:
            raise ValueError(f"question {qid} has no post_id provenance")
        result[qid] = {
            "frequency": len(post_ids),
            "post_ids": post_ids,
            "project_ids": sorted(project_ids),
            "project_id": next(iter(project_ids)) if project_ids else None,
            "atom_count": len(atom_ids),
        }
    return result


def input_hashes() -> dict[str, dict[str, Any]]:
    paths = [BANK_PATH, MAPPING_PATH, PROJECTS_PATH]
    return {
        str(path.relative_to(ROOT)): {
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
        }
        for path in paths
    }
