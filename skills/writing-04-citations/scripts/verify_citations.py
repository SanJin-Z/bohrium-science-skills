#!/usr/bin/env python3
"""Verify bi-directional consistency, embedded ref-list sync, deduplication integrity, and claim alignment."""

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

from _citation_common import (  # noqa: E402
    LATEX_CITE_RE,
    assign_author_year_suffixes,
    audit_claim_citation_alignment,
    check_entry_metadata_sanity,
    clean_doi,
    extract_all_numeric_cite_keys,
    extract_author_year_mentions,
    norm_title,
    resolve_author_year,
    split_manuscript_and_refs,
)

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
STANDARD_CONTRACT_KEYS = {
    "case_id", "status", "sources", "uncertainty", "change_records",
    "synced_manuscript", "synced_bibliography", "formatted_bibliography",
    "bib_snapshot_sha256", "suggested_insertions", "deduplication_merges",
    "orphan_citations", "uncited_references", "edit_log", "suspected_duplicates",
}


def _norm_ref_display(text: str) -> str:
    return " ".join(re.sub(r"[*_]", "", text).split())


def verify_citations(case_path: Path, result_path: Path, strict: bool = False) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {
            "ok": False,
            "bibliography_count": 0,
            "cited_keys_count": 0,
            "orphans": [],
            "uncited": [],
            "bib_snapshot_sha256_valid": None,
            "suggested_insertions_count": 0,
            "duplicate_keys": [],
            "metadata_issues": [],
            "metadata_mismatches": [],
            "topic_mismatch_warnings": [],
            "embedded_refs_synced": None,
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
            for ck in cd["output_contract"]:
                if ck in res and ck not in STANDARD_CONTRACT_KEYS and res.get(ck) in ("", [], {}, None):
                    msg = f"Custom output_contract field '{ck}' is empty; populate it before finalizing."
                    (errors if strict else warnings).append(msg)

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    if res.get("status") == "in_progress":
        msg = "Status is 'in_progress'; complete citation insertions/review and run citation_manager.py --mode sync --finalize."
        (errors if strict else warnings).append(f"Strict mode: {msg}" if strict else msg)

    bib_sha = res.get("bib_snapshot_sha256")
    bib_sha_valid: bool | None = None
    if bib_sha is not None:
        bib_sha_valid = bool(isinstance(bib_sha, str) and SHA256_RE.match(bib_sha))
        if not bib_sha_valid:
            errors.append("Invalid bib_snapshot_sha256 format (expected 64 lowercase hex chars).")

    bib = res.get("synced_bibliography", [])
    fmt_bib = res.get("formatted_bibliography")
    if isinstance(fmt_bib, list) and len(fmt_bib) != len(bib):
        errors.append(
            f"formatted_bibliography length ({len(fmt_bib)}) "
            f"does not match synced_bibliography ({len(bib)})."
        )

    # Ensure year_disambig suffixes are populated for verification if not already present
    if bib and not any(isinstance(e, dict) and e.get("year_disambig") for e in bib):
        assign_author_year_suffixes(bib)

    raw_keys = [str(e.get("key")) for e in bib]
    dup_keys = sorted(k for k, cnt in Counter(raw_keys).items() if cnt > 1)
    if dup_keys:
        errors.append(f"Duplicate keys in synced_bibliography: {dup_keys}")

    bib_keys = set(raw_keys)
    entry_map = {str(e.get("key")): e for e in bib if isinstance(e, dict)}

    ms = str(res.get("synced_manuscript", ""))
    before_refs, ref_header, ref_block, after_refs = split_manuscript_and_refs(ms)
    combined_prose = f"{before_refs}\n{after_refs}".strip()

    # Check embedded reference section sync when present (ignoring harmless * / _ Markdown emphasis)
    embedded_refs_synced: bool | None = None
    if ref_header and isinstance(fmt_bib, list):
        expected_norm = _norm_ref_display("\n".join(str(x) for x in fmt_bib))
        actual_norm = _norm_ref_display(ref_block)
        embedded_refs_synced = expected_norm == actual_norm
        if not embedded_refs_synced:
            msg = "Embedded reference block in synced_manuscript is out of sync with formatted_bibliography. Run citation_manager.py --mode sync --finalize."
            (errors if strict else warnings).append(msg)

    cited_keys: list[str] = []
    cited_keys.extend(extract_all_numeric_cite_keys(combined_prose))
    for grp in LATEX_CITE_RE.findall(combined_prose):
        cited_keys.extend(k.strip() for k in grp.split(",") if k.strip())

    ay_orphans: list[str] = []
    for m in extract_author_year_mentions(combined_prose):
        matched = resolve_author_year(m["surname"], m["year"], bib)
        if not matched:
            ay_orphans.append(m["raw"])
        else:
            cited_keys.append(matched[0])

    orphans = sorted((set(cited_keys) - bib_keys) | set(ay_orphans))
    if orphans:
        errors.append(f"Unresolved in-text citations: {orphans}")

    uncited = sorted(bib_keys - set(cited_keys))
    if uncited:
        warnings.append(f"Uncited bibliography entries: {uncited}")

    # Residual duplicate DOIs / (norm_title, year) in synced_bibliography
    seen_dois: dict[str, str] = {}
    seen_tys: dict[tuple[str, str], str] = {}
    residual_dups: list[str] = []
    for e in bib:
        k = str(e.get("key", "?"))
        d = clean_doi(e.get("doi", "")).lower()
        if d:
            if d in seen_dois:
                residual_dups.append(f"DOI {d}: {seen_dois[d]} vs {k}")
            seen_dois[d] = k
        nt = norm_title(e.get("title", ""))
        yr = str(e.get("year", "")).strip()
        if nt and yr:
            if (nt, yr) in seen_tys:
                residual_dups.append(f"Title+Year ({yr}): {seen_tys[(nt, yr)]} vs {k}")
            seen_tys[(nt, yr)] = k

    if residual_dups:
        msg = f"Residual duplicate bibliography records: {residual_dups[:10]}. Merge or disambiguate keys via citation_manager.py --mode sync --finalize."
        (errors if strict else warnings).append(msg)

    reported_unc_pairs = {
        (str(u.get("issue", "")), str(u.get("key", "")))
        for u in (res.get("uncertainty") or [])
        if isinstance(u, dict)
    }
    metadata_issues = check_entry_metadata_sanity(bib)
    if metadata_issues:
        unreported_meta = [m for m in metadata_issues if (str(m.get("issue", "")), str(m.get("key", ""))) not in reported_unc_pairs]
        reported_meta = [m for m in metadata_issues if (str(m.get("issue", "")), str(m.get("key", ""))) in reported_unc_pairs]
        if reported_meta:
            warnings.append(f"Reported metadata anomalies in uncertainty: {reported_meta[:10]}")
        if unreported_meta:
            msg = f"Unreported metadata anomalies: {unreported_meta[:10]}. Document genuine source metadata anomalies in uncertainty rather than fabricating values."
            (errors if strict else warnings).append(msg)

    metadata_mismatches, claim_audit = audit_claim_citation_alignment(combined_prose, entry_map)
    if metadata_mismatches:
        msg = f"Prose-vs-citation metadata mismatches: {metadata_mismatches[:10]}. Verify cited key matches narrative author/year."
        (errors if strict else warnings).append(msg)

    topic_mismatch_warnings = [c for c in claim_audit if c.get("support_level") == "potential_topic_mismatch"]
    if topic_mismatch_warnings:
        warnings.append(f"{len(topic_mismatch_warnings)} cited sentence(s) show zero topical keyword overlap with cited entry metadata.")

    non_ay_cited = [k for k in cited_keys if k in bib_keys]
    if bib and all(k.isdigit() for k in bib_keys) and (not non_ay_cited or all(k.isdigit() for k in non_ay_cited)):
        expected_nums = {str(i) for i in range(1, len(bib) + 1)}
        if bib_keys != expected_nums:
            msg = f"Non-contiguous numeric bibliography keys: {sorted(bib_keys)} vs expected 1..{len(bib)}. Run citation_manager.py --mode sync --renumber --finalize."
            (errors if strict else warnings).append(msg)

    suggested = res.get("suggested_insertions", [])
    suggested_count = len(suggested) if isinstance(suggested, list) else 0

    return {
        "ok": len(errors) == 0,
        "bibliography_count": len(bib),
        "cited_keys_count": len(set(cited_keys)),
        "orphans": orphans,
        "uncited": uncited,
        "bib_snapshot_sha256_valid": bib_sha_valid,
        "suggested_insertions_count": suggested_count,
        "duplicate_keys": dup_keys,
        "metadata_issues": metadata_issues,
        "metadata_mismatches": metadata_mismatches,
        "topic_mismatch_warnings": topic_mismatch_warnings[:15],
        "embedded_refs_synced": embedded_refs_synced,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify citation-bibliography bi-directional sync.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Promote duplicate, metadata, contiguity, sync, and mismatch warnings to errors.")
    parser.add_argument("--report-out", type=Path, default=None, help="Optional JSON path to persist audit report.")
    args = parser.parse_args()

    rep = verify_citations(args.case_json, args.result, strict=args.strict)
    if args.report_out is not None:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
