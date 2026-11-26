#!/usr/bin/env python3
"""Segment scientific paper text/PDF, extract glossary candidates & invariants, and write initial result.json."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ACRONYM_RE = re.compile(r"\b([A-Z][A-Za-z0-9-]{2,}(?:\s+[A-Z]?[a-z0-9-]+){1,5})\s*\(([A-Z][A-Z0-9-]{1,10})\)")
CAP_TERM_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b")
NUM_UNIT_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:%|％|ms|s|min|h|Hz|kHz|MHz|GHz|nm|um|mm|cm|m|km|mg|g|kg|mol|mM|uM|K|°C|eV|GeV|MeV|V|mV|A|mA|W|kW|Pa|kPa|MPa|GPa|bits|bytes|KB|MB|GB|TB|fps|tokens))?"
)
CITE_RE = re.compile(r"(\[\d+(?:\s*[-,]\s*\d+)*\]|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?)*\))")
CHEM_RE = re.compile(r"\b(?:[A-Z][a-z]?\d+){2,}[A-Za-z0-9]*\b")
REF_LABEL_RE = re.compile(r"\b(?:Table|Fig\.?|Figure|Eq\.?|Equation|Section|Sec\.?)\s*\d+(?:\.\d+)*|表\s*\d+|图\s*\d+|式\s*[（(]\d+[)）]", re.I)
NEG_RE = re.compile(r"\b(?:not|never|no|neither|nor|without|cannot|can't|fail(?:s|ed)?|unable|absent|lack(?:s|ed)?)\b|不|未|无|没有|并非|绝非", re.I)
HEADING_RE = re.compile(r"^(?:#{1,4}\s+.+|\d+(?:\.\d+){0,2}\s+[A-Z\u4e00-\u9fff][^\n]{1,75}|Abstract|Introduction|Methods?|Results?|Discussion|Conclusion|References|摘要|引言|方法|结果|讨论|结论|参考文献)$")


def _find_source_files(case_data: dict[str, Any], case_dir: Path, explicit_input: Path | None) -> list[Path]:
    found: list[Path] = []
    if explicit_input and explicit_input.is_file():
        found.append(explicit_input)
    for key in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path", "document_path"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            p = Path(val.strip())
            if not p.is_absolute():
                p = case_dir / p
            if p.is_file() and p not in found:
                found.append(p)
    if not found and case_dir.is_dir():
        for ext in ("*.pdf", "*.md", "*.txt"):
            for p in sorted(case_dir.glob(ext)):
                if p.name != "task.md" and p not in found:
                    found.append(p)
    return found


def _load_pages(src_path: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    uncertainty: list[dict[str, Any]] = []
    if src_path.suffix.lower() != ".pdf":
        text = src_path.read_text(encoding="utf-8", errors="replace")
        chunks = [c.strip() for c in re.split(r"\[\[p\.(\d+)\]\]", text)]
        pages: list[dict[str, Any]] = []
        if "[[p." in text:
            # Pattern splits into [pre, page_num, body, page_num, body...]
            it = iter(chunks[1:])
            for pno_str in it:
                body = next(it, "")
                if body.strip():
                    pages.append({"page": int(pno_str), "text": body.strip()})
        if not pages:
            pages = [{"page": 1, "text": text.strip()}]
        return pages, "plain_text", uncertainty

    try:
        import fitz

        doc = fitz.open(str(src_path))
        if doc.is_encrypted and doc.needs_pass:
            uncertainty.append({"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF cannot be read."})
            return [], "fitz", uncertainty
        pages = [{"page": i + 1, "text": (p.get_text("text") or "").strip()} for i, p in enumerate(doc)]
        for p in pages:
            if len(p["text"]) < 15:
                uncertainty.append({"page": p["page"], "issue": "sparse_or_image_page", "detail": f"Page {p['page']} has minimal text layer."})
        return pages, "fitz", uncertainty
    except Exception:
        pass

    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src_path), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            raw_pages = proc.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            return [{"page": i + 1, "text": txt.strip()} for i, txt in enumerate(raw_pages)], "pdftotext", uncertainty

    uncertainty.append({"page": None, "issue": "pdf_backend_missing", "detail": "No fitz or pdftotext available."})
    return [], "none", uncertainty


def extract_invariants(text: str) -> dict[str, Any]:
    nums = [m.group(0).strip() for m in NUM_UNIT_RE.finditer(text) if any(ch.isdigit() for ch in m.group(0))]
    cites = CITE_RE.findall(text)
    labels = REF_LABEL_RE.findall(text)
    negs = NEG_RE.findall(text)
    return {
        "numbers_units": nums[:30],
        "citations": cites[:20],
        "labels": labels[:20],
        "negation_count": len(negs),
        "negation_cues": negs[:10],
    }


def build_segments(pages: list[dict[str, Any]], max_chars: int = 1200) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    current_section = "Opening"
    for p in pages:
        pno = p["page"]
        clean_p = re.sub(r"-\s*\n\s*", "", p["text"])
        raw_paras = [blk.strip() for blk in re.split(r"\n\s*\n", clean_p) if blk.strip()]
        paras: list[str] = []
        for blk in raw_paras:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            has_inline_heading = len(lines) > 1 and any(HEADING_RE.match(ln) for ln in lines)
            if has_inline_heading or len(blk) > max_chars:
                buf: list[str] = []
                cur_len = 0
                for ln in lines:
                    if HEADING_RE.match(ln):
                        if buf:
                            paras.append(" ".join(buf))
                            buf, cur_len = [], 0
                        paras.append(ln)
                        continue
                    buf.append(ln)
                    cur_len += len(ln)
                    if cur_len >= max_chars or (len(blk) > max_chars and cur_len >= 400 and ln.endswith((".", "。", "!", "?"))):
                        paras.append(" ".join(buf))
                        buf, cur_len = [], 0
                if buf:
                    paras.append(" ".join(buf))
            else:
                paras.append(blk)

        for para in paras:
            first_line = para.splitlines()[0].strip()
            is_heading = bool(HEADING_RE.match(para)) or (len(para) < 90 and bool(HEADING_RE.match(first_line)))
            is_caption = bool(re.match(r"^(?:Table|Fig\.?|Figure|表|图)\s*\d+", para, re.I))
            if is_heading:
                current_section = para[:100]
            clean_para = re.sub(r"\s+", " ", para).strip()

            # Cross-page continuation join: previous segment ended mid-sentence & current starts lowercase/continuation
            if (
                segments
                and not is_heading
                and not is_caption
                and not segments[-1]["is_heading"]
                and not segments[-1]["is_caption"]
                and segments[-1]["page"] == pno - 1
                and not segments[-1]["source_text"].endswith((".", "!", "?", "。", "！", "？", ":"))
                and clean_para
                and (clean_para[0].islower() or clean_para[0] in (",", ";", ")"))
            ):
                joined = segments[-1]["source_text"] + " " + clean_para
                segments[-1]["source_text"] = joined
                segments[-1]["page_range"] = [segments[-1]["page"], pno]
                segments[-1]["cross_page_joined"] = True
                segments[-1]["invariants"] = extract_invariants(joined)
                continue

            seg_id = f"SEG_{len(segments) + 1:03d}"
            segments.append(
                {
                    "seg_id": seg_id,
                    "page": pno,
                    "page_range": [pno, pno],
                    "cross_page_joined": False,
                    "section": current_section,
                    "is_heading": is_heading,
                    "is_caption": is_caption,
                    "source_text": clean_para,
                    "invariants": extract_invariants(para),
                }
            )
    return segments


def extract_glossary_candidates(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    acronyms: dict[str, dict[str, Any]] = {}
    phrase_counts: Counter[str] = Counter()
    for seg in segments:
        txt = seg["source_text"]
        for full, acr in ACRONYM_RE.findall(txt):
            acronyms.setdefault(
                acr,
                {"term": full.strip(), "acronym": acr, "target_term": "", "first_page": seg["page"], "count": 0, "locked": False},
            )
            acronyms[acr]["count"] += 1
        for m in CAP_TERM_RE.findall(txt):
            if len(m) >= 5:
                phrase_counts[m] += 1

    entries = list(acronyms.values())
    seen_lower = {e["term"].lower() for e in entries}
    for term, cnt in phrase_counts.most_common(40):
        if cnt >= 2 and term.lower() not in seen_lower:
            entries.append({"term": term, "acronym": "", "target_term": "", "first_page": None, "count": cnt, "locked": False})
            seen_lower.add(term.lower())
    return entries[:60]


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment paper and extract translation glossary/invariants.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None, help="Optional explicit PDF/text source")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    sources = _find_source_files(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not sources:
        result = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "bilingual_pairs": [],
            "glossary": [],
            "uncertainty": [{"page": None, "issue": "missing_source", "detail": "No source PDF or text file found."}],
            "change_records": [{"step": "segment_and_glossary", "summary": "No input files discovered."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    pages, backend, uncertainty = _load_pages(sources[0])
    segments = build_segments(pages)
    glossary = extract_glossary_candidates(segments)

    (args.work_dir / "segments.json").write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.work_dir / "glossary_draft.json").write_text(json.dumps(glossary, ensure_ascii=False, indent=2), encoding="utf-8")

    # Preserve all output_contract keys
    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if uncertainty or not segments else "scaffold_ready"
    result["sources"] = [{"path": str(s), "backend": backend, "pages": len(pages)} for s in sources]
    result["glossary"] = glossary
    result["bilingual_pairs"] = [
        {
            "seg_id": s["seg_id"],
            "page": s["page"],
            "section": s["section"],
            "source_text": s["source_text"],
            "target_text": "",
            "translation_basis": "pending_agent_translation",
        }
        for s in segments
    ]
    result["uncertainty"] = uncertainty
    result["change_records"] = [
        {
            "step": "segment_and_glossary",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Segmented {len(pages)} page(s) into {len(segments)} units; extracted {len(glossary)} glossary candidates.",
        }
    ]

    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Segmented {len(segments)} units, {len(glossary)} glossary candidates -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
