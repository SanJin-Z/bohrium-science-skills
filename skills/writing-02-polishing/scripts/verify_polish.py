#!/usr/bin/env python3
"""Verify polished text preserves numbers, citations, refs, negations, and hedging strength."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:[.,]\d+)?%?")
CITE_RE = re.compile(r"(\[\d+(?:\s*[-,]\s*\d+)*\]|\\cite[pt]?\{[^}]+\}|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?\))")
REF_RE = re.compile(r"\b(?:Table|Fig\.?|Figure|Eq\.?|Equation|Section|Sec\.?)\s*\d+|表\s*\d+|图\s*\d+|式\s*[（(]\d+[)）]", re.I)
HEDGE_WEAK_RE = re.compile(r"\b(?:may|might|could|suggests?|indicates?|appears?|possibly|likely|tentatively)\b|可能|提示|表明|倾向于", re.I)
HEDGE_STRONG_RE = re.compile(r"\b(?:proves?|proved|undoubtedly|definitely|always|guarantees?|certainly)\b|充分证明|证明了|证实了|确证|必定|绝对|毫无疑问|必然", re.I)
CORR_RE = re.compile(r"\b(?:correlates?\s+with|correlated\s+with|associated\s+with|linked\s+to|association\s+between|correlation\s+between)\b|相关|关联", re.I)
CAUSE_RE = re.compile(r"\b(?:causes?|caused\s+by|leads?\s+to|results?\s+in|drives?|induces?)\b|导致|引起|造成|引发", re.I)
PVAL_RE = re.compile(r"(?<![A-Za-z0-9_])p\s*[<=>≤≥]\s*0?\.\d+", re.I)
NEG_RE = re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|can't)\b|不|未|无|没有|并非", re.I)
ACR_DEF_RE = re.compile(r"[(（]([A-Z][A-Z0-9-]{2,8})[)）]")
STAND_ACR_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Z]{3,8})(?![A-Za-z0-9_])")
KNOWN_ACRS = {"PDF", "DNA", "RNA", "CPU", "GPU", "API", "URL", "USA", "BLEU", "ROUGE", "RMSE", "MAE", "AUC", "DOI", "UTF", "JSON", "YAML", "HTML", "XML", "TEX", "IEEE", "ACL", "NLP"}


def verify_polish(case_path: Path, sentences_path: Path, result_path: Path) -> dict[str, Any]:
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

    if not str(res.get("polished_text", "")).strip():
        errors.append("polished_text is empty.")

    edits = res.get("edits", [])
    if not edits:
        errors.append("edits list is empty; sentence-by-sentence explanations are required.")

    semantic_violations: list[dict[str, Any]] = []
    for ed in edits:
        sid = ed.get("sent_id", "?")
        orig = ed.get("original", "")
        rev = ed.get("revised", "")
        if not rev.strip():
            errors.append(f"{sid}: revised text is empty.")
            continue
        if not ed.get("edit_type") or not ed.get("reason"):
            errors.append(f"{sid}: missing edit_type or reason.")
        if ed.get("preserved_claim") is False:
            warnings.append(f"{sid}: preserved_claim is false; flagged for author confirmation.")

        miss_nums = set(NUM_RE.findall(orig)) - set(NUM_RE.findall(rev))
        if miss_nums:
            semantic_violations.append({"sent_id": sid, "issue": "dropped_or_altered_numbers", "items": sorted(miss_nums)})
        miss_cites = set(CITE_RE.findall(orig)) - set(CITE_RE.findall(rev))
        if miss_cites:
            semantic_violations.append({"sent_id": sid, "issue": "dropped_citations", "items": sorted(miss_cites)})
        miss_refs = set(REF_RE.findall(orig)) - set(REF_RE.findall(rev))
        if miss_refs:
            semantic_violations.append({"sent_id": sid, "issue": "dropped_figure_table_refs", "items": sorted(miss_refs)})
        if bool(NEG_RE.search(orig)) != bool(NEG_RE.search(rev)):
            semantic_violations.append({"sent_id": sid, "issue": "negation_polarity_shift", "items": []})
        if HEDGE_WEAK_RE.search(orig) and not HEDGE_STRONG_RE.search(orig) and HEDGE_STRONG_RE.search(rev):
            semantic_violations.append({"sent_id": sid, "issue": "hedging_strength_escalated", "items": []})
        if CORR_RE.search(orig) and not CAUSE_RE.search(orig) and CAUSE_RE.search(rev):
            semantic_violations.append({"sent_id": sid, "issue": "correlation_to_causation_shift", "items": []})
        orig_pvals = set(re.sub(r"\s+", "", x.lower()) for x in PVAL_RE.findall(orig))
        rev_pvals = set(re.sub(r"\s+", "", x.lower()) for x in PVAL_RE.findall(rev))
        if orig_pvals and orig_pvals != rev_pvals:
            semantic_violations.append({"sent_id": sid, "issue": "p_value_altered", "items": sorted(orig_pvals)})

    if semantic_violations:
        errors.append(f"{len(semantic_violations)} semantic preservation violation(s) detected.")

    if sentences_path.is_file():
        orig_count = len(json.loads(sentences_path.read_text(encoding="utf-8")))
        if len(edits) != orig_count:
            warnings.append(f"Edit count ({len(edits)}) differs from original sentence count ({orig_count}).")

    # Glossary internal conflict check
    gloss = res.get("glossary", [])
    seen_canon: dict[str, str] = {}
    for g in gloss:
        if not isinstance(g, dict):
            continue
        src_k = str(g.get("canonical") or g.get("term") or "").strip().lower()
        tgt_v = str(g.get("target_term") or g.get("revised") or "").strip()
        if not tgt_v and g.get("source_term") and g.get("canonical"):
            src_k = str(g.get("source_term")).strip().lower()
            tgt_v = str(g.get("canonical")).strip()
        if src_k and tgt_v:
            if src_k in seen_canon and seen_canon[src_k] != tgt_v:
                errors.append(f"Glossary internal conflict for '{src_k}': {seen_canon[src_k]!r} vs {tgt_v!r}")
            seen_canon[src_k] = tgt_v

    # Acronym first-occurrence check on polished_text
    polished = str(res.get("polished_text", ""))
    defined_acrs = set(ACR_DEF_RE.findall(polished)) | {
        str(g.get("acronym", "")).strip() for g in gloss if isinstance(g, dict) and g.get("acronym")
    }
    used_acrs = set(STAND_ACR_RE.findall(polished)) - KNOWN_ACRS
    undefined_acrs = sorted(a for a in used_acrs if a not in defined_acrs)
    if undefined_acrs:
        warnings.append(f"Standalone acronym(s) without Full Name (ACR) definition: {undefined_acrs[:8]}")

    return {
        "ok": len(errors) == 0,
        "edits_checked": len(edits),
        "semantic_violations": semantic_violations[:10],
        "undefined_acronyms": undefined_acrs[:10],
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify polished manuscript semantics and edit log.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--sentences-json", type=Path, default=Path("/app/work/sentences.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Fail on undefined acronyms as well as semantic/glossary errors.")
    args = parser.parse_args()

    rep = verify_polish(args.case_json, args.sentences_json, args.result)
    if args.strict and rep["undefined_acronyms"]:
        rep["ok"] = False
        rep["errors"].append(f"Strict mode: undefined acronyms {rep['undefined_acronyms']}")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
