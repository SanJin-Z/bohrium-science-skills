#!/usr/bin/env python3
"""Verify bilingual translation alignment, glossary consistency, and invariant preservation."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NUM_RE = re.compile(r"\b\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?[%％]?")
CITE_RE = re.compile(r"(\[\d+(?:\s*[-,]\s*\d+)*\]|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?)*\))")
CHEM_RE = re.compile(r"\b(?:[A-Z][a-z]?\d+){2,}[A-Za-z0-9]*\b")
NEG_EN_RE = re.compile(r"\b(?:not|never|no|neither|nor|without|cannot|can't|unable)\b", re.I)
NEG_ZH_RE = re.compile(r"(?:不|未|无|没有|并非|绝非|无法|不能)")


def verify_translation(
    case_path: Path, segments_path: Path, glossary_path: Path | None, result_path: Path
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    result = json.loads(result_path.read_text(encoding="utf-8"))
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8"))
        if case_data.get("case_id") and result.get("case_id") != case_data["case_id"]:
            errors.append("case_id mismatch.")
        contract = case_data.get("output_contract")
        if isinstance(contract, dict):
            missing = [k for k in contract if k not in result]
            if missing:
                errors.append(f"Missing output_contract keys: {missing}")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in result:
            errors.append(f"Missing audit key: {k}")

    pairs = result.get("bilingual_pairs", [])
    seg_by_id: dict[str, dict[str, Any]] = {}
    if segments_path.is_file():
        for s in json.loads(segments_path.read_text(encoding="utf-8")):
            seg_by_id[s["seg_id"]] = s

    glossary: list[dict[str, Any]] = []
    if glossary_path and glossary_path.is_file():
        glossary = json.loads(glossary_path.read_text(encoding="utf-8"))
    elif isinstance(result.get("glossary"), list):
        glossary = result["glossary"]

    seen_ids: set[str] = set()
    untranslated = 0
    invariant_issues: list[dict[str, Any]] = []
    glossary_issues: list[dict[str, Any]] = []

    for pair in pairs:
        sid = pair.get("seg_id", "")
        if sid in seen_ids:
            errors.append(f"Duplicate seg_id: {sid}")
        seen_ids.add(sid)

        src = pair.get("source_text", "")
        tgt = (pair.get("target_text") or "").strip()
        if not tgt:
            untranslated += 1
            continue
        if tgt.startswith("[UNTRANSLATED"):
            warnings.append(f"{sid}: marked intentionally untranslated.")
            continue

        # Check numbers, formulas & citations preserved
        src_nums = {n.replace("％", "%") for n in NUM_RE.findall(src)}
        tgt_nums = {n.replace("％", "%") for n in NUM_RE.findall(tgt)}
        missing_nums = [n for n in sorted(src_nums) if n not in tgt_nums and n.rstrip("%") not in tgt]
        if missing_nums:
            invariant_issues.append({"seg_id": sid, "issue": "missing_numbers", "items": missing_nums[:5]})

        missing_chem = [ch for ch in sorted(set(CHEM_RE.findall(src))) if ch not in tgt]
        if missing_chem:
            invariant_issues.append({"seg_id": sid, "issue": "missing_chemical_or_formula_tokens", "items": missing_chem[:5]})

        src_cites = set(CITE_RE.findall(src))
        missing_cites = [c for c in sorted(src_cites) if c not in tgt]
        if missing_cites:
            invariant_issues.append({"seg_id": sid, "issue": "missing_citations", "items": missing_cites[:5]})

        # Negation parity check (flag if source has explicit negation but target has none)
        src_has_neg = bool(NEG_EN_RE.search(src) or NEG_ZH_RE.search(src))
        tgt_has_neg = bool(NEG_EN_RE.search(tgt) or NEG_ZH_RE.search(tgt))
        if src_has_neg and not tgt_has_neg:
            invariant_issues.append({"seg_id": sid, "issue": "negation_check_needed", "items": ["source contains negation"]})

        # Locked glossary consistency check
        for entry in glossary:
            term = entry.get("term", "")
            target_term = (entry.get("target_term") or "").strip()
            if term and target_term and re.search(r"\b" + re.escape(term) + r"\b", src, re.I):
                if target_term not in tgt and (not entry.get("acronym") or entry["acronym"] not in tgt):
                    glossary_issues.append({"seg_id": sid, "term": term, "expected": target_term})

    if seg_by_id:
        missing_segs = [sid for sid in seg_by_id if sid not in seen_ids]
        if missing_segs:
            errors.append(f"Missing segments in bilingual_pairs: {missing_segs[:10]}")

    if untranslated > 0:
        warnings.append(f"{untranslated}/{len(pairs)} segments still have empty target_text.")
    if invariant_issues:
        warnings.append(f"{len(invariant_issues)} invariant check warning(s) flagged.")
    if glossary_issues:
        warnings.append(f"{len(glossary_issues)} glossary consistency warning(s) flagged.")

    return {
        "ok": len(errors) == 0,
        "segments_total": len(pairs),
        "segments_translated": len(pairs) - untranslated,
        "invariant_issues": invariant_issues[:15],
        "glossary_issues": glossary_issues[:15],
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify translation quality and invariants.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--segments-json", type=Path, default=Path("/app/work/segments.json"))
    parser.add_argument("--glossary", type=Path, default=Path("/app/work/glossary_locked.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Fail if any invariant or glossary violations occur.")
    args = parser.parse_args()

    rep = verify_translation(args.case_json, args.segments_json, args.glossary, args.result)
    if args.strict and (rep["invariant_issues"] or rep["glossary_issues"]):
        rep["ok"] = False
        rep["errors"].append("Strict mode failed due to invariant or glossary violations.")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
