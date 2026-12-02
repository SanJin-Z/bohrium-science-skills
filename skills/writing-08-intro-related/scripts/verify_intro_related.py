#!/usr/bin/env python3
"""Verify Intro & Related Work 4-pillar coverage, citation grounding, and overclaim discipline."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

BRACKET_SPAN_RE = re.compile(r"\[([^\[\]\n]{1,100})\](?!\()")
PAREN_CITE_RE = re.compile(
    r"\(([A-Z][A-Za-z\-]+(?:\s+et\s+al\.|\s+(?:&|and)\s+[A-Z][A-Za-z\-]+)?,\s*(?:19|20)\d{2}[a-z]?)\)"
)
OVERCLAIM_RE = re.compile(
    r"(?:\b(?:first\s+ever|first-ever|outperforms\s+all\s+(?:prior|existing)|"
    r"solves\s+completely|completely\s+solves|universally\s+(?:best|optimal|superior)|"
    r"proves\s+conclusively|definitively\s+solves|without\s+any\s+limitation)\b|"
    r"首次彻底解决|全面超越所有|绝对最优|史无前例|彻底解决所有)",
    re.I,
)
UNALIGNED_ANCHORS = {"", "pending", "tbd", "todo", "unverified", "none", "n/a"}


def _extract_citations(text: str, valid_labels: set[str]) -> list[str]:
    found: list[str] = []
    for m in BRACKET_SPAN_RE.finditer(text):
        inner = m.group(1).strip()
        if not inner or inner.startswith("evidence:") or inner.lower() == "x":
            continue
        candidate = f"[{inner}]"
        if candidate in valid_labels:
            found.append(candidate)
            continue
        if "," in inner or ";" in inner:
            tokens = [t.strip() for t in re.split(r"[,;]", inner) if t.strip()]
            if tokens and all(re.fullmatch(r"[A-Za-z0-9_.-]+", tok) for tok in tokens):
                for tok in tokens:
                    found.append(f"[{tok}]")
                continue
        if re.search(r"\b(?:19|20)\d{2}[a-z]?\b", inner) or re.fullmatch(r"[A-Za-z0-9_.-]+", inner):
            found.append(candidate)

    for m in PAREN_CITE_RE.finditer(text):
        inner = m.group(1).strip()
        paren_label = f"({inner})"
        bracket_label = f"[{inner}]"
        if paren_label in valid_labels:
            found.append(paren_label)
        elif bracket_label in valid_labels:
            found.append(bracket_label)
        else:
            found.append(paren_label)
    return found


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
    matrix_data: dict[str, Any] = {}
    if matrix_path.is_file():
        matrix_data = json.loads(matrix_path.read_text(encoding="utf-8"))
    if not cmap and matrix_data:
        cmap = matrix_data.get("citation_map", {})

    smat = res.get("synthesis_matrix")
    if not smat and matrix_data:
        smat = matrix_data.get("groups", {})
    method_families = len(smat) if isinstance(smat, dict) else 0
    if len(cmap) > 0 and method_families == 0:
        warnings.append("synthesis_matrix is empty despite supplied references.")

    valid_labels = {str(v.get("citation_label", "")) for v in cmap.values() if isinstance(v, dict)} | {
        f"[{k}]" for k in cmap
    }
    for v in cmap.values():
        if isinstance(v, dict) and v.get("authors") and v.get("year"):
            auth = str(v["authors"]).strip()
            yr = str(v["year"]).strip()
            valid_labels.add(f"({auth}, {yr})")
            valid_labels.add(f"[{auth}, {yr}]")
    valid_ref_ids = set(cmap.keys()) | valid_labels

    used_cites = _extract_citations(intro + "\n" + rw, valid_labels)
    hallucinated = [c for c in sorted(set(used_cites)) if (not valid_labels) or (c not in valid_labels)]
    if hallucinated:
        errors.append(f"Unverified/hallucinated citations in text: {hallucinated}")

    ungrounded_gaps: list[dict[str, Any]] = []
    for idx, g in enumerate(res.get("research_gaps", []), start=1):
        if not isinstance(g, dict):
            ungrounded_gaps.append({"gap_id": f"GAP_{idx:02d}", "derived_from_ref": g})
            continue
        gid = str(g.get("gap_id") or f"GAP_{idx:02d}")
        ref_val = g.get("derived_from_ref")
        ref_items = ref_val if isinstance(ref_val, list) else ([ref_val] if ref_val is not None else [])
        ref_strs = [str(x).strip() for x in ref_items if str(x).strip()]
        if not ref_strs or any((r not in valid_ref_ids and f"[{r}]" not in valid_ref_ids) for r in ref_strs):
            ungrounded_gaps.append({"gap_id": gid, "derived_from_ref": ref_val})
    if ungrounded_gaps:
        errors.append(f"Research gaps with missing or unverified derived_from_ref: {ungrounded_gaps}")

    overclaims = OVERCLAIM_RE.findall(intro + "\n" + rw)
    if overclaims:
        warnings.append(f"Unsupported superlative/overclaim phrasing detected: {overclaims}")

    unaligned_contribs: list[str] = []
    for idx, c in enumerate(res.get("contributions", []), start=1):
        if not isinstance(c, dict):
            unaligned_contribs.append(f"C{idx}")
            continue
        anchor = str(c.get("evidence_anchor") or "").strip().lower()
        if anchor in UNALIGNED_ANCHORS:
            unaligned_contribs.append(str(c.get("contrib_id") or f"C{idx}"))
    if unaligned_contribs:
        warnings.append(f"Contributions missing concrete evidence_anchor: {unaligned_contribs}")

    return {
        "ok": len(errors) == 0,
        "citations_used": len(set(used_cites)),
        "valid_references": len(cmap),
        "method_families": method_families,
        "hallucinated_citations": hallucinated,
        "ungrounded_gaps": ungrounded_gaps,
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
        if rep["overclaims"]:
            rep["errors"].append(f"Strict mode: overclaim phrasing detected: {rep['overclaims']}")
        if rep["unaligned_contributions"]:
            rep["errors"].append(
                f"Strict mode: unaligned contributions without concrete evidence_anchor: {rep['unaligned_contributions']}"
            )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
