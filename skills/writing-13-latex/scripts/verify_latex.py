#!/usr/bin/env python3
"""Verify LaTeX structural integrity, reference convergence, deliverables, and honest compile status."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

try:
    import difflib
except ImportError:
    difflib = None  # type: ignore[assignment]

PLACEHOLDER_MARKERS = ("[PENDING]", "TODO_FILL", "[scaffold_")
LEGIT_EMPTY_LIST_KEYS = {
    "uncertainty", "unresolved_refs", "unresolved_cites", "warnings",
    "overfull_hboxes", "errors", "missing_files", "missing_fonts",
    "root_cause_errors", "bib_errors", "undefined_refs_or_cites",
}


def _is_empty_or_placeholder(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        s = val.strip()
        return (not s) or any(m in s for m in PLACEHOLDER_MARKERS)
    if isinstance(val, list):
        if not val:
            return True
        return any(_is_empty_or_placeholder(x) for x in val if isinstance(x, str))
    if isinstance(val, dict):
        return len(val) == 0
    return False


def _build_suggestions(
    unresolved_refs: list[str],
    unresolved_cites: list[str],
    known_labels: list[str],
    known_bib_keys: list[str],
) -> dict[str, dict[str, list[str]]]:
    ref_sug: dict[str, list[str]] = {}
    cite_sug: dict[str, list[str]] = {}
    if difflib is not None and unresolved_refs and known_labels:
        for rk in unresolved_refs[:20]:
            matches = difflib.get_close_matches(rk, known_labels, n=3, cutoff=0.45)
            if matches:
                ref_sug[rk] = matches
    if difflib is not None and unresolved_cites and known_bib_keys:
        for ck in unresolved_cites[:20]:
            matches = difflib.get_close_matches(ck, known_bib_keys, n=3, cutoff=0.45)
            if matches:
                cite_sug[ck] = matches
    out: dict[str, dict[str, list[str]]] = {}
    if ref_sug:
        out["unresolved_refs"] = ref_sug
    if cite_sug:
        out["unresolved_cites"] = cite_sug
    return out


def verify_latex(
    case_path: Path,
    audit_path: Path,
    result_path: Path,
    strict: bool = False,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    out_dir = output_dir or result_path.parent

    if not result_path.is_file():
        return {
            "ok": False,
            "compiled": False,
            "checks": {},
            "unresolved_refs": [],
            "unresolved_cites": [],
            "suggestions": {},
            "errors": [f"Missing result.json: {result_path}"],
            "warnings": [],
        }

    res = json.loads(result_path.read_text(encoding="utf-8"))
    audit_data: dict[str, Any] = {}
    if audit_path.is_file():
        audit_data = json.loads(audit_path.read_text(encoding="utf-8"))
        audit_compiled = bool(audit_data.get("build_result", {}).get("compiled"))
        res_compiled = bool(res.get("build_result", {}).get("compiled"))
        if audit_compiled != res_compiled:
            errors.append(
                f"Audit/result compile mismatch: audit compiled={audit_compiled}, result compiled={res_compiled}."
            )

    case_data: dict[str, Any] = {}
    contract_missing: list[str] = []
    contract_empty: list[str] = []
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8"))
        if case_data.get("case_id") and res.get("case_id") != case_data["case_id"]:
            errors.append("case_id mismatch.")
        if isinstance(case_data.get("output_contract"), dict):
            contract_missing = [k for k in case_data["output_contract"] if k not in res]
            if contract_missing:
                errors.append(f"Missing output_contract keys: {contract_missing}")
            if strict:
                for k, schema_val in case_data["output_contract"].items():
                    if k not in res or k in LEGIT_EMPTY_LIST_KEYS:
                        continue
                    if isinstance(schema_val, list) and k in ("warnings", "uncertainty", "errors"):
                        continue
                    if _is_empty_or_placeholder(res.get(k)):
                        contract_empty.append(k)
                if contract_empty:
                    errors.append(f"Strict mode: declared output_contract fields are empty or placeholder: {contract_empty}")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    early_stop_ok = True
    if strict:
        status_val = str(res.get("status", "")).strip()
        if status_val == "in_progress":
            early_stop_ok = False
            errors.append("Strict mode: status='in_progress' (early stop after Step 1 inspect; edit sources and run --mode finalize).")
        raw_text = json.dumps(res, ensure_ascii=False)
        found_markers = [m for m in PLACEHOLDER_MARKERS if m in raw_text]
        if found_markers:
            early_stop_ok = False
            errors.append(f"Strict mode: untouched placeholder markers remain in result.json: {found_markers}")

    static = res.get("static_audit", {})
    build = res.get("build_result", {})

    if static.get("env_issues"):
        errors.append(f"Unbalanced LaTeX environments: {static['env_issues']}")
    if static.get("syntax_issues"):
        errors.append(f"Unbalanced braces or syntax errors: {static['syntax_issues']}")
    if static.get("missing_inputs"):
        errors.append(f"Missing \\input or bib targets: {static['missing_inputs']}")
    if static.get("missing_class_files"):
        warnings.append(f"Non-standard .cls not found locally: {static['missing_class_files']}")
    if static.get("duplicate_labels"):
        errors.append(f"Duplicate \\label definitions: {static['duplicate_labels']}")
    if static.get("math_issues"):
        errors.append(f"Unbalanced math delimiters: {static['math_issues']}")
    if static.get("bib_issues"):
        errors.append(f"BibTeX syntax or duplicate key errors: {static['bib_issues']}")
    if static.get("table_float_issues"):
        if strict:
            errors.append(f"Float \\label-before-\\caption errors: {static['table_float_issues']}")
        else:
            warnings.append(f"Float \\label-before-\\caption warnings: {static['table_float_issues']}")

    unresolved_refs = static.get("unresolved_refs", [])
    unresolved_cites = static.get("unresolved_cites", [])
    if unresolved_refs:
        errors.append(f"Unresolved \\ref keys: {unresolved_refs}")
    if unresolved_cites:
        errors.append(f"Unresolved \\cite keys: {unresolved_cites}")
    if static.get("pkg_issues"):
        warnings.append(f"Package/table warnings: {static['pkg_issues']}")
    if static.get("math_warnings"):
        warnings.append(f"Math style warnings: {static['math_warnings']}")
    if static.get("table_float_warnings"):
        warnings.append(f"Table/float warnings: {static['table_float_warnings']}")
    if static.get("missing_graphics"):
        warnings.append(f"Referenced graphics not found locally: {static['missing_graphics']}")

    known_labels = static.get("known_labels") or audit_data.get("static_audit", {}).get("known_labels", [])
    known_bib_keys = static.get("known_bib_keys") or audit_data.get("static_audit", {}).get("known_bib_keys", [])
    suggestions = _build_suggestions(unresolved_refs, unresolved_cites, known_labels, known_bib_keys)

    compiled_flag = bool(build.get("compiled"))
    convergence_ok = True
    if compiled_flag:
        pdf_rel = build.get("pdf_path")
        if not pdf_rel:
            errors.append("Inconsistent build_result: compiled=True but pdf_path is null.")
        elif not (out_dir / pdf_rel).is_file() or (out_dir / pdf_rel).stat().st_size == 0:
            errors.append(f"Inconsistent build_result: compiled=True but valid PDF missing at {pdf_rel}.")
        if build.get("root_cause_errors"):
            errors.append("Inconsistent build_result: compiled=True despite non-empty root_cause_errors.")
        if strict:
            if build.get("undefined_refs_or_cites"):
                convergence_ok = False
                errors.append(f"Strict mode: PDF compiled with unresolved references/citations: {build['undefined_refs_or_cites']}")
            if build.get("bib_errors"):
                convergence_ok = False
                errors.append(f"Strict mode: BibTeX/Biber errors during build: {build['bib_errors']}")
    else:
        if res.get("status") == "completed":
            errors.append("Inconsistent status: status='completed' requires compiled=True.")
        if build.get("engine") is None and strict:
            if not res.get("uncertainty"):
                errors.append("Strict mode: compiler unavailable (partial) requires non-empty uncertainty explanation.")
            warnings.append("No TeX compiler available in container; static verification passed in partial mode.")
        else:
            warnings.append("PDF was not compiled (compiler missing or build errors present); verify status='partial'.")

    deliverables_ok = True
    if strict:
        out_tex = [p for p in out_dir.rglob("*.tex") if p.is_file()] if out_dir.is_dir() else []
        if res.get("status") == "completed" and not out_tex:
            deliverables_ok = False
            errors.append(f"Strict mode: status='completed' requires editable .tex deliverables under {out_dir}.")
        if audit_path.is_file() and out_tex:
            audit_mtime = audit_path.stat().st_mtime
            out_bib = [p for p in out_dir.rglob("*.bib") if p.is_file()]
            newer = [p.name for p in (out_tex + out_bib) if p.stat().st_mtime > audit_mtime + 0.5]
            if newer:
                deliverables_ok = False
                errors.append(
                    f"Strict mode: source files modified after last audit ({newer}); re-run latex_build_audit.py --mode finalize."
                )

    build_instr = res.get("build_instructions")
    repro_ok = isinstance(build_instr, dict) and bool(build_instr.get("commands"))
    if not repro_ok:
        errors.append("Missing or empty build_instructions.commands.")

    static_ok = not any(
        [
            static.get("env_issues"),
            static.get("syntax_issues"),
            static.get("missing_inputs"),
            static.get("duplicate_labels"),
            static.get("math_issues"),
            static.get("bib_issues"),
            unresolved_refs,
            unresolved_cites,
            strict and bool(static.get("table_float_issues")),
        ]
    )

    checks = {
        "contract_completeness": "pass" if (not contract_missing and not contract_empty) else "fail",
        "early_stop_gate": "pass" if early_stop_ok else "fail",
        "static_integrity": "pass" if static_ok else "fail",
        "deliverables_and_freshness": "pass" if deliverables_ok else "fail",
        "build_and_convergence": "pass" if (convergence_ok and (compiled_flag or res.get("status") != "completed")) else "fail",
        "reproducibility_recipe": "pass" if repro_ok else "fail",
    }

    return {
        "ok": len(errors) == 0,
        "compiled": compiled_flag,
        "status": res.get("status"),
        "checks": checks,
        "unresolved_refs": unresolved_refs,
        "unresolved_cites": unresolved_cites,
        "suggestions": suggestions,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify LaTeX deliverables and audit consistency.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--audit", type=Path, default=Path("/app/work/latex_audit.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Enforce strict deliverable, freshness, convergence, and contract gates.")
    args = parser.parse_args()

    rep = verify_latex(args.case_json, args.audit, args.result, strict=args.strict, output_dir=args.output_dir)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
