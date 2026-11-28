#!/usr/bin/env python3
"""Group exact/near candidates into review clusters (no merging decisions)."""
import json, re, difflib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/work"
FILLER = re.compile(r"^\s*(?:请|那你|你|能|可以|简单|具体|详细)?\s*(?:讲讲|说一下|说说|介绍一下|讲一下|聊聊|谈谈|描述一下|解释一下)\s*")

def norm(t):
    v = t.lower().strip()
    v = FILLER.sub("", v)
    return re.sub(r"[\s，,。.;；:：!！?？、\"“”'‘’（）()\[\]【】<>《》]", "", v)

atoms = [json.loads(l) for l in open(WORK/"atomic_questions.jsonl")]
by_id = {a["atom_id"]: a for a in atoms}
parent = {}
def find(x):
    parent.setdefault(x, x)
    while parent[x] != x:
        parent[x] = parent[parent[x]]; x = parent[x]
    return x
def union(a,b):
    ra, rb = find(a), find(b)
    if ra != rb: parent[rb] = ra

exact = defaultdict(list)
for a in atoms:
    exact[norm(a["question"])].append(a["atom_id"])
exact_groups = [v for v in exact.values() if len(v) > 1]
for g in exact_groups:
    for x in g[1:]: union(g[0], x)

by_topic = defaultdict(list)
for a in atoms: by_topic[a["_topic_code"]].append(a)
pairs = []
for topic, rows in by_topic.items():
    for i in range(len(rows)):
        a = rows[i]; na = norm(a["question"])
        for j in range(i+1, len(rows)):
            b = rows[j]; nb = norm(b["question"])
            if na == nb: continue
            m = difflib.SequenceMatcher(None, na, nb)
            if m.real_quick_ratio() < 0.84 or m.quick_ratio() < 0.84: continue
            r = m.ratio()
            if r >= 0.84:
                pairs.append((r, a["atom_id"], b["atom_id"]))
                union(a["atom_id"], b["atom_id"])

clusters = defaultdict(list)
for a in atoms: clusters[find(a["atom_id"])].append(a["atom_id"])
clusters = [sorted(v) for v in clusters.values() if len(v) > 1]
clusters.sort(key=lambda c: (-len(c), min(c)))
exact_sets = {frozenset(g) for g in exact_groups}

lines = ["# 去重复核簇（E/P 合并视图）", "", f"原子题 {len(atoms)}；簇 {len(clusters)}；其中完全同形簇 {len(exact_groups)}", ""]
for i, c in enumerate(clusters, 1):
    topics = sorted({by_id[x]["_topic_code"] for x in c})
    exact_flag = "EXACT" if frozenset(c) in exact_sets else "near"
    lines.append(f"## C{i:04d} [{exact_flag}] n={len(c)} topics={','.join(topics)}")
    for x in c:
        a = by_id[x]
        ctx = (a.get("context") or "-").replace("\n"," ")[:50]
        lines.append(f"- {x} [{a['_topic_code']}] {a['question']} | ctx={ctx}")
    lines.append("")
(WORK/"clusters.md").write_text("\n".join(lines)+"\n")
print(json.dumps({"atoms":len(atoms),"clusters":len(clusters),"exact":len(exact_groups)}))
