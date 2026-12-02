#!/usr/bin/env python3
"""Verify Methods & Experiments parameter alignment, conflict disclosure, and ungrounded numbers."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NUM_RE = re.compile(r"\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b", re.I)
NUMERIC_FULL_RE = re.compile(r"\d+(?:\.\d+)?(?:e[+-]?\d+)?", re.I)


def _norm_param_name(name: str) -> str:
    nk = name.strip().lower().replace("-", "_")
    if nk == "lr":
        return "learning_rate"
    if nk == "epoch":
        return "epochs"
    return nk


def _canonical_num(val: str) -> str:
    s = val.strip().strip("%")
    try:
        return f"{float(s):.12g}"
    except ValueError:
        return s.lower()


def _num_equal(a: str, b: str) -> bool:
    return _canonical_num(a) == _canonical_num(b)


def _aliases_for_param(norm_name: str, raw_names: set[str]) -> list[str]:
    aliases = {norm_name, norm_name.replace("_", "-"), norm_name.replace("_", " ")}
    for rn in raw_names:
        aliases.add(rn)
        aliases.add(rn.replace("_", "-"))
        aliases.add(rn.replace("-", "_"))
    if norm_name == "learning_rate":
        aliases.update({"lr", "learning rate"})
    elif norm_name == "epochs":
        aliases.update({"epoch"})
    return sorted(aliases, key=len, reverse=True)


def _collect_nums(obj: Any, target: set[str]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_nums(v, target)
    elif isinstance(obj, list):
        for v in obj:
            _collect_nums(v, target)
    elif obj is not None:
        target.update(NUM_RE.findall(str(obj)))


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
    for key in ("parameters", "metrics_observed", "splits", "seeds", "commands", "baselines", "parameter_conflicts"):
        _collect_nums(facts.get(key, []), grounded_nums)

    prose = str(res.get("methods_text", "")) + "\n" + str(res.get("experiments_text", ""))
    prose_nums = set(NUM_RE.findall(prose))
    ungrounded = sorted(n for n in prose_nums if n not in grounded_nums)
    if ungrounded and facts:
        warnings.append(f"Numbers in prose not directly found in exp_facts.json: {ungrounded[:10]}")

    table_vals_by_norm: dict[str, list[str]] = {}
    raw_names_by_norm: dict[str, set[str]] = {}

    for p in res.get("parameter_table", []):
        src = str(p.get("source", "")).strip()
        if not src:
            errors.append(f"Parameter {p.get('name')} missing source file:line provenance.")
        elif ":" not in src:
            warnings.append(f"Parameter {p.get('name')} source '{src}' lacks ':line' locator.")

        pname = str(p.get("name", "")).strip()
        pval = str(p.get("value", "")).strip()
        if pname and pval and NUMERIC_FULL_RE.fullmatch(pval):
            nk = _norm_param_name(pname)
            table_vals_by_norm.setdefault(nk, []).append(pval)
            raw_names_by_norm.setdefault(nk, set()).add(pname)

    # Check table numeric values against extracted facts when facts exist
    if facts:
        fact_vals_by_norm: dict[str, list[str]] = {}
        for fp in facts.get("parameters", []):
            fp_name = str(fp.get("name", "")).strip()
            fp_val = str(fp.get("value", "")).strip()
            if fp_name and fp_val and NUMERIC_FULL_RE.fullmatch(fp_val):
                fact_vals_by_norm.setdefault(_norm_param_name(fp_name), []).append(fp_val)
        for nk, tvals in table_vals_by_norm.items():
            fvals = fact_vals_by_norm.get(nk, [])
            if fvals:
                for tv in tvals:
                    if not any(_num_equal(tv, fv) for fv in fvals):
                        warnings.append(f"parameter_table value {nk}={tv} not found in exp_facts.json ({fvals}).")

    # Verify cross-file parameter conflicts are disclosed in uncertainty/parameter_conflicts
    disclosed_conflicts = {
        _norm_param_name(str(u.get("parameter", "")))
        for u in res.get("uncertainty", [])
        if isinstance(u, dict) and u.get("issue") == "parameter_conflict" and u.get("parameter")
    } | {
        _norm_param_name(str(c.get("parameter", "")))
        for c in res.get("parameter_conflicts", [])
        if isinstance(c, dict) and c.get("parameter")
    }
    for nk, tvals in table_vals_by_norm.items():
        distinct = {_canonical_num(v) for v in tvals}
        if len(distinct) > 1 and nk not in disclosed_conflicts:
            errors.append(f"Conflicting values for {nk} ({sorted(set(tvals))}) not disclosed in uncertainty/parameter_conflicts.")

    # Bidirectional check 1: parameter_table vs prose
    table_prose_mismatches: list[dict[str, Any]] = []
    seen_mismatches: set[tuple[str, str]] = set()
    for nk, tvals in table_vals_by_norm.items():
        aliases = _aliases_for_param(nk, raw_names_by_norm.get(nk, set()))
        alias_pat = "|".join(re.escape(a) for a in aliases)
        pat = re.compile(
            rf"(?<![A-Za-z0-9_])(?:{alias_pat})\s*(?:=|:|is|was|of|set to)\s*(\d+(?:\.\d+)?(?:e[+-]?\d+)?)\b",
            re.I,
        )
        for pm in pat.finditer(prose):
            prose_val = pm.group(1)
            if not any(_num_equal(prose_val, tv) for tv in tvals):
                mkey = (nk, prose_val.lower())
                if mkey not in seen_mismatches:
                    seen_mismatches.add(mkey)
                    table_prose_mismatches.append({
                        "parameter": nk,
                        "table_values": sorted(set(tvals)),
                        "prose_value": prose_val,
                    })
                    errors.append(f"Table-vs-prose mismatch for {nk}: table={sorted(set(tvals))} vs prose={prose_val}")

    # Bidirectional check 2: observed metrics (e.g. chart/log metrics) vs prose
    metrics_by_name: dict[str, list[str]] = {}
    for m in facts.get("metrics_observed", []):
        mname = str(m.get("metric", "")).strip().lower()
        mval = str(m.get("value", "")).strip()
        if mname and mval and NUMERIC_FULL_RE.fullmatch(mval.rstrip("%")):
            metrics_by_name.setdefault(mname, []).append(mval)
    for mname, mvals in metrics_by_name.items():
        pat = re.compile(
            rf"\b{re.escape(mname)}\s*(?:=|:|is|was|of)\s*(\d+(?:\.\d+)?%?)\b",
            re.I,
        )
        for mm in pat.finditer(prose):
            prose_val = mm.group(1)
            if not any(_num_equal(prose_val, mv) for mv in mvals):
                mkey = (f"metric:{mname}", prose_val.lower())
                if mkey not in seen_mismatches:
                    seen_mismatches.add(mkey)
                    table_prose_mismatches.append({
                        "metric": mname,
                        "observed_values": sorted(set(mvals)),
                        "prose_value": prose_val,
                    })
                    errors.append(f"Metric-vs-prose mismatch for {mname}: observed={sorted(set(mvals))} vs prose={prose_val}")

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
