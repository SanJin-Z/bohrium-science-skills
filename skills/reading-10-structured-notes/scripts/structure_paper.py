#!/usr/bin/env python3
"""Build section-aligned note scaffold, paper card, and page-anchored knowledge points."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+(.+)|"
    r"(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+([A-Z\u4e00-\u9fff][^\n]{1,78})|"
    r"([IVX]{1,4})\.\s+([A-Z][^\n]{1,78})|"
    r"([A-H](?:\.\d{1,2})?)\.?\s+([A-Z][^\n]{1,78})|"
    r"([一二三四五六七八九十]+(?:、|\s+))([\u4e00-\u9fff][^\n]{1,50})|"
    r"((?i:Abstract|Introduction|Background|Related\s+Work|Method(?:s|ology)?|"
    r"Experiments?|Evaluation|Results?|Discussion|Conclusion(?:s)?|Limitations?|"
    r"References|Bibliography|Acknowledgments?|Author\s+Declarations|Data\s+Availability|Appendix)|"
    r"[【［]?\s*(?:摘\s*要|引\s*言|绪\s*论|相关工作|研究方法|方\s*法|实\s*验|结\s*果|讨\s*论|结\s*论|局限性|参考文献|致\s*谢)\s*[】］]?))$"
)
INLINE_ZH_ABSTRACT_RE = re.compile(r"^[【［]?\s*摘\s*要\s*[】］]?\s*[:：]\s*(.+)$")
PREFIX_NUM_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})\.?$")
PREFIX_ROMAN_RE = re.compile(r"^([IVX]{1,4})\.$")
PREFIX_ALPHA_RE = re.compile(r"^([A-H](?:\.\d{1,2})?)\.?$")
PREFIX_ZH_RE = re.compile(r"^([一二三四五六七八九十]+)$")
PRL_RUNIN_RE = re.compile(r"^([A-Z][^\n]{3,65})\.\s*[—–-]{1,2}\s+(.+)$")

UNIT_TOKENS = {"THz", "GHz", "MHz", "kHz", "Hz", "nm", "um", "mm", "cm", "mS", "eV", "meV", "K", "mK", "%"}
AXIS_UNIT_RE = re.compile(r"\((?:THz|GHz|MHz|kHz|Hz|ps|ns|ms|mS|nm|um|mm|cm|eV|meV|K|mK|%)\)$")
ZH_UNIT_PREFIX_RE = re.compile(r"^(?:年|月|日|世纪|个|次|条|种|项|章|节|页|倍|%|％)")
STOP_TAIL_WORDS = {
    "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with",
    "that", "which", "from", "is", "are", "was", "were", "usually", "not", "be",
}
URL_OR_BIB_RE = re.compile(r"(?:https?://|doi:|ISSN|ISBN|\bURL\b|\bPreprint\b|\barXiv:)", re.I)
REF_SECTION_RE = re.compile(r"^(?:References|Bibliography|参考文献)$", re.I)
NON_CONTENT_SECTION_RE = re.compile(
    r"(?:References|Bibliography|参考文献|Acknowledgments?|致谢|Author\s+Declarations|Data\s+Availability)",
    re.I,
)
TABLE_HEADER_TOKENS = {
    "configuration", "variant", "exact", "sctm", "metric", "dataset", "model",
    "method", "baseline", "score", "accuracy", "auc", "time", "length",
}

FINDING_CUE_RE = re.compile(
    r"\b(?:we\s+(?:find|show|demonstrate|observe|propose|conclude|formulate|measure|obtain|extract|establish|introduce|present)|"
    r"results?\s+(?:show|indicate|suggest|reveal|confirm)|"
    r"outperforms?|achieves?|yields?|exhibits?|improves?|is\s+(?:measured|determined|extracted|demonstrated))\b|"
    r"结果表明|本文提出|实验证明|发现|认为|指出|论证了|表明|说明|可见|归因于|奠定|核心在于",
    re.I,
)
DATA_CUE_RE = re.compile(
    r"\b(?:dataset|corpus|benchmark|GLUE|SQuAD|WMT\d+|MNLI|Wikipedia|BookCorpus|ImageNet|"
    r"OpenKnot\d*|PseudoBase\S*|Eterna\S*|Rfam\S*|substrate|epitaxial|film|specimen|"
    r"train(?:ing)?\s+(?:set|data)|samples?)\b|数据集|语料|样本|样品|实验材料|史料|文献",
    re.I,
)
LIMIT_CUE_RE = re.compile(r"\b(?:limitation|however|caveat|future\s+work|fail(?:s|ed)?|restricted\s+to|cannot)\b|局限|不足|然而|未来工作", re.I)


def _find_inputs(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> list[Path]:
    found: list[Path] = []
    if explicit and explicit.is_file():
        found.append(explicit)
    for k in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            p = Path(v.strip())
            if not p.is_absolute():
                p = base_dir / p
            if p.is_file() and p not in found:
                found.append(p)
    if not found and base_dir.is_dir():
        for ext in ("*.pdf", "*.md", "*.txt"):
            for p in sorted(base_dir.glob(ext)):
                if p.name != "task.md" and p not in found:
                    found.append(p)
    return found


def _sort_blocks_reading_order(blocks: list[Any], page_width: float) -> list[str]:
    """Reconstruct reading order by isolating full-width spans and left/right columns."""
    text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0 and b[4].strip()]
    if not text_blocks:
        return []

    wide: list[Any] = []
    cols: list[Any] = []
    for b in text_blocks:
        x0, x1 = b[0], b[2]
        if x0 < page_width * 0.35 and x1 > page_width * 0.65:
            wide.append(b)
        else:
            cols.append(b)

    left = [b for b in cols if ((b[0] + b[2]) / 2.0) <= page_width * 0.52]
    right = [b for b in cols if ((b[0] + b[2]) / 2.0) > page_width * 0.52]
    long_left = [b for b in left if (b[2] - b[0]) >= page_width * 0.25 and len(b[4].strip()) >= 12]
    long_right = [b for b in right if (b[2] - b[0]) >= page_width * 0.25 and len(b[4].strip()) >= 12]
    is_two_col = len(long_left) >= 2 and len(long_right) >= 2

    if not is_two_col:
        ordered = sorted(text_blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))
        return [b[4].rstrip() for b in ordered]

    wide.sort(key=lambda b: b[1])
    bands: list[tuple[float, float]] = []
    prev_y = -1e9
    for wb in wide:
        bands.append((prev_y, wb[1]))
        prev_y = wb[3]
    bands.append((prev_y, 1e9))

    output: list[str] = []
    for idx, (y_min, y_max) in enumerate(bands):
        band_left = sorted([b for b in left if y_min <= b[1] < y_max], key=lambda b: (b[1], b[0]))
        band_right = sorted([b for b in right if y_min <= b[1] < y_max], key=lambda b: (b[1], b[0]))
        for b in band_left + band_right:
            output.append(b[4].rstrip())
        if idx < len(wide):
            output.append(wide[idx][4].rstrip())
    return output


def _extract_pages(src: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    uncertainty: list[dict[str, Any]] = []
    if src.suffix.lower() != ".pdf":
        txt = src.read_text(encoding="utf-8", errors="replace").strip()
        pages = [{"page": 1, "text": txt}]
        if len(txt) < 20:
            uncertainty.append({"page": 1, "issue": "low_text_or_scanned_page", "detail": "Source text has <20 characters."})
        return pages, "plain_text", uncertainty
    try:
        import fitz

        doc = fitz.open(str(src))
        if doc.is_encrypted and doc.needs_pass:
            return [], "fitz", [{"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF."}]
        pages = []
        for i, p in enumerate(doc):
            w = float(p.rect.width or 1.0)
            ordered = _sort_blocks_reading_order(p.get_text("blocks") or [], w)
            raw = "\n".join(ordered) if ordered else (p.get_text("text") or "")
            cleaned = re.sub(r"-\s*\n\s*", "", raw).strip()
            pages.append({"page": i + 1, "text": cleaned})
            if len(cleaned) < 20:
                uncertainty.append(
                    {
                        "page": i + 1,
                        "issue": "low_text_or_scanned_page",
                        "detail": "Page has <20 extracted characters; may be scanned or figure-only.",
                    }
                )
        return pages, "fitz", uncertainty
    except Exception:
        pass
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            parts = proc.stdout.split("\f")
            if parts and not parts[-1].strip():
                parts = parts[:-1]
            pages = []
            for i, t in enumerate(parts):
                cleaned = t.strip()
                pages.append({"page": i + 1, "text": cleaned})
                if len(cleaned) < 20:
                    uncertainty.append(
                        {
                            "page": i + 1,
                            "issue": "low_text_or_scanned_page",
                            "detail": "Page has <20 extracted characters; may be scanned or figure-only.",
                        }
                    )
            return pages, "pdftotext", uncertainty
    return [], "none", [{"page": None, "issue": "missing_backend", "detail": "No fitz or pdftotext available."}]


def _looks_like_heading(line: str, m: re.Match[str], next_line: str = "") -> bool:
    """Filter out reference years, physical units, table headers, and sentence fragments."""
    if len(line) > 90 or URL_OR_BIB_RE.search(line) or AXIS_UNIT_RE.search(line):
        return False
    is_zh_heading = bool(m.group(8) or (m.group(10) and re.search(r"[\u4e00-\u9fff]", m.group(10))))
    if line.endswith((".", ",", ";", "。", "，", "；", "-")) or (line.endswith((":", "：")) and not is_zh_heading):
        return False
    if m.group(1):
        return True
    if m.group(10):
        raw_std = m.group(10).strip()
        if raw_std.lower() in {"method", "methods", "results", "discussion"} and next_line:
            nxt_clean = re.sub(r"[^a-zA-Z0-9]+", " ", next_line).strip().lower()
            nxt_words = nxt_clean.split()
            if len(next_line) <= 25 and (
                (nxt_words and nxt_words[0] in TABLE_HEADER_TOKENS)
                or (len(nxt_words) <= 2 and not next_line.endswith("."))
            ):
                return False
        return True
    if m.group(8):
        body = (m.group(9) or "").strip()
        return not ZH_UNIT_PREFIX_RE.match(body)

    num_str = (m.group(2) or m.group(4) or m.group(6) or "").strip()
    body = (m.group(3) or m.group(5) or m.group(7) or "").strip()
    if m.group(2):
        parts = [int(x) for x in num_str.split(".")]
        if parts[0] < 1 or parts[0] > 15 or any(p == 0 or p > 20 for p in parts[1:]):
            return False
        if ZH_UNIT_PREFIX_RE.match(body):
            return False
        if re.search(r"[\u4e00-\u9fff]", body) and "." not in line.split()[0]:
            return False
        if "." not in num_str and (re.match(r"^[A-H]\s+", body) or len(body.split()) == 1 and not body.isupper()):
            return False
    if m.group(6):
        if "." not in num_str and len(body.split()) < 2:
            return False
        if re.match(r"^[A-Z]\.\s", body) or re.search(r",\s*\d{2,4}$", body):
            return False
    words = body.split()
    if not words or len(words) > 12:
        return False
    first_tok = words[0].rstrip(".,;:")
    if first_tok in UNIT_TOKENS or re.match(r"^[A-Za-z]{1,3}\.\d+$", words[0]):
        return False
    if m.group(2) and "." not in num_str and len(words) >= 5:
        lower_cnt = sum(1 for w in words[1:] if w[:1].islower())
        if lower_cnt >= len(words) - 1:
            return False
    if words[-1].lower().strip(".,;:") in STOP_TAIL_WORDS:
        return False
    return True


def _merge_prefix_with_next(ln: str, nxt: str) -> str | None:
    """Merge standalone section numbers/numerals with the next heading line on the same page."""
    if not nxt or len(nxt) < 3 or len(nxt) > 85 or URL_OR_BIB_RE.search(nxt):
        return None
    if nxt.endswith((".", ",", ";", "。", "，", "；", "-")) or not re.match(r"^[A-Z\u4e00-\u9fff]", nxt):
        return None
    if PREFIX_NUM_RE.match(ln):
        parts = [int(x) for x in ln.rstrip(".").split(".")]
        if 1 <= parts[0] <= 15 and all(1 <= p <= 20 for p in parts[1:]):
            if re.search(r"[\u4e00-\u9fff]", nxt) and "." not in ln:
                return None
            return f"{ln} {nxt}"
    elif PREFIX_ROMAN_RE.match(ln) or PREFIX_ALPHA_RE.match(ln) or PREFIX_ZH_RE.match(ln):
        return f"{ln} {nxt}"
    return None


def build_structure(pages: list[dict[str, Any]]) -> dict[str, Any]:
    sections: list[dict[str, Any]] = []
    cur: dict[str, Any] = {
        "sec_id": "SEC_000",
        "heading": "Opening / Metadata",
        "level": 1,
        "page_start": 1,
        "page_end": 1,
        "lines": [],
    }
    in_references = False

    def _start_section(heading: str, level: int, pno: int, initial_lines: list[dict[str, Any]] | None = None) -> None:
        nonlocal cur, in_references
        if cur["lines"] or cur["sec_id"] != "SEC_000":
            sections.append(cur)
        sec_idx = len(sections)
        clean_h = re.sub(r"\s+", " ", heading).strip()
        if REF_SECTION_RE.match(re.sub(r"[【】［］\s]+", "", clean_h)):
            in_references = True
        elif re.match(r"^(?:[A-H](?:\.\d+)?\b|Appendix|Related\s+Work)", clean_h, re.I):
            in_references = False
        cur = {
            "sec_id": f"SEC_{sec_idx:03d}",
            "heading": clean_h,
            "level": level,
            "page_start": pno,
            "page_end": pno,
            "lines": initial_lines or [],
        }

    for p in pages:
        pno = p["page"]
        page_lines = [raw_ln.strip() for raw_ln in p["text"].splitlines() if raw_ln.strip()]
        idx = 0
        while idx < len(page_lines):
            ln = page_lines[idx]
            nxt = page_lines[idx + 1] if idx + 1 < len(page_lines) else ""
            nxt2 = page_lines[idx + 2] if idx + 2 < len(page_lines) else ""

            abs_m = INLINE_ZH_ABSTRACT_RE.match(ln)
            if abs_m:
                _start_section("摘要", 1, pno, [{"page": pno, "text": abs_m.group(1).strip()}])
                idx += 1
                continue

            if ln == "摘" and nxt:
                abs_m2 = INLINE_ZH_ABSTRACT_RE.match(f"{ln}{nxt}")
                if abs_m2:
                    _start_section("摘要", 1, pno, [{"page": pno, "text": abs_m2.group(1).strip()}])
                    idx += 2
                    continue

            if re.match(r"^[【［]?参$", ln):
                joined = "".join(page_lines[idx : idx + 4])
                if re.match(r"^[【［]?参考文献[】］]?$", joined):
                    _start_section("参考文献", 1, pno)
                    idx += 4
                    continue

            merged = _merge_prefix_with_next(ln, nxt)
            if merged and not in_references:
                mm = SECTION_RE.match(merged)
                if mm and _looks_like_heading(merged, mm, nxt2):
                    num = (mm.group(2) or mm.group(6) or "").strip()
                    lvl = num.count(".") + 1 if num else 1
                    _start_section(merged, lvl, pno)
                    idx += 2
                    continue

            if not in_references:
                prl_m = PRL_RUNIN_RE.match(ln)
                if prl_m and len(prl_m.group(1).split()) <= 8 and len(prl_m.group(2).strip()) >= 25 and not re.match(r"^\d+:$", nxt):
                    _start_section(prl_m.group(1).strip(), 1, pno, [{"page": pno, "text": prl_m.group(2).strip()}])
                    idx += 1
                    continue

            m = SECTION_RE.match(ln)
            if m and _looks_like_heading(ln, m, nxt):
                cand_std = m.group(10) or ""
                if not in_references or cand_std or (m.group(6) and not URL_OR_BIB_RE.search(ln)):
                    heading = (m.group(1) or m.group(3) or m.group(5) or m.group(7) or m.group(9) or m.group(10) or ln).strip()
                    num = (m.group(2) or m.group(6) or "").strip()
                    lvl = num.count(".") + 1 if num else 1
                    full_h = ln if (num or m.group(4) or m.group(8)) else re.sub(r"^[【［]|[】］]$", "", heading).strip()
                    _start_section(full_h, lvl, pno)
                    idx += 1
                    continue

            cur["page_end"] = pno
            cur["lines"].append({"page": pno, "text": ln})
            idx += 1

    if cur["lines"] or not sections:
        sections.append(cur)

    section_notes: list[dict[str, Any]] = []
    knowledge_points: list[dict[str, Any]] = []
    seen_kps: set[str] = set()
    limitations_cues: list[str] = []
    findings_cues: list[str] = []
    data_cues: list[str] = []

    for sec in sections:
        page_start_lines = [x for x in sec["lines"] if x["page"] == sec["page_start"]]
        sample_quotes = page_start_lines[:3] if page_start_lines else sec["lines"][:3]
        excerpt = " ".join(x["text"] for x in sample_quotes)[:280]
        quote_item = next((x for x in page_start_lines if len(x["text"]) >= 8), None) or (
            page_start_lines[0] if page_start_lines else None
        )
        section_notes.append(
            {
                "sec_id": sec["sec_id"],
                "heading": sec["heading"],
                "level": sec["level"],
                "page_start": sec["page_start"],
                "page_end": sec["page_end"],
                "summary": excerpt or "not_reported",
                "evidence_anchor": f"[[p.{sec['page_start']}]] {sec['heading']}",
                "evidence_quote": quote_item["text"][:140] if quote_item else "",
            }
        )
        if NON_CONTENT_SECTION_RE.search(sec["heading"]):
            continue
        for item in sec["lines"]:
            t = item["text"]
            if DATA_CUE_RE.search(t) and len(data_cues) < 4 and len(t) >= 20:
                data_cues.append(f"[p.{item['page']}] {t[:160]}")
            if FINDING_CUE_RE.search(t) and len(knowledge_points) < 25 and len(t) >= 25:
                norm_claim = re.sub(r"\s+", " ", t).strip().lower()[:80]
                if norm_claim not in seen_kps:
                    seen_kps.add(norm_claim)
                    knowledge_points.append(
                        {
                            "kp_id": f"KP_{len(knowledge_points) + 1:03d}",
                            "concept_or_claim": t[:220],
                            "section": sec["heading"],
                            "page": item["page"],
                            "evidence_quote": t[:160],
                            "evidence_grade": "E1_explicit",
                            "verification_mode": "machine_verifiable",
                        }
                    )
                if len(findings_cues) < 5:
                    findings_cues.append(f"[p.{item['page']}] {t[:180]}")
            if LIMIT_CUE_RE.search(t) and len(limitations_cues) < 5 and len(t) >= 20:
                limitations_cues.append(f"[p.{item['page']}] {t[:180]}")

    for idx, sn in enumerate(section_notes):
        sn["transition_to_next"] = (
            f"Leads into {section_notes[idx + 1]['sec_id']} ({section_notes[idx + 1]['heading']})"
            if idx + 1 < len(section_notes)
            else "end_of_document"
        )

    covered = sum(1 for p in pages if len(p["text"]) >= 20)
    rq_sec = next(
        (s for s in section_notes if re.search(r"abstract|摘要|introduction|引言|绪论", s["heading"], re.I) and s["summary"] != "not_reported"),
        None,
    ) or next(
        (s for s in section_notes if s["sec_id"] != "SEC_000" and s["summary"] != "not_reported"),
        section_notes[0] if section_notes else None,
    )
    method_sec = next(
        (
            s for s in section_notes
            if not NON_CONTENT_SECTION_RE.search(s["heading"])
            and re.search(
                r"method|model|pipeline|framework|approach|architecture|formulation|theory|sample|measurement|setup|algorithm|experimental|方法|模型|框架|原理|设计|系统",
                s["heading"],
                re.I,
            )
            and s["summary"] != "not_reported"
        ),
        None,
    )
    paper_card = {
        "research_question": f"[p.{rq_sec['page_start']}] {rq_sec['summary']}" if rq_sec else "not_reported",
        "data_and_materials": "; ".join(data_cues) if data_cues else "not_reported",
        "method_and_conditions": f"[p.{method_sec['page_start']}] {method_sec['summary']}" if method_sec else "not_reported",
        "main_findings": "; ".join(findings_cues) if findings_cues else "not_reported",
        "limitations": "; ".join(limitations_cues) if limitations_cues else "not_reported",
        "reusability_notes": "Structured section anchors and evidence_grade tags preserved.",
    }
    return {
        "reading_coverage": {"pages_covered": covered, "total_pages": len(pages)},
        "section_notes": section_notes,
        "paper_card": paper_card,
        "knowledge_points": knowledge_points,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build section-aligned structured paper notes.")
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

    sources = _find_inputs(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not sources:
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "uncertainty": [{"page": None, "issue": "missing_source", "detail": "No PDF or text source found."}],
            "change_records": [{"step": "structure_paper", "summary": "No source files found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    pages, backend, uncertainty = _extract_pages(sources[0])
    (args.work_dir / "pages.json").write_text(json.dumps({"pages": pages}, ensure_ascii=False, indent=2), encoding="utf-8")

    structured = build_structure(pages)
    (args.work_dir / "paper_structure.json").write_text(json.dumps(structured, ensure_ascii=False, indent=2), encoding="utf-8")

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if uncertainty else "completed"
    result["sources"] = [{"path": str(s), "backend": backend, "pages": len(pages)} for s in sources]
    result.update(structured)
    result["uncertainty"] = uncertainty
    result["change_records"] = [
        {
            "step": "structure_paper",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Built {len(structured['section_notes'])} section notes and {len(structured['knowledge_points'])} knowledge points.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote structured notes -> {args.output_dir / 'result.json'} (sections={len(structured['section_notes'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
