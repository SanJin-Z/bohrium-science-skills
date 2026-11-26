#!/usr/bin/env python3
"""Verify Intro & Related Work 4-pillar coverage, citation grounding, and overclaim discipline."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

CITE_TOKEN_RE = re.compile(r"\[([A-Za-z0-9_.-]+)\]")
OVERCLAIM_RE = re.compile(r"\b(?:first\s+ever|outperforms\s+all\s+prior|solves\s+completely|universally\s+best)\b", re.I)


def verify_intro_related(case_path: Path, matrix_path: Path, result_path: Path) -> dict[str, Any]:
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

    intro = str(res.get("introduction_text", ""))
    rw = str(res.get("related_work_text", ""))
    if not intro.strip() or not rw.strip():
        errors.append("Both introduction_text and related_work_text must be non-empty.")

    if not res.get("research_gaps"):
        warnings.append("research_gaps list is empty.")
    if not res.get("contributions"):
        warnings.append("contributions list is empty.")

    cmap = res.get("citation_map", {})
    if not cmap and matrix_path.is_file():
        cmap = json.loads(matrix_path.read_text(encoding="utf-8")).get("citation_map", {})

    valid_labels = {str(v.get("citation_label", "")) for v in cmap.values()} | {f"[{k}]" for k in cmap}
    used_cites = [f"[{m}]" for m in CITE_TOKEN_RE.findall(intro + "\n" + rw) if not m.startswith("evidence:")]
    hallucinated = [c for c in sorted(set(used_cites)) if (not valid_labels) or (c not in valid_labels)]
    if hallucinated:
        errors.append(f"Unverified/hallucinated citations in text: {hallucinated}")

    overclaims = OVERCLAIM_RE.findall(intro + "\n" + rw)
    if overclaims:
        warnings.append(f"Unsupported superlative/overclaim phrasing detected: {overclaims}")

    unaligned_contribs = [
        c.get("contrib_id", "?")
        for c in res.get("contributions", [])
        if not str(c.get("evidence_anchor", "")).strip() or str(c.get("evidence_anchor", "")).strip() == "pending"
    ]
    if unaligned_contribs:
        warnings.append(f"Contributions missing concrete evidence_anchor: {unaligned_contribs}")

    return {
        "ok": len(errors) == 0,
        "citations_used": len(set(used_cites)),
        "valid_references": len(cmap),
        "hallucinated_citations": hallucinated,
        "overclaims": overclaims,
        "unaligned_contributions": unaligned_contribs,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Intro & Related Work draft.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--matrix", type=Path, default=Path("/app/work/synthesis_matrix.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Fail on overclaim phrasing or unaligned contributions.")
    args = parser.parse_args()

    rep = verify_intro_related(args.case_json, args.matrix, args.result)
    if args.strict and (rep["overclaims"] or rep["unaligned_contributions"]):
        rep["ok"] = False
        rep["errors"].append("Strict mode: overclaim or unaligned contribution detected.")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
