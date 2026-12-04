#!/usr/bin/env python3
"""Independently verify parsing, case completion, and source evidence."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _pdf_common import (
    case_specific_fields,
    empty_value,
    normalize_for_match,
    normalize_output_contract,
)

REQUIRED_AUDIT_KEYS = ("case_id", "status", "sources", "uncertainty", "change_records")
VALID_CASE_STATUSES = {"complete", "incomplete", "blocked", "failed"}
TERMINAL_MISSING_REASONS = {
    "not_reported_in_source", "unreadable_source", "not_applicable", "missing_source",
    "parse_failed", "encrypted_source", "insufficient_evidence", "unresolved_source_conflict",
}
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?"
)
CITATION_RE = re.compile(r"\[\[?p\.?\s*\d+(?:\s+[^\]]+)?\s*\]?\]?", re.I)


def _anchor_matches_page(snippet: str, page_text: str) -> bool:
    """Allow prefixes for generated headings/previews, not for answer evidence."""
    norm_snippet = normalize_for_match(snippet)
    if len(norm_snippet) < 6:
        return True
    norm_page = normalize_for_match(page_text)
    probe = norm_snippet[:60]
    if probe in norm_page:
        return True
    return bool(len(norm_snippet) >= 32 and norm_snippet[:32] in norm_page)


def _exact_quote_matches(quote: str, source_text: str) -> bool:
    normalized = normalize_for_match(quote)
    return len(normalized) >= 6 and normalized in normalize_for_match(source_text)


def _flatten_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, dict):
        return " ".join(_flatten_text(v) for v in value.values())
    if isinstance(value, list):
        return " ".join(_flatten_text(v) for v in value)
    return ""


def _number_key(token: str) -> str | None:
    try:
        return str(Decimal(token.replace(",", "")).normalize())
    except InvalidOperation:
        return None


def _numbers(text: str) -> set[str]:
    # Page/block citations are locators, not scientific claims requiring provenance.
    cleaned = CITATION_RE.sub(" ", text)
    return {
        key for token in NUMBER_RE.findall(cleaned)
        if (key := _number_key(token)) is not None
    }


def verify_result(case_path: Path, pages_path: Path, result_path: Path) -> dict[str, Any]:
    """Return structural, answer-evidence, numeric-provenance, and status checks."""
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result file: {result_path}"], "warnings": []}
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Invalid JSON in {result_path}: {exc}"], "warnings": []}

    case_data: dict[str, Any] = {}
    contract: dict[str, Any] = {}
    if case_path.is_file():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid case JSON: {exc}")
        expected_id = case_data.get("case_id")
        if expected_id and result.get("case_id") != expected_id:
            errors.append(f"case_id mismatch: got {result.get('case_id')!r}, expected {expected_id!r}")
        raw_contract = case_data.get("output_contract")
        if raw_contract is None:
            warnings.append("output_contract is absent from case.json; verifying structural & audit fields only.")
        elif isinstance(raw_contract, (dict, list)):
            contract = normalize_output_contract(raw_contract)
            missing_contract = [k for k in contract if k not in result]
            if missing_contract:
                errors.append(f"Missing output_contract keys: {missing_contract}")
        else:
            errors.append("output_contract must be an object or list of field names.")

    for key in REQUIRED_AUDIT_KEYS:
        if key not in result:
            errors.append(f"Missing required audit key: {key}")
    if result.get("status") not in ("completed", "partial", "failed"):
        errors.append(f"Invalid status value: {result.get('status')!r}")
    if result.get("parse_status", result.get("status")) not in ("completed", "partial", "failed"):
        errors.append(f"Invalid parse_status value: {result.get('parse_status')!r}")
    if result.get("case_status") not in VALID_CASE_STATUSES:
        errors.append(f"Invalid case_status value: {result.get('case_status')!r}")
    if not isinstance(result.get("sources"), list) or not result.get("sources"):
        warnings.append("sources list is empty.")

    pages_by_no: dict[int, str] = {}
    blocks_by_id: dict[str, dict[str, Any]] = {}
    if pages_path.is_file():
        try:
            pages_obj = json.loads(pages_path.read_text(encoding="utf-8"))
            for page in pages_obj.get("pages", []):
                page_no = int(page["page"])
                pages_by_no[page_no] = page.get("text", "")
                for block in page.get("blocks", []):
                    if block.get("block_id"):
                        blocks_by_id[str(block["block_id"])] = {
                            **block,
                            "page": page_no,
                            "page_text": page.get("text", ""),
                        }
        except Exception as exc:
            errors.append(f"Invalid pages JSON: {exc}")

    total_anchors = 0
    matched_anchors = 0
    mismatches: list[dict[str, Any]] = []
    if pages_by_no:
        max_page = max(pages_by_no)
        for sec in result.get("sections", []):
            p_start = sec.get("page_start")
            if not isinstance(p_start, int) or not (1 <= p_start <= max_page):
                errors.append(f"Invalid section page_start: {sec.get('id')} -> {p_start}")
                continue
            heading = sec.get("heading", "")
            if heading and sec.get("id") != "SEC_000":
                total_anchors += 1
                if _anchor_matches_page(heading, pages_by_no[p_start]):
                    matched_anchors += 1
                else:
                    mismatches.append({"type": "section", "id": sec.get("id"), "page": p_start, "snippet": heading[:80]})

        for kind, records, text_key in (
            ("figure", result.get("figures", []), "caption"),
            ("equation", result.get("equations", []), "text"),
            ("table", result.get("tables", []), "caption"),
        ):
            for record in records:
                pno = record.get("page")
                if not isinstance(pno, int) or not (1 <= pno <= max_page):
                    errors.append(f"Invalid {kind} page: {record.get('id')} -> {pno}")
                    continue
                text = record.get(text_key, "")
                if text:
                    total_anchors += 1
                    if _anchor_matches_page(text, pages_by_no[pno]):
                        matched_anchors += 1
                    else:
                        mismatches.append({"type": kind, "id": record.get("id"), "page": pno, "snippet": text[:80]})

        for fn_idx, footnote in enumerate(result.get("footnotes", []), start=1):
            pno = footnote.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= max_page):
                errors.append(f"Invalid footnote page: index={fn_idx} -> {pno}")
        for ref_idx, reference in enumerate(result.get("references", []), start=1):
            pno = reference.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= max_page):
                errors.append(f"Invalid reference page: index={reference.get('index', ref_idx)} -> {pno}")
    elif result.get("parse_status", result.get("status")) == "completed":
        errors.append("parse_status is 'completed' but pages.json has 0 extracted pages.")

    hit_rate = round(matched_anchors / total_anchors, 4) if total_anchors else 1.0
    if total_anchors > 0 and hit_rate < 0.85:
        errors.append(f"Anchor verification hit rate too low: {hit_rate} ({matched_anchors}/{total_anchors})")
    elif mismatches:
        warnings.append(f"{len(mismatches)} minor anchor mismatch(es) detected.")

    missing_info = result.get("missing_information", [])
    if not isinstance(missing_info, list):
        errors.append("missing_information must be a list.")
        missing_info = []
    missing_by_field: dict[str, list[dict[str, Any]]] = {}
    for item in missing_info:
        if isinstance(item, dict) and item.get("field"):
            missing_by_field.setdefault(str(item["field"]), []).append(item)

    evidence = result.get("evidence", [])
    if not isinstance(evidence, list):
        errors.append("evidence must be a list of field/page/block_id/bbox/quote records.")
        evidence = []
    evidence_by_field: dict[str, list[dict[str, Any]]] = {}
    evidence_checked = 0
    for index, item in enumerate(evidence, start=1):
        if not isinstance(item, dict):
            errors.append(f"Evidence #{index} is not an object.")
            continue
        field = str(item.get("field", "")).strip()
        page = item.get("page")
        quote = item.get("quote", "")
        block_id = str(item.get("block_id", "")).strip()
        if not field or not isinstance(page, int) or not isinstance(quote, str):
            errors.append(f"Evidence #{index} requires field, integer page, and quote.")
            continue
        source_text = pages_by_no.get(page)
        if source_text is None:
            errors.append(f"Evidence #{index} ({field}) has invalid page {page}.")
            continue
        if block_id:
            block = blocks_by_id.get(block_id)
            if not block:
                errors.append(f"Evidence #{index} ({field}) has unknown block_id {block_id}.")
                continue
            if block.get("page") != page:
                errors.append(f"Evidence #{index} ({field}) block/page mismatch for {block_id}.")
                continue
            source_text = block.get("text", "")
        if not _exact_quote_matches(quote, source_text):
            errors.append(f"Evidence #{index} ({field}) quote does not exactly match the cited source block/page.")
            continue
        evidence_checked += 1
        evidence_by_field.setdefault(field, []).append(item)

    answer_fields = case_specific_fields(contract)
    blocked_fields: list[str] = []
    for field in answer_fields:
        value = result.get(field)
        if empty_value(value):
            reasons = missing_by_field.get(field, [])
            terminal_reasons = [
                item for item in reasons
                if item.get("reason") in TERMINAL_MISSING_REASONS
                and isinstance(item.get("detail"), str) and item["detail"].strip()
            ]
            if terminal_reasons:
                blocked_fields.append(field)
            else:
                errors.append(f"Case field {field!r} is unanswered; provide a real answer or a terminal missing-information reason.")
            continue

        field_evidence = evidence_by_field.get(field, [])
        if not field_evidence:
            errors.append(f"Case field {field!r} has no valid source evidence.")
        if isinstance(value, str):
            abstract = result.get("document", {}).get("abstract", "")
            if abstract and normalize_for_match(value) == normalize_for_match(abstract):
                errors.append(f"Case field {field!r} duplicates the abstract instead of answering the case question.")
        answer_numbers = _numbers(_flatten_text(value))
        evidence_numbers = _numbers(" ".join(str(item.get("quote", "")) for item in field_evidence))
        untraceable = sorted(answer_numbers - evidence_numbers)
        if untraceable:
            errors.append(f"Case field {field!r} contains numbers absent from its evidence quotes: {untraceable}")

    for field in contract:
        if field not in answer_fields and empty_value(result.get(field)) and field != "uncertainty":
            warnings.append(f"Structural contract field {field!r} is empty; confirm that this reflects the source.")

    parse_status = result.get("parse_status", result.get("status", "partial"))
    ok = not errors
    if parse_status == "failed":
        case_status = "failed"
    elif not ok:
        case_status = "incomplete"
    elif blocked_fields:
        case_status = "blocked"
    else:
        case_status = "complete"
    status = (
        "failed" if parse_status == "failed"
        else "completed" if case_status == "complete" and parse_status == "completed"
        else "partial"
    )

    return {
        "ok": ok,
        "case_id": result.get("case_id"),
        "status": status,
        "parse_status": parse_status,
        "case_status": case_status,
        "blocked_fields": blocked_fields,
        "case_fields": answer_fields,
        "anchors_checked": total_anchors,
        "anchors_matched": matched_anchors,
        "anchor_hit_rate": hit_rate,
        "evidence_checked": evidence_checked,
        "mismatches": mismatches[:10],
        "errors": errors,
        "warnings": warnings,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def apply_verification(result: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Make status a consequence of verification and persist the actual checks."""
    result["parse_status"] = report.get("parse_status", result.get("parse_status", "partial"))
    result["case_status"] = report.get("case_status", "incomplete")
    result["status"] = report.get("status", "partial")
    result["verification"] = report
    records = result.get("change_records", [])
    if not isinstance(records, list):
        records = []
    records = [r for r in records if not isinstance(r, dict) or r.get("step") != "verify_result"]
    records.append({
        "step": "verify_result",
        "action": "independent_contract_and_evidence_verification",
        "timestamp_utc": report.get("timestamp_utc"),
        "summary": (
            f"ok={report.get('ok')}; case_status={report.get('case_status')}; "
            f"anchors={report.get('anchors_matched')}/{report.get('anchors_checked')}; "
            f"evidence={report.get('evidence_checked')}; errors={len(report.get('errors', []))}."
        ),
    })
    result["change_records"] = records
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify result.json contract, case answers, and evidence.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/pages.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--no-write", action="store_true", help="Do not update result.json; print the report only.")
    args = parser.parse_args()

    report = verify_result(args.case_json, args.pages_json, args.result)
    if args.result.is_file() and not args.no_write:
        try:
            result = json.loads(args.result.read_text(encoding="utf-8"))
        except Exception:
            result = None
        if isinstance(result, dict):
            apply_verification(result, report)
            args.result.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_path = args.report or (args.result.parent / "verification.json" if args.result.parent else None)
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
