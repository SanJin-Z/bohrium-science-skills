#!/usr/bin/env python3
"""Verify Methods & Experiments parameter alignment and flag ungrounded numbers."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NUM_RE = re.compile(r"\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b", re.I)


def verify_methods_exp(case_path: Path, facts_path: Path, result_path: Path) -> dict[str, Any]:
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

    facts: dict[str, Any] = {}
    if facts_path.is_file():
        facts = json.loads(facts_path.read_text(encoding="utf-8"))

    grounded_nums: set[str] = {"1", "2", "3", "4", "5"}
    for item in facts.get("parameters", []) + facts.get("metrics_observed", []) + facts.get("splits", []) + facts.get("seeds", []):
        for v in item.values():
            grounded_nums.update(NUM_RE.findall(str(v)))

    prose = str(res.get("methods_text", "")) + "\n" + str(res.get("experiments_text", ""))
    prose_nums = set(NUM_RE.findall(prose))
    ungrounded = sorted(n for n in prose_nums if n not in grounded_nums)
    if ungrounded and facts:
        warnings.append(f"Numbers in prose not directly found in exp_facts.json: {ungrounded[:10]}")

    for p in res.get("parameter_table", []):
        if not p.get("source"):
            errors.append(f"Parameter {p.get('name')} missing source file:line provenance.")

    # Table-vs-prose bi-directional alignment check
    table_prose_mismatches: list[dict[str, Any]] = []
    for p in res.get("parameter_table", []):
        pname = str(p.get("name", "")).strip()
        pval = str(p.get("value", "")).strip()
        if pname and pval and re.fullmatch(r"\d+(?:\.\d+)?(?:e[+-]?\d+)?", pval, re.I):
            for pm in re.finditer(r"\b" + re.escape(pname) + r"\s*(?:=|:|is|was)\s*(\d+(?:\.\d+)?(?:e[+-]?\d+)?)\b", prose, re.I):
                if pm.group(1).lower() != pval.lower():
                    table_prose_mismatches.append({"parameter": pname, "table_value": pval, "prose_value": pm.group(1)})
                    errors.append(f"Table-vs-prose mismatch for {pname}: table={pval} vs prose={pm.group(1)}")

    return {
        "ok": len(errors) == 0,
        "parameters_count": len(res.get("parameter_table", [])),
        "missing_confirmation_count": len(res.get("missing_for_author_confirmation", [])),
        "ungrounded_numbers": ungrounded[:10],
        "table_prose_mismatches": table_prose_mismatches,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Methods & Experiments provenance and alignment.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--facts", type=Path, default=Path("/app/work/exp_facts.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Fail if prose contains numeric values ungrounded in exp_facts.json.")
    args = parser.parse_args()

    rep = verify_methods_exp(args.case_json, args.facts, args.result)
    if args.strict and rep["ungrounded_numbers"]:
        rep["ok"] = False
        rep["errors"].append(f"Strict mode: ungrounded numbers detected in drafted prose: {rep['ungrounded_numbers']}")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
