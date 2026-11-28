#!/usr/bin/env python3
"""Helpers for the semantic pass: compact reading views and expansion of per-batch work.

The semantic decisions are written by a model into data/work/parts/part-NNN.jsonl.
This script only renders input, expands the compact records into the contract files,
and checks structural invariants. It never decides whether two questions are equal.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREPARED = ROOT / "data/prepared"
WORK = ROOT / "data/work"
DIRECTIONS = {"a": "agent", "b": "backend", "g": "general"}


def load_jsonl(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(rows)


def load_prepared():
    questions = load_jsonl(PREPARED / "questions.jsonl")
    projects = {p["project_id"]: p for p in load_jsonl(PREPARED / "projects.jsonl")}
    sources = {s["source_id"]: s for s in load_jsonl(PREPARED / "sources.jsonl")}
    index = json.loads((PREPARED / "batch_index.json").read_text(encoding="utf-8"))
    manifest = json.loads((PREPARED / "manifest.json").read_text(encoding="utf-8"))
    return questions, projects, sources, index, manifest


def compact_metadata(meta):
    keys = ("company", "position", "published_at", "source_stage")
    return " | ".join(str(meta[k]) for k in keys if meta.get(k) is not None)


def cmd_view(args):
    questions, projects, sources, index, manifest = load_prepared()
    by_raw = {q["raw_id"]: q for q in questions}
    out_dir = WORK / "view"
    out_dir.mkdir(parents=True, exist_ok=True)
    sizes = []
    for number, batch in enumerate(index, 1):
        lines = [f"# {Path(batch['file']).name}  输入指纹 {manifest['input_fingerprint'][:12]}",
                 "格式：R编号 [类型] 原文（→ 追问 R编号 / 项目背景）", ""]
        current_post = None
        current_source = None
        for rid in batch["raw_ids"]:
            q = by_raw[rid]
            if q["post_id"] != current_post:
                current_post = q["post_id"]
                src = sources[q["source_id"]]
                meta = compact_metadata(src.get("metadata", {}))
                title = src.get("metadata", {}).get("title")
                lines.append("")
                lines.append(f"== post {current_post} | {q['dataset']} | {meta}")
                if title:
                    lines.append(f"   标题: {title}")
            if q["kind"] == "project":
                pid = q["project_id"]
                marker = f"P:{pid}"
                if marker != current_source:
                    current_source = marker
                    lines.append(f"   [项目] {q['project_name']}（{pid}）")
                    ctx = projects[pid]["context"]
                    lines.append(f"   背景: {ctx if ctx else '未提供'}")
                meta = f"[project #{q['raw']['order']}]"
            else:
                current_source = None
                meta = f"[{q['kind']} #{q['raw']['order']}]"
            text = q["raw"]["text"].replace("\n", " ")
            extra = ""
            if q["followup_of_raw_ids"]:
                extra += "  追问← " + ",".join(q["followup_of_raw_ids"])
            lines.append(f"{rid} {meta} {text}{extra}")
        content = "\n".join(lines) + "\n"
        path = out_dir / f"part-{number:03d}.txt"
        path.write_text(content, encoding="utf-8")
        sizes.append((path.name, len(batch["raw_ids"]), len(content)))
    for name, count, size in sizes:
        print(f"{name}\t{count} raws\t{size} chars")


PREFIX = re.compile(
    r"^\s*(?:[0-9]{1,2}\s*[.、)）]\s*|[-*·]\s*|（[0-9]{1,2}）\s*)"
    r"(?:算法题|手撕题|手撕|代码题|编程题|场景题|题目|面试题)\s*[：:]\s*"
    r"|^\s*(?:算法题|手撕题|手撕|代码题|编程题|场景题|题目|面试题)\s*[：:]\s*"
)


def normalize_question(text):
    value = re.sub(r"\s+", " ", text).strip()
    prev = None
    while prev != value:
        prev = value
        value = PREFIX.sub("", value, count=1).strip()
    return value


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


TOPIC_DIRECTION = (
    (("agent",), "agent"),
    (("rag",), "agent"),
    (("llm",), "agent"),
    (("java", "spring", "mybatis", "mysql", "db", "redis", "mq", "sys"), "backend"),
)


def infer_directions(topic_code, raw):
    for prefixes, direction in TOPIC_DIRECTION:
        if topic_code.split(".")[0] in prefixes:
            return [direction]
    if topic_code.startswith("fund."):
        return ["general"] if raw["kind"] == "coding" else [raw["dataset"]]
    return ["general"]


def topic_ok(code, catalog):
    if code not in catalog:
        raise ValueError(f"unknown topic code: {code!r}")
    path = catalog[code].get("path") if isinstance(catalog[code], dict) else catalog[code]
    if not isinstance(path, list) or not path or any(not isinstance(p, str) or not p.strip() for p in path):
        raise ValueError(f"bad topic path for {code!r}")
    return path


def expand_atom(raw, spec, catalog, inherited_topic=None):
    """spec: dict. Fields: q, t, ts, s, a, d, c, e, f, n."""
    text = raw["raw"]["text"]
    topic_code = spec.get("t", inherited_topic)
    if not topic_code:
        raise ValueError(f"{raw['raw_id']}: missing topic")
    if "q" in spec and spec["q"]:
        question = spec["q"].strip()
    else:
        question = normalize_question(spec.get("_segment", text))
    if not question:
        raise ValueError(f"{raw['raw_id']}: empty question")
    directions = spec.get("d")
    if directions:
        dirs = [DIRECTIONS[c] for c in directions] if isinstance(directions, str) else list(directions)
    else:
        dirs = infer_directions(topic_code, raw)
    if raw["kind"] == "coding" and "general" not in dirs:
        dirs.append("general")
    dirs = list(OrderedDict.fromkeys(dirs))
    if "c" in spec:
        ctx = spec["c"]
        if ctx == "p":
            ctx = raw.get("project_context")
        elif ctx in (None, "n", ""):
            ctx = None
    else:
        ctx = raw.get("project_context") if raw["kind"] == "project" else None
    evidence = spec.get("e")
    if evidence is None:
        evidence = [spec.get("_segment", text)]
    evidence = as_list(evidence)
    for piece in evidence:
        if not piece or piece not in text:
            raise ValueError(f"{raw['raw_id']}: evidence not verbatim: {piece!r}")
    notes = as_list(spec.get("n"))
    followups = as_list(spec.get("f"))
    return {
        "question": question,
        "context": ctx,
        "topic_path": topic_ok(topic_code, catalog),
        "directions": dirs,
        "evidence": evidence,
        "followup_of_atom_ids": followups,
        "notes": notes,
        "_topic_code": topic_code,
    }


def expand_raw(raw, spec, catalog, inherited_topic=None):
    """Return (atoms, decision, next_topic_code)."""
    rid = raw["raw_id"]
    text = raw["raw"]["text"]
    if "x" in spec:  # explicit non_question decision
        reason = spec["x"] if isinstance(spec["x"], str) else spec["x"].get("reason")
        return [], {"raw_id": rid, "status": "non_question", "atom_ids": [], "reason": reason}, inherited_topic
    atoms, next_topic = [], inherited_topic
    if "s" in spec:
        segments = spec["s"]
        topics = spec.get("ts") or [spec.get("t", inherited_topic)] * len(segments)
        questions = spec.get("q")
        if questions is not None and not isinstance(questions, list):
            questions = [questions]
        if questions is None:
            questions = [None] * len(segments)
        if len(topics) != len(segments) or len(questions) != len(segments):
            raise ValueError(f"{rid}: s/ts/q length mismatch")
        for segment, topic, question in zip(segments, topics, questions):
            piece = dict(spec)
            piece.pop("s", None)
            piece.pop("ts", None)
            piece.pop("q", None)
            piece.pop("t", None)
            piece["_segment"] = segment
            piece["t"] = topic
            if question:
                piece["q"] = question
            atoms.append(expand_atom(raw, piece, catalog, inherited_topic))
            next_topic = topic
    elif "a" in spec:
        for i, item in enumerate(spec["a"], 1):
            piece = dict(item)
            piece.setdefault("c", spec.get("c", None) if "c" in spec else None)
            if "c" not in item and "c" not in spec:
                piece.pop("c", None)
            atoms.append(expand_atom(raw, piece, catalog, next_topic))
            next_topic = piece.get("t", next_topic)
    else:
        atoms.append(expand_atom(raw, spec, catalog, inherited_topic))
        next_topic = spec.get("t", inherited_topic)
    for i, atom in enumerate(atoms, 1):
        atom["raw_id"] = rid
        atom["atom_id"] = f"{rid}:{i:02d}"
    # Automatic follow-up mapping only when both sides are unambiguous single atoms.
    if raw["followup_of_raw_ids"] and not any(a["followup_of_atom_ids"] for a in atoms):
        single = len(atoms) == 1
        parents = [p for p in raw["followup_of_raw_ids"] if p != rid]
        if single and parents:
            candidates = []
            ok = True
            for parent in parents:
                parent_atoms = spec.get("_parent_atoms", {}).get(parent, [])
                if len(parent_atoms) != 1:
                    ok = False
                    break
                candidates.append(parent_atoms[0]["atom_id"])
            if ok and candidates:
                atoms[0]["followup_of_atom_ids"] = candidates
    decision = {"raw_id": rid, "status": "included", "atom_ids": [a["atom_id"] for a in atoms]}
    if raw["followup_of_raw_ids"] and not any(a["followup_of_atom_ids"] for a in atoms):
        parents = ",".join(raw["followup_of_raw_ids"])
        decision["followup_status"] = "source_only"
        decision["followup_note"] = (
            f"原帖显式记录本题追问 {parents}，但拆分后无法唯一确定对应的原子题"
            f"（本题拆为 {len(atoms)} 题），保留原始记录层面的关联，不做全连接。"
        )
    return atoms, decision, next_topic


def cmd_expand(args):
    questions, projects, sources, index, manifest = load_prepared()
    catalog = json.loads((WORK / "topic_catalog.json").read_text(encoding="utf-8"))
    by_raw = {q["raw_id"]: q for q in questions}
    parts = sorted((WORK / "parts").glob("part-*.jsonl"))
    if not parts:
        raise SystemExit("no data/work/parts/part-*.jsonl yet")
    atoms, decisions, errors = [], [], []
    seen = set()
    for path in parts:
        specs = load_jsonl(path)
        topics_so_far = None
        atoms_by_raw = {}
        for spec in specs:
            rid = spec.get("r")
            raw = by_raw.get(rid)
            if raw is None:
                errors.append(f"{path.name}: unknown raw_id {rid!r}")
                continue
            if rid in seen:
                errors.append(f"{path.name}: duplicate raw_id {rid}")
                continue
            seen.add(rid)
            try:
                spec = dict(spec)
                spec["_parent_atoms"] = atoms_by_raw
                new_atoms, decision, topics_so_far = expand_raw(raw, spec, catalog, topics_so_far)
            except ValueError as exc:
                errors.append(f"{path.name}: {exc}")
                continue
            atoms.extend(new_atoms)
            decisions.append(decision)
            atoms_by_raw[rid] = new_atoms
    missing = [rid for rid in by_raw if rid not in seen]
    if errors:
        for err in errors[:40]:
            print("ERROR", err)
        print(f"{len(errors)} errors; nothing written")
        return 1
    write_jsonl(WORK / "atomic_questions.jsonl", atoms)
    write_jsonl(WORK / "raw_decisions.jsonl", decisions)
    progress = {
        "input_fingerprint": manifest["input_fingerprint"],
        "step": "stage1_atomic_questions",
        "parts_expanded": [p.name for p in parts],
        "raw_covered": len(seen),
        "raw_total": len(by_raw),
        "missing_raw": missing[:20],
        "atomic_questions": len(atoms),
        "non_question": sum(d["status"] == "non_question" for d in decisions),
        "source_only": sum(d.get("followup_status") == "source_only" for d in decisions),
        "topics_used": len({a["_topic_code"] for a in atoms}),
    }
    (WORK / "progress.json").write_text(json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(progress, ensure_ascii=False, indent=2))
    if missing:
        print(f"WARNING: {len(missing)} raw_ids not yet covered (partial run)")
    return 0


def cmd_stats(args):
    atoms = load_jsonl(WORK / "atomic_questions.jsonl")
    by_topic = Counter(a["_topic_code"] for a in atoms)
    print("atoms", len(atoms), "topics", len(by_topic))
    for code, count in by_topic.most_common(40):
        print(f"{count:5d}  {code}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_view = sub.add_parser("view")
    p_view.set_defaults(func=cmd_view)
    p_expand = sub.add_parser("expand")
    p_expand.set_defaults(func=cmd_expand)
    p_stats = sub.add_parser("stats")
    p_stats.set_defaults(func=cmd_stats)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
