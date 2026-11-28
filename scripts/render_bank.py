#!/usr/bin/env python3
"""Render the unified question bank to a readable Markdown document.

Sources are rendered inline as a compact appendix per question: raw_id, the
original phrasing and the post URL, so every standard question stays traceable
without repeating full metadata in the body.
"""

from __future__ import annotations

import argparse
import json
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/work"
PREPARED = ROOT / "data/prepared"
OUTPUT = ROOT / "output"


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=OUTPUT / "question_bank.json")
    parser.add_argument("--out", type=Path, default=OUTPUT / "question_bank.md")
    parser.add_argument("--split", action="store_true", help="also split into output/topics/*.md")
    args = parser.parse_args()

    bank = json.loads(args.bank.read_text(encoding="utf-8"))
    atoms = {a["atom_id"]: a for a in load_jsonl(WORK / "atomic_questions.jsonl")}
    raws = {q["raw_id"]: q for q in load_jsonl(PREPARED / "questions.jsonl")}
    sources = {s["source_id"]: s for s in load_jsonl(PREPARED / "sources.jsonl")}

    groups = OrderedDict()
    for q in bank["questions"]:
        top = q["topic_path"][0]
        groups.setdefault(top, []).append(q)

    lines = [
        "# 小红书开发实习面经统一题库",
        "",
        f"- 输入指纹：`{bank['input_fingerprint']}`",
        f"- 标准题：{len(bank['questions'])} 道；原子题：{len(atoms)} 道",
        "- 每题来源见「来源」小节：`raw_id`、原始问法与原帖链接；方向按内容标注，原始采集方向另见来源映射。",
        "",
        "## 主题目录",
        "",
    ]
    for top, questions in groups.items():
        lines.append(f"- **{top}**（{len(questions)} 题）")
        by_path = OrderedDict()
        for q in questions:
            by_path.setdefault(" / ".join(q["topic_path"]), []).append(q)
        for path, items in by_path.items():
            ids = "、".join(q["question_id"] for q in items)
            lines.append(f"  - {path}：{ids}")
    lines.append("")

    def render_question(q):
        out = [f"### {q['question_id']} {q['question']}", ""]
        out.append(f"- 主题：{' / '.join(q['topic_path'])}；方向：{'、'.join(q['directions'])}")
        if q.get("context"):
            out.append(f"- 语境：{q['context']}")
        if q.get("related_question_ids"):
            out.append(f"- 相关题：{'、'.join(q['related_question_ids'])}")
        out.append(f"- 合并说明：{q['merge_rationale']}")
        out.append("")
        out.append("来源：")
        seen = set()
        for aid in q["member_atom_ids"]:
            atom = atoms.get(aid, {})
            rid = atom.get("raw_id")
            raw = raws.get(rid)
            if not raw or rid in seen:
                continue
            seen.add(rid)
            src = sources.get(raw["source_id"], {})
            meta = src.get("metadata", {})
            url = meta.get("post_url") or ""
            title = meta.get("title") or ""
            company = meta.get("company") or ""
            label = " ".join(x for x in (company, title) if x)
            out.append(f"- `{rid}`「{raw['raw']['text']}」 {label} {url}".rstrip())
            if atom.get("followup_of_atom_ids"):
                out.append(f"  - 追问自：{'、'.join(atom['followup_of_atom_ids'])}")
        out.append("")
        return out

    if args.split:
        topics_dir = OUTPUT / "topics"
        topics_dir.mkdir(parents=True, exist_ok=True)
        for index, (top, questions) in enumerate(groups.items(), 1):
            name = f"{index:02d}-{top}.md"
            content = [f"# {top}", "", f"返回：[题库总目录](../question_bank.md)", ""]
            for q in questions:
                content.extend(render_question(q))
            (topics_dir / name).write_text("\n".join(content) + "\n", encoding="utf-8")

    for top, questions in groups.items():
        lines.extend(["", f"## {top}", ""])
        for q in questions:
            lines.extend(render_question(q))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"questions": len(bank["questions"]), "topics": len(groups), "out": str(args.out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
