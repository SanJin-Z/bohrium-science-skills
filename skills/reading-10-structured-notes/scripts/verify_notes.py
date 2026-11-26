#!/usr/bin/env python3
"""Verify structured paper notes, paper card completeness, and verbatim page anchors."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_CARD_KEYS = (
    "research_question",
    "data_and_materials",
    "method_and_conditions",
    "main_findings",
    "limitations",
    "reusability_notes",
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("-\n", "")).strip().lower()


def verify_notes(case_path: Path, pages_path: Path, result_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    res = json.loads(result_path.read_text(encoding="utf-8"))
    if case_path.is_file():
        cd = json.loads(case_path.read_text(encoding="utf-8"))
        if cd.get("case_id") and res.get("case_id") != cd["case_id"]:
            errors.append("case_id mismatch.")
        if isinstance(cd.get("output_contract"), dict):
            miss = [k for k in cd["output_contract"] if k not in res]
            if miss:
                errors.append(f"Missing output_contract keys: {miss}")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    card = res.get("paper_card", {})
    missing_card = [k for k in REQUIRED_CARD_KEYS if not isinstance(card, dict) or not str(card.get(k, "")).strip()]
    if missing_card:
        errors.append(f"Incomplete paper_card slots: {missing_card}")

    pages_map: dict[int, str] = {}
    if pages_path.is_file():
        for p in json.loads(pages_path.read_text(encoding="utf-8")).get("pages", []):
            pages_map[int(p["page"])] = _norm(p.get("text", ""))

    checked = 0
    matched = 0
    for kp in res.get("knowledge_points", []):
        pno = kp.get("page")
        quote = kp.get("evidence_quote", "")
        if pages_map and isinstance(pno, int) and pno in pages_map and quote:
            checked += 1
            if _norm(quote)[:45] in pages_map[pno]:
                matched += 1
        elif quote and pages_map:
            errors.append(f"Invalid knowledge point page anchor: {kp.get('kp_id')} -> {pno}")

    for sec in res.get("section_notes", []):
        pno = sec.get("page_start")
        quote = sec.get("evidence_quote", "")
        if pages_map and isinstance(pno, int) and pno in pages_map and quote:
            checked += 1
            if _norm(quote)[:45] in pages_map[pno]:
                matched += 1

    hit_rate = round(matched / checked, 4) if checked else 1.0
    if checked > 0 and hit_rate < 0.85:
        errors.append(f"Anchor hit rate {hit_rate} below 0.85 ({matched}/{checked}).")

    seen_claims: set[str] = set()
    dup_kps = 0
    for kp in res.get("knowledge_points", []):
        c = _norm(kp.get("concept_or_claim", ""))[:80]
        if c in seen_claims:
            dup_kps += 1
        seen_claims.add(c)
    if dup_kps:
        warnings.append(f"{dup_kps} duplicate knowledge point(s) detected.")

    return {
        "ok": len(errors) == 0,
        "sections": len(res.get("section_notes", [])),
        "knowledge_points": len(res.get("knowledge_points", [])),
        "anchors_checked": checked,
        "anchor_hit_rate": hit_rate,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify structured paper notes.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/pages.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    args = parser.parse_args()

    rep = verify_notes(args.case_json, args.pages_json, args.result)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
