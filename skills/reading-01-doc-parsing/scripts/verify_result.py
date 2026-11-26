#!/usr/bin/env python3
"""Independent verifier for Reading 01 result.json against case.json and pages.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _pdf_common import normalize_for_match

REQUIRED_AUDIT_KEYS = ("case_id", "status", "sources", "uncertainty", "change_records")


def _anchor_matches_page(snippet: str, page_text: str) -> bool:
    """Check if a snippet (or meaningful prefix) is grounded in the target page text."""
    norm_snippet = normalize_for_match(snippet)
    if len(norm_snippet) < 6:
        return True
    norm_page = normalize_for_match(page_text)
    probe = norm_snippet[:60]
    if probe in norm_page:
        return True
    # Check 32-char sliding slice in case heading/preview has trailing joins
    if len(norm_snippet) >= 32 and norm_snippet[:32] in norm_page:
        return True
    return False


def verify_result(case_path: Path, pages_path: Path, result_path: Path) -> dict[str, Any]:
    """Run structural and anchor-grounding checks on result.json."""
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result file: {result_path}"], "warnings": []}

    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Invalid JSON in {result_path}: {exc}"], "warnings": []}

    case_data: dict[str, Any] = {}
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8"))
        expected_id = case_data.get("case_id")
        if expected_id and result.get("case_id") != expected_id:
            errors.append(f"case_id mismatch: got {result.get('case_id')!r}, expected {expected_id!r}")
        contract = case_data.get("output_contract")
        if isinstance(contract, dict):
            missing_contract = [k for k in contract if k not in result]
            if missing_contract:
                errors.append(f"Missing output_contract keys: {missing_contract}")

    for k in REQUIRED_AUDIT_KEYS:
        if k not in result:
            errors.append(f"Missing required audit key: {k}")

    if result.get("status") not in ("completed", "partial", "failed"):
        errors.append(f"Invalid status value: {result.get('status')!r}")

    if not isinstance(result.get("sources"), list) or not result.get("sources"):
        warnings.append("sources list is empty.")

    pages_by_no: dict[int, str] = {}
    if pages_path.is_file():
        pages_obj = json.loads(pages_path.read_text(encoding="utf-8"))
        for p in pages_obj.get("pages", []):
            pages_by_no[int(p["page"])] = p.get("text", "")

    total_anchors = 0
    matched_anchors = 0
    mismatches: list[dict[str, Any]] = []

    if pages_by_no:
        max_page = max(pages_by_no)
        for sec in result.get("sections", []):
            p_start = sec.get("page_start")
            if not isinstance(p_start, int) or not (1 <= p_start <= max_page):
                errors.append(f"Invalid section page_start: {sec.get('id')} -> {p_start}")
                continue
            heading = sec.get("heading", "")
            if heading and sec.get("id") != "SEC_000":
                total_anchors += 1
                if _anchor_matches_page(heading, pages_by_no[p_start]):
                    matched_anchors += 1
                else:
                    mismatches.append({"type": "section", "id": sec.get("id"), "page": p_start, "snippet": heading[:80]})

        for fig in result.get("figures", []):
            pno = fig.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= max_page):
                errors.append(f"Invalid figure page: {fig.get('id')} -> {pno}")
                continue
            cap = fig.get("caption", "")
            if cap:
                total_anchors += 1
                if _anchor_matches_page(cap, pages_by_no[pno]):
                    matched_anchors += 1
                else:
                    mismatches.append({"type": "figure", "id": fig.get("id"), "page": pno, "snippet": cap[:80]})

        for eq in result.get("equations", []):
            pno = eq.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= max_page):
                errors.append(f"Invalid equation page: {eq.get('id')} -> {pno}")
                continue
            txt = eq.get("text", "")
            if txt:
                total_anchors += 1
                if _anchor_matches_page(txt, pages_by_no[pno]):
                    matched_anchors += 1
                else:
                    mismatches.append({"type": "equation", "id": eq.get("id"), "page": pno, "snippet": txt[:80]})

        for tbl in result.get("tables", []):
            pno = tbl.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= max_page):
                errors.append(f"Invalid table page: {tbl.get('id')} -> {pno}")
                continue
            cap = tbl.get("caption", "")
            if cap:
                total_anchors += 1
                if _anchor_matches_page(cap, pages_by_no[pno]):
                    matched_anchors += 1
                else:
                    mismatches.append({"type": "table", "id": tbl.get("id"), "page": pno, "snippet": cap[:80]})

        for fn_idx, fn in enumerate(result.get("footnotes", []), start=1):
            pno = fn.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= max_page):
                errors.append(f"Invalid footnote page: index={fn_idx} -> {pno}")

        for ref_idx, ref in enumerate(result.get("references", []), start=1):
            pno = ref.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= max_page):
                errors.append(f"Invalid reference page: index={ref.get('index', ref_idx)} -> {pno}")
    elif result.get("status") == "completed":
        errors.append("status is 'completed' but pages.json has 0 extracted pages.")

    hit_rate = round(matched_anchors / total_anchors, 4) if total_anchors else 1.0
    if total_anchors > 0 and hit_rate < 0.85:
        errors.append(f"Anchor verification hit rate too low: {hit_rate} ({matched_anchors}/{total_anchors})")
    elif mismatches:
        warnings.append(f"{len(mismatches)} minor anchor mismatch(es) detected.")

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "anchors_checked": total_anchors,
        "anchors_matched": matched_anchors,
        "anchor_hit_rate": hit_rate,
        "mismatches": mismatches[:10],
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Reading 01 result.json integrity and anchors.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/pages.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    args = parser.parse_args()

    report = verify_result(args.case_json, args.pages_json, args.result)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
