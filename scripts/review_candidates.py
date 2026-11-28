#!/usr/bin/env python3
"""Render candidate clusters for the model's global dedupe review.

No merging logic here. Each candidate gets a stable ID (E### exact phrasing
across topics, P### near paraphrase within a topic) that is referenced when
writing data/work/merge/*.jsonl.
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


def norm(text):
    value = text.lower().strip()
    value = FILLER.sub("", value)
    return re.sub(r"[\s，,。.;；:：!！?？、\"“”'‘’（）()\[\]【】<>《》]", "", value)


def load(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def context_label(atom):
    ctx = atom.get("context")
    if not ctx:
        return "-"
    return ctx[:36].replace("\n", " ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threshold", type=float, default=0.84)
    parser.add_argument("--out", type=Path, default=WORK / "review_candidates.md")
    args = parser.parse_args()
    atoms = load(WORK / "atomic_questions.jsonl")

    groups = defaultdict(list)
    for atom in atoms:
        groups[norm(atom["question"])].append(atom)
    exact = [members for members in groups.values() if len(members) > 1]
    exact.sort(key=lambda m: (-len(m), m[0]["_topic_code"]))

    lines = ["# 全局去重复核候选", "", f"原子题 {len(atoms)}；同形簇 {len(exact)}", "",
             "## A. 跨主题同形簇（E 编号）", ""]
    for i, members in enumerate(exact, 1):
        topics = sorted({m["_topic_code"] for m in members})
        lines.append(f"### E{i:03d} topics={','.join(topics)} n={len(members)}")
        for m in members:
            lines.append(f"- {m['atom_id']} [{m['_topic_code']}] {m['question']} | ctx={context_label(m)}")
        lines.append("")

    by_topic = defaultdict(list)
    for atom in atoms:
        by_topic[atom["_topic_code"]].append(atom)
    pairs = []
    for topic, rows in by_topic.items():
        for i in range(len(rows)):
            a = rows[i]
            na = norm(a["question"])
            for j in range(i + 1, len(rows)):
                b = rows[j]
                nb = norm(b["question"])
                if na == nb:
                    continue
                matcher = difflib.SequenceMatcher(None, na, nb)
                if matcher.real_quick_ratio() < args.threshold or matcher.quick_ratio() < args.threshold:
                    continue
                ratio = matcher.ratio()
                if ratio >= args.threshold:
                    pairs.append((ratio, a, b))
    pairs.sort(key=lambda x: (x[1]["_topic_code"], -x[0]))
    lines.append(f"## B. 同主题近似候选（P 编号，阈值 {args.threshold}，共 {len(pairs)}）")
    lines.append("")
    for i, (ratio, a, b) in enumerate(pairs, 1):
        lines.append(f"- P{i:04d} {ratio:.2f} [{a['_topic_code']}] {a['atom_id']} {a['question']}")
        lines.append(f"    vs {b['atom_id']} {b['question']}")
    (WORK / "review_candidates.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"atoms": len(atoms), "exact": len(exact), "pairs": len(pairs)}))


if __name__ == "__main__":
    main()
