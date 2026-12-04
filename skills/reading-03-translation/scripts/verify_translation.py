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

SUP_SUB_STRIP_RE = re.compile(r"[\^_]\{([^}]*)\}")
SUB_SUP_TRANS = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹", "01234567890123456789")
INLINE_SUP_CITE_RE = re.compile(
    r"(?<=[A-Za-z0-9.,;\)])\^\{([1-9]\d*(?:\s*[,\-\u2013\u2014]\s*[1-9]\d*)+)\}|"
    r"(?:(?<=[.,;\)])|(?<=[A-Za-z]{2}))\^\{([1-9]\d*)\}"
)
INLINE_SUP_NOTE_RE = re.compile(r"(?<=[A-Za-z0-9.,;\)])\^\{(?=[^}]*[a-z\)])([a-z0-9,\s\)]+)\}")

NUM_RE = re.compile(r"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?[%％]?(?!\d)")
SCI_TEN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:×|\\times|\*)\s*10\s*\^\s*\{?\s*([+-]?\d+)\s*\}?")
CITE_RE = re.compile(
    r"(\[\d+(?:\s*[-\u2013\u2014\u2212,]\s*\d+)*\]|"
    r"(?<=[A-Za-z0-9.,;\)])\^\{([1-9]\d*(?:\s*[,\-\u2013\u2014]\s*[1-9]\d*)+)\}|"
    r"(?:(?<=[.,;\)])|(?<=[A-Za-z]{2}))\^\{([1-9]\d*)\}|"
    r"\([A-Z][A-Za-z-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?"
    r"(?:;\s*[A-Z][A-Za-z-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?)*\))"
)
CHEM_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z][a-z]?(?:\d+(?:(?<=0)\.\d+|\.\d+(?=[A-Z]))?)?){2,}(?![A-Za-z0-9])")
CHEM_PART_RE = re.compile(r"([A-Z][a-z]?)(\d+(?:\.\d+)?)?")
NEG_EN_RE = re.compile(
    r"\b(?:not|never|no|neither|nor|without|cannot|can't|doesn't|don't|didn't|won't|isn't|aren't|wasn't|weren't|"
    r"fail(?:s|ed)?|unable|lack(?:s|ed)?|impossible|invisible|indispensable|incapable|incompatible|inaccurate|"
    r"invalid|insufficient|inevitable|rather\s+than|non-[a-z]+)\b",
    re.I,
)
NEG_ZH_RE = re.compile(r"(?:不|未|无|没有|并非|绝非|而非|无法|不能|未能|并未|尚未|缺乏|缺少|难以|无需|无须|毫不)")
ZH_AFFIRMATIVE_IDIOM_RE = re.compile(
    r"(?:不\s*可\s*避\s*免|并行不悖|必\s*不\s*可\s*少|不\s*仅|不\s*但|不\s*过|不\s*断|不\s*同|不\s*小|不屈不挠|不知不觉|不得不)"
)


def _plain_chemical_norm(text: str) -> str:
    return SUP_SUB_STRIP_RE.sub(r"\1", text).translate(SUB_SUP_TRANS)


def extract_chemical_formulas(text: str) -> list[str]:
    """Extract tokens that decompose completely into >= 2 valid IUPAC element symbols with at least one digit."""
    plain = _plain_chemical_norm(text)
    formulas: list[str] = []
    seen: set[str] = set()
    for m in CHEM_CANDIDATE_RE.finditer(plain):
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


def _strip_cites_and_chems_for_num_check(text: str) -> str:
    """Remove inline superscript citations/author notes and chemical formulas while spacing math exponents for number checks."""
    cleaned = INLINE_SUP_CITE_RE.sub("", text)
    cleaned = INLINE_SUP_NOTE_RE.sub("", cleaned)
    out_tokens: list[str] = []
    for tok in cleaned.split():
        chems = extract_chemical_formulas(tok)
        if chems:
            norm_tok = _plain_chemical_norm(tok)
            for cf in chems:
                norm_tok = re.sub(r"(?<![A-Za-z0-9])" + re.escape(cf) + r"(?![A-Za-z0-9])", "CHEM_TOK", norm_tok)
            out_tokens.append(norm_tok)
        else:
            spaced = SUP_SUB_STRIP_RE.sub(r" \1 ", tok)
            spaced = re.sub(
                r"([A-Za-z])([₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹]+)",
                lambda m: m.group(1) + " " + m.group(2).translate(SUB_SUP_TRANS) + " ",
                spaced,
            ).translate(SUB_SUP_TRANS)
            out_tokens.append(spaced)
    return " ".join(out_tokens)


def _normalize_num_token(tok: str) -> str:
    norm = tok.strip().replace("％", "%").lower()
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?%?", norm):
        norm = norm.replace(",", "")
    return norm


def _extract_target_numbers(text: str) -> tuple[set[str], set[str]]:
    cleaned = _strip_cites_and_chems_for_num_check(text)
    exact_set = {_normalize_num_token(n) for n in NUM_RE.findall(cleaned)}
    for mant, exp in SCI_TEN_RE.findall(cleaned):
        exact_set.add(f"{mant}e{exp}")
    base_set = {n.rstrip("%") for n in exact_set}
    return exact_set, base_set


def _extract_citations(text: str) -> list[str]:
    cites: list[str] = []
    for m in CITE_RE.finditer(text):
        tok = m.group(2) or m.group(3)
        cites.append(f"[{tok}]" if tok else m.group(1))
    return cites


def _english_glossary_match(target_norm: str, tgt_lower: str) -> bool:
    if target_norm in tgt_lower:
        return True
    if not re.fullmatch(r"[a-z][a-z\s\-]+", target_norm):
        return False
    words = target_norm.split()
    last = words[-1]
    if last.endswith("ism") and len(last) > 4:
        last_pat = re.escape(last[:-3]) + r"(?:ism|ist|ists|istic)"
    elif last.endswith("y") and len(last) > 4:
        last_pat = re.escape(last[:-1]) + r"(?:y|ies|ical|ian|ians)"
    elif last.endswith("s") and len(last) > 3:
        last_pat = re.escape(last[:-1]) + r"s?"
    else:
        last_pat = re.escape(last) + r"(?:s|es|al|ic)?"
    prefix = r"\s+".join(re.escape(w) for w in words[:-1])
    full_pat = (prefix + r"\s+" + last_pat) if prefix else last_pat
    return bool(re.search(r"\b" + full_pat + r"\b", tgt_lower))


def _normalize_citation(cite: str) -> str:
    s = re.sub(r"^\^\{(.+)\}$", r"[\1]", cite)
    s = re.sub(r"[\u2013\u2014\u2212]", "-", s)
    s = re.sub(r"\s*,\s*", ",", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _normalize_contract_dict(raw_contract: Any) -> dict[str, Any]:
    if isinstance(raw_contract, dict):
        fields = raw_contract.get("fields")
        if isinstance(fields, list) and len(raw_contract) <= 2:
            out: dict[str, Any] = {}
            for item in fields:
                if isinstance(item, str) and item.strip():
                    out[item.strip()] = ""
                elif isinstance(item, dict):
                    k = item.get("name") or item.get("key") or item.get("field")
                    if isinstance(k, str) and k.strip():
                        out[k.strip()] = ""
            if out:
                return out
        return raw_contract
    if isinstance(raw_contract, list):
        out = {}
        for item in raw_contract:
            if isinstance(item, str) and item.strip():
                out[item.strip()] = ""
            elif isinstance(item, dict):
                k = item.get("name") or item.get("key") or item.get("field")
                if isinstance(k, str) and k.strip():
                    out[k.strip()] = ""
        return out
    return {}


def verify_translation(
    case_path: Path, segments_path: Path, glossary_path: Path | None, result_path: Path
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    result = json.loads(result_path.read_text(encoding="utf-8"))
    contract_norm: dict[str, Any] = {}
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8"))
        if case_data.get("case_id") and result.get("case_id") != case_data["case_id"]:
            errors.append("case_id mismatch.")
        contract_norm = _normalize_contract_dict(case_data.get("output_contract"))
        if contract_norm:
            missing = [k for k in contract_norm if k not in result]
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
        if (pair.get("translation_basis") == "preserve_reference_verbatim" or seg_by_id.get(sid, {}).get("is_reference")) and tgt == src.strip():
            continue

        # Check numbers, formulas & citations preserved
        src_nums_exact, _ = _extract_target_numbers(src)
        tgt_nums_exact, tgt_nums_base = _extract_target_numbers(tgt)
        missing_nums = [
            n
            for n in sorted(src_nums_exact)
            if n not in tgt_nums_exact and not (n.endswith("%") and n.rstrip("%") in tgt_nums_base)
        ]
        if missing_nums:
            invariant_issues.append({"seg_id": sid, "issue": "missing_numbers", "items": missing_nums[:5]})

        tgt_chems = set(extract_chemical_formulas(tgt))
        tgt_plain = _plain_chemical_norm(tgt)
        missing_chem = [ch for ch in sorted(set(extract_chemical_formulas(src))) if ch not in tgt_chems and ch not in tgt_plain]
        if missing_chem:
            invariant_issues.append({"seg_id": sid, "issue": "missing_chemical_or_formula_tokens", "items": missing_chem[:5]})

        src_cites = sorted(set(_extract_citations(src)))
        tgt_cites_norm = {_normalize_citation(c) for c in _extract_citations(tgt)}
        missing_cites = [c for c in src_cites if _normalize_citation(c) not in tgt_cites_norm and c not in tgt]
        if missing_cites:
            invariant_issues.append({"seg_id": sid, "issue": "missing_citations", "items": missing_cites[:5]})

        # Negation parity check (flag if source has explicit negation but target has none)
        src_neg_clean = ZH_AFFIRMATIVE_IDIOM_RE.sub("", src)
        src_has_neg = bool(NEG_EN_RE.search(src) or NEG_ZH_RE.search(src_neg_clean))
        tgt_has_neg = bool(NEG_EN_RE.search(tgt) or NEG_ZH_RE.search(tgt))
        if src_has_neg and not tgt_has_neg:
            invariant_issues.append({"seg_id": sid, "issue": "negation_check_needed", "items": ["source contains negation"]})

        # Locked glossary consistency check (handles both English and Chinese terms)
        src_plain = _plain_chemical_norm(src)
        for entry in glossary:
            term = (entry.get("term") or "").strip()
            acr = (entry.get("acronym") or "").strip()
            target_term = (entry.get("target_term") or "").strip()
            if not target_term:
                continue
            if re.search(r"[\u4e00-\u9fff]", term):
                if term.endswith(("家", "者", "院", "系", "界", "派")):
                    term_in_src = bool(term and term in src_plain)
                else:
                    term_in_src = bool(term and re.search(re.escape(term) + r"(?![家者院系界派])", src_plain))
            else:
                term_in_src = bool(term and re.search(r"\b" + re.escape(term) + r"\b", src_plain, re.I))
            acr_in_src = bool(len(acr) >= 2 and re.search(r"\b" + re.escape(acr) + r"\b", src_plain))
            if term_in_src or acr_in_src:
                target_norm = _plain_chemical_norm(target_term).lower()
                tgt_ok = _english_glossary_match(target_norm, tgt_plain.lower()) or (target_term.lower() in tgt.lower()) or (acr and acr in tgt_plain)
                if not tgt_ok:
                    glossary_issues.append({"seg_id": sid, "term": term or acr, "expected": target_term})

    if seg_by_id:
        missing_segs = [sid for sid in seg_by_id if sid not in seen_ids]
        if missing_segs:
            errors.append(f"Missing segments in bilingual_pairs: {missing_segs[:10]}")

    final_status = result.get("status") in ("completed", "partial", "failed")
    if not final_status:
        warnings.append(f"Non-final scaffold status: {result.get('status')!r}; choose completed/partial after translation.")
    if untranslated > 0:
        warnings.append(f"{untranslated}/{len(pairs)} segments still have empty target_text.")
    if result.get("status") == "completed" and any(
        str(pair.get("target_text") or "").strip().startswith("[UNTRANSLATED") for pair in pairs
    ):
        errors.append("status is 'completed' but intentionally untranslated segments remain; use 'partial'.")
    if invariant_issues:
        warnings.append(f"{len(invariant_issues)} invariant check warning(s) flagged.")
    if glossary_issues:
        warnings.append(f"{len(glossary_issues)} glossary consistency warning(s) flagged.")

    return {
        "ok": len(errors) == 0,
        "segments_total": len(pairs),
        "segments_translated": len(pairs) - untranslated,
        "segments_untranslated": untranslated,
        "status": result.get("status"),
        "final_status": final_status,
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
    incomplete_scaffold = (
        not rep["final_status"]
        or rep["segments_total"] == 0
        or rep["segments_untranslated"] > 0
        or rep.get("status") == "failed"
    )
    if args.strict and (rep["invariant_issues"] or rep["glossary_issues"] or incomplete_scaffold):
        rep["ok"] = False
        rep["errors"].append("Strict mode failed due to invariant/glossary violations or an incomplete translation scaffold.")
    if args.strict and args.case_json.is_file() and args.result.is_file():
        cd_obj = json.loads(args.case_json.read_text(encoding="utf-8"))
        res_obj = json.loads(args.result.read_text(encoding="utf-8"))
        std_r03 = {"case_id", "status", "sources", "glossary", "bilingual_pairs", "uncertainty", "change_records"}
        empty_custom = [ck for ck in _normalize_contract_dict(cd_obj.get("output_contract")) if ck in res_obj and ck not in std_r03 and res_obj.get(ck) in ("", [], {}, None)]
        if empty_custom:
            rep["ok"] = False
            rep["errors"].append(f"Strict mode: empty custom output_contract fields {empty_custom}")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
