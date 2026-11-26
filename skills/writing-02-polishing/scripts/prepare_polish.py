#!/usr/bin/env python3
"""Split manuscript into indexed sentences, detect terminology drift, and record invariants."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NUM_UNIT_RE = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:[.,]\d+)?%?")
CITE_RE = re.compile(r"(\[\d+(?:\s*[-,]\s*\d+)*\]|\\cite[pt]?\{[^}]+\}|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?\))")
REF_RE = re.compile(r"\b(?:Table|Fig\.?|Figure|Eq\.?|Equation|Section|Sec\.?)\s*\d+|表\s*\d+|图\s*\d+|式\s*[（(]\d+[)）]", re.I)
HEDGE_WEAK_RE = re.compile(r"\b(?:may|might|could|suggests?|indicates?|appears?|possibly|likely|tentatively)\b|可能|提示|倾向于|表明", re.I)
HEDGE_STRONG_RE = re.compile(r"\b(?:proves?|undoubtedly|definitely|always|never|guarantees?|certainly)\b|必定|绝对|毫无疑问", re.I)
NEG_RE = re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|can't)\b|不|未|无|没有|并非", re.I)
ACR_RE = re.compile(r"([\u4e00-\u9fff]{2,16}|\b[A-Z][A-Za-z0-9-]{2,}(?:\s+[A-Za-z0-9-]+){1,4})\s*[(（]([A-Z][A-Z0-9-]{1,10})[)）]")
TERM_VAR_RE = re.compile(r"\b([a-zA-Z]+(?:-[a-zA-Z]+)+|[A-Z][a-z]+(?:\s+[A-Z]?[a-z]+){1,2})\b")
ABBREV_END_RE = re.compile(r"\b(?:Fig|Eq|Sec|Tab|Ref|et\s+al|e\.g|i\.e|vs|Dr|Prof|No|Vol)\.$", re.I)
CLOSING_START_RE = re.compile(r"^[”’」』）)\]]")
CITE_START_RE = re.compile(r"^\[\d")


def _load_manuscript(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> tuple[str, list[str]]:
    if explicit and explicit.is_file():
        return explicit.read_text(encoding="utf-8", errors="replace"), [str(explicit)]
    for k in ("text", "manuscript", "draft", "content"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            return v, ["case.json:" + k]
    for k in ("manuscript_path", "input_path", "text_path", "file_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            p = Path(v.strip())
            if not p.is_absolute():
                p = base_dir / p
            if p.is_file():
                return p.read_text(encoding="utf-8", errors="replace"), [str(p)]
    if base_dir.is_dir():
        for ext in ("*.md", "*.txt", "*.tex"):
            for p in sorted(base_dir.glob(ext)):
                if p.name != "task.md":
                    return p.read_text(encoding="utf-8", errors="replace"), [str(p)]
    return "", []


def _split_sentences(text: str) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    current_sec = "Main"
    for para_idx, para in enumerate(re.split(r"\n\s*\n", text.strip()), start=1):
        para = para.strip()
        if not para:
            continue
        if para.startswith("#") or (len(para) < 70 and "\n" not in para and not para.endswith((".", "。"))):
            current_sec = para.lstrip("# ").strip()
        flat = re.sub(r"\s+", " ", para)
        raw_parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|(?<=[。！？])\s*", flat) if p.strip()]
        merged_parts: list[str] = []
        for part in raw_parts:
            if merged_parts and CLOSING_START_RE.match(part):
                merged_parts[-1] = merged_parts[-1] + part
            elif merged_parts and (ABBREV_END_RE.search(merged_parts[-1]) or CITE_START_RE.match(part)):
                merged_parts[-1] = merged_parts[-1] + " " + part
            else:
                merged_parts.append(part)
        for s in merged_parts:
            if not s:
                continue
            sentences.append(
                {
                    "sent_id": f"S{len(sentences) + 1:03d}",
                    "paragraph": para_idx,
                    "section": current_sec,
                    "original": s,
                    "invariants": {
                        "numbers": sorted(set(NUM_UNIT_RE.findall(s))),
                        "citations": sorted(set(CITE_RE.findall(s))),
                        "refs": sorted(set(REF_RE.findall(s))),
                        "has_negation": bool(NEG_RE.search(s)),
                        "has_weak_hedge": bool(HEDGE_WEAK_RE.search(s)),
                        "has_strong_claim": bool(HEDGE_STRONG_RE.search(s)),
                    },
                }
            )
    return sentences


def _scan_terminology(sentences: list[dict[str, Any]]) -> list[dict[str, Any]]:
    variants: dict[str, set[str]] = defaultdict(set)
    acronyms: dict[str, str] = {}
    for s in sentences:
        txt = s["original"]
        for full, acr in ACR_RE.findall(txt):
            acronyms[acr] = full.strip()
        for m in TERM_VAR_RE.findall(txt):
            key = re.sub(r"[\s-]+", "", m.lower())
            if len(key) >= 6:
                variants[key].add(m)
    glossary: list[dict[str, Any]] = []
    for acr, full in acronyms.items():
        glossary.append({"canonical": f"{full} ({acr})", "acronym": acr, "variants": [full, acr], "issue": "acronym_defined"})
    for _, forms in variants.items():
        if len(forms) > 1:
            sorted_forms = sorted(forms)
            glossary.append({"canonical": sorted_forms[0], "variants": sorted_forms, "issue": "spelling_or_case_variant"})
    return glossary[:40]


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare manuscript sentences and invariants for polishing.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    text, sources = _load_manuscript(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not text.strip():
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "uncertainty": [{"issue": "missing_manuscript", "detail": "No manuscript text found."}],
            "change_records": [{"step": "prepare_polish", "summary": "No manuscript input found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    sentences = _split_sentences(text)
    detected_glossary = _scan_terminology(sentences)

    case_glossary: list[dict[str, Any]] = []
    raw_gloss = case_data.get("glossary")
    if isinstance(raw_gloss, list):
        for item in raw_gloss:
            if isinstance(item, dict):
                case_glossary.append(dict(item))
    elif isinstance(raw_gloss, dict):
        for src_term, tgt_term in raw_gloss.items():
            case_glossary.append({"canonical": str(src_term), "target_term": str(tgt_term), "issue": "case_glossary"})

    seen_canon_keys = {
        str(g.get("canonical") or g.get("term") or "").strip().lower()
        for g in case_glossary
        if g.get("canonical") or g.get("term")
    }
    seen_acronyms = {str(g.get("acronym") or "").strip().upper() for g in case_glossary if g.get("acronym")}
    glossary = list(case_glossary)
    for g in detected_glossary:
        c_key = str(g.get("canonical") or "").strip().lower()
        a_key = str(g.get("acronym") or "").strip().upper()
        if (c_key and c_key in seen_canon_keys) or (a_key and a_key in seen_acronyms):
            continue
        glossary.append(g)
        if c_key:
            seen_canon_keys.add(c_key)
        if a_key:
            seen_acronyms.add(a_key)
    glossary = glossary[:40]

    (args.work_dir / "sentences.json").write_text(json.dumps(sentences, ensure_ascii=False, indent=2), encoding="utf-8")

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "completed"
    result["sources"] = [{"path": s, "sentences": len(sentences)} for s in sources]
    result["glossary"] = glossary
    result["edits"] = [
        {
            "sent_id": s["sent_id"],
            "section": s["section"],
            "original": s["original"],
            "revised": s["original"],
            "edit_type": "unchanged_baseline",
            "reason": "Initial sentence fingerprint ready for polishing.",
            "preserved_claim": True,
        }
        for s in sentences
    ]
    result["polished_text"] = "\n".join(e["revised"] for e in result["edits"])
    result["uncertainty"] = [
        {"issue": "terminology_variant", "detail": f"Variant forms detected: {g['variants']}"}
        for g in glossary
        if g.get("issue") == "spelling_or_case_variant"
    ]
    result["change_records"] = [
        {
            "step": "prepare_polish",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Indexed {len(sentences)} sentences and {len(glossary)} glossary entries.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Prepared {len(sentences)} sentences -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
