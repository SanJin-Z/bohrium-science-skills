#!/usr/bin/env python3
"""Retrieve source blocks for case questions without generating an answer."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _pdf_common import case_questions, normalize_for_match

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does", "for",
    "from", "give", "how", "in", "is", "it", "of", "on", "or", "reported", "that",
    "the", "their", "this", "to", "was", "were", "what", "when", "where", "which",
    "with", "请", "问", "什么", "如何", "是否", "给出", "指出", "说明", "文中", "论文",
    "报道", "报告", "结果", "多少", "哪个", "哪些", "依据", "页码", "以及", "和", "的",
}


def _query_terms(question: str) -> list[str]:
    """Use word/number tokens plus CJK bigrams; retain symbols and numerical values."""
    terms: list[str] = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_+.-]*|\d+(?:\.\d+)?%?", question.lower()):
        cleaned = token.strip(".-")
        if len(cleaned) >= 2 and cleaned not in STOPWORDS:
            terms.append(cleaned)
    for sequence in re.findall(r"[\u3400-\u9fff]+", question):
        chars = [c for c in sequence if c not in STOPWORDS]
        if len(chars) == 1:
            terms.extend(chars)
        else:
            terms.extend("".join(chars[i:i + 2]) for i in range(len(chars) - 1))
    return list(dict.fromkeys(term for term in terms if term))


def retrieve(pages: list[dict[str, Any]], question: str, topk: int) -> list[dict[str, Any]]:
    terms = _query_terms(question)
    normalized_question = normalize_for_match(question)
    candidates: list[dict[str, Any]] = []
    for page in pages:
        page_no = page.get("page")
        blocks = page.get("blocks") or [
            {"block_id": f"p{page_no}b001", "page": page_no, "bbox": None, "text": page.get("text", "")}
        ]
        for block in blocks:
            text = block.get("text", "").strip()
            normalized = normalize_for_match(text)
            if not normalized:
                continue
            matched = [term for term in terms if normalize_for_match(term) in normalized]
            if not matched and normalized_question not in normalized:
                continue
            coverage = len(matched) / max(len(terms), 1)
            numeric_hits = sum(1 for term in matched if any(c.isdigit() for c in term))
            score = coverage + 0.15 * len(matched) + 0.5 * numeric_hits
            if normalized_question and normalized_question in normalized:
                score += 5.0
            candidates.append({
                "block_id": block.get("block_id"),
                "page": page_no,
                "bbox": block.get("bbox"),
                "quote": text,
                "matched_terms": matched,
                "term_coverage": round(coverage, 4),
                "retrieval_score": round(score, 4),
            })
    candidates.sort(key=lambda item: (-item["retrieval_score"], item["page"] or 0, item["block_id"] or ""))
    return candidates[:topk]


def main() -> int:
    parser = argparse.ArgumentParser(description="Retrieve page/block/bbox evidence for actual case questions.")
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/pages.json"))
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--question", action="append", default=[])
    parser.add_argument("--topk", type=int, default=6)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    pages_obj = json.loads(args.pages_json.read_text(encoding="utf-8"))
    questions = list(args.question)
    if args.case_json:
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))
        questions.extend(case_questions(case_data))
    questions = list(dict.fromkeys(q.strip() for q in questions if q.strip()))
    if not questions:
        print("No question supplied; use --question or --case-json.", file=sys.stderr)
        return 2

    results = []
    for question in questions:
        matches = retrieve(pages_obj.get("pages", []), question, max(1, args.topk))
        results.append({
            "question": question,
            "status": "found" if matches else "not_found",
            "matches": matches,
            "instruction": "Answer only from these or other retrieved source blocks; attach field/page/block_id/bbox/quote evidence.",
        })
    report = {"queries": results}
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
