#!/usr/bin/env python3
"""Verify LaTeX structural integrity, reference convergence, and honest compile status."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def verify_latex(case_path: Path, audit_path: Path, result_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    res = json.loads(result_path.read_text(encoding="utf-8"))
    if audit_path.is_file():
        audit_data = json.loads(audit_path.read_text(encoding="utf-8"))
        audit_compiled = bool(audit_data.get("build_result", {}).get("compiled"))
        res_compiled = bool(res.get("build_result", {}).get("compiled"))
        if audit_compiled != res_compiled:
            errors.append(
                f"Audit/result compile mismatch: audit compiled={audit_compiled}, result compiled={res_compiled}."
            )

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

    static = res.get("static_audit", {})
    build = res.get("build_result", {})

    if static.get("env_issues"):
        errors.append(f"Unbalanced LaTeX environments: {static['env_issues']}")
    if static.get("missing_inputs"):
        errors.append(f"Missing \\input targets: {static['missing_inputs']}")
    if static.get("missing_class_files"):
        warnings.append(f"Non-standard .cls not found locally: {static['missing_class_files']}")
    if static.get("duplicate_labels"):
        errors.append(f"Duplicate \\label definitions: {static['duplicate_labels']}")
    if static.get("math_issues"):
        errors.append(f"Unbalanced math delimiters: {static['math_issues']}")
    if static.get("unresolved_refs"):
        errors.append(f"Unresolved \\ref keys: {static['unresolved_refs']}")
    if static.get("unresolved_cites"):
        errors.append(f"Unresolved \\cite keys: {static['unresolved_cites']}")
    if static.get("pkg_issues"):
        warnings.append(f"Package ordering warnings: {static['pkg_issues']}")

    if build.get("compiled"):
        pdf_rel = build.get("pdf_path")
        if not pdf_rel:
            errors.append("Inconsistent build_result: compiled=True but pdf_path is null.")
        elif not (result_path.parent / pdf_rel).is_file():
            errors.append(f"Inconsistent build_result: compiled=True but PDF missing at {pdf_rel}.")
        if build.get("root_cause_errors"):
            errors.append("Inconsistent build_result: compiled=True despite non-empty root_cause_errors.")
    else:
        if res.get("status") == "completed":
            errors.append("Inconsistent status: status='completed' requires compiled=True.")
        warnings.append("PDF was not compiled (compiler missing or build errors present); verify status='partial'.")

    build_instr = res.get("build_instructions")
    if not isinstance(build_instr, dict) or not build_instr.get("commands"):
        errors.append("Missing or empty build_instructions.commands.")

    return {
        "ok": len(errors) == 0,
        "compiled": bool(build.get("compiled")),
        "unresolved_refs": static.get("unresolved_refs", []),
        "unresolved_cites": static.get("unresolved_cites", []),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify LaTeX deliverables and audit consistency.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--audit", type=Path, default=Path("/app/work/latex_audit.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    args = parser.parse_args()

    rep = verify_latex(args.case_json, args.audit, args.result)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
