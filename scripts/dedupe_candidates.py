#!/usr/bin/env python3
"""Generate duplicate *candidates* for the model to review. Never merges by itself.

Outputs data/work/candidates.md with:
  1. exact-normalized groups within a topic;
  2. near-text pairs within a topic (difflib ratio >= --threshold).

Similarity is only a reading aid; equivalence decisions must be recorded in
data/work/merge/*.jsonl after checking scope and constraints.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/work"

FILLER = re.compile(r"^\s*(?:请|那你|你|能|可以|简单|具体|详细)?\s*(?:讲讲|说一下|说说|介绍一下|讲一下|聊聊|谈谈|描述一下|解释一下)\s*")


def normalize(text):
    value = text.lower()
    value = FILLER.sub("", value.strip())
    value = re.sub(r"[\s，,。.;；:：!！?？、\"“”'‘’（）()\[\]【】<>《》]", "", value)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atoms", type=Path, default=WORK / "atomic_questions.jsonl")
    parser.add_argument("--threshold", type=float, default=0.86)
    parser.add_argument("--limit-pairs", type=int, default=400)
    parser.add_argument("--out", type=Path, default=WORK / "candidates.md")
    args = parser.parse_args()
    atoms = [json.loads(line) for line in args.atoms.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_topic = defaultdict(list)
    for atom in atoms:
        by_topic[atom["_topic_code"]].append(atom)

    exact_total = 0
    lines = ["# 语义去重候选（仅供模型复核，不代表等价）", "", f"原子题：{len(atoms)}", ""]
    for topic in sorted(by_topic):
        rows = by_topic[topic]
        groups = defaultdict(list)
        for atom in rows:
            groups[normalize(atom["question"])].append(atom)
        dup = {k: v for k, v in groups.items() if len(v) > 1}
        if not dup:
            continue
        exact_total += len(dup)
        lines.append(f"## {topic}（{len(dup)} 组完全同形）")
        for key, members in sorted(dup.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"- `{key}`")
            for atom in members:
                lines.append(f"  - {atom['atom_id']} {atom['question']}")
        lines.append("")

    pairs = []
    for topic, rows in by_topic.items():
        for i in range(len(rows)):
            a = rows[i]
            na = normalize(a["question"])
            for j in range(i + 1, len(rows)):
                b = rows[j]
                nb = normalize(b["question"])
                if na == nb:
                    continue
                matcher = difflib.SequenceMatcher(None, na, nb)
                if matcher.real_quick_ratio() < args.threshold or matcher.quick_ratio() < args.threshold:
                    continue
                ratio = matcher.ratio()
                if ratio >= args.threshold:
                    pairs.append((ratio, a, b))
    pairs.sort(key=lambda x: -x[0])
    lines.append(f"# 近文候选（阈值 {args.threshold}，仅相似，不等于等价；最多 {args.limit_pairs} 对）")
    lines.append("")
    for ratio, a, b in pairs[: args.limit_pairs]:
        lines.append(f"- {ratio:.3f} `{a['_topic_code']}` {a['atom_id']}「{a['question']}」 ≈ {b['atom_id']}「{b['question']}」")
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"atoms": len(atoms), "exact_groups": exact_total, "near_pairs": len(pairs), "out": str(args.out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
