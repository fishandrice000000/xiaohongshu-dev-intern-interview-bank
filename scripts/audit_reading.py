#!/usr/bin/env python3
"""Independent audit of output/reading/.

The audit deliberately re-parses the generated Markdown instead of trusting the
builder's in-memory state.  It checks:

* retained / excluded / body coverage against the authoritative bank;
* per-question frequency against distinct post_id values;
* heading numbering, anchor uniqueness, child nesting;
* high-frequency section completeness, order and link targets;
* all relative Markdown links, README coverage, and empty files.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

from reading_common import (
    FREQ_THRESHOLD,
    PROJECTS_PATH,
    READING_DIR,
    ROOT,
    compute_frequency,
    input_hashes,
    iter_jsonl,
    load_data,
    split_kept,
)

BODY_RE = re.compile(
    r'^(?P<indent> *)(?:(?P<num>\d+)\.|-) '
    r'<a id="(?P<anchor>q\d+)"></a>'
    r'(?P<text>.*)（(?P<count>\d+) 次出现）$'
)
ANCHOR_RE = re.compile(r'<a id="([^"]+)"></a>')
HEADING_RE = re.compile(r"^### (.*)$")
SECTION_RE = re.compile(r"^## (.*)$")
HF_LINK_RE = re.compile(r"^- \[(.*)\]\(#(q\d+)\)$")
LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)]+)\)")


def unescape_link_text(text: str) -> str:
    return text.replace("\\[", "[").replace("\\]", "]").replace("\\\\", "\\")


def anchor_for(qid: str) -> str:
    return "q" + qid[1:].lower()


def add_error(errors: list[str], message: str) -> None:
    if len(errors) < 500:
        errors.append(message)


def parse_markdown(path: Path, rel_path: str, errors: list[str]) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    body_entries: list[dict] = []
    anchors: list[str] = []
    heading = ""
    section = ""
    current_root: str | None = None
    current_root_indent = 0
    number_expected: dict[str, int] = defaultdict(int)
    body_order = 0

    for line_no, line in enumerate(lines, 1):
        if line.startswith("### "):
            match = HEADING_RE.match(line)
            heading = match.group(1) if match else line[4:]
            current_root = None
            current_root_indent = 0
            continue
        if line.startswith("## "):
            match = SECTION_RE.match(line)
            section = match.group(1) if match else line[3:]
            current_root = None
            current_root_indent = 0
            continue

        line_anchors = ANCHOR_RE.findall(line)
        if line_anchors:
            if len(line_anchors) != 1:
                add_error(
                    errors,
                    f"{rel_path}:{line_no}: expected one anchor, found {len(line_anchors)}",
                )
            anchors.extend(line_anchors)
            match = BODY_RE.match(line)
            if not match:
                add_error(errors, f"{rel_path}:{line_no}: malformed question line: {line[:160]}")
                continue
            if section != "题目":
                add_error(
                    errors,
                    f"{rel_path}:{line_no}: question anchor outside '## 题目' (section={section!r})",
                )
            indent = match.group("indent")
            number = match.group("num")
            if indent == "":
                if number is None:
                    add_error(errors, f"{rel_path}:{line_no}: top-level question has no number")
                    continue
                number_expected[heading] += 1
                if int(number) != number_expected[heading]:
                    add_error(
                        errors,
                        f"{rel_path}:{line_no}: heading {heading!r} number {number}, "
                        f"expected {number_expected[heading]}",
                    )
                current_root = match.group("anchor")
                current_root_indent = max(4, len(str(int(number))) + 2)
            else:
                if indent != " " * current_root_indent:
                    add_error(
                        errors,
                        f"{rel_path}:{line_no}: child indent is {indent!r}, "
                        f"expected {current_root_indent} spaces",
                    )
                if number is not None:
                    add_error(errors, f"{rel_path}:{line_no}: child question has a number")
                if current_root is None:
                    add_error(errors, f"{rel_path}:{line_no}: child before any parent")
            body_order += 1
            body_entries.append(
                {
                    "file": rel_path,
                    "line": line_no,
                    "heading": heading,
                    "section": section,
                    "indent": indent,
                    "number": number,
                    "anchor": match.group("anchor"),
                    "text": match.group("text"),
                    "count": int(match.group("count")),
                    "parent": current_root if indent else None,
                    "body_order": body_order,
                }
            )

    return {
        "path": rel_path,
        "lines": lines,
        "body": body_entries,
        "anchors": anchors,
        "headings": list(dict.fromkeys(entry["heading"] for entry in body_entries)),
    }


def find_high_section(lines: list[str], rel_path: str, errors: list[str]) -> tuple[int, int] | None:
    starts = [i for i, line in enumerate(lines) if line.strip() == "## 高频速览"]
    if not starts:
        return None
    if len(starts) > 1:
        add_error(errors, f"{rel_path}: duplicate '## 高频速览' section")
    start = starts[0]
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("## "):
            end = i
            break
    return start, end


def audit() -> dict:
    errors: list[str] = []
    data = load_data()
    bank_questions = data["questions"]
    kept_bank, excluded_bank = split_kept(bank_questions)
    expected_freq_meta = compute_frequency(kept_bank, data["mapping_by_atom"])
    expected_by_id = {q["question_id"]: q for q in kept_bank}
    expected_ids = set(expected_by_id)
    expected_freq = {qid: meta["frequency"] for qid, meta in expected_freq_meta.items()}
    excluded_ids = {q["question_id"] for q in excluded_bank}
    expected_high = {qid for qid, value in expected_freq.items() if value >= FREQ_THRESHOLD}
    anchor_to_qid = {anchor_for(qid): qid for qid in expected_ids}
    qid_to_anchor = {qid: anchor_for(qid) for qid in expected_ids}

    if len(bank_questions) != 8740:
        add_error(errors, f"standard question total is {len(bank_questions)}, expected 8740")
    if len(excluded_bank) != 550:
        add_error(errors, f"excluded question total is {len(excluded_bank)}, expected 550")
    if len(kept_bank) != 8190:
        add_error(errors, f"retained question total is {len(kept_bank)}, expected 8190")
    if len(expected_high) != 84:
        add_error(errors, f"expected high-frequency total is {len(expected_high)}, expected 84")

    # ------------------------------------------------------------------
    # Internal index
    # ------------------------------------------------------------------
    index_path = READING_DIR / "_meta" / "question_index.jsonl"
    file_index_path = READING_DIR / "_meta" / "file_index.json"
    index_rows: list[dict] = []
    if not index_path.exists():
        add_error(errors, "missing _meta/question_index.jsonl")
    else:
        index_rows = list(iter_jsonl(index_path))
    index_by_id: dict[str, dict] = {}
    for row in index_rows:
        qid = row.get("question_id")
        if qid in index_by_id:
            add_error(errors, f"duplicate index row for {qid}")
        else:
            index_by_id[qid] = row
        if qid not in expected_ids:
            add_error(errors, f"index contains unexpected/ excluded question {qid}")
        if qid in expected_freq and row.get("frequency") != expected_freq[qid]:
            add_error(
                errors,
                f"{qid}: index frequency {row.get('frequency')} != {expected_freq[qid]}",
            )
        if qid in expected_by_id and row.get("question") != expected_by_id[qid]["question"]:
            add_error(errors, f"{qid}: index question text differs from bank")
        if qid in expected_ids and row.get("anchor") != anchor_for(qid):
            add_error(errors, f"{qid}: index anchor {row.get('anchor')!r} is not stable")

    cluster_sequences: dict[tuple[str, str], list[str | None]] = defaultdict(list)
    for row in sorted(
        index_rows, key=lambda item: (item.get("file", ""), item.get("heading", ""), item.get("body_order", 0))
    ):
        cluster_sequences[(row.get("file", ""), row.get("heading", ""))].append(row.get("cluster"))
    cluster_order_errors = 0
    for (rel_path, heading), clusters in cluster_sequences.items():
        seen: set[str] = set()
        previous: object = object()
        for cluster in clusters:
            if cluster == previous:
                continue
            if cluster in seen:
                add_error(
                    errors,
                    f"{rel_path}:{heading}: cluster {cluster!r} is not contiguous",
                )
                cluster_order_errors += 1
                break
            if cluster is not None:
                seen.add(cluster)
            previous = cluster

    missing_index = expected_ids - set(index_by_id)
    extra_index = set(index_by_id) - expected_ids
    for qid in sorted(missing_index)[:30]:
        add_error(errors, f"missing index row for {qid}")
    for qid in sorted(extra_index)[:30]:
        add_error(errors, f"unexpected index row for {qid}")

    file_index: dict = {}
    if not file_index_path.exists():
        add_error(errors, "missing _meta/file_index.json")
    else:
        file_index = json.loads(file_index_path.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # Topic directories and generated files
    # ------------------------------------------------------------------
    topic_dirs = sorted(
        path.name
        for path in READING_DIR.iterdir()
        if path.is_dir() and path.name != "_meta"
    )
    expected_topics = sorted({q["topic_path"][0] for q in kept_bank})
    if topic_dirs != expected_topics:
        add_error(errors, f"topic directories {topic_dirs} != expected {expected_topics}")
    if set(topic_dirs) & {"LLM", "Python", "C++", "Go", "其他", "软技能", "Rust"}:
        add_error(errors, "an excluded primary-topic directory exists in the reading edition")

    md_files = sorted(
        path.relative_to(READING_DIR).as_posix()
        for path in READING_DIR.rglob("*.md")
        if path.name != "README.md" and "_meta" not in path.parts
    )
    if not md_files:
        add_error(errors, "no knowledge Markdown files found")
    expected_files = {item["path"] for item in file_index.get("files", [])}
    if set(md_files) != expected_files:
        add_error(
            errors,
            f"generated Markdown files != file index: "
            f"missing={sorted(expected_files - set(md_files))[:10]}, "
            f"extra={sorted(set(md_files) - expected_files)[:10]}",
        )
    if len(md_files) != len(set(md_files)):
        add_error(errors, "duplicate generated Markdown file paths")
    for path in md_files:
        if (READING_DIR / path).stat().st_size == 0:
            add_error(errors, f"empty Markdown file: {path}")

    # ------------------------------------------------------------------
    # Parse every file
    # ------------------------------------------------------------------
    parsed: dict[str, dict] = {}
    body_by_id: dict[str, dict] = {}
    for rel_path in md_files:
        parsed[rel_path] = parse_markdown(READING_DIR / rel_path, rel_path, errors)
        for entry in parsed[rel_path]["body"]:
            anchor = entry["anchor"]
            if anchor in body_by_id:
                add_error(errors, f"duplicate body anchor {anchor} in {rel_path}")
            body_by_id[anchor] = entry
            qid = anchor_to_qid.get(anchor)
            if qid is None:
                add_error(errors, f"{rel_path}:{entry['line']}: anchor {anchor} has no bank question")
                continue
            entry["question_id"] = qid
            if qid in excluded_ids:
                add_error(errors, f"{rel_path}:{entry['line']}: excluded question {qid} leaked")
            if entry["text"] != expected_by_id[qid]["question"]:
                add_error(errors, f"{qid}: body text differs from bank")
            if entry["count"] != expected_freq[qid]:
                add_error(
                    errors,
                    f"{qid}: body count {entry['count']} != expected {expected_freq[qid]}",
                )
            index_row = index_by_id.get(qid)
            if index_row:
                if index_row.get("file") != rel_path:
                    add_error(errors, f"{qid}: index file {index_row.get('file')} != {rel_path}")
                if index_row.get("heading") != entry["heading"]:
                    add_error(
                        errors,
                        f"{qid}: index heading {index_row.get('heading')!r} != "
                        f"body heading {entry['heading']!r}",
                    )
                if index_row.get("body_order") != entry["body_order"]:
                    add_error(
                        errors,
                        f"{qid}: index body_order {index_row.get('body_order')} != "
                        f"{entry['body_order']}",
                    )
                expected_parent = entry["parent"]
                index_parent = index_row.get("parent_question_id")
                expected_parent_qid = anchor_to_qid.get(expected_parent) if expected_parent else None
                if index_parent != expected_parent_qid:
                    add_error(
                        errors,
                        f"{qid}: index parent {index_parent!r} != rendered parent "
                        f"{expected_parent_qid!r}",
                    )
                if index_parent and index_parent not in expected_ids:
                    add_error(errors, f"{qid}: parent {index_parent} is not a retained question")
                if index_parent == qid:
                    add_error(errors, f"{qid}: question is its own parent")
                if index_parent:
                    parent_entry = body_by_id.get(anchor_for(index_parent))
                    if not parent_entry:
                        add_error(errors, f"{qid}: parent anchor {index_parent} not found")
                    else:
                        if parent_entry["file"] != rel_path:
                            add_error(errors, f"{qid}: parent is in another file")
                        if parent_entry["heading"] != entry["heading"]:
                            add_error(errors, f"{qid}: parent is in another heading")
                        if parent_entry["parent"] is not None:
                            add_error(errors, f"{qid}: parent is itself a child")
                        if parent_entry["body_order"] >= entry["body_order"]:
                            add_error(errors, f"{qid}: parent appears after child")

    body_ids = {
        entry["question_id"]
        for file_data in parsed.values()
        for entry in file_data["body"]
        if "question_id" in entry
    }
    missing_body = expected_ids - body_ids
    extra_body = body_ids - expected_ids
    duplicate_body = [
        qid for qid, count in Counter(
            entry["question_id"]
            for file_data in parsed.values()
            for entry in file_data["body"]
            if "question_id" in entry
        ).items()
        if count != 1
    ]
    for qid in sorted(missing_body)[:30]:
        add_error(errors, f"missing body question {qid}")
    for qid in sorted(extra_body)[:30]:
        add_error(errors, f"unexpected body question {qid}")
    for qid in sorted(duplicate_body)[:30]:
        add_error(errors, f"duplicate body question {qid}")

    # The index and the body must cover exactly the same set.
    if set(index_by_id) != body_ids:
        add_error(errors, "index question set != body question set")

    # ------------------------------------------------------------------
    # High-frequency sections
    # ------------------------------------------------------------------
    high_link_count = 0
    high_link_targets: set[str] = set()
    for rel_path, file_data in parsed.items():
        lines = file_data["lines"]
        body = file_data["body"]
        body_high = [
            entry
            for entry in body
            if "question_id" in entry
            and expected_freq.get(entry["question_id"], 0) >= FREQ_THRESHOLD
        ]
        section = find_high_section(lines, rel_path, errors)
        if not body_high:
            if section is not None:
                add_error(errors, f"{rel_path}: high-frequency section exists but no >=3 question")
            continue
        if section is None:
            add_error(errors, f"{rel_path}: missing high-frequency section")
            continue
        start, end = section
        links: list[dict] = []
        for line in lines[start + 1 : end]:
            stripped = line.strip()
            if not stripped or stripped.startswith(">"):
                continue
            match = HF_LINK_RE.match(line)
            if not match:
                add_error(errors, f"{rel_path}: malformed high-frequency line: {line[:160]}")
                continue
            raw_text = match.group(1)
            anchor = match.group(2)
            count_match = re.search(r"（(\d+) 次出现）$", raw_text)
            if not count_match:
                add_error(errors, f"{rel_path}: high-frequency link has no count: {line[:160]}")
                continue
            text = unescape_link_text(raw_text[: count_match.start()])
            links.append(
                {
                    "anchor": anchor,
                    "text": text,
                    "count": int(count_match.group(1)),
                }
            )
        if len(links) != len({link["anchor"] for link in links}):
            add_error(errors, f"{rel_path}: duplicate high-frequency link targets")
        target_entries = []
        for link in links:
            target = next(
                (entry for entry in body if entry["anchor"] == link["anchor"]),
                None,
            )
            if target is None:
                add_error(errors, f"{rel_path}: high-frequency link {link['anchor']} not in body")
                continue
            qid = target.get("question_id")
            if not qid:
                continue
            if link["count"] != expected_freq[qid]:
                add_error(errors, f"{rel_path}: high-frequency count for {qid} is wrong")
            if link["text"] != expected_by_id[qid]["question"]:
                add_error(errors, f"{rel_path}: high-frequency text for {qid} differs from bank")
            if expected_freq[qid] < FREQ_THRESHOLD:
                add_error(errors, f"{rel_path}: high-frequency link for low-frequency {qid}")
            target_entries.append(target)
            high_link_targets.add(qid)
            high_link_count += 1

        expected_targets = {entry["question_id"] for entry in body_high}
        actual_targets = {entry["question_id"] for entry in target_entries}
        if actual_targets != expected_targets:
            add_error(
                errors,
                f"{rel_path}: high-frequency targets mismatch; "
                f"missing={sorted(expected_targets - actual_targets)[:10]}, "
                f"extra={sorted(actual_targets - expected_targets)[:10]}",
            )
        for previous, current in zip(links, links[1:]):
            if current["count"] > previous["count"]:
                add_error(errors, f"{rel_path}: high-frequency links are not count-descending")
                break
        # Equal-count links follow body/learning order.
        for previous, current in zip(target_entries, target_entries[1:]):
            if previous["count"] == current["count"]:
                if previous["body_order"] > current["body_order"]:
                    add_error(errors, f"{rel_path}: equal-frequency links are not in body order")
                    break

    if high_link_targets != expected_high:
        add_error(
            errors,
            "global high-frequency set mismatch: "
            f"missing={sorted(expected_high - high_link_targets)[:20]}, "
            f"extra={sorted(high_link_targets - expected_high)[:20]}",
        )
    if high_link_count != len(expected_high):
        add_error(
            errors,
            f"high-frequency link count {high_link_count} != expected {len(expected_high)}",
        )

    # ------------------------------------------------------------------
    # Links: all generated Markdown plus README
    # ------------------------------------------------------------------
    invalid_links: list[str] = []
    all_anchor_ids = {entry["anchor"] for file_data in parsed.values() for entry in file_data["body"]}

    readme_path = READING_DIR / "README.md"
    readme_links: list[str] = []
    if not readme_path.exists():
        add_error(errors, "missing README.md")
    else:
        readme_text = readme_path.read_text(encoding="utf-8")
        for _, target in LINK_RE.findall(readme_text):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            path_part = unquote(target.split("#", 1)[0])
            if not path_part:
                continue
            readme_links.append(path_part)
        readme_md_links = [link for link in readme_links if link.endswith(".md")]
        readme_counts = Counter(readme_md_links)
        expected_link_set = set(md_files)
        actual_link_set = set(readme_md_links)
        if actual_link_set != expected_link_set:
            add_error(
                errors,
                "README does not link exactly the generated knowledge files: "
                f"missing={sorted(expected_link_set - actual_link_set)[:20]}, "
                f"extra={sorted(actual_link_set - expected_link_set)[:20]}",
            )
        for path, count in readme_counts.items():
            if count != 1:
                add_error(errors, f"README links {path} {count} times")

    for rel_path in ["README.md", *md_files]:
        path = READING_DIR / rel_path
        text = path.read_text(encoding="utf-8")
        for _, target in LINK_RE.findall(text):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if "#" in target:
                target_path, fragment = target.split("#", 1)
            else:
                target_path, fragment = target, ""
            target_path = unquote(target_path)
            if not target_path:
                resolved = path
            else:
                resolved = (path.parent / target_path).resolve()
            try:
                resolved.relative_to(READING_DIR.resolve())
            except ValueError:
                invalid_links.append(f"{rel_path} -> {target} (outside reading dir)")
                continue
            if not resolved.exists() or not resolved.is_file():
                invalid_links.append(f"{rel_path} -> {target} (missing file)")
                continue
            if fragment:
                if resolved.suffix == ".md":
                    fragment_text = resolved.read_text(encoding="utf-8")
                    fragment_anchors = set(ANCHOR_RE.findall(fragment_text))
                    if fragment not in fragment_anchors:
                        # Only body anchors are guaranteed; headings rely on
                        # preview-generated slugs, so flag only q-anchors.
                        if fragment.startswith("q"):
                            invalid_links.append(
                                f"{rel_path} -> {target} (missing anchor {fragment})"
                            )

    for item in invalid_links[:50]:
        add_error(errors, f"invalid link: {item}")

    # ------------------------------------------------------------------
    # Counts and audit document
    # ------------------------------------------------------------------
    actual_topic_counts: dict[str, int] = defaultdict(int)
    for file_data in parsed.values():
        for entry in file_data["body"]:
            qid = entry.get("question_id")
            if qid in expected_by_id:
                actual_topic_counts[expected_by_id[qid]["topic_path"][0]] += 1
    expected_topic_counts = Counter(q["topic_path"][0] for q in kept_bank)
    if dict(actual_topic_counts) != dict(expected_topic_counts):
        add_error(
            errors,
            f"per-topic body counts differ: actual={dict(actual_topic_counts)}, "
            f"expected={dict(expected_topic_counts)}",
        )

    if file_index:
        if file_index.get("total_questions") != len(kept_bank):
            add_error(errors, "file index total_questions is wrong")
        if file_index.get("total_high_frequency") != len(expected_high):
            add_error(errors, "file index total_high_frequency is wrong")
        if file_index.get("topic_counts") != dict(expected_topic_counts):
            add_error(errors, "file index topic_counts is wrong")
        for item in file_index.get("files", []):
            file_path = item.get("path")
            if file_path not in parsed:
                add_error(errors, f"file index references missing file {file_path}")
                continue
            if item.get("questions") != len(parsed[file_path]["body"]):
                add_error(errors, f"{file_path}: file index question count is wrong")
            actual_high = sum(
                1
                for entry in parsed[file_path]["body"]
                if expected_freq.get(entry.get("question_id"), 0) >= FREQ_THRESHOLD
            )
            if item.get("high_frequency") != actual_high:
                add_error(errors, f"{file_path}: file index high-frequency count is wrong")

    counts = {
        "standard_questions_total": len(bank_questions),
        "excluded_standard_questions": len(excluded_bank),
        "retained_standard_questions": len(kept_bank),
        "body_questions": len(body_ids),
        "missing_ids": len(missing_body),
        "duplicate_ids": len(duplicate_body),
        "high_frequency_questions": high_link_count,
        "invalid_navigation_links": len(invalid_links),
        "frequency_errors": sum(1 for item in errors if "count" in item and "expected" in item),
        "excluded_topic_leaks": sum(1 for item in errors if "leaked" in item),
        "anchor_errors": sum(1 for item in errors if "anchor" in item),
        "high_frequency_errors": sum(
            1 for item in errors if "high-frequency" in item or "high_frequency" in item
        ),
        "markdown_files": len(md_files),
        "topic_directories": len(topic_dirs),
        "empty_files": sum(1 for item in errors if "empty Markdown file" in item),
        "cluster_order_errors": cluster_order_errors,
    }
    audit_doc = {
        "status": "pass" if not errors else "fail",
        "reading_root": str(READING_DIR.relative_to(ROOT)),
        "bank_input_fingerprint": data["bank"].get("input_fingerprint"),
        "inputs": input_hashes(),
        "counts": counts,
        "topics": dict(expected_topic_counts),
        "excluded_topics": dict(Counter(q["topic_path"][0] for q in excluded_bank)),
        "files": [
            {
                "path": rel_path,
                "questions": len(parsed[rel_path]["body"]),
                "high_frequency": sum(
                    1
                    for entry in parsed[rel_path]["body"]
                    if expected_freq.get(entry.get("question_id"), 0) >= FREQ_THRESHOLD
                ),
            }
            for rel_path in md_files
        ],
        "errors": errors,
        "checks": {
            "retained_set_exact": not missing_body and not extra_body and not duplicate_body,
            "frequency_exact": all(
                entry["count"] == expected_freq[entry["question_id"]]
                for file_data in parsed.values()
                for entry in file_data["body"]
                if entry.get("question_id") in expected_freq
            ),
            "high_frequency_complete": high_link_targets == expected_high,
            "high_frequency_links_valid": not any(
                "high-frequency" in error for error in errors
            ),
            "navigation_links_valid": not invalid_links,
            "readme_covers_all_files": not any("README does not link" in error for error in errors),
            "no_excluded_topic_leaks": not any("leaked" in error for error in errors),
            "anchors_unique": not any("duplicate body anchor" in error for error in errors),
            "topic_clusters_contiguous": cluster_order_errors == 0,
        },
    }
    return audit_doc


def main() -> int:
    audit_doc = audit()
    output_path = READING_DIR / "_meta" / "audit.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(audit_doc, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    counts = audit_doc["counts"]
    print(json.dumps({"status": audit_doc["status"], **counts}, ensure_ascii=False, indent=2))
    if audit_doc["errors"]:
        print("first errors:")
        for error in audit_doc["errors"][:20]:
            print(" -", error)
        return 1
    print(f"audit: {output_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
