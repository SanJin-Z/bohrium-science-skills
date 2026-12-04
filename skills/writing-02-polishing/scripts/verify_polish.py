#!/usr/bin/env python3
"""Verify polished text preserves semantics, quantifiers, conditions, terminology, register, and minimal edits."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _polish_common import (  # noqa: E402
    CONTRACTION_RE,
    PROMO_HYPE_RE,
    REGISTER_PROFILES,
    analyze_condition,
    analyze_negation,
    assemble_polished_text,
    compute_edit_metrics,
    count_academic_words,
    extract_citations,
    extract_formulas,
    extract_number_units,
    extract_pvalues,
    extract_refs,
    find_undefined_acronyms,
    find_used_before_defined_acronyms,
    has_causation,
    has_correlation,
    has_strong_claim,
    has_universal_quantifier,
    has_weak_hedge,
    has_weak_quantifier,
    numbers_diff,
    term_present,
)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def _mask_term(text: str, canon: str, case_sensitive: bool = False) -> str:
    if not canon:
        return text
    if re.search(r"[\u4e00-\u9fff]", canon):
        return text.replace(canon, " ")
    flags = 0 if case_sensitive else re.I
    return re.sub(rf"(?<![A-Za-z0-9_]){re.escape(canon)}(?![A-Za-z0-9_])", " ", text, flags=flags)


def _render_diff_md(rep: dict[str, Any]) -> str:
    ms = rep.get("minimal_edit_summary", {})
    lines = [
        "# Academic Polishing Audit Report",
        "",
        f"- **Status:** {'PASS' if rep.get('ok') else 'FAIL'}",
        f"- **Edits Checked:** {rep.get('edits_checked', 0)}",
        f"- **Modified / Unchanged:** {ms.get('modified_count', 0)} / {ms.get('unchanged_count', 0)} (avg similarity: {ms.get('avg_similarity', 1.0)})",
        f"- **Semantic Violations:** {len(rep.get('semantic_violations', []))}",
        f"- **Terminology Violations:** {len(rep.get('terminology_violations', []))}",
        f"- **Register Violations:** {len(rep.get('register_violations', []))}",
        "",
    ]
    if rep.get("errors"):
        lines.append("## Errors")
        for err in rep["errors"]:
            lines.append(f"- {err}")
        lines.append("")
    if rep.get("warnings"):
        lines.append("## Warnings")
        for w in rep["warnings"]:
            lines.append(f"- {w}")
        lines.append("")
    previews = rep.get("diff_preview", [])
    if previews:
        lines.extend([
            "## Modified Sentence Diff Preview",
            "",
            "| sent_id | edit_type | similarity | inline_diff |",
            "|---|---|---:|---|",
        ])
        for p in previews:
            diff_cell = str(p.get("inline_diff", "")).replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {p['sent_id']} | {p['edit_type']} | {p['similarity']:.4f} | {diff_cell} |")
        lines.append("")
    return "\n".join(lines)


def verify_polish(case_path: Path, sentences_path: Path, result_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {
            "ok": False,
            "edits_checked": 0,
            "semantic_violations": [],
            "terminology_violations": [],
            "register_violations": [],
            "undefined_acronyms": [],
            "minimal_edit_summary": {"modified_count": 0, "unchanged_count": 0, "avg_similarity": 1.0, "high_rewrite_sent_ids": []},
            "diff_preview": [],
            "errors": [f"Missing result.json: {result_path}"],
            "warnings": [],
        }

    res = json.loads(result_path.read_text(encoding="utf-8"))
    cd: dict[str, Any] = {}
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

    if res.get("status") == "in_progress":
        warnings.append("Status is still 'in_progress'; polish edits and run prepare_polish.py --mode sync before finalizing.")
    elif res.get("status") not in ("completed", "partial", "failed"):
        errors.append(f"Invalid status value: {res.get('status')!r}")

    std_polish_keys = {"case_id", "status", "target_register", "language_profile", "sources", "glossary", "edits", "polished_text", "uncertainty", "change_records"}
    if isinstance(cd.get("output_contract"), dict):
        for ck in cd["output_contract"]:
            if ck in res and ck not in std_polish_keys and res.get(ck) in ("", [], {}, None):
                warnings.append(f"Custom output_contract field '{ck}' is still empty.")

    polished = str(res.get("polished_text", ""))
    if not polished.strip():
        errors.append("polished_text is empty.")

    edits = res.get("edits", [])
    if not edits:
        errors.append("edits list is empty; sentence-by-sentence explanations are required.")

    sents_meta: list[dict[str, Any]] = []
    sent_orig_by_id: dict[str, str] = {}
    if sentences_path.is_file():
        sents_meta = json.loads(sentences_path.read_text(encoding="utf-8"))
        for s in sents_meta:
            if isinstance(s, dict) and s.get("sent_id"):
                sent_orig_by_id[str(s["sent_id"])] = str(s.get("original", ""))
        if len(edits) != len(sents_meta):
            warnings.append(f"Edit count ({len(edits)}) differs from original sentence count ({len(sents_meta)}).")

    semantic_violations: list[dict[str, Any]] = []
    sims: list[float] = []
    modified_count = 0
    unchanged_count = 0
    high_rewrite_sent_ids: list[str] = []
    diff_preview: list[dict[str, Any]] = []

    for ed in edits:
        sid = str(ed.get("sent_id", "?"))
        orig = str(ed.get("original", ""))
        rev = str(ed.get("revised", ""))
        if not rev.strip():
            errors.append(f"{sid}: revised text is empty.")
            continue
        if not ed.get("edit_type") or not ed.get("reason"):
            errors.append(f"{sid}: missing edit_type or reason.")
        if ed.get("preserved_claim") is False:
            warnings.append(f"{sid}: preserved_claim is false; flagged for author confirmation.")

        # Anti-tampering check against sentences.json original
        if sid in sent_orig_by_id and _norm_ws(orig) != _norm_ws(sent_orig_by_id[sid]):
            semantic_violations.append({
                "sent_id": sid,
                "issue": "original_text_tampered",
                "items": [sent_orig_by_id[sid][:80]],
            })

        # 1. Numbers (citation-masked, thousands-comma & APA 1-9 aware)
        dropped_nums, added_nums = numbers_diff(orig, rev)
        if dropped_nums:
            semantic_violations.append({"sent_id": sid, "issue": "dropped_or_altered_numbers", "items": dropped_nums})
        if added_nums:
            semantic_violations.append({"sent_id": sid, "issue": "added_ungrounded_numbers", "items": added_nums})

        # 2. Scientific / SI / compute units
        orig_units = Counter(extract_number_units(orig))
        rev_units = Counter(extract_number_units(rev))
        dropped_units = orig_units - rev_units
        if dropped_units:
            unit_items = [f"{n} {u}" for (n, u), cnt in sorted(dropped_units.items()) for _ in range(cnt)]
            semantic_violations.append({"sent_id": sid, "issue": "altered_units", "items": unit_items})

        # 3. Citations
        orig_cites = set(extract_citations(orig))
        rev_cites = set(extract_citations(rev))
        miss_cites = orig_cites - rev_cites
        if miss_cites:
            semantic_violations.append({"sent_id": sid, "issue": "dropped_citations", "items": sorted(miss_cites)})
        added_cites = rev_cites - orig_cites
        if added_cites:
            semantic_violations.append({"sent_id": sid, "issue": "added_ungrounded_citations", "items": sorted(added_cites)})

        # 4. Figure / table / equation / section / LaTeX refs
        miss_refs = set(extract_refs(orig)) - set(extract_refs(rev))
        if miss_refs:
            semantic_violations.append({"sent_id": sid, "issue": "dropped_figure_table_refs", "items": sorted(miss_refs)})

        # 5. LaTeX formulas
        orig_formulas = Counter(extract_formulas(orig))
        rev_formulas = Counter(extract_formulas(rev))
        dropped_formulas = orig_formulas - rev_formulas
        if dropped_formulas:
            semantic_violations.append({
                "sent_id": sid,
                "issue": "altered_or_dropped_formula",
                "items": sorted(dropped_formulas.keys()),
            })

        # 6. P-values
        orig_pvals = Counter(extract_pvalues(orig))
        rev_pvals = Counter(extract_pvalues(rev))
        if orig_pvals and orig_pvals != rev_pvals:
            semantic_violations.append({
                "sent_id": sid,
                "issue": "p_value_altered",
                "items": sorted(orig_pvals.keys()),
            })

        # 7. Negation polarity
        orig_has_neg, orig_neg_cnt = analyze_negation(orig)
        rev_has_neg, rev_neg_cnt = analyze_negation(rev)
        if orig_has_neg != rev_has_neg:
            semantic_violations.append({"sent_id": sid, "issue": "negation_polarity_shift", "items": []})
        elif orig_has_neg and orig_neg_cnt != rev_neg_cnt:
            warnings.append(f"{sid}: negation count changed ({orig_neg_cnt} -> {rev_neg_cnt}); verify multi-clause polarity.")

        # 8. Hedging strength & correlation vs causation
        if has_weak_hedge(orig) and not has_strong_claim(orig) and has_strong_claim(rev):
            semantic_violations.append({"sent_id": sid, "issue": "hedging_strength_escalated", "items": []})
        elif has_weak_hedge(orig) and not has_weak_hedge(rev) and not has_strong_claim(rev):
            warnings.append(f"{sid}: hedging cue removed; verify claim strength was not implicitly strengthened.")
        elif has_strong_claim(orig) and not has_strong_claim(rev) and has_weak_hedge(rev):
            warnings.append(f"{sid}: strong claim softened to weak hedge; verify author intent.")

        if has_correlation(orig) and not has_causation(orig) and has_causation(rev):
            semantic_violations.append({"sent_id": sid, "issue": "correlation_to_causation_shift", "items": []})

        # 9. Quantifier escalation & conditional-clause preservation
        if has_weak_quantifier(orig) and not has_universal_quantifier(orig) and has_universal_quantifier(rev):
            semantic_violations.append({"sent_id": sid, "issue": "quantifier_escalated", "items": []})

        orig_strong_cond, orig_any_cond = analyze_condition(orig)
        _, rev_any_cond = analyze_condition(rev)
        if orig_strong_cond and not rev_any_cond:
            semantic_violations.append({"sent_id": sid, "issue": "conditional_clause_dropped", "items": []})
        elif orig_any_cond and not rev_any_cond:
            warnings.append(f"{sid}: conditional/scope cue removed; verify scope restriction was preserved.")

        # 10. Minimal-edit quantitative audit & edit_type sanity
        edit_type = str(ed.get("edit_type", ""))
        metrics = compute_edit_metrics(orig, rev)
        sims.append(metrics["similarity"])
        if _norm_ws(orig) != _norm_ws(rev):
            modified_count += 1
            if len(diff_preview) < 40:
                diff_preview.append({
                    "sent_id": sid,
                    "edit_type": edit_type,
                    "similarity": metrics["similarity"],
                    "inline_diff": metrics["inline_diff"],
                })
            if metrics["orig_tokens"] >= 8 and metrics["similarity"] < 0.35:
                high_rewrite_sent_ids.append(sid)
                warnings.append(
                    f"{sid}: low token similarity ({metrics['similarity']:.2f}) indicates heavy rewrite; verify minimal-edit discipline."
                )
        else:
            unchanged_count += 1

        if _norm_ws(orig) != _norm_ws(rev) and edit_type == "unchanged_baseline":
            warnings.append(f"{sid}: text modified while edit_type is still 'unchanged_baseline'.")
        elif _norm_ws(orig) == _norm_ws(rev) and edit_type != "unchanged_baseline":
            warnings.append(f"{sid}: edit_type='{edit_type}' set but original and revised are identical.")
        if len(orig) >= 40:
            ratio = len(rev) / max(len(orig), 1)
            if ratio < 0.45 or ratio > 2.5:
                warnings.append(f"{sid}: edit length ratio {ratio:.2f}x violates minimal-edit guideline; review carefully.")

    if semantic_violations:
        errors.append(f"{len(semantic_violations)} semantic preservation violation(s) detected.")

    minimal_edit_summary = {
        "modified_count": modified_count,
        "unchanged_count": unchanged_count,
        "avg_similarity": round(sum(sims) / len(sims), 4) if sims else 1.0,
        "high_rewrite_sent_ids": high_rewrite_sent_ids[:20],
    }

    # Sentence-level glossary internal conflict & consistency sweep
    gloss = res.get("glossary", [])
    seen_canon: dict[str, str] = {}
    terminology_violations: list[dict[str, Any]] = []
    has_substantive_edits = any(
        e.get("edit_type") != "unchanged_baseline" or _norm_ws(str(e.get("original", ""))) != _norm_ws(str(e.get("revised", "")))
        for e in edits
    )

    for g in gloss:
        if not isinstance(g, dict):
            continue
        src_k = str(g.get("source_term") or g.get("canonical") or g.get("term") or "").strip().lower()
        tgt_v = str(g.get("target_term") or g.get("revised") or g.get("canonical") or "").strip()
        if src_k and tgt_v:
            if src_k in seen_canon and seen_canon[src_k] != tgt_v:
                errors.append(f"Glossary internal conflict for '{src_k}': {seen_canon[src_k]!r} vs {tgt_v!r}")
            seen_canon[src_k] = tgt_v

        if has_substantive_edits:
            issue_kind = str(g.get("issue", ""))
            is_locked = bool(g.get("locked")) or issue_kind == "case_glossary"
            canon_val = str(g.get("target_term") or g.get("canonical") or "").strip()
            variants_list = [str(v).strip() for v in g.get("variants", []) if str(v).strip()] if isinstance(g.get("variants"), list) else []
            case_only = (
                issue_kind == "spelling_or_case_variant"
                and len({v.lower() for v in variants_list}) <= 1
            )

            forbidden: list[str] = []
            if isinstance(g.get("forbidden_variants"), list):
                for v in g["forbidden_variants"]:
                    vs = str(v).strip()
                    if vs and vs not in forbidden:
                        forbidden.append(vs)
            raw_src = str(g.get("source_term", "")).strip()
            if raw_src and canon_val and raw_src.lower() != canon_val.lower() and raw_src not in forbidden:
                forbidden.append(raw_src)
            if is_locked and issue_kind != "acronym_defined":
                for v in variants_list:
                    if v and canon_val and v.lower() != canon_val.lower() and v not in forbidden:
                        forbidden.append(v)

            for bad in forbidden:
                if bad.lower() == canon_val.lower() and not case_only:
                    continue
                hit_sids = [
                    str(e.get("sent_id", "?"))
                    for e in edits
                    if term_present(_mask_term(str(e.get("revised", "")), canon_val, case_sensitive=case_only), bad, case_sensitive=case_only)
                ]
                in_polished = term_present(_mask_term(polished, canon_val, case_sensitive=case_only), bad, case_sensitive=case_only)
                if hit_sids or in_polished:
                    terminology_violations.append({
                        "canonical": canon_val or src_k,
                        "forbidden_found": bad,
                        "sent_ids": hit_sids,
                        "locked": is_locked,
                    })
                    loc = f" in {hit_sids}" if hit_sids else ""
                    if is_locked:
                        errors.append(f"Locked glossary term violated: found deprecated '{bad}' instead of '{canon_val}'{loc}.")
                    else:
                        warnings.append(f"Glossary variant '{bad}' remains{loc} (canonical: '{canon_val}').")

            if issue_kind in ("spelling_or_case_variant", "hyphenation_or_spacing_variant", "us_uk_spelling_variant"):
                variant_hits: dict[str, list[str]] = {}
                for v in variants_list:
                    sids_v = [
                        str(e.get("sent_id", "?"))
                        for e in edits
                        if term_present(str(e.get("revised", "")), v, case_sensitive=case_only)
                    ]
                    if sids_v or term_present(polished, v, case_sensitive=case_only):
                        variant_hits[v] = sids_v
                if len(variant_hits) > 1:
                    terminology_violations.append({
                        "canonical": canon_val,
                        "variants_remaining": sorted(variant_hits.keys()),
                        "variant_sent_ids": variant_hits,
                        "locked": False,
                    })
                    warnings.append(f"Unresolved terminology variants remain across sentences: {variant_hits}")

    # Register-aware post-polish check
    register = str(res.get("target_register") or cd.get("target_register") or "journal_article")
    reg_profile = REGISTER_PROFILES.get(register, REGISTER_PROFILES["journal_article"])
    register_violations: list[dict[str, Any]] = []
    if has_substantive_edits:
        for ed in edits:
            sid = str(ed.get("sent_id", "?"))
            rev = str(ed.get("revised", ""))
            if reg_profile.get("check_contractions"):
                ctrs = sorted(set(CONTRACTION_RE.findall(rev)))
                if ctrs:
                    register_violations.append({"sent_id": sid, "register": register, "issue": "informal_contraction", "items": ctrs})
                    warnings.append(f"{sid}: contraction(s) {ctrs} violate '{register}' register.")
            if reg_profile.get("check_promo_hype"):
                hypes = sorted(set(PROMO_HYPE_RE.findall(rev)))
                if hypes:
                    register_violations.append({"sent_id": sid, "register": register, "issue": "promotional_hype", "items": hypes})
                    warnings.append(f"{sid}: promotional phrasing {hypes} violates '{register}' register.")
            if reg_profile.get("check_exclamation") and re.search(r"[A-Za-z0-9\u4e00-\u9fff]!", rev):
                register_violations.append({"sent_id": sid, "register": register, "issue": "exclamation_mark", "items": ["!"]})
                warnings.append(f"{sid}: exclamation mark found in '{register}' register.")

        if register == "abstract":
            raw_wl = cd.get("word_limit") if cd.get("word_limit") is not None else cd.get("max_words")
            wl: int | None = None
            if isinstance(raw_wl, int) and raw_wl > 0:
                wl = raw_wl
            elif isinstance(raw_wl, str) and raw_wl.strip().isdigit() and int(raw_wl.strip()) > 0:
                wl = int(raw_wl.strip())
            if wl is not None:
                wc = count_academic_words(polished)
                if wc > wl:
                    register_violations.append({
                        "sent_id": "ALL",
                        "register": register,
                        "issue": "abstract_word_limit_exceeded",
                        "items": [f"{wc} > {wl}"],
                    })
                    warnings.append(f"Abstract length ({wc} words/chars) exceeds target word_limit ({wl}).")

    # Sync check between edits[].revised and polished_text
    if edits:
        expected_assembled = assemble_polished_text(edits, sents_meta or None)
        simple_joined = "\n".join(str(e.get("revised", "")).strip() for e in edits if str(e.get("revised", "")).strip())
        if _norm_ws(polished) not in (_norm_ws(expected_assembled), _norm_ws(simple_joined)):
            warnings.append("polished_text is out of sync with edits[].revised; run prepare_polish.py --mode sync.")

    # Acronym first-occurrence & order check on polished_text
    undefined_acrs = find_undefined_acronyms(polished, gloss if isinstance(gloss, list) else None)
    if undefined_acrs:
        warnings.append(f"Standalone acronym(s) without Full Name (ACR) definition: {undefined_acrs[:12]}")

    late_acrs = find_used_before_defined_acronyms(polished)
    if late_acrs:
        warnings.append(f"Acronym(s) used standalone before first definition: {late_acrs[:10]}")

    return {
        "ok": len(errors) == 0,
        "edits_checked": len(edits),
        "semantic_violations": semantic_violations[:50],
        "terminology_violations": terminology_violations[:30],
        "register_violations": register_violations[:30],
        "undefined_acronyms": undefined_acrs[:20],
        "minimal_edit_summary": minimal_edit_summary,
        "diff_preview": diff_preview,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify polished manuscript semantics, terminology, register, and edits.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--sentences-json", type=Path, default=Path("/app/work/sentences.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Fail on undefined acronyms as well as semantic/glossary errors.")
    parser.add_argument("--report-out", type=Path, default=None, help="Optional JSON path to persist full audit report.")
    parser.add_argument("--diff-md", type=Path, default=None, help="Optional Markdown path to persist human-readable diff table.")
    args = parser.parse_args()

    rep = verify_polish(args.case_json, args.sentences_json, args.result)
    if args.strict:
        res_obj = json.loads(args.result.read_text(encoding="utf-8")) if args.result.is_file() else {}
        if res_obj.get("status") == "in_progress":
            rep["ok"] = False
            rep["errors"].append("Strict mode: status is still 'in_progress'; finish edits and run prepare_polish.py --mode sync.")
        cd_obj = json.loads(args.case_json.read_text(encoding="utf-8")) if args.case_json.is_file() else {}
        if isinstance(cd_obj.get("output_contract"), dict):
            std_k = {"case_id", "status", "target_register", "language_profile", "sources", "glossary", "edits", "polished_text", "uncertainty", "change_records"}
            empty_custom = [ck for ck in cd_obj["output_contract"] if ck in res_obj and ck not in std_k and res_obj.get(ck) in ("", [], {}, None)]
            if empty_custom:
                rep["ok"] = False
                rep["errors"].append(f"Strict mode: empty custom output_contract fields {empty_custom}")
    if args.strict and rep["undefined_acronyms"]:
        rep["ok"] = False
        rep["errors"].append(f"Strict mode: undefined acronyms {rep['undefined_acronyms']}")

    if args.report_out is not None:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.diff_md is not None:
        args.diff_md.parent.mkdir(parents=True, exist_ok=True)
        args.diff_md.write_text(_render_diff_md(rep), encoding="utf-8")

    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
