#!/usr/bin/env python3
"""Extract structured, page-anchored PDF data and write contract-compliant result.json."""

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

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _pdf_common import (
    GREEK_MATH_RE,
    classify_page_text,
    detect_running_headers_footers,
    load_case_and_pdfs,
    probe_environment,
)

SECTION_RE = re.compile(
    r"^(?:(\d+(?:\.\d+){0,3})(?:\.|\s+)\s*([A-Z\u4e00-\u9fff][^\n]{1,75})|"
    r"([IVX]+\.\s+[A-Z][^\n]{1,65})|"
    r"([一二三四五六七八九十]+、\s*[^\n]{1,50})|"
    r"((?i:Abstract|Introduction|Background|Related\s+Work|Method(?:s|ology)?|"
    r"Experiments?|Evaluation|Results?|Discussion|Conclusion(?:s)?|References|"
    r"Bibliography|Acknowledgments?|Appendix|Author\s+Declarations|Data\s+Availability)|"
    r"［?摘\s*要］?|引\s*言|绪\s*论|相关工作|"
    r"研究方法|实\s*验|结\s*果|讨\s*论|结\s*论|参考文献|致\s*谢))$"
)
STANDALONE_ROMAN_RE = re.compile(r"^[IVX]{1,4}\.$")
STANDALONE_LETTER_RE = re.compile(r"^[A-F]\.$")
TABLE_CAPTION_RE = re.compile(
    r"^(Table\s+(?:\d+|[IVXLCDM]+)[\.:：]\s*[^\n]*|表\s*\d+[\.:：]?\s*[^\n]*)",
    re.IGNORECASE,
)
FIG_CAPTION_RE = re.compile(
    r"^((?:Figure|Fig\.)\s+\d+[\.:：]\s*[^\n]*|图\s*\d+[\.:：]?\s*[^\n]*)",
    re.IGNORECASE,
)
EQ_NUM_RE = re.compile(r"((?:^|\s)\(\d+(?:\.\d+)?\)\s*$|Eq\.?\s*\(?\d+\)?|式\s*[（(]\d+[)）])")
AIP_REF_START_RE = re.compile(r"^\d{1,3}[A-Z]\.\s+.+\(\d{4}\)")
REF_ITEM_RE = re.compile(
    r"^(\[\d+\]|\d+\.\s+[A-Z\u4e00-\u9fff]|\d{1,3}[A-Z]\.\s+|[A-Z][A-Za-z\u00C0-\u024F' -]+,\s*[A-Z]\..{10,})"
)
STOP_TAIL_WORDS = {"the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with", "that", "which", "usually", "not", "be", "is", "are", "was", "were"}
UNIT_TOKENS = {"THz", "GHz", "MHz", "kHz", "Hz", "nm", "um", "mm", "cm", "mS", "eV", "meV", "K", "mK", "%"}


def _looks_like_heading(line: str, sec_m: re.Match[str]) -> bool:
    """Filter out footnotes and sentence fragments masquerading as numbered headings."""
    if len(line) > 90 or line.endswith((".", "。", ",", "，", ";", "；", "-")):
        return False
    if sec_m.group(3) or sec_m.group(4) or sec_m.group(5):
        return True
    num_str = sec_m.group(1) or ""
    if num_str.startswith("0"):
        return False
    body = (sec_m.group(2) or "").strip()
    words = body.split()
    if len(words) > 12:
        return False
    if words:
        first_tok = words[0].rstrip(".,;:")
        if first_tok in UNIT_TOKENS or re.match(r"^[A-Za-z]{1,3}\.\d+$", words[0]):
            return False
    # Single integer without dot followed by long lowercase clause is usually a footnote
    if "." not in num_str and len(words) >= 5 and sum(1 for w in words[1:] if w[:1].islower()) >= len(words) - 1:
        return False
    if words and words[-1].lower().strip(".,;:") in STOP_TAIL_WORDS:
        return False
    return True


def _sort_blocks_reading_order(blocks: list[Any], page_width: float) -> list[str]:
    """Reconstruct reading order by separating full-width bands from left/right columns."""
    text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0 and b[4].strip()]
    if not text_blocks:
        return []

    wide: list[Any] = []
    cols: list[Any] = []
    for b in text_blocks:
        x0, y0, x1, y1, txt = b[0], b[1], b[2], b[3], b[4]
        if x0 < page_width * 0.35 and x1 > page_width * 0.65:
            wide.append(b)
        else:
            cols.append(b)

    left = [b for b in cols if b[2] <= page_width * 0.54]
    right = [b for b in cols if b[2] > page_width * 0.54]
    is_two_col = len(left) >= 2 and len(right) >= 2

    if not is_two_col:
        ordered = sorted(text_blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))
        return [b[4].rstrip() for b in ordered]

    # Partition vertically by wide spans (e.g., title/abstract or wide tables)
    wide.sort(key=lambda b: b[1])
    bands: list[tuple[float, float]] = []
    prev_y = -1e9
    for wb in wide:
        bands.append((prev_y, wb[1]))
        prev_y = wb[3]
    bands.append((prev_y, 1e9))

    output: list[str] = []
    for idx, (y_min, y_max) in enumerate(bands):
        band_left = sorted(
            [b for b in left if y_min <= b[1] < y_max], key=lambda b: (b[1], b[0])
        )
        band_right = sorted(
            [b for b in right if y_min <= b[1] < y_max], key=lambda b: (b[1], b[0])
        )
        for b in band_left + band_right:
            output.append(b[4].rstrip())
        if idx < len(wide):
            output.append(wide[idx][4].rstrip())
    return output


def _ocr_page_with_tesseract(
    pdf_path: Path, page_num: int, work_dir: Path, fitz_doc: Any = None
) -> str | None:
    """Render a single page to PNG and run tesseract OCR if available."""
    if not shutil.which("tesseract"):
        return None
    img_dir = work_dir / "ocr_img"
    img_dir.mkdir(parents=True, exist_ok=True)
    png_path = img_dir / f"page_{page_num:03d}.png"

    if not png_path.exists():
        if fitz_doc is not None:
            fitz_doc[page_num - 1].get_pixmap(dpi=180).save(str(png_path))
        elif shutil.which("pdftoppm"):
            prefix = img_dir / f"raw_{page_num:03d}"
            subprocess.run(
                [
                    "pdftoppm",
                    "-png",
                    "-r",
                    "180",
                    "-f",
                    str(page_num),
                    "-l",
                    str(page_num),
                    str(pdf_path),
                    str(prefix),
                ],
                capture_output=True,
                check=False,
            )
            generated = sorted(img_dir.glob(f"raw_{page_num:03d}*.png"))
            if generated:
                generated[0].rename(png_path)

    if not png_path.exists():
        return None

    langs_proc = subprocess.run(
        ["tesseract", "--list-langs"], capture_output=True, text=True, check=False
    )
    avail = langs_proc.stdout
    lang = "chi_sim+eng" if ("chi_sim" in avail and "eng" in avail) else "eng"
    ocr_proc = subprocess.run(
        ["tesseract", str(png_path), "stdout", "-l", lang],
        capture_output=True,
        text=True,
        check=False,
    )
    if ocr_proc.returncode == 0 and ocr_proc.stdout.strip():
        return ocr_proc.stdout.strip()
    return None


def _is_valid_extracted_table(clean_rows: list[list[str]]) -> bool:
    """Filter out degenerate vector-figure bounding boxes misdetected as tables."""
    if len(clean_rows) < 2 or len(clean_rows[0]) < 2:
        return False
    data_non_empty = sum(1 for r in clean_rows[1:] for c in r if c)
    total_cells = sum(len(r) for r in clean_rows)
    total_non_empty = sum(1 for r in clean_rows for c in r if c)
    return data_non_empty >= 2 and (total_non_empty / max(total_cells, 1)) >= 0.25


def _strip_headers_footers(text: str, repeated_norms: set[str]) -> str:
    """Remove repeated running header/footer lines while keeping page body intact."""
    if not repeated_norms:
        return text
    lines = text.splitlines()
    kept: list[str] = []
    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        is_edge = idx < 3 or idx >= max(0, len(lines) - 3)
        if is_edge and stripped:
            norm = re.sub(r"\d+", "#", stripped)
            if norm in repeated_norms:
                continue
        kept.append(ln)
    return "\n".join(kept)


def extract_pdf(
    pdf_path: Path,
    work_dir: Path,
    env_info: dict[str, Any],
    max_ocr_pages: int = 12,
) -> dict[str, Any]:
    """Extract page-anchored text, sections, tables, equations, figures, and references."""
    py_libs = env_info["python_libs"]
    cli = env_info["cli_tools"]
    uncertainty: list[dict[str, Any]] = []
    pages_data: list[dict[str, Any]] = []
    extracted_tables: list[dict[str, Any]] = []
    backend = "none"
    layout_type = "unknown"

    fitz_doc = None
    raw_pages_text: list[str] = []
    raw_pages_layout: list[str] = []
    raw_img_cov: list[float] = []

    if py_libs.get("fitz"):
        import fitz

        try:
            fitz_doc = fitz.open(str(pdf_path))
            if fitz_doc.is_encrypted and fitz_doc.needs_pass:
                return {
                    "status": "failed",
                    "backend": "fitz",
                    "error": "PDF is encrypted and requires a password.",
                    "pages": [],
                    "uncertainty": [
                        {
                            "page": None,
                            "issue": "encrypted_pdf",
                            "detail": "PDF requires password; cannot extract without credentials.",
                            "severity": "critical",
                        }
                    ],
                }
            backend = "fitz"
            for idx, page in enumerate(fitz_doc, start=1):
                blocks = page.get_text("blocks") or []
                ordered_blocks = _sort_blocks_reading_order(blocks, float(page.rect.width or 1.0))
                txt = "\n\n".join(ordered_blocks) if ordered_blocks else (page.get_text("text") or "")
                try:
                    imgs = page.get_image_info()
                    area = sum(
                        max(0.0, im["bbox"][2] - im["bbox"][0])
                        * max(0.0, im["bbox"][3] - im["bbox"][1])
                        for im in imgs
                    )
                    img_cov = min(area / max(page.rect.width * page.rect.height, 1.0), 1.0)
                except Exception:
                    img_cov = 0.0

                # Detect column layout from block spans
                w = float(page.rect.width or 1.0)
                left_c = sum(1 for b in blocks if len(b) >= 7 and b[6] == 0 and b[2] <= w * 0.54 and len(b[4].strip()) >= 20)
                right_c = sum(1 for b in blocks if len(b) >= 7 and b[6] == 0 and b[0] >= w * 0.46 and len(b[4].strip()) >= 20)
                col_mode = "two_column" if (left_c >= 2 and right_c >= 2) else "single_column"

                raw_pages_text.append(txt)
                raw_pages_layout.append(col_mode)
                raw_img_cov.append(img_cov)

                # Native PyMuPDF table detection when supported
                if hasattr(page, "find_tables"):
                    try:
                        tf = page.find_tables()
                        for t_idx, tbl in enumerate(getattr(tf, "tables", []) or [], start=1):
                            rows = tbl.extract() or []
                            if len(rows) >= 2 and len(rows[0]) >= 2:
                                clean_rows = [
                                    [re.sub(r"\s+", " ", (c or "").strip()) for c in r]
                                    for r in rows
                                ]
                                if _is_valid_extracted_table(clean_rows):
                                    extracted_tables.append(
                                        {
                                            "id": f"TBL_P{idx}_{t_idx}",
                                            "caption": "",
                                            "page": idx,
                                            "source_method": "pymupdf_find_tables",
                                            "headers": clean_rows[0],
                                            "rows": clean_rows[1:],
                                            "notes": "Verify merged/spanning cells if header spans multiple columns.",
                                        }
                                    )
                    except Exception:
                        pass
        except Exception as exc:
            return {
                "status": "failed",
                "backend": "fitz",
                "error": f"Failed opening PDF with fitz: {exc}",
                "pages": [],
                "uncertainty": [
                    {
                        "page": None,
                        "issue": "corrupted_pdf",
                        "detail": str(exc),
                        "severity": "critical",
                    }
                ],
            }
    elif cli.get("pdftotext"):
        proc = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 and not proc.stdout:
            return {
                "status": "failed",
                "backend": "pdftotext",
                "error": proc.stderr.strip(),
                "pages": [],
                "uncertainty": [
                    {
                        "page": None,
                        "issue": "pdftotext_failed",
                        "detail": proc.stderr.strip(),
                        "severity": "critical",
                    }
                ],
            }
        backend = "pdftotext"
        split_pages = proc.stdout.split("\f")
        if split_pages and split_pages[-1].strip() == "":
            split_pages = split_pages[:-1]
        for txt in split_pages:
            raw_pages_text.append(txt)
            raw_pages_layout.append("unknown")
            raw_img_cov.append(0.0)
        uncertainty.append(
            {
                "page": None,
                "issue": "text_only_backend",
                "detail": "Extracted via pdftotext without block geometry; verify multi-column reading order on dense pages.",
                "severity": "info",
            }
        )
    elif py_libs.get("pypdf") or py_libs.get("PyPDF2"):
        mod_name = "pypdf" if py_libs.get("pypdf") else "PyPDF2"
        mod = __import__(mod_name)
        reader = mod.PdfReader(str(pdf_path))
        if getattr(reader, "is_encrypted", False):
            return {
                "status": "failed",
                "backend": mod_name,
                "error": "PDF is encrypted.",
                "pages": [],
                "uncertainty": [
                    {"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF", "severity": "critical"}
                ],
            }
        backend = mod_name
        for page in reader.pages:
            raw_pages_text.append(page.extract_text() or "")
            raw_pages_layout.append("unknown")
            raw_img_cov.append(0.0)
    else:
        return {
            "status": "failed",
            "backend": "none",
            "error": "No PDF extraction backend installed.",
            "pages": [],
            "uncertainty": [
                {"page": None, "issue": "missing_backend", "detail": "No fitz/pdftotext/pypdf found.", "severity": "critical"}
            ],
        }

    # Optional pdfplumber table pass if installed and fitz found none
    if py_libs.get("pdfplumber") and not extracted_tables:
        try:
            import pdfplumber

            with pdfplumber.open(str(pdf_path)) as plumber_pdf:
                for p_idx, p_obj in enumerate(plumber_pdf.pages, start=1):
                    for t_idx, tbl in enumerate(p_obj.extract_tables() or [], start=1):
                        if tbl and len(tbl) >= 2:
                            clean_rows = [
                                [re.sub(r"\s+", " ", (c or "").strip()) for c in r]
                                for r in tbl
                            ]
                            if _is_valid_extracted_table(clean_rows):
                                extracted_tables.append(
                                    {
                                        "id": f"TBL_P{p_idx}_{t_idx}",
                                        "caption": "",
                                        "page": p_idx,
                                        "source_method": "pdfplumber",
                                        "headers": clean_rows[0],
                                        "rows": clean_rows[1:],
                                        "notes": "",
                                    }
                                )
        except Exception:
            pass

    repeated_norms = detect_running_headers_footers([t.splitlines() for t in raw_pages_text])
    ocr_used = 0

    for idx, (raw_txt, col_mode, img_cov) in enumerate(
        zip(raw_pages_text, raw_pages_layout, raw_img_cov), start=1
    ):
        cls, metrics = classify_page_text(raw_txt, img_cov)
        source_mode = backend
        cleaned = _strip_headers_footers(raw_txt, repeated_norms)

        if cls in ("image_only", "garbled_text") and ocr_used < max_ocr_pages:
            ocr_txt = _ocr_page_with_tesseract(pdf_path, idx, work_dir, fitz_doc=fitz_doc)
            if ocr_txt:
                ocr_used += 1
                cleaned = ocr_txt
                source_mode = f"{backend}+tesseract_ocr"
                uncertainty.append(
                    {
                        "page": idx,
                        "issue": "ocr_derived",
                        "detail": f"Page {idx} ({cls}) recovered via tesseract OCR; verify critical numbers/symbols.",
                        "severity": "warning",
                    }
                )
            else:
                uncertainty.append(
                    {
                        "page": idx,
                        "issue": cls,
                        "detail": f"Page {idx} classified as {cls}; OCR unavailable or returned empty.",
                        "severity": "warning",
                    }
                )
        elif cls in ("image_only", "sparse_text", "garbled_text"):
            uncertainty.append(
                {
                    "page": idx,
                    "issue": cls,
                    "detail": f"Page {idx} classified as {cls} ({';'.join(metrics.get('issues', []))}).",
                    "severity": "warning",
                }
            )

        pages_data.append(
            {
                "page": idx,
                "class": cls,
                "layout": col_mode,
                "extraction_source": source_mode,
                "char_count": len(cleaned.strip()),
                "text": cleaned.strip(),
            }
        )

    if any(l == "two_column" for l in raw_pages_layout):
        layout_type = "two_column"
    elif any(l == "single_column" for l in raw_pages_layout):
        layout_type = "single_column"

    # Build structured document elements with [[p.N]] provenance
    sections: list[dict[str, Any]] = []
    figures: list[dict[str, Any]] = []
    equations: list[dict[str, Any]] = []
    references: list[dict[str, Any]] = []
    caption_tables: list[dict[str, Any]] = []
    footnotes: list[dict[str, Any]] = []

    PRL_RUNIN_RE = re.compile(r"^([A-Z][^\n]{3,75})\.\s*[—–-]{1,2}\s+(.+)$")
    FOOTNOTE_RE = re.compile(r"^(\*+|\d{1,2}\s+[A-Z\u4e00-\u9fff][^\n]{10,}|[a-z]\)\s+[^\n]{5,})$")

    current_section: dict[str, Any] = {
        "id": "SEC_000",
        "heading": "Front Matter / Opening",
        "level": 1,
        "page_start": 1,
        "page_end": 1,
        "paragraphs": [],
    }
    in_references = False

    for p_rec in pages_data:
        pno = p_rec["page"]
        lines = [ln.strip() for ln in p_rec["text"].splitlines() if ln.strip()]
        n_lines = len(lines)
        l_idx = 0
        while l_idx < n_lines:
            ln = lines[l_idx]
            if not in_references and pno >= max(2, len(pages_data) - 2) and AIP_REF_START_RE.match(ln):
                in_references = True

            prl_m = PRL_RUNIN_RE.match(ln)
            if prl_m and len(prl_m.group(1).split()) <= 10 and not in_references:
                if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                    sections.append(current_section)
                current_section = {
                    "id": f"SEC_{len(sections) + 1:03d}",
                    "heading": prl_m.group(1).strip(),
                    "level": 1,
                    "page_start": pno,
                    "page_end": pno,
                    "paragraphs": [{"page": pno, "text": prl_m.group(2).strip()}],
                }
                l_idx += 1
                continue

            is_standalone_roman = bool(STANDALONE_ROMAN_RE.match(ln))
            is_standalone_letter = bool(STANDALONE_LETTER_RE.match(ln))
            if (is_standalone_roman or is_standalone_letter) and not in_references and l_idx + 1 < n_lines:
                nxt = lines[l_idx + 1]
                if (
                    3 <= len(nxt) <= 85
                    and nxt[0].isupper()
                    and not nxt.endswith(("(", ",", ";", ".", ":", ")"))
                    and not TABLE_CAPTION_RE.match(nxt)
                    and not FIG_CAPTION_RE.match(nxt)
                ):
                    if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                        sections.append(current_section)
                    heading_text = f"{ln} {nxt}"
                    current_section = {
                        "id": f"SEC_{len(sections) + 1:03d}",
                        "heading": heading_text,
                        "level": 1 if is_standalone_roman else 2,
                        "page_start": pno,
                        "page_end": pno,
                        "paragraphs": [],
                    }
                    l_idx += 2
                    continue

            sec_m = SECTION_RE.match(ln)
            if sec_m and _looks_like_heading(ln, sec_m):
                if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                    sections.append(current_section)
                num_prefix = sec_m.group(1) or ""
                level = num_prefix.count(".") + 1 if num_prefix else 1
                if re.search(r"^(References|Bibliography|参考文献)$", ln, re.IGNORECASE):
                    in_references = True
                current_section = {
                    "id": f"SEC_{len(sections) + 1:03d}",
                    "heading": ln,
                    "level": level,
                    "page_start": pno,
                    "page_end": pno,
                    "paragraphs": [],
                }
                l_idx += 1
                continue

            if l_idx >= max(0, n_lines - 6) and not in_references and FOOTNOTE_RE.match(ln):
                footnotes.append({"page": pno, "text": ln[:250]})

            current_section["page_end"] = pno
            current_section["paragraphs"].append({"page": pno, "text": ln})

            tbl_m = TABLE_CAPTION_RE.match(ln)
            if tbl_m:
                caption_tables.append({"page": pno, "caption": tbl_m.group(1)})

            fig_m = FIG_CAPTION_RE.match(ln)
            if fig_m:
                lbl_m = re.match(r"^((?:Figure|Fig\.?)\s+\d+|图\s*\d+)", ln, re.IGNORECASE)
                label = lbl_m.group(1).strip() if lbl_m else fig_m.group(1).split(":")[0].strip()
                figures.append(
                    {
                        "id": f"FIG_{len(figures) + 1:03d}",
                        "label": label,
                        "page": pno,
                        "caption": ln[:300],
                    }
                )

            if (EQ_NUM_RE.search(ln) or GREEK_MATH_RE.search(ln)) and len(ln) <= 220:
                eq_m = EQ_NUM_RE.search(ln)
                if eq_m or (len(GREEK_MATH_RE.findall(ln)) >= 2 and "=" in ln):
                    eq_text = ln
                    if (
                        re.fullmatch(r"\(\d+(?:\.\d+)?\)", ln)
                        and l_idx > 0
                        and len(lines[l_idx - 1]) <= 140
                        and not SECTION_RE.match(lines[l_idx - 1])
                    ):
                        eq_text = f"{lines[l_idx - 1]} {ln}"
                    equations.append(
                        {
                            "id": f"EQ_{len(equations) + 1:03d}",
                            "label": eq_m.group(1).strip() if eq_m else f"inline-p{pno}",
                            "page": pno,
                            "text": eq_text,
                            "has_greek_or_math_symbols": bool(GREEK_MATH_RE.search(eq_text)),
                        }
                    )

            if in_references and REF_ITEM_RE.match(ln):
                references.append(
                    {
                        "index": len(references) + 1,
                        "page": pno,
                        "text": ln[:350],
                    }
                )
            l_idx += 1

    if current_section["paragraphs"] or not sections:
        sections.append(current_section)

    # Attach detected captions to tables on matching pages
    for cap in caption_tables:
        is_cont = bool(re.search(r"\bcontinued\b|续表", cap["caption"], re.I))
        matched = [t for t in extracted_tables if t["page"] == cap["page"] and not t["caption"]]
        if matched:
            matched[0]["caption"] = cap["caption"]
            if is_cont:
                matched[0]["continued_table"] = True
        else:
            extracted_tables.append(
                {
                    "id": f"TBL_CAP_{len(extracted_tables) + 1:03d}",
                    "caption": cap["caption"],
                    "page": cap["page"],
                    "continued_table": is_cont,
                    "source_method": "caption_detection_fallback",
                    "headers": [],
                    "rows": [],
                    "notes": "Table caption detected in text; inspect rendered page PNG if structured grid is required.",
                }
            )
            uncertainty.append(
                {
                    "page": cap["page"],
                    "issue": "table_grid_unextracted",
                    "detail": f"Detected '{cap['caption'][:80]}' without programmatic grid; render page PNG to verify.",
                    "severity": "info",
                }
            )

    # Compact section view for result.json (keep full anchored text in work/full_anchored.md)
    compact_sections = []
    for sec in sections:
        preview_lines = [p["text"] for p in sec["paragraphs"][:4]]
        compact_sections.append(
            {
                "id": sec["id"],
                "heading": sec["heading"],
                "level": sec["level"],
                "page_start": sec["page_start"],
                "page_end": sec["page_end"],
                "paragraph_count": len(sec["paragraphs"]),
                "text_preview": " ".join(preview_lines)[:320],
            }
        )

    first_page_lines = [ln.strip() for ln in pages_data[0]["text"].splitlines() if ln.strip()] if pages_data else []
    title_guess = ""
    if fitz_doc is not None and len(fitz_doc) > 0:
        try:
            p0 = fitz_doc[0]
            h0 = float(p0.rect.height or 1000.0)
            pdict = p0.get_text("dict")
            candidates: list[tuple[float, float, str]] = []
            for blk in pdict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    # Skip vertical margin text (e.g. arXiv watermark)
                    bbox = ln.get("bbox", (0, 0, 0, 0))
                    if bbox[1] > h0 * 0.55 or (bbox[2] - bbox[0]) < 20:
                        continue
                    spans = ln.get("spans", [])
                    txt = "".join(sp.get("text", "") for sp in spans).strip()
                    if len(txt) < 4 or re.search(r"^(?:doi:|http|©|\x01|arxiv:|preprint|provided proper|reproduce the|solely for|vol\.|第\d+卷|studies in )", txt, re.I):
                        continue
                    max_sz = max((float(sp.get("size", 0.0)) for sp in spans), default=0.0)
                    candidates.append((round(max_sz, 1), bbox[1], txt))
            if candidates:
                top_sz = max(c[0] for c in candidates)
                title_parts = [c[2] for c in sorted(candidates, key=lambda x: x[1]) if c[0] >= top_sz - 0.8][:3]
                title_guess = " ".join(title_parts).strip()[:200]
        except Exception:
            title_guess = ""
    if not title_guess:
        title_guess = next(
            (
                ln
                for ln in first_page_lines
                if len(ln) >= 10
                and not re.search(r"^(?:doi:|http|©|\x01|printed in|vol\.|pp\.|\d{4}\.?$|arxiv:|preprint|provided proper attribution|reproduce the|solely for|permission to|studies in |journal of )", ln, re.I)
                and not re.search(r"\b\d+\s*:\s*\d+[–-]\d+,\s*\d{4}\b", ln)
                and not re.search(r"^\d+[\.．]\s*\d+$", ln)
            ),
            first_page_lines[0] if first_page_lines else "",
        )[:200]
    abstract_text = ""
    for sec in compact_sections:
        if "abstract" in sec["heading"].lower() or "摘要" in sec["heading"]:
            abstract_text = sec["text_preview"]
            break

    authors_affiliations: list[str] = []
    if first_page_lines:
        seen_title = False
        for ln in first_page_lines[:18]:
            if title_guess and (
                title_guess[:20].lower() in ln.lower()
                or (len(ln) >= 6 and ln.lower() in title_guess.lower())
            ):
                seen_title = True
                continue
            if re.search(r"^(?:abstract|introduction|1[\.\s]+introduction|［?摘要|keywords|[（(]?\s*dated:)", ln, re.I):
                break
            if seen_title or len(authors_affiliations) < 6:
                if len(ln) >= 3 and not re.search(r"^(?:arxiv:|preprint|doi:|http)", ln, re.I):
                    authors_affiliations.append(ln[:160])
                    if len(authors_affiliations) >= 6:
                        break

    has_warnings = any(u.get("severity") in ("warning", "critical") for u in uncertainty)
    status = "partial" if has_warnings else "completed"

    return {
        "status": status,
        "backend": backend,
        "document": {
            "title": title_guess,
            "authors_affiliations": authors_affiliations,
            "abstract": abstract_text,
            "page_count": len(pages_data),
            "layout_type": layout_type,
            "headers_footers": sorted(repeated_norms),
        },
        "sections": compact_sections,
        "tables": extracted_tables,
        "equations": equations[:60],
        "figures": figures,
        "footnotes": footnotes[:40],
        "references": references[:120],
        "page_index": [
            {
                "page": p["page"],
                "class": p["class"],
                "layout": p["layout"],
                "extraction_source": p["extraction_source"],
                "char_count": p["char_count"],
            }
            for p in pages_data
        ],
        "pages": pages_data,
        "uncertainty": uncertainty,
    }


def _build_contract_result(
    case_data: dict[str, Any],
    extraction: dict[str, Any],
    pdf_paths: list[Path],
    load_notes: list[str],
) -> dict[str, Any]:
    """Assemble result.json preserving case_id and all output_contract keys."""
    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            if isinstance(v, dict):
                result[k] = {}
            elif isinstance(v, list):
                result[k] = []
            else:
                result[k] = ""

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = extraction.get("status", "partial")
    result["sources"] = [
        {
            "path": str(p),
            "type": "pdf",
            "backend": extraction.get("backend", "unknown"),
            "pages_total": extraction.get("document", {}).get("page_count", 0),
        }
        for p in pdf_paths
    ]

    uncertainty = list(extraction.get("uncertainty", []))
    for note in load_notes:
        uncertainty.append({"page": None, "issue": "input_note", "detail": note, "severity": "warning"})
    result["uncertainty"] = uncertainty

    result["change_records"] = [
        {
            "step": "extract_pdf",
            "action": "automated_pdf_extraction",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": (
                f"Extracted {extraction.get('document', {}).get('page_count', 0)} pages "
                f"via {extraction.get('backend', 'none')}; "
                f"sections={len(extraction.get('sections', []))}, "
                f"tables={len(extraction.get('tables', []))}, "
                f"equations={len(extraction.get('equations', []))}, "
                f"figures={len(extraction.get('figures', []))}."
            ),
        }
    ]

    for key in ("document", "sections", "tables", "equations", "figures", "footnotes", "references", "page_index"):
        if key in extraction:
            result[key] = extraction[key]

    # If output_contract defines domain-specific keys not in the default set, populate safe summary links
    if isinstance(contract, dict):
        for k in contract:
            if k not in result or result[k] in ("", [], {}):
                if "answer" in k.lower() or "summary" in k.lower() or "content" in k.lower():
                    result[k] = extraction.get("document", {}).get("abstract") or (
                        f"Parsed {extraction.get('document', {}).get('page_count', 0)} pages; see sections/tables/full_anchored.md."
                    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract structured scientific PDF outputs.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pdf", type=Path, default=None, help="Optional explicit PDF path")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--triage", type=Path, default=None)
    parser.add_argument("--max-ocr-pages", type=int, default=12)
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    env_info = probe_environment()
    case_data, pdfs, load_notes = load_case_and_pdfs(args.case_json, args.pdf)

    if not pdfs:
        extraction = {
            "status": "failed",
            "backend": "none",
            "document": {"page_count": 0},
            "sections": [],
            "tables": [],
            "equations": [],
            "figures": [],
            "references": [],
            "page_index": [],
            "pages": [],
            "uncertainty": [
                {
                    "page": None,
                    "issue": "missing_pdf",
                    "detail": "No readable PDF found from case.json or input directory.",
                    "severity": "critical",
                }
            ],
        }
    else:
        extraction = extract_pdf(pdfs[0], args.work_dir, env_info, max_ocr_pages=args.max_ocr_pages)

    # Save pages.json & full_anchored.md in work_dir
    pages = extraction.pop("pages", [])
    pages_path = args.work_dir / "pages.json"
    pages_path.write_text(
        json.dumps({"pdf_path": str(pdfs[0]) if pdfs else "", "pages": pages}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    md_lines = [f"# Page-Anchored Extraction ({pdfs[0].name if pdfs else 'none'})\n"]
    for p in pages:
        md_lines.append(f"\n[[p.{p['page']}]] ({p['class']} | {p['extraction_source']})\n")
        md_lines.append(p["text"] + "\n")
    (args.work_dir / "full_anchored.md").write_text("\n".join(md_lines), encoding="utf-8")

    result_obj = _build_contract_result(case_data, extraction, pdfs, load_notes)
    result_path = args.output_dir / "result.json"
    result_path.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"Wrote {result_path} (status={result_obj['status']}, "
        f"pages={len(pages)}, sections={len(result_obj.get('sections', []))})"
    )
    return 0 if result_obj["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
