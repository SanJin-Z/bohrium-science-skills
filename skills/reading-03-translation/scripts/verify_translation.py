#!/usr/bin/env python3
"""Verify bilingual translation alignment, glossary consistency, and invariant preservation."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

IUPAC_ELEMENTS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
    "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
    "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
    "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
}
UNIT_TOKENS_EXCLUDED = {"GeV", "MeV", "keV", "eV", "THz", "GHz", "MHz", "kHz", "Hz", "MPa", "GPa", "kPa"}

NUM_RE = re.compile(r"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?[%％]?(?!\d)")
SCI_TEN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:×|\\times|\*)\s*10\s*\^\s*\{?\s*([+-]?\d+)\s*\}?")
CITE_RE = re.compile(
    r"(\[\d+(?:\s*[-\u2013\u2014\u2212,]\s*\d+)*\]|"
    r"\([A-Z][A-Za-z-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?"
    r"(?:;\s*[A-Z][A-Za-z-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?)*\))"
)
CHEM_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z][a-z]?(?:\d+(?:(?<=0)\.\d+|\.\d+(?=[A-Z]))?)?){2,}(?![A-Za-z0-9])")
CHEM_PART_RE = re.compile(r"([A-Z][a-z]?)(\d+(?:\.\d+)?)?")
NEG_EN_RE = re.compile(
    r"\b(?:not|never|no|neither|nor|without|cannot|can't|doesn't|don't|didn't|won't|isn't|aren't|wasn't|weren't|fail(?:s|ed)?|unable|lack(?:s|ed)?)\b",
    re.I,
)
NEG_ZH_RE = re.compile(r"(?:不|未|无|没有|并非|绝非|无法|不能|未能|并未|尚未|缺乏|缺少|难以|无需|无须|毫不)")


def extract_chemical_formulas(text: str) -> list[str]:
    """Extract tokens that decompose completely into >= 2 valid IUPAC element symbols with at least one digit."""
    formulas: list[str] = []
    seen: set[str] = set()
    for m in CHEM_CANDIDATE_RE.finditer(text):
        tok = m.group(0)
        if tok in UNIT_TOKENS_EXCLUDED or not any(ch.isdigit() for ch in tok):
            continue
        parts = CHEM_PART_RE.findall(tok)
        if len(parts) < 2:
            continue
        if "".join(el + num for el, num in parts) != tok:
            continue
        if all(el in IUPAC_ELEMENTS for el, _ in parts) and tok not in seen:
            seen.add(tok)
            formulas.append(tok)
    return formulas


def _normalize_num_token(tok: str) -> str:
    norm = tok.strip().replace("％", "%").lower()
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?%?", norm):
        norm = norm.replace(",", "")
    return norm


def _extract_target_numbers(text: str) -> tuple[set[str], set[str]]:
    exact_set = {_normalize_num_token(n) for n in NUM_RE.findall(text)}
    for mant, exp in SCI_TEN_RE.findall(text):
        exact_set.add(f"{mant}e{exp}")
    base_set = {n.rstrip("%") for n in exact_set}
    return exact_set, base_set


def _normalize_citation(cite: str) -> str:
    s = re.sub(r"[\u2013\u2014\u2212]", "-", cite)
    s = re.sub(r"\s+", " ", s).strip()
    return s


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
        src_nums = sorted({_normalize_num_token(n) for n in NUM_RE.findall(src)})
        tgt_nums_exact, tgt_nums_base = _extract_target_numbers(tgt)
        missing_nums = [
            n
            for n in src_nums
            if n not in tgt_nums_exact and not (n.endswith("%") and n.rstrip("%") in tgt_nums_base)
        ]
        if missing_nums:
            invariant_issues.append({"seg_id": sid, "issue": "missing_numbers", "items": missing_nums[:5]})

        tgt_chems = set(extract_chemical_formulas(tgt))
        missing_chem = [ch for ch in sorted(set(extract_chemical_formulas(src))) if ch not in tgt_chems and ch not in tgt]
        if missing_chem:
            invariant_issues.append({"seg_id": sid, "issue": "missing_chemical_or_formula_tokens", "items": missing_chem[:5]})

        src_cites = sorted(set(CITE_RE.findall(src)))
        tgt_cites_norm = {_normalize_citation(c) for c in CITE_RE.findall(tgt)}
        missing_cites = [c for c in src_cites if _normalize_citation(c) not in tgt_cites_norm and c not in tgt]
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
            acr = (entry.get("acronym") or "").strip()
            target_term = (entry.get("target_term") or "").strip()
            if not target_term:
                continue
            term_in_src = bool(term and re.search(r"\b" + re.escape(term) + r"\b", src, re.I))
            acr_in_src = bool(len(acr) >= 2 and re.search(r"\b" + re.escape(acr) + r"\b", src))
            if term_in_src or acr_in_src:
                if target_term not in tgt and (not acr or acr not in tgt):
                    glossary_issues.append({"seg_id": sid, "term": term or acr, "expected": target_term})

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
