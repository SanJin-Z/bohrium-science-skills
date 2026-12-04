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
    case_questions,
    case_specific_fields,
    classify_page_text,
    detect_running_headers_footers,
    load_case_and_pdfs,
    normalize_output_contract,
    probe_environment,
)

SECTION_RE = re.compile(
    r"^(?:(\d+(?:\.\d+){0,3})(?:\.|\s+)\s*([A-Z\u4e00-\u9fff][^\n]{1,75})|"
    r"([IVX]+\.\s+[A-Z][^\n]{1,65})|"
    r"([一二三四五六七八九十]+(?:、|\s{1,4})[^\n]{1,48})|"
    r"((?i:Abstract|Introduction|Background|Related\s+Work|Method(?:s|ology)?|"
    r"Experiments?|Evaluation|Results?|Discussion|Conclusion(?:s)?|References|"
    r"Bibliography|Acknowledgments?|Appendix|Author\s+Declarations|Data\s+Availability)|"
    r"[【［]?\s*(?:摘\s*要|引\s*言|绪\s*论|相关工作|"
    r"研究方法|实\s*验|结\s*果|讨\s*论|结\s*论|参考文献|致\s*谢)\s*[】］]?))$"
)
STANDALONE_ROMAN_RE = re.compile(r"^[IVX]{1,4}\.$")
STANDALONE_LETTER_RE = re.compile(r"^[A-F]\.$")
STANDALONE_ZH_RE = re.compile(r"^[一二三四五六七八九十]+$")
TABLE_CAPTION_RE = re.compile(
    r"^(Table\s+(?:\d+|[IVXLCDM]+)[\.:：]\s*[^\n]*|表\s*\d+[\.:：]?\s*[^\n]*)",
    re.IGNORECASE,
)
FIG_CAPTION_RE = re.compile(
    r"^((?:Figure|Fig\.)\s+\d+[\.:：]\s*[^\n]*|图\s*\d+[\.:：]?\s*[^\n]*)",
    re.IGNORECASE,
)
EQ_NUM_RE = re.compile(r"((?:^|\s)\(\d+(?:\.\d+)?\)\s*$|Eq\.?\s*\(?\d+\)?|式\s*[（(]\d+[)）])")
AIP_REF_START_RE = re.compile(r"^(?:\^\{)?\d{1,3}(?:\})?\s*[A-Z]\.\s+[A-Z]")
PRL_REF_START_RE = re.compile(r"^\[1\]\s+[A-Z\u4e00-\u9fff]")
REF_ITEM_RE = re.compile(
    r"^(\[\d{1,3}\]|(?:\^\{)?\d{1,3}(?:\})?\s*[A-Z]\.\s+|(?!19\d{2}|20\d{2})\d{1,3}\.\s+[A-Z\u4e00-\u9fff]|[A-Z][A-Za-z\u00C0-\u024F' -]+,\s*[A-Z]\..{10,})"
)
SUP_SUB_STRIP_RE = re.compile(r"[\^_]\{([^}]*)\}")
FOOTNOTE_START_RE = re.compile(
    r"^(?:\^\{)?([a-z]\)|\*+|†|‡|§|①|\d{1,2}\))(?:\})?\s*([^\n]{5,})$|^(Electronic mail:|Corresponding author|【收稿日期】|【作者简介】)",
    re.I,
)
INLINE_ABS_LABEL_RE = re.compile(r"^(?:[【［]?\s*摘\s*要\s*[】］]?|Abstract)\s*[:：.—-]\s*(.+)$", re.I)
ABS_STOP_RE = re.compile(
    r"^(?:关键词|key\s*words|中图分类号|文献标识码|文章编号|I\.\s+|1\.\s+|[一二三四五六七八九十]+(?:、|\s{1,4}))",
    re.I,
)
MASTHEAD_RE = re.compile(
    r"(?:^第\s*\d+\s*卷|\bVol[\.．]\s*\d+|\bNo[\.．]\s*\d+|^\d{4}\s*年\s*\d+\s*月|"
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[\.．,\s]+\d{4}|"
    r"^Studies\s+in\s+|^Journal\s+of\s+|^科学技术哲学研究$|^China\s+Academic\s+Journal)",
    re.I,
)
ZH_DATE_COUNTER_RE = re.compile(r"^(?:年|月|日|世纪|个|次|条|种|项|章|节|页|倍|%|％|来|方面)")
STOP_TAIL_WORDS = {"the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with", "that", "which", "usually", "not", "be", "is", "are", "was", "were"}
UNIT_TOKENS = {"THz", "GHz", "MHz", "kHz", "Hz", "nm", "um", "mm", "cm", "mS", "eV", "meV", "K", "mK", "%"}


def _plain_text(text: str) -> str:
    return SUP_SUB_STRIP_RE.sub(r"\1", text)


def _normalize_zh_split_labels(lines: list[str]) -> list[str]:
    """Rejoin wide-spaced Chinese section labels split across consecutive lines."""
    merged: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        cur = lines[i].strip()
        nxt = lines[i + 1].strip() if i + 1 < n else ""
        nxt2 = lines[i + 2].strip() if i + 2 < n else ""
        if cur == "摘" and re.match(r"^要\s*[:：]?", nxt):
            merged.append(f"摘要{nxt[1:].lstrip()}")
            i += 2
            continue
        if cur == "关" and nxt == "键" and re.match(r"^词\s*[:：]?", nxt2):
            merged.append(f"关键词{nxt2[1:].lstrip()}")
            i += 3
            continue
        if cur == "关键" and re.match(r"^词\s*[:：]?", nxt):
            merged.append(f"关键词{nxt[1:].lstrip()}")
            i += 2
            continue
        merged.append(cur)
        i += 1
    return merged


def _looks_like_heading(line: str, sec_m: re.Match[str]) -> bool:
    """Filter out dates, OCR garble, footnotes, and sentence fragments masquerading as headings."""
    plain = _plain_text(line)
    if len(plain) > 90 or plain.endswith((".", "。", ",", "，", ";", "；", "-")):
        return False
    # Filter OCR-garbled headings with heavy symbol noise or isolated 1-2 char fragments
    non_word_syms = sum(1 for ch in plain if not (ch.isalnum() or "\u4e00" <= ch <= "\u9fff" or ch.isspace() or ch in ".,:;()-–—"))
    if plain and (non_word_syms / len(plain)) > 0.25:
        return False
    tokens = plain.split()
    weird_short = sum(
        1 for t in tokens
        if len(t) <= 2 and not t.isdigit() and not re.match(r"^(?:in|of|to|on|at|by|as|or|is|a|an|no|ii|iv|vi|ix|xi|[ivx]+\.|[a-z]\.)$", t, re.I)
    )
    if weird_short >= 3:
        return False

    if sec_m.group(4):
        body_4 = re.sub(r"^[一二三四五六七八九十]+(?:、|\s+)", "", plain).strip()
        if "、" not in plain:
            if len(plain) > 35 or ZH_DATE_COUNTER_RE.match(body_4) or re.search(r"[，。；！？]", body_4):
                return False
        elif len(plain) > 55 or re.search(r"[。！？]", body_4):
            return False
        return True
    if sec_m.group(3) or sec_m.group(5):
        return True

    num_str = sec_m.group(1) or ""
    if num_str.startswith("0"):
        return False
    first_num = int(num_str.split(".")[0]) if num_str.split(".")[0].isdigit() else 0
    body = (sec_m.group(2) or "").strip()
    if first_num >= 1900 or ZH_DATE_COUNTER_RE.match(body):
        return False
    if "." not in num_str and first_num >= 15:
        return False
    cjk_cnt = sum(1 for c in body if "\u4e00" <= c <= "\u9fff")
    if cjk_cnt >= 8 and (len(body) > 26 or re.search(r"[，。；！？]", body) or body.endswith(("的", "了", "着", "和", "与"))):
        return False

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


def _format_dict_line(spans: list[dict[str, Any]]) -> tuple[str, float]:
    """Reconstruct one PDF line with ^{...} superscript and _{...} subscript tags."""
    size_weights: dict[float, int] = {}
    for sp in spans:
        t = str(sp.get("text", ""))
        if t.strip():
            sz = round(float(sp.get("size", 0.0)), 1)
            size_weights[sz] = size_weights.get(sz, 0) + len(t.strip())
    if not size_weights:
        return "", 0.0
    dom_size = max(size_weights.items(), key=lambda kv: (kv[1], kv[0]))[0]
    y_vals = [
        float(sp.get("origin", (0.0, 0.0))[1])
        for sp in spans
        if str(sp.get("text", "")).strip() and float(sp.get("size", 0.0)) >= dom_size - 0.5
    ]
    dom_y = sum(y_vals) / len(y_vals) if y_vals else 0.0

    tagged: list[tuple[str, str]] = []
    for sp in spans:
        raw = str(sp.get("text", ""))
        if not raw:
            continue
        sz = float(sp.get("size", 0.0))
        flags = int(sp.get("flags", 0))
        oy = float(sp.get("origin", (0.0, dom_y))[1])
        stripped = raw.strip()
        kind = "norm"
        if stripped and len(stripped) <= 24 and sz <= dom_size * 0.86:
            if oy <= dom_y - 1.2 or ((flags & 1) and oy <= dom_y + 0.2):
                kind = "sup"
            elif oy >= dom_y + 0.8:
                kind = "sub"
        elif not stripped and tagged and tagged[-1][0] in ("sup", "sub"):
            # Tentatively carry space inside sup/sub run; trimmed cleanly if followed by norm
            kind = tagged[-1][0]
        tagged.append((kind, raw))

    # Merge contiguous sup/sub runs cleanly
    merged: list[tuple[str, str]] = []
    for kind, raw in tagged:
        if merged and merged[-1][0] == kind:
            merged[-1] = (kind, merged[-1][1] + raw)
        else:
            merged.append((kind, raw))

    parts: list[str] = []
    for kind, chunk in merged:
        if kind in ("sup", "sub"):
            lead = chunk[: len(chunk) - len(chunk.lstrip())]
            trail = chunk[len(chunk.rstrip()) :]
            core = chunk.strip()
            if not core:
                parts.append(chunk)
            else:
                prefix = "^" if kind == "sup" else "_"
                parts.append(f"{lead}{prefix}{{{core}}}{trail}")
        else:
            parts.append(chunk)
    return "".join(parts).rstrip(), dom_size


def _extract_fitz_page_geometry(page: Any) -> dict[str, Any]:
    """Extract block-ordered text, line geometry, body font size, and footnote rules via PyMuPDF dict."""
    pw = float(page.rect.width or 1.0)
    ph = float(page.rect.height or 1.0)
    pdict = page.get_text("dict") or {}

    blocks_meta: list[dict[str, Any]] = []
    size_hist: dict[float, int] = {}

    for blk in pdict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        bx0, by0, bx1, by1 = blk.get("bbox", (0.0, 0.0, 0.0, 0.0))
        line_metas: list[dict[str, Any]] = []
        line_texts: list[str] = []
        for ln in blk.get("lines", []):
            lx0, ly0, lx1, ly1 = ln.get("bbox", (bx0, by0, bx1, by1))
            # Skip rotated vertical watermark strips (e.g. arXiv margin stamp)
            dir_vec = ln.get("dir", (1.0, 0.0))
            if abs(float(dir_vec[1])) > 0.7:
                continue
            fmt_txt, dom_sz = _format_dict_line(ln.get("spans", []))
            if not fmt_txt.strip():
                continue
            plain_len = len(_plain_text(fmt_txt).strip())
            if dom_sz > 0:
                size_hist[dom_sz] = size_hist.get(dom_sz, 0) + plain_len
            col = "wide" if (lx0 < pw * 0.35 and lx1 > pw * 0.65) else ("left" if lx1 <= pw * 0.54 else "right")
            line_metas.append(
                {
                    "x0": float(lx0),
                    "y0": float(ly0),
                    "x1": float(lx1),
                    "y1": float(ly1),
                    "dom_size": dom_sz,
                    "col": col,
                    "text": fmt_txt.strip(),
                }
            )
            line_texts.append(fmt_txt.rstrip())
        if line_texts:
            blocks_meta.append(
                {
                    "bbox": (float(bx0), float(by0), float(bx1), float(by1)),
                    "text": "\n".join(line_texts),
                    "lines": line_metas,
                }
            )

    body_size = max(size_hist.items(), key=lambda kv: (kv[1], kv[0]))[0] if size_hist else 10.0

    wide = [b for b in blocks_meta if b["bbox"][0] < pw * 0.35 and b["bbox"][2] > pw * 0.65]
    cols = [b for b in blocks_meta if b not in wide]
    left = [b for b in cols if b["bbox"][2] <= pw * 0.54]
    right = [b for b in cols if b["bbox"][2] > pw * 0.54]
    is_two_col = len(left) >= 2 and len(right) >= 2

    # Conserved vertical-center partitioning across wide full-span bands (never drops overlapping lines)
    if not is_two_col:
        ordered_blocks = sorted(blocks_meta, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))
    else:
        wide.sort(key=lambda b: ((b["bbox"][1] + b["bbox"][3]) / 2.0, b["bbox"][1], b["bbox"][0]))
        wide_cys = [(wb["bbox"][1] + wb["bbox"][3]) / 2.0 for wb in wide]
        b_left: list[list[dict[str, Any]]] = [[] for _ in range(len(wide) + 1)]
        b_right: list[list[dict[str, Any]]] = [[] for _ in range(len(wide) + 1)]
        for b in left:
            cy = (b["bbox"][1] + b["bbox"][3]) / 2.0
            pos = sum(1 for wcy in wide_cys if cy >= wcy)
            b_left[pos].append(b)
        for b in right:
            cy = (b["bbox"][1] + b["bbox"][3]) / 2.0
            pos = sum(1 for wcy in wide_cys if cy >= wcy)
            b_right[pos].append(b)
        ordered_blocks = []
        for idx in range(len(wide) + 1):
            bl = sorted(b_left[idx], key=lambda b: (b["bbox"][1], b["bbox"][0]))
            br = sorted(b_right[idx], key=lambda b: (b["bbox"][1], b["bbox"][0]))
            ordered_blocks.extend(bl + br)
            if idx < len(wide):
                ordered_blocks.append(wide[idx])

    ordered_texts = [b["text"] for b in ordered_blocks]
    ordered_lines = [lm for b in ordered_blocks for lm in b["lines"]]

    # Detect solitary short horizontal footnote separator rules (filtering out paired booktabs table rules)
    all_h_rules: list[dict[str, float]] = []
    footnote_rules: list[dict[str, float]] = []
    try:
        for dr in page.get_drawings() or []:
            rc = dr.get("rect")
            if not rc:
                continue
            w_r = float(rc.x1 - rc.x0)
            h_r = float(rc.y1 - rc.y0)
            if h_r <= 3.0 and w_r >= pw * 0.08:
                all_h_rules.append({"x0": float(rc.x0), "x1": float(rc.x1), "y": float(rc.y0), "w": w_r})
        for r in all_h_rules:
            if not (pw * 0.08 <= r["w"] <= pw * 0.38 and r["y"] >= ph * 0.50):
                continue
            if not is_two_col and r["x0"] > pw * 0.25:
                continue
            has_parallel_pair = any(
                other is not r
                and abs(other["x0"] - r["x0"]) <= 18.0
                and abs(other["x1"] - r["x1"]) <= 18.0
                and abs(other["y"] - r["y"]) >= 8.0
                for other in all_h_rules
            )
            has_same_row_cmidrule = any(
                other is not r and abs(other["y"] - r["y"]) <= 4.0 for other in all_h_rules
            )
            enclosed_by_table_rule = any(
                other is not r and other["w"] >= pw * 0.45 and -40.0 <= other["y"] - r["y"] <= 260.0
                for other in all_h_rules
            )
            if not has_parallel_pair and not has_same_row_cmidrule and not enclosed_by_table_rule:
                footnote_rules.append({"x0": r["x0"], "x1": r["x1"], "y": r["y"]})
    except Exception:
        pass

    return {
        "text": "\n\n".join(ordered_texts),
        "blocks": [
            {"bbox": [float(v) for v in b["bbox"]], "text": b["text"]}
            for b in ordered_blocks
        ],
        "lines": ordered_lines,
        "body_size": body_size,
        "page_width": pw,
        "page_height": ph,
        "col_mode": "two_column" if is_two_col else "single_column",
        "footnote_rules": footnote_rules,
    }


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

    # Partition vertically by wide spans using conserved vertical centers
    wide.sort(key=lambda b: ((b[1] + b[3]) / 2.0, b[1], b[0]))
    wide_cys = [(wb[1] + wb[3]) / 2.0 for wb in wide]
    b_left: list[list[Any]] = [[] for _ in range(len(wide) + 1)]
    b_right: list[list[Any]] = [[] for _ in range(len(wide) + 1)]
    for b in left:
        cy = (b[1] + b[3]) / 2.0
        pos = sum(1 for wcy in wide_cys if cy >= wcy)
        b_left[pos].append(b)
    for b in right:
        cy = (b[1] + b[3]) / 2.0
        pos = sum(1 for wcy in wide_cys if cy >= wcy)
        b_right[pos].append(b)

    output: list[str] = []
    for idx in range(len(wide) + 1):
        band_left = sorted(b_left[idx], key=lambda b: (b[1], b[0]))
        band_right = sorted(b_right[idx], key=lambda b: (b[1], b[0]))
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


def _is_valid_extracted_table(
    clean_rows: list[list[str]],
    page_has_table_caption: bool = False,
    page_has_fig_caption: bool = False,
) -> bool:
    """Filter out degenerate vector-figure bounding boxes misdetected as tables."""
    non_empty_rows = [r for r in clean_rows if any(c for c in r)]
    if len(non_empty_rows) < 2:
        return False
    col_count = max(len(r) for r in non_empty_rows)
    active_cols = sum(1 for c_idx in range(col_count) if any(c_idx < len(r) and r[c_idx] for r in non_empty_rows))
    if active_cols < 2:
        return False
    non_empty_cells = [c for r in non_empty_rows for c in r if c]
    density = len(non_empty_cells) / max(len(non_empty_rows) * active_cols, 1)
    num_cells = sum(1 for c in non_empty_cells if re.search(r"\d", c))
    long_cells = sum(1 for c in non_empty_cells if len(c) >= 10)

    # Vector schematic diagrams often appear on pages with Fig. captions and no Table caption
    if not page_has_table_caption and page_has_fig_caption:
        if len(non_empty_rows) < 3 or density < 0.55 or (num_cells < 2 and long_cells < 2):
            return False
    if density < (0.30 if page_has_table_caption else 0.42):
        return False
    if not page_has_table_caption and num_cells == 0 and max((len(c) for c in non_empty_cells), default=0) <= 8:
        return False
    return True


def _table_caption_key(caption: str) -> tuple[str, str] | None:
    """Return a stable table number for matching an explicit continued caption."""
    match = re.match(r"^\s*(Table\s+(\d+|[IVXLCDM]+)|表\s*(\d+))", caption, re.I)
    if not match:
        return None
    number = match.group(2) or match.group(3) or ""
    return ("table" if match.group(2) else "表", number.upper())


def _normalized_table_header(cells: list[str]) -> list[str]:
    return [re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", cell.lower()) for cell in cells]


def _merge_explicit_cross_page_tables(
    tables: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge only compatible, explicitly labelled continuations on adjacent pages.

    The page range provides provenance for the merged record.  Ambiguous column
    layouts remain separate instead of risking silent cell-to-column shifts.
    """
    consumed: set[str] = set()
    for continuation in sorted(tables, key=lambda item: (item["page"], item["id"])):
        if not continuation.get("continued_table"):
            continue
        page_no = continuation["page"]
        caption_key = _table_caption_key(continuation.get("caption", ""))
        candidates = [
            table for table in tables
            if table["id"] not in consumed
            and not table.get("continued_table")
            and table.get("page_end", table["page"]) == page_no - 1
            and _table_caption_key(table.get("caption", "")) == caption_key
        ]
        if not candidates:
            continue
        primary = candidates[-1]
        continuation["continued_from_page"] = page_no - 1
        primary_headers = primary.get("headers") or []
        continuation_headers = continuation.get("headers") or []
        if not primary_headers or not continuation_headers or len(primary_headers) != len(continuation_headers):
            continue
        repeated_header = _normalized_table_header(primary_headers) == _normalized_table_header(continuation_headers)
        if not repeated_header and not continuation.get("header_uncertain"):
            continue
        new_rows = continuation.get("rows", []) if repeated_header else [continuation_headers, *continuation.get("rows", [])]
        if not new_rows:
            continue
        primary.setdefault("rows", []).extend(new_rows)
        primary["page_end"] = page_no
        primary["notes"] = (
            f"Explicit continuation merged through p.{page_no}; row order preserved. "
            "Verify merged/spanning cells against the source pages."
        )
        consumed.add(continuation["id"])
    return [table for table in tables if table["id"] not in consumed]


def _strip_headers_footers(text: str, repeated_norms: set[str], page_num: int = 0) -> str:
    """Remove repeated running header/footer lines while protecting page-1 author lines."""
    if not repeated_norms:
        return text
    lines = text.splitlines()
    kept: list[str] = []
    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        is_edge = idx < 3 or idx >= max(0, len(lines) - 3)
        if is_edge and stripped:
            norm = re.sub(r"\d+", "#", _plain_text(stripped))
            if norm in repeated_norms:
                if page_num == 1 and idx < 3:
                    if not re.search(r"(?:©|copyright|\bvol\.|\bno\.|第\s*\d+\s*卷|issn|doi:|^\d+$)", _plain_text(stripped), re.I):
                        kept.append(ln)
                        continue
                continue
        kept.append(ln)
    return "\n".join(kept)


def _build_evidence_blocks(
    page_num: int,
    cleaned_text: str,
    geometry: dict[str, Any] | None,
    repeated_norms: set[str],
    use_geometry: bool,
) -> list[dict[str, Any]]:
    """Create stable page/block/bbox evidence units without duplicating page text."""
    candidates: list[tuple[str, list[float] | None]] = []
    if use_geometry and geometry:
        for block in geometry.get("blocks", []):
            text = _strip_headers_footers(block.get("text", ""), repeated_norms, page_num).strip()
            if text:
                bbox = [round(float(v), 3) for v in block.get("bbox", [])]
                candidates.append((text, bbox if len(bbox) == 4 else None))
    if not candidates:
        for part in re.split(r"\n\s*\n", cleaned_text):
            text = part.strip()
            if text:
                candidates.append((text, None))
    return [
        {
            "block_id": f"p{page_num}b{block_num:03d}",
            "page": page_num,
            "bbox": bbox,
            "text": text,
        }
        for block_num, (text, bbox) in enumerate(candidates, start=1)
    ]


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
    raw_table_candidates: list[dict[str, Any]] = []
    page_geom_map: dict[int, dict[str, Any]] = {}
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
                geom = _extract_fitz_page_geometry(page)
                page_geom_map[idx] = geom
                txt = geom["text"] or (page.get_text("text") or "")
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

                raw_pages_text.append(txt)
                raw_pages_layout.append(geom["col_mode"])
                raw_img_cov.append(img_cov)

                # Native PyMuPDF table detection (filtered after page captions are known)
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
                                clean_rows = [r for r in clean_rows if any(c for c in r)]
                                if clean_rows:
                                    raw_table_candidates.append(
                                        {
                                            "id": f"TBL_P{idx}_{t_idx}",
                                            "page": idx,
                                            "source_method": "pymupdf_find_tables",
                                            "clean_rows": clean_rows,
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
    if py_libs.get("pdfplumber") and not raw_table_candidates:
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
                            clean_rows = [r for r in clean_rows if any(c for c in r)]
                            if clean_rows:
                                raw_table_candidates.append(
                                    {
                                        "id": f"TBL_P{p_idx}_{t_idx}",
                                        "page": p_idx,
                                        "source_method": "pdfplumber",
                                        "clean_rows": clean_rows,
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
        cleaned = _strip_headers_footers(raw_txt, repeated_norms, page_num=idx)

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

        cleaned = cleaned.strip()
        evidence_blocks = _build_evidence_blocks(
            idx,
            cleaned,
            page_geom_map.get(idx),
            repeated_norms,
            use_geometry=(source_mode == backend),
        )
        pages_data.append(
            {
                "page": idx,
                "class": cls,
                "layout": col_mode,
                "extraction_source": source_mode,
                "char_count": len(cleaned),
                "text": cleaned,
                "blocks": evidence_blocks,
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
    pages_with_table_cap: set[int] = set()
    pages_with_fig_cap: set[int] = set()

    PRL_RUNIN_RE = re.compile(r"^([A-Z][^\n]{3,75})\.\s*[—–-]{1,2}\s+(.+)$")
    FOOTNOTE_RE = re.compile(r"^(\*+|\d{1,2}\s+[A-Z\u4e00-\u9fff][^\n]{10,}|(?:\^\{)?[a-z]\)(?:\})?\s*[^\n]{5,})$")

    current_section: dict[str, Any] = {
        "id": "SEC_000",
        "heading": "Front Matter / Opening",
        "level": 1,
        "page_start": 1,
        "page_end": 1,
        "paragraphs": [],
    }
    in_references = False
    current_ref_buf = ""
    current_ref_page = 0

    def _flush_ref() -> None:
        nonlocal current_ref_buf, current_ref_page
        if current_ref_buf.strip():
            references.append({"index": len(references) + 1, "page": current_ref_page, "text": current_ref_buf.strip()[:400]})
        current_ref_buf = ""
        current_ref_page = 0

    for p_rec in pages_data:
        pno = p_rec["page"]
        lines = _normalize_zh_split_labels([ln.strip() for ln in p_rec["text"].splitlines() if ln.strip()])
        n_lines = len(lines)
        l_idx = 0
        while l_idx < n_lines:
            ln = lines[l_idx]
            plain_ln = _plain_text(ln)

            if not in_references and (
                (pno >= max(2, int(len(pages_data) * 0.65)) and AIP_REF_START_RE.match(ln))
                or (pno >= max(2, int(len(pages_data) * 0.45)) and PRL_REF_START_RE.match(plain_ln))
            ):
                _flush_ref()
                if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                    sections.append(current_section)
                current_section = {
                    "id": f"SEC_{len(sections) + 1:03d}",
                    "heading": "References (auto-detected)",
                    "level": 1,
                    "page_start": pno,
                    "page_end": pno,
                    "paragraphs": [],
                }
                in_references = True

            prl_m = PRL_RUNIN_RE.match(plain_ln)
            if prl_m and len(prl_m.group(1).split()) <= 10 and not in_references:
                if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                    sections.append(current_section)
                # Keep formatted sub/sup in paragraph body if present
                orig_parts = re.split(r"\.\s*[—–-]{1,2}\s+", ln, maxsplit=1)
                para_body = orig_parts[1].strip() if len(orig_parts) == 2 else prl_m.group(2).strip()
                current_section = {
                    "id": f"SEC_{len(sections) + 1:03d}",
                    "heading": prl_m.group(1).strip(),
                    "level": 1,
                    "page_start": pno,
                    "page_end": pno,
                    "paragraphs": [{"page": pno, "text": para_body}],
                }
                l_idx += 1
                continue

            is_standalone_roman = bool(STANDALONE_ROMAN_RE.match(plain_ln))
            is_standalone_letter = bool(STANDALONE_LETTER_RE.match(plain_ln))
            is_standalone_zh = bool(STANDALONE_ZH_RE.match(plain_ln))
            if is_standalone_zh and not in_references and l_idx + 1 < n_lines:
                nxt = lines[l_idx + 1]
                plain_nxt = _plain_text(nxt)
                if (
                    3 <= len(plain_nxt) <= 45
                    and not ZH_DATE_COUNTER_RE.match(plain_nxt)
                    and not plain_nxt.endswith(("。", "，", "；", "."))
                    and not re.search(r"[。！？]", plain_nxt)
                ):
                    if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                        sections.append(current_section)
                    current_section = {
                        "id": f"SEC_{len(sections) + 1:03d}",
                        "heading": f"{plain_ln} {plain_nxt}",
                        "level": 1,
                        "page_start": pno,
                        "page_end": pno,
                        "paragraphs": [],
                    }
                    l_idx += 2
                    continue
            if (is_standalone_roman or is_standalone_letter) and not in_references and l_idx + 1 < n_lines:
                nxt = lines[l_idx + 1]
                plain_nxt = _plain_text(nxt)
                if (
                    3 <= len(plain_nxt) <= 85
                    and plain_nxt[0].isupper()
                    and not plain_nxt.endswith(("(", ",", ";", ".", ":", ")"))
                    and not TABLE_CAPTION_RE.match(plain_nxt)
                    and not FIG_CAPTION_RE.match(plain_nxt)
                ):
                    if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                        sections.append(current_section)
                    heading_text = f"{plain_ln} {plain_nxt}"
                    step_adv = 2
                    extra_p = ""
                    letters_h = [c for c in plain_nxt if c.isalpha()]
                    all_caps_h = bool(letters_h) and (sum(1 for c in letters_h if c.isupper()) / len(letters_h)) >= 0.75
                    dang_h = heading_text.rstrip().upper().endswith((" OF", " THE", " TO", " AND", " IN", " FOR", " ON", " WITH", " FROM"))
                    if (all_caps_h or dang_h) and l_idx + 2 < n_lines:
                        nxt2 = lines[l_idx + 2]
                        pnxt2 = _plain_text(nxt2)
                        caps2 = re.match(r"^([A-Z][A-Z0-9\s\-–/:,]{1,50}?)(?:\s+([A-Z][a-z].*)|\s*$)", pnxt2)
                        if caps2 and not TABLE_CAPTION_RE.match(pnxt2) and not FIG_CAPTION_RE.match(pnxt2) and not SECTION_RE.match(pnxt2):
                            heading_text = f"{heading_text} {caps2.group(1).strip()}"
                            if caps2.group(2):
                                extra_p = nxt2[len(caps2.group(1)):].strip()
                            step_adv = 3
                    current_section = {
                        "id": f"SEC_{len(sections) + 1:03d}",
                        "heading": heading_text,
                        "level": 1 if is_standalone_roman else 2,
                        "page_start": pno,
                        "page_end": pno,
                        "paragraphs": [{"page": pno, "text": extra_p}] if extra_p else [],
                    }
                    l_idx += step_adv
                    continue

            sec_m = SECTION_RE.match(plain_ln)
            nxt_plain_chk = _plain_text(lines[l_idx + 1]) if l_idx + 1 < n_lines else ""
            is_table_col_hdr = plain_ln.lower() in {"method", "methods", "results", "discussion"} and bool(
                re.search(r"^(?:Configuration|Dataset|Exact|Solve|AUC|Metric|Model)", nxt_plain_chk, re.I)
            )
            if sec_m and not is_table_col_hdr and _looks_like_heading(plain_ln, sec_m) and not (in_references and not re.search(r"^(References|Bibliography|参考文献|Appendix)", plain_ln, re.I)):
                if current_section["paragraphs"] or current_section["id"] != "SEC_000":
                    sections.append(current_section)
                heading_full = plain_ln
                step_advance = 1
                extra_para = ""
                # Merge wrapped 2-line ALL-CAPS headings (e.g. 'III. ... OF' + 'PARAMETRIZATION ...')
                letters = [c for c in plain_ln if c.isalpha()]
                is_all_caps = bool(letters) and (sum(1 for c in letters if c.isupper()) / len(letters)) >= 0.75
                dangling = plain_ln.rstrip().upper().endswith((" OF", " THE", " TO", " AND", " IN", " FOR", " ON", " WITH", " FROM"))
                if (is_all_caps or dangling) and l_idx + 1 < n_lines:
                    nxt = lines[l_idx + 1]
                    plain_nxt = _plain_text(nxt)
                    caps_m = re.match(r"^([A-Z][A-Z0-9\s\-–/:,]{1,50}?)(?:\s+([A-Z][a-z].*)|\s*$)", plain_nxt)
                    if caps_m and (dangling or len(caps_m.group(1).split()) >= 2) and not TABLE_CAPTION_RE.match(plain_nxt) and not FIG_CAPTION_RE.match(plain_nxt):
                        heading_full = f"{heading_full} {caps_m.group(1).strip()}"
                        if caps_m.group(2):
                            extra_para = nxt[len(caps_m.group(1)):].strip()
                        step_advance = 2

                num_prefix = sec_m.group(1) or ""
                level = num_prefix.count(".") + 1 if num_prefix else 1
                if re.search(r"^(References|Bibliography|参考文献)$", heading_full, re.IGNORECASE):
                    _flush_ref()
                    in_references = True
                elif in_references and re.search(r"^Appendix", heading_full, re.I):
                    _flush_ref()
                    in_references = False
                current_section = {
                    "id": f"SEC_{len(sections) + 1:03d}",
                    "heading": heading_full,
                    "level": level,
                    "page_start": pno,
                    "page_end": pno,
                    "paragraphs": [{"page": pno, "text": extra_para}] if extra_para else [],
                }
                l_idx += step_advance
                continue

            if l_idx >= max(0, n_lines - 6) and not in_references and FOOTNOTE_RE.match(plain_ln):
                if not any(fn["page"] == pno and _plain_text(fn["text"])[:40] == plain_ln[:40] for fn in footnotes):
                    footnotes.append({"page": pno, "marker": "", "text": plain_ln[:250]})

            current_section["page_end"] = pno
            current_section["paragraphs"].append({"page": pno, "text": ln})

            tbl_m = TABLE_CAPTION_RE.match(plain_ln)
            if tbl_m:
                pages_with_table_cap.add(pno)
                cap_parts = [ln]
                k = 1
                while l_idx + k < n_lines and k <= 5 and len(" ".join(cap_parts)) < 420:
                    nxt_l = lines[l_idx + k]
                    pnxt = _plain_text(nxt_l)
                    if SECTION_RE.match(pnxt) or FIG_CAPTION_RE.match(pnxt) or TABLE_CAPTION_RE.match(pnxt) or (re.search(r"(?:^|\s)\(\d+(?:\.\d+)?\)\s*$", pnxt) and "=" in pnxt):
                        break
                    if (len(cap_parts) > 1 or len(_plain_text(cap_parts[0])) > 18) and cap_parts[-1].endswith(".") and len(pnxt) >= 65 and pnxt[0].isupper():
                        break
                    cap_parts.append(nxt_l)
                    k += 1
                caption_tables.append({"page": pno, "caption": " ".join(cap_parts)[:400]})

            fig_m = FIG_CAPTION_RE.match(plain_ln)
            if fig_m:
                pages_with_fig_cap.add(pno)
                lbl_m = re.match(r"^((?:Figure|Fig\.?)\s+\d+|图\s*\d+)", plain_ln, re.IGNORECASE)
                label = lbl_m.group(1).strip() if lbl_m else fig_m.group(1).split(":")[0].strip()
                cap_parts = [ln]
                k = 1
                while l_idx + k < n_lines and k <= 5 and len(" ".join(cap_parts)) < 420:
                    nxt_l = lines[l_idx + k]
                    pnxt = _plain_text(nxt_l)
                    if SECTION_RE.match(pnxt) or FIG_CAPTION_RE.match(pnxt) or TABLE_CAPTION_RE.match(pnxt) or (re.search(r"(?:^|\s)\(\d+(?:\.\d+)?\)\s*$", pnxt) and "=" in pnxt):
                        break
                    if (len(cap_parts) > 1 or len(_plain_text(cap_parts[0])) > 18) and cap_parts[-1].endswith(".") and len(pnxt) >= 75 and pnxt[0].isupper():
                        break
                    cap_parts.append(nxt_l)
                    k += 1
                figures.append(
                    {
                        "id": f"FIG_{len(figures) + 1:03d}",
                        "label": label,
                        "page": pno,
                        "caption": " ".join(cap_parts)[:420],
                    }
                )

            if (EQ_NUM_RE.search(plain_ln) or GREEK_MATH_RE.search(plain_ln)) and len(plain_ln) <= 220:
                eq_m = EQ_NUM_RE.search(plain_ln)
                if eq_m or (len(GREEK_MATH_RE.findall(plain_ln)) >= 2 and "=" in plain_ln):
                    eq_text = ln
                    if (
                        re.fullmatch(r"\(\d+(?:\.\d+)?\)", plain_ln)
                        and l_idx > 0
                        and len(_plain_text(lines[l_idx - 1])) <= 140
                        and not SECTION_RE.match(_plain_text(lines[l_idx - 1]))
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

            if in_references:
                if REF_ITEM_RE.match(ln):
                    _flush_ref()
                    current_ref_buf = ln
                    current_ref_page = pno
                elif (
                    current_ref_buf
                    and re.search(r"(?:\b(?:19|20)\d{2}[a-z]?\.?|https?://\S+|doi:\s*\S+|\))\s*$", _plain_text(current_ref_buf))
                    and re.match(r"^[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+(?:\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'.-]+){1,4}[.,]", plain_ln)
                ):
                    _flush_ref()
                    current_ref_buf = ln
                    current_ref_page = pno
                elif current_ref_buf and len(current_ref_buf) < 380:
                    current_ref_buf = (current_ref_buf[:-1] + ln) if current_ref_buf.endswith("-") else f"{current_ref_buf} {ln}"
            l_idx += 1

    _flush_ref()
    if current_section["paragraphs"] or not sections:
        sections.append(current_section)

    # Geometry-based footnote extraction for fitz pages (captures left-column bottom + multi-line footnotes)
    if page_geom_map:
        seen_fn: set[tuple[int, str]] = {(fn["page"], _plain_text(fn["text"])[:45]) for fn in footnotes}
        for pno, geom in sorted(page_geom_map.items()):
            ph = geom["page_height"]
            bsz = geom["body_size"]
            rules = geom["footnote_rules"]
            g_lines = geom["lines"]
            idx_g = 0
            ref_cols_seen: set[str] = set()
            while idx_g < len(g_lines):
                lm = g_lines[idx_g]
                txt = lm["text"]
                ptxt = _plain_text(txt)
                norm = re.sub(r"\d+", "#", ptxt)
                if norm in repeated_norms or SECTION_RE.match(ptxt) or FIG_CAPTION_RE.match(ptxt) or TABLE_CAPTION_RE.match(ptxt):
                    idx_g += 1
                    continue
                if AIP_REF_START_RE.match(txt) or re.match(r"^\[\d+\]", ptxt) or (pno >= max(2, int(len(pages_data) * 0.70)) and REF_ITEM_RE.match(txt)):
                    ref_cols_seen.add(lm["col"])
                    idx_g += 1
                    continue
                if lm["col"] in ref_cols_seen:
                    idx_g += 1
                    continue
                is_fn_start = bool(FOOTNOTE_START_RE.match(txt))
                if any(sym in ptxt for sym in ("↑", "↓")) or re.search(r"^(?:Sample Description|Exact\s*\(/|Solve AUC|Method\s+Configuration)", ptxt, re.I) or (not is_fn_start and len(re.findall(r"(?:\b\d+(?:\.\d+)?\b|—|±)", ptxt)) >= 3):
                    idx_g += 1
                    continue
                below_rule = any(
                    r["y"] - 2.0 <= lm["y0"] and not (lm["x1"] < r["x0"] - 12 or lm["x0"] > r["x1"] + 12)
                    for r in rules
                )
                in_lower_band = lm["y0"] >= ph * 0.65 and lm["dom_size"] <= bsz - 0.5
                if (below_rule and lm["dom_size"] <= bsz - 0.4 and lm["y0"] >= ph * 0.55) or (in_lower_band and is_fn_start):
                    fn_parts = [txt]
                    prev_y = lm["y0"]
                    col_k = lm["col"]
                    j = idx_g + 1
                    while j < len(g_lines):
                        nxt_m = g_lines[j]
                        pnxt = _plain_text(nxt_m["text"])
                        if (
                            nxt_m["col"] == col_k
                            and 0 <= nxt_m["y0"] - prev_y <= max(lm["dom_size"], 6.0) * 2.2
                            and nxt_m["dom_size"] <= bsz - 0.4
                            and not FOOTNOTE_START_RE.match(nxt_m["text"])
                            and re.sub(r"\d+", "#", pnxt) not in repeated_norms
                        ):
                            fn_parts.append(nxt_m["text"])
                            prev_y = nxt_m["y0"]
                            j += 1
                        else:
                            break
                    merged_fn = " ".join(fn_parts).strip()
                    m_mark = re.match(r"^(?:\^\{)?([a-z]\)|\*+|†|‡|§|①|\d{1,2}\)?)(?:\})?\s*", merged_fn)
                    marker = m_mark.group(1) if m_mark else ""
                    key_fn = (pno, _plain_text(merged_fn)[:45])
                    if len(merged_fn) >= 10 and key_fn not in seen_fn:
                        seen_fn.add(key_fn)
                        footnotes.append({"page": pno, "marker": marker, "text": merged_fn[:300]})
                    idx_g = j
                    continue
                idx_g += 1

    # Filter table candidates now that page captions are known (removes schematic figure boxes)
    extracted_tables: list[dict[str, Any]] = []
    for cand in raw_table_candidates:
        pno = cand["page"]
        crows = cand["clean_rows"]
        if not _is_valid_extracted_table(crows, pno in pages_with_table_cap, pno in pages_with_fig_cap):
            continue
        hdr_uncertain = any(
            re.search(r"±|\d+\.\d+", cell)
            or re.fullmatch(r"[+\-−±]?\s*\d+(?:\s*(?:%|％|K|eV|meV|e?V|nm|um|mm|cm))?", cell.strip(), re.I)
            for cell in crows[0]
        )
        note = (
            "Row 0 contains numeric values; verify true column headers against page PNG."
            if hdr_uncertain
            else "Verify merged/spanning cells if header spans multiple columns."
        )
        t_rec: dict[str, Any] = {
            "id": cand["id"],
            "caption": "",
            "page": pno,
            "source_method": cand["source_method"],
            "headers": crows[0],
            "rows": crows[1:],
            "notes": note,
        }
        if hdr_uncertain:
            t_rec["header_uncertain"] = True
        extracted_tables.append(t_rec)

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

    extracted_tables = _merge_explicit_cross_page_tables(extracted_tables)

    # Compact section view for result.json (keep full anchored text in work/full_anchored.md)
    compact_sections = []
    for sec in sections:
        preview_lines = [p["text"] for p in sec["paragraphs"][:8]]
        compact_sections.append(
            {
                "id": sec["id"],
                "heading": sec["heading"],
                "level": sec["level"],
                "page_start": sec["page_start"],
                "page_end": sec["page_end"],
                "paragraph_count": len(sec["paragraphs"]),
                "text_preview": " ".join(preview_lines)[:800],
            }
        )

    first_page_lines = (
        _normalize_zh_split_labels([ln.strip() for ln in pages_data[0]["text"].splitlines() if ln.strip()])
        if pages_data
        else []
    )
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
                    bbox = ln.get("bbox", (0, 0, 0, 0))
                    dir_vec = ln.get("dir", (1.0, 0.0))
                    if abs(float(dir_vec[1])) > 0.7 or bbox[1] > h0 * 0.55 or (bbox[2] - bbox[0]) < 20:
                        continue
                    spans = ln.get("spans", [])
                    txt, max_sz = _format_dict_line(spans)
                    txt = txt.strip()
                    ptxt_t = _plain_text(txt)
                    if len(ptxt_t) < 4 or MASTHEAD_RE.search(ptxt_t) or re.search(r"^(?:doi:|http|©|\x01|arxiv:|preprint|provided proper|reproduce the|solely for)", ptxt_t, re.I):
                        continue
                    all_max = max((float(sp.get("size", 0.0)) for sp in spans), default=max_sz)
                    candidates.append((round(all_max, 1), bbox[1], txt))
            if candidates:
                top_sz = max(c[0] for c in candidates)
                title_parts = [c[2] for c in sorted(candidates, key=lambda x: x[1]) if c[0] >= top_sz - 0.8][:3]
                title_guess = " ".join(title_parts).strip()[:240]
        except Exception:
            title_guess = ""
    if not title_guess:
        title_guess = next(
            (
                ln
                for ln in first_page_lines
                if len(_plain_text(ln)) >= 10
                and not MASTHEAD_RE.search(_plain_text(ln))
                and not re.search(r"^(?:doi:|http|©|\x01|printed in|vol\.|pp\.|\d{4}\.?$|arxiv:|preprint|provided proper attribution|reproduce the|solely for|permission to)", _plain_text(ln), re.I)
                and not re.search(r"\b\d+\s*:\s*\d+[–-]\d+,\s*\d{4}\b", _plain_text(ln))
                and not re.search(r"^\d+[\.．]\s*\d+$", _plain_text(ln))
            ),
            first_page_lines[0] if first_page_lines else "",
        )[:240]

    authors_affiliations: list[str] = []
    title_plain = _plain_text(title_guess).lower()
    has_title_in_head = bool(title_plain) and any(
        title_plain[:20] in _plain_text(x).lower() or (len(_plain_text(x)) >= 6 and _plain_text(x).lower() in title_plain)
        for x in first_page_lines[:18]
    )
    if first_page_lines:
        seen_title = False
        for ln in first_page_lines[:28]:
            pln = _plain_text(ln)
            if title_plain and (title_plain[:20] in pln.lower() or (len(pln) >= 6 and pln.lower() in title_plain)):
                seen_title = True
                continue
            if has_title_in_head and not seen_title:
                continue
            if re.search(r"^(?:abstract|introduction|1[\.\s]+introduction|[【［]?\s*摘\s*要|关键词|keywords|中图分类号|文献标识码|文章编号|[（(]?\s*dated:)", pln, re.I):
                break
            if MASTHEAD_RE.search(pln):
                continue
            cjk_n = sum(1 for c in pln if "\u4e00" <= c <= "\u9fff")
            has_aff_cue = bool(re.search(r"(?:大学|学院|研究所|系|实验室|中心|作者|通信|@|university|institute|department|college|laboratory|center|school|\d\)|[a-z]\))", pln, re.I))
            is_prose = (len(pln) >= 135 and not has_aff_cue) or (cjk_n >= 26 and not has_aff_cue)
            if is_prose:
                break
            if len(pln) >= 2 and not re.search(r"^(?:arxiv:|preprint|doi:|http)", pln, re.I):
                authors_affiliations.append(ln[:180])
                if len(authors_affiliations) >= 10:
                    break

    abstract_text = ""
    for sec in sections:
        if "abstract" in sec["heading"].lower() or "摘要" in sec["heading"]:
            abs_chunks: list[str] = []
            for p_it in sec["paragraphs"]:
                ptxt_a = _plain_text(p_it["text"].strip())
                if ABS_STOP_RE.match(ptxt_a):
                    break
                abs_chunks.append(p_it["text"].strip())
                if len(" ".join(abs_chunks)) >= 1900:
                    break
            abstract_text = " ".join(abs_chunks)[:2000]
            break

    if not abstract_text and first_page_lines:
        for idx_l, ln in enumerate(first_page_lines[:45]):
            pln_l = _plain_text(ln)
            inl_m = INLINE_ABS_LABEL_RE.match(pln_l)
            if inl_m:
                # Reconstruct from original line preserving sub/sup where possible
                orig_rhs = re.sub(r"^(?:[【［]?\s*摘\s*要\s*[】］]?|Abstract)\s*[:：.—-]\s*", "", ln, flags=re.I).strip()
                buf_a = [orig_rhs or inl_m.group(1).strip()]
                k_a = idx_l + 1
                while k_a < len(first_page_lines) and len(" ".join(buf_a)) < 1900:
                    nxt_a = first_page_lines[k_a]
                    pnxt_a = _plain_text(nxt_a)
                    if ABS_STOP_RE.match(pnxt_a) or (SECTION_RE.match(pnxt_a) and _looks_like_heading(pnxt_a, SECTION_RE.match(pnxt_a))):  # type: ignore[arg-type]
                        break
                    buf_a.append(nxt_a)
                    k_a += 1
                cand_inl = " ".join(buf_a).strip()
                if len(_plain_text(cand_inl)) >= 40:
                    abstract_text = cand_inl[:2000]
                break

    if not abstract_text and sections and sections[0]["id"] == "SEC_000":
        aff_set = {_plain_text(a)[:40].lower() for a in authors_affiliations}
        abs_paras: list[str] = []
        for p_item in sections[0]["paragraphs"]:
            pt = p_item["text"].strip()
            ppt = _plain_text(pt)
            if len(ppt) < 8:
                continue
            ppt_low = ppt.lower().strip()
            if title_plain and len(ppt_low) <= len(title_plain) + 8 and ppt_low in title_plain:
                continue
            if any(a and (a in ppt_low or (len(ppt_low) >= 6 and ppt_low in a)) for a in aff_set):
                continue
            if MASTHEAD_RE.search(ppt) or re.match(r"^(?:\^\{)?[a-z]\)|[（(]?\s*dated:|arxiv:|electronic mail:", ppt, re.I):
                continue
            if ABS_STOP_RE.match(ppt):
                break
            abs_paras.append(pt)
            if len(" ".join(abs_paras)) >= 1900:
                break
        cand_abs = " ".join(abs_paras).strip()
        if len(_plain_text(cand_abs)) >= 80:
            abstract_text = cand_abs[:2000]

    # Build annotation_links mapping superscript markers -> affiliations / footnotes / references
    annotation_links: list[dict[str, Any]] = []
    aff_by_marker: dict[str, str] = {}
    for aff in authors_affiliations:
        mm = re.match(r"^(?:\^\{)?([A-Za-z0-9]+)\)?(?:\})?[)\.]?\s*(.+)$", aff)
        if mm and ("university" in aff.lower() or "institute" in aff.lower() or "department" in aff.lower() or "college" in aff.lower() or "大学" in aff or "学院" in aff or "研究所" in aff or ")" in aff[:8]):
            aff_by_marker[mm.group(1).strip()] = _plain_text(aff)[:140]
    fn_by_marker: dict[str, str] = {}
    for fn in footnotes:
        mk = str(fn.get("marker", "")).rstrip(").").strip()
        if mk:
            fn_by_marker[mk] = _plain_text(fn["text"])[:160]
    ref_by_idx = {str(r["index"]): _plain_text(r["text"])[:160] for r in references}

    # Author superscripts
    for aff_line in authors_affiliations:
        for au_m in re.finditer(r"([A-Z][A-Za-zÀ-ÖØ-öø-ÿ.\- ]{2,45}),?\^\{([^}]+)\}", aff_line):
            au_name = au_m.group(1).strip().rstrip(",")
            raw_marks = [x.strip() for x in au_m.group(2).split(",") if x.strip()]
            for rm in raw_marks:
                clean_m = rm.rstrip(").").strip()
                if clean_m in aff_by_marker:
                    annotation_links.append({"kind": "author_affiliation", "marker": rm, "anchor_text": au_name, "target_type": "affiliation", "target_text": aff_by_marker[clean_m], "page": 1})
                if clean_m in fn_by_marker:
                    annotation_links.append({"kind": "author_footnote", "marker": rm, "anchor_text": au_name, "target_type": "footnote", "target_text": fn_by_marker[clean_m], "page": 1})

    # Inline superscript citation markers -> references
    seen_cite_links: set[tuple[str, str]] = set()
    for p_rec in pages_data:
        for cm in re.finditer(r"([A-Za-z0-9\-\)]{2,}[.,;]?)\^\{(\d+(?:[,\-–]\d+)*)\}", p_rec["text"]):
            anchor_ctx = cm.group(1).strip()
            for tok in re.split(r"[,]", cm.group(2)):
                tok = tok.strip()
                if tok in ref_by_idx and (tok, anchor_ctx) not in seen_cite_links and len(annotation_links) < 60:
                    seen_cite_links.add((tok, anchor_ctx))
                    annotation_links.append({"kind": "inline_citation", "marker": tok, "anchor_text": anchor_ctx, "target_type": "reference", "target_text": ref_by_idx[tok], "page": p_rec["page"]})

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
        "annotation_links": annotation_links[:60],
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
        "evidence_index": {
            block["block_id"]: {
                "page": block["page"],
                "bbox": block["bbox"],
                "quote": block["text"][:600],
                "truncated": len(block["text"]) > 600,
            }
            for page in pages_data
            for block in page.get("blocks", [])
        },
        "pages": pages_data,
        "uncertainty": uncertainty,
    }


def _build_contract_result(
    case_data: dict[str, Any],
    extraction: dict[str, Any],
    pdf_paths: list[Path],
    load_notes: list[str],
) -> dict[str, Any]:
    """Assemble an honest draft without auto-answering case-specific questions."""
    result: dict[str, Any] = {}
    contract = normalize_output_contract(case_data.get("output_contract"))
    for k, v in contract.items():
        if isinstance(v, dict):
            result[k] = {}
        elif isinstance(v, list):
            result[k] = []
        else:
            result[k] = ""

    questions = case_questions(case_data)
    answer_fields = case_specific_fields(contract)
    parse_status = extraction.get("status", "partial")
    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["parse_status"] = parse_status
    result["case_status"] = (
        "failed" if parse_status == "failed" else ("incomplete" if answer_fields else "complete")
    )
    result["status"] = (
        "failed" if parse_status == "failed" else ("partial" if answer_fields else parse_status)
    )
    result["case_questions"] = questions
    result["missing_information"] = [
        {
            "field": field,
            "reason": "case_specific_answer_required",
            "detail": "Answer the actual case question from source evidence; do not substitute the abstract.",
            "questions": questions,
        }
        for field in answer_fields
    ]
    result["evidence"] = []
    result["verification"] = {
        "ok": False,
        "checks": [
            {
                "name": "case_contract_completion",
                "status": "pending" if answer_fields else "pass",
                "detail": "Run verify_result.py after filling all case-specific fields and evidence.",
            }
        ],
    }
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
                f"figures={len(extraction.get('figures', []))}, "
                f"footnotes={len(extraction.get('footnotes', []))}, "
                f"references={len(extraction.get('references', []))}."
            ),
        }
    ]

    for key in (
        "document", "sections", "tables", "equations", "figures", "footnotes",
        "annotation_links", "references", "page_index", "evidence_index",
    ):
        if key in extraction:
            result[key] = extraction[key]

    # Case-specific fields deliberately remain empty until the agent answers the
    # actual question and attaches source evidence. The abstract is not an answer.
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
        for block in p.get("blocks", []):
            md_lines.append(f"[[block={block['block_id']}; bbox={block['bbox']}]]")
            md_lines.append(block["text"] + "\n")
        if not p.get("blocks"):
            md_lines.append(p["text"] + "\n")
    (args.work_dir / "full_anchored.md").write_text("\n".join(md_lines), encoding="utf-8")

    result_obj = _build_contract_result(case_data, extraction, pdfs, load_notes)
    result_path = args.output_dir / "result.json"
    result_path.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    # Also write human- and LLM-auditable structured Markdown deliverable under output_dir
    doc_meta = result_obj.get("document", {})
    out_md_lines = [
        f"# {doc_meta.get('title') or (pdfs[0].stem if pdfs else 'Parsed Document')}",
        "",
        f"- **Status:** `{result_obj['status']}`",
        f"- **Layout:** `{doc_meta.get('layout_type', 'unknown')}` | **Pages:** {doc_meta.get('page_count', len(pages))}",
        "",
        "## Authors & Affiliations",
    ]
    for a in doc_meta.get("authors_affiliations", []) or ["(none detected)"]:
        out_md_lines.append(f"- {a}")
    out_md_lines.extend(["", "## Abstract", doc_meta.get("abstract") or "(none detected)", "", "## Sections"])
    for sec in result_obj.get("sections", []):
        out_md_lines.append(f"- **{sec['id']}** [[p.{sec['page_start']}–{sec['page_end']}]] {sec['heading']}")
    if result_obj.get("figures"):
        out_md_lines.extend(["", "## Figures"])
        for fg in result_obj["figures"]:
            out_md_lines.append(f"- **{fg['id']}** [[p.{fg['page']}]] {fg['caption']}")
    if result_obj.get("tables"):
        out_md_lines.extend(["", "## Tables"])
        for tb in result_obj["tables"]:
            out_md_lines.append(f"- **{tb['id']}** [[p.{tb['page']}]] {tb.get('caption') or '(no caption)'} ({len(tb.get('rows', []))} rows)")
    if result_obj.get("footnotes"):
        out_md_lines.extend(["", "## Footnotes"])
        for fn in result_obj["footnotes"]:
            out_md_lines.append(f"- [[p.{fn['page']}]] {fn['text']}")
    if result_obj.get("annotation_links"):
        out_md_lines.extend(["", "## Annotation Links"])
        for lk in result_obj["annotation_links"][:30]:
            out_md_lines.append(f"- [{lk['kind']}] `{lk['anchor_text']}`^{{{lk['marker']}}} -> {lk['target_text']} [[p.{lk['page']}]]")
    if result_obj.get("references"):
        out_md_lines.extend(["", "## References"])
        for rf in result_obj["references"]:
            out_md_lines.append(f"- [{rf['index']}] [[p.{rf['page']}]] {rf['text']}")
    out_md_lines.extend(["", "## Page-Anchored Full Text", ""])
    for p in pages:
        out_md_lines.append(f"### [[p.{p['page']}]] ({p['class']} | {p['extraction_source']})")
        for block in p.get("blocks", []):
            out_md_lines.append(f"<!-- evidence: {block['block_id']}; bbox={block['bbox']} -->")
            out_md_lines.append(block["text"])
            out_md_lines.append("")
        if not p.get("blocks"):
            out_md_lines.append(p["text"])
            out_md_lines.append("")
    (args.output_dir / "parsed_document.md").write_text("\n".join(out_md_lines), encoding="utf-8")

    print(
        f"Wrote {result_path} (status={result_obj['status']}, "
        f"pages={len(pages)}, sections={len(result_obj.get('sections', []))})"
    )
    return 0 if result_obj["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
