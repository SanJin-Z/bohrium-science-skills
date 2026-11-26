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
VALID_EVIDENCE_GRADES = {"E1_explicit", "E2_inferred", "unknown"}
VALID_VERIFICATION_MODES = {"machine_verifiable", "requires_human_review"}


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

    cov = res.get("reading_coverage", {})
    if isinstance(cov, dict) and "pages_covered" in cov and "total_pages" in cov:
        pc, tp = cov.get("pages_covered", 0), cov.get("total_pages", 0)
        if isinstance(pc, int) and isinstance(tp, int):
            if pc > tp:
                errors.append(f"Invalid reading_coverage: pages_covered ({pc}) > total_pages ({tp}).")
            elif pc < tp and not res.get("uncertainty"):
                warnings.append(f"Partial reading_coverage ({pc}/{tp}) without uncertainty explanation.")

    pages_map: dict[int, str] = {}
    if pages_path.is_file():
        for p in json.loads(pages_path.read_text(encoding="utf-8")).get("pages", []):
            pages_map[int(p["page"])] = _norm(p.get("text", ""))

    checked = 0
    matched = 0
    for kp in res.get("knowledge_points", []):
        eg = kp.get("evidence_grade")
        if eg is not None and eg not in VALID_EVIDENCE_GRADES:
            errors.append(f"Invalid evidence_grade on {kp.get('kp_id')}: {eg!r}")
        vm = kp.get("verification_mode")
        if vm is not None and vm not in VALID_VERIFICATION_MODES:
            errors.append(f"Invalid verification_mode on {kp.get('kp_id')}: {vm!r}")
        pno = kp.get("page")
        quote = kp.get("evidence_quote", "")
        if pages_map and isinstance(pno, int) and pno in pages_map and quote:
            checked += 1
            if _norm(quote)[:45] in pages_map[pno]:
                matched += 1
        elif quote and pages_map:
            errors.append(f"Invalid knowledge point page anchor: {kp.get('kp_id')} -> {pno}")

    for sec in res.get("section_notes", []):
        ps, pe = sec.get("page_start"), sec.get("page_end")
        if isinstance(ps, int) and isinstance(pe, int) and ps > pe:
            warnings.append(f"Section {sec.get('sec_id')} has page_start ({ps}) > page_end ({pe}).")
        pno = ps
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
        "reading_coverage": cov if isinstance(cov, dict) else {},
        "sections": len(res.get("section_notes", [])),
        "knowledge_points": len(res.get("knowledge_points", [])),
        "anchors_checked": checked,
        "anchors_matched": matched,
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
