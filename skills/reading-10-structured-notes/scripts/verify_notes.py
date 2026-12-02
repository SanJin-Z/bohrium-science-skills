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
    s = re.sub(r"[\^_]\{([^}]*)\}", r"\1", s)
    s = re.sub(r"-\s*\n\s*", "", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)


def _quote_grounded(quote: str, page_norm: str) -> bool:
    nq = _norm(quote)
    if not nq:
        return True
    if len(nq) <= 180:
        return nq in page_norm
    return (nq[:90] in page_norm) and (nq[-80:] in page_norm)


def _claim_shingles(text: str) -> set[str]:
    norm = _norm(text)
    cjk = re.findall(r"[\u4e00-\u9fff]", norm)
    if len(cjk) >= 8:
        joined = "".join(cjk)
        return {joined[i : i + 3] for i in range(max(0, len(joined) - 2))}
    return {w for w in re.findall(r"[a-z0-9]+", norm) if len(w) >= 3}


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

    # Verify page anchors on substantive paper_card slots
    if isinstance(card, dict) and not missing_card:
        substantive = ("research_question", "data_and_materials", "method_and_conditions", "main_findings", "limitations")
        non_empty_sub = [k for k in substantive if str(card.get(k, "")).strip().lower() != "not_reported"]
        unanchored_slots: list[str] = []
        for k in non_empty_sub:
            val = str(card.get(k, ""))
            anchors = [int(m) for m in re.findall(r"\[{1,2}p\.(\d+)\]{1,2}", val)]
            if not anchors:
                unanchored_slots.append(k)
            elif pages_map:
                bad_p = [n for n in anchors if n not in pages_map]
                if bad_p:
                    errors.append(f"Out-of-range page anchor in paper_card.{k}: p.{bad_p[0]}")
        if len(non_empty_sub) >= 2 and len(unanchored_slots) == len(non_empty_sub):
            errors.append(f"Unanchored paper_card: substantive slots lack [p.N] page anchors ({unanchored_slots}).")
        elif unanchored_slots:
            warnings.append(f"paper_card slot(s) missing [p.N] anchors: {unanchored_slots}")

    checked = 0
    matched = 0
    bad_kps: list[str] = []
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
            if _quote_grounded(quote, pages_map[pno]):
                matched += 1
            else:
                bad_kps.append(str(kp.get("kp_id") or f"p{pno}"))
        elif quote and pages_map:
            errors.append(f"Invalid knowledge point page anchor: {kp.get('kp_id')} -> {pno}")

    if bad_kps:
        errors.append(f"Ungrounded knowledge_point quote(s): {bad_kps}")

    bad_secs: list[str] = []
    for sec in res.get("section_notes", []):
        ps, pe = sec.get("page_start"), sec.get("page_end")
        if isinstance(ps, int) and isinstance(pe, int) and ps > pe:
            warnings.append(f"Section {sec.get('sec_id')} has page_start ({ps}) > page_end ({pe}).")
        quote = sec.get("evidence_quote", "")
        if pages_map and isinstance(ps, int) and ps in pages_map and quote:
            checked += 1
            span_end = pe if isinstance(pe, int) and pe >= ps else ps
            span_text = " ".join(pages_map[p] for p in range(ps, min(span_end, ps + 2) + 1) if p in pages_map)
            if _quote_grounded(quote, span_text or pages_map[ps]):
                matched += 1
            else:
                bad_secs.append(str(sec.get("sec_id") or f"p{ps}"))
        elif quote and pages_map:
            errors.append(f"Invalid section_notes page anchor: {sec.get('sec_id')} -> {ps}")

    if bad_secs:
        errors.append(f"Ungrounded section_notes quote(s): {bad_secs}")

    hit_rate = round(matched / checked, 4) if checked else 1.0
    if checked > 0 and hit_rate < 0.85:
        errors.append(f"Anchor hit rate {hit_rate} below 0.85 ({matched}/{checked}).")

    seen_claims: list[tuple[str, set[str]]] = []
    dup_kps = 0
    near_dups = 0
    for kp in res.get("knowledge_points", []):
        norm_c = _norm(kp.get("concept_or_claim", ""))
        short_c = norm_c[:80]
        sh = _claim_shingles(norm_c)
        if any(prev == short_c for prev, _ in seen_claims):
            dup_kps += 1
        elif len(sh) >= 4:
            for prev, prev_sh in seen_claims:
                union = len(sh | prev_sh)
                jacc = len(sh & prev_sh) / union if union else 0.0
                if jacc >= 0.72 or (len(norm_c) >= 30 and (norm_c in prev or prev in norm_c)):
                    near_dups += 1
                    break
        seen_claims.append((short_c, sh))
    if dup_kps:
        warnings.append(f"{dup_kps} duplicate knowledge point(s) detected.")
    if near_dups:
        warnings.append(f"{near_dups} near-duplicate knowledge point(s) detected.")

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
    parser.add_argument("--strict", action="store_true", help="Fail on warnings as well as errors.")
    args = parser.parse_args()

    rep = verify_notes(args.case_json, args.pages_json, args.result)
    if args.strict and rep["warnings"]:
        rep["ok"] = False
        rep["errors"].append("Strict mode failed due to verification warnings.")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
