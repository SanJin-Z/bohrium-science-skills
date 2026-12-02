#!/usr/bin/env python3
"""Grounded scientific KG CLI: adaptive ingest (+XML diff), locate, ID-preserving merge (+audit radar), graph query & GraphML export."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.I)
SUP_SUB_STRIP_RE = re.compile(r"[\^_]\{([^}]*)\}")
CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
FIG_TABLE_RE = re.compile(r"\b(?:Table|Tab\.|Fig\.|Figure|Eq\.|Equation)\s*\d+[a-zA-Z]?\b|表\s*\d+|图\s*\d+")

LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00ad": "",
}
COMPOUND_LEFT = {
    "self", "non", "multi", "cross", "over", "under", "out",
    "bi", "tri", "two", "three", "fine", "low", "high", "time",
    "long", "short", "real", "end", "open", "close", "well", "best", "first",
    "second", "third", "zero", "one", "few", "full", "half", "semi", "anti",
    "meta", "inter", "intra", "super", "pseudo", "quasi", "auto", "bio", "geo",
    "electro", "photo", "thermo", "magneto", "quantum", "spin", "thin", "thick",
    "english", "french", "german", "chinese", "target", "task", "step",
    "shift", "sequence", "attention", "dot", "scale", "state", "layer", "rank",
    "data", "model", "large", "small", "inference", "feedback", "fold", "cap",
    "bare", "exact", "closed", "ground", "context", "rule", "type", "single",
    "double", "triple", "pair", "post", "graph",
}
COMPOUND_RIGHT_PREFIXES = (
    "to-", "of-", "in-", "on-", "based", "free", "like", "level", "time",
    "scale", "rate", "width", "length", "fold", "specific", "driven", "guided",
    "conditioned", "trained", "training", "tuned", "tuning", "consistent",
    "consistency", "agnostic", "layer", "dimensional", "order", "state",
    "stage", "step", "way", "body", "particle", "spin", "band", "film",
    "cap", "benchmark", "sequence", "reduce", "rank", "shot", "back", "term",
)

ARXIV_STAMP_RE = re.compile(r"^arXiv:\d{4}\.\d{4,5}(?:v\d+)?\s+\[[^\]]+\].*$")
MASTHEAD_RE = re.compile(
    r"(?:^第\s*\d+\s*卷|\bVol[\.．]\s*\d+|\bNo[\.．]\s*\d+|^\d{4}\s*年\s*\d+\s*月|"
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[\.．,，\s]+\d{4}|"
    r"^Studies\s+in\s+|^Journal\s+of\s+|^科学技术哲学研究$|^China\s+Academic\s+Journal)",
    re.I,
)
PERMISSION_BOILERPLATE_RE = re.compile(
    r"^(?:Provided\s+proper\s+attribution|permission\s+to\s+reproduce|reproduce\s+the\s+tables|"
    r"Published\s+as\s+a\s+conference|Preprint\.?\s+Under\s+review)",
    re.I,
)
SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+(.+)|"
    r"(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+([A-Z\u4e00-\u9fff][^\n]{1,78})|"
    r"([IVX]{1,4})\.\s+([A-Z][^\n]{1,78})|"
    r"([A-H](?:\.\d{1,2})?)\.\s+([A-Z][^\n]{1,78})|"
    r"([一二三四五六七八九十]+(?:、|\s+))([\u4e00-\u9fff][^\n]{1,50})|"
    r"((?i:Abstract|Introduction|Background|Related\s+Work|Method(?:s|ology)?|"
    r"Experiments?|Evaluation|Results?|Discussion|Conclusion(?:s)?|Limitations?|"
    r"References|Bibliography|Acknowledgments?|Acknowledgements?|Author\s+Declarations|Data\s+Availability|Appendix)|"
    r"[【［]?\s*(?:摘\s*要|引\s*言|绪\s*论|相关工作|研究方法|方\s*法|实\s*验|结\s*果|讨\s*论|结\s*论|局限性|参考文献|致\s*谢)\s*[】］]?))$"
)
INLINE_ZH_ABSTRACT_RE = re.compile(r"^[【［]?\s*摘\s*要\s*[】］]?\s*[:：]\s*(.+)$")
PREFIX_NUM_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})\.?$")
PREFIX_ROMAN_RE = re.compile(r"^([IVX]{1,4})\.$")
PREFIX_ALPHA_RE = re.compile(r"^([A-H](?:\.\d{1,2})?)\.?$")
PREFIX_ZH_RE = re.compile(r"^([一二三四五六七八九十]+)$")
NON_CONTENT_SECTION_RE = re.compile(
    r"(?:References|Bibliography|参考文献|Acknowledgments?|Acknowledgements?|致谢|Author\s+Declarations|Data\s+Availability|Funding)",
    re.I,
)
APPENDIX_RESUME_RE = re.compile(r"^(?:Appendix\b|[A-H](?:\.\d{1,2})?\.\s+[A-Z]|[A-H]\s+[A-Z]{2,})", re.I)
AIP_REF_START_RE = re.compile(r"^(?:\^\{)?1(?:\})?\s*[A-Z]\.\s+[A-Z]")
PRL_REF_START_RE = re.compile(r"^\[1\]\s+[A-Z\u4e00-\u9fff]")
STD_SINGLE_WORD_HEADINGS = {
    "introduction", "background", "methods", "method", "methodology", "results",
    "experiments", "experiment", "evaluation", "discussion", "conclusion",
    "conclusions", "limitations", "limitation", "appendix", "conventions",
    "acknowledgments", "acknowledgements", "references", "bibliography", "abstract",
}
UNIT_TOKENS = {"THz", "GHz", "MHz", "kHz", "Hz", "nm", "um", "mm", "cm", "mS", "eV", "meV", "K", "mK", "%"}
AXIS_UNIT_RE = re.compile(r"\((?:THz|GHz|MHz|kHz|Hz|ps|ns|ms|mS|nm|um|mm|cm|eV|meV|K|mK|%)\)$")
ZH_UNIT_PREFIX_RE = re.compile(r"^(?:年|月|日|世纪|个|次|条|种|项|章|节|页|倍|%|％)")
URL_OR_BIB_RE = re.compile(r"(?:https?://|doi:|ISSN|ISBN|\bURL\b|\bPreprint\b|\barXiv:)", re.I)
STOP_TAIL_WORDS = {
    "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with",
    "that", "which", "from", "is", "are", "was", "were", "usually", "not", "be",
}
TABLE_HEADER_TOKENS = {
    "configuration", "variant", "exact", "sctm", "metric", "dataset", "model",
    "method", "baseline", "score", "accuracy", "auc", "time", "length",
}
KNOWN_PATH_KEYS = {
    "pdf_path", "input_pdf", "source_path", "text_path", "file_path", "document_path",
    "manifest_path", "existing_kg", "existing_kg_path", "base_graph", "papers", "documents",
    "files", "materials", "sources", "inputs", "pdf_paths", "paths", "output_contract", "case_id",
}
OPPOSITE_REL_PAIRS = {
    ("supports", "contradicts"),
    ("contradicts", "supports"),
    ("improves", "contradicts"),
    ("contradicts", "improves"),
    ("increases", "decreases"),
    ("decreases", "increases"),
}
OCR_MAX_PAGES = 6
OCR_PAGE_TIMEOUT_S = 15
OCR_TOTAL_BUDGET_S = 60.0
OCR_DPI = 200
CHUNK_CHAR_LIMIT = 28000
CHUNK_THRESHOLD = 30000


def _plain_text(s: str) -> str:
    return SUP_SUB_STRIP_RE.sub(r"\1", s)


def _normalize_ligatures(s: str) -> str:
    for k, v in LIGATURES.items():
        if k in s:
            s = s.replace(k, v)
    return s


def _norm_match(s: str) -> str:
    s = unicodedata.normalize("NFKC", _normalize_ligatures(s))
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = SUP_SUB_STRIP_RE.sub(r"\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _safe_dehyphenate(text: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        left, right = m.group(1), m.group(2)
        if left.lower() in COMPOUND_LEFT or "-" in right or right.lower().startswith(COMPOUND_RIGHT_PREFIXES):
            return f"{left}-{right}"
        return f"{left}{right}"

    return re.sub(r"\b([A-Za-z]{2,})-\s*\n\s*([A-Za-z]{2,}(?:-[A-Za-z]+)*)", _repl, text)


def _resolve_path(raw: str, base_dir: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    rel = base_dir / p
    if rel.exists():
        return rel
    inp = Path("/input") / p
    return inp if inp.exists() else rel


def _looks_garbled_page(txt: str) -> bool:
    s = txt.strip()
    if len(s) < 10:
        return False
    if re.search(r"/F\d+\s+\d+(?:\.\d+)?\s+Tf\b", s):
        return True
    if len(re.findall(r"\b(?:Tj|TJ|Td|Tm|Tf|Tw|Tc)\b", s)) >= 3:
        return True
    if len(re.findall(r"(?:###|@@@|\$\$\$|%%%|···)", s)) >= 3:
        return True
    bad_chars = sum(1 for ch in s if ch == "\ufffd" or (0xE000 <= ord(ch) <= 0xF8FF) or ord(ch) < 9 or (14 <= ord(ch) < 32))
    if bad_chars / len(s) > 0.03:
        return True
    spam_chars = sum(1 for ch in s if ch in "#@$%·\ufffd")
    if spam_chars / len(s) > 0.15:
        return True
    return False


def _detect_running_headers_footers(pages_lines: list[list[str]]) -> set[str]:
    if len(pages_lines) < 3:
        return set()
    norm_counts: dict[str, int] = {}
    for lines in pages_lines:
        non_empty = [ln.strip() for ln in lines if ln.strip()]
        seen: set[str] = set()
        for ln in non_empty[:2] + non_empty[-2:]:
            if len(ln) > 120:
                continue
            norm = re.sub(r"\d+", "#", _plain_text(ln))
            if norm not in seen:
                seen.add(norm)
                norm_counts[norm] = norm_counts.get(norm, 0) + 1
    threshold = max(3, len(pages_lines) // 3)
    return {k for k, v in norm_counts.items() if v >= threshold}


def _strip_page_noise(text: str, repeated_norms: set[str], page_num: int) -> str:
    kept: list[str] = []
    lines = text.splitlines()
    for idx, ln in enumerate(lines):
        s = ln.strip()
        if ARXIV_STAMP_RE.match(s) or MASTHEAD_RE.match(s) or PERMISSION_BOILERPLATE_RE.match(s):
            continue
        is_edge = idx < 3 or idx >= max(0, len(lines) - 3)
        if repeated_norms and is_edge and s:
            norm = re.sub(r"\d+", "#", _plain_text(s))
            if norm in repeated_norms:
                if page_num == 1 and idx < 3 and not re.search(r"(?:©|copyright|\bvol\.|\bno\.|第\s*\d+\s*卷|issn|doi:|^\d+$)", _plain_text(s), re.I):
                    kept.append(ln)
                    continue
                continue
        kept.append(ln)
    return "\n".join(kept)


def _format_dict_line(spans: list[dict[str, Any]]) -> str:
    size_weights: dict[float, int] = {}
    for sp in spans:
        t = str(sp.get("text", ""))
        if t.strip():
            sz = round(float(sp.get("size", 0.0)), 1)
            size_weights[sz] = size_weights.get(sz, 0) + len(t.strip())
    if not size_weights:
        return ""
    dom_size = max(size_weights.items(), key=lambda kv: (kv[1], kv[0]))[0]
    y_vals = [float(sp.get("origin", (0.0, 0.0))[1]) for sp in spans if str(sp.get("text", "")).strip() and float(sp.get("size", 0.0)) >= dom_size - 0.5]
    dom_y = sum(y_vals) / len(y_vals) if y_vals else 0.0
    tokens: list[tuple[str, str]] = []
    for sp in spans:
        raw = _normalize_ligatures(str(sp.get("text", "")))
        if not raw:
            continue
        sz = float(sp.get("size", 0.0))
        flags = int(sp.get("flags", 0))
        oy = float(sp.get("origin", (0.0, dom_y))[1])
        stripped = raw.strip()
        if stripped and len(stripped) <= 24 and sz <= dom_size * 0.86:
            if oy <= dom_y - 1.2 or ((flags & 1) and oy <= dom_y + 0.2):
                tokens.append(("sup", stripped))
                continue
            if oy >= dom_y + 0.8:
                tokens.append(("sub", stripped))
                continue
        tokens.append(("txt", raw))
    merged: list[str] = []
    idx = 0
    while idx < len(tokens):
        kind, val = tokens[idx]
        if kind in ("sup", "sub"):
            buf = [val]
            j = idx + 1
            while j < len(tokens):
                nk, nv = tokens[j]
                if nk == kind:
                    buf.append(nv)
                    j += 1
                elif nk == "txt" and not nv.strip() and j + 1 < len(tokens) and tokens[j + 1][0] == kind:
                    j += 1
                else:
                    break
            merged.append(f"{'^' if kind == 'sup' else '_'}{{{''.join(buf)}}}")
            idx = j
        else:
            merged.append(val)
            idx += 1
    return "".join(merged).rstrip()


def _extract_fitz_page_text(page: Any, collect_vertical: list[str] | None = None) -> str:
    pw = float(page.rect.width or 1.0)
    ph = float(page.rect.height or 1.0)
    pdict = page.get_text("dict") or {}
    blocks_meta: list[dict[str, Any]] = []
    deferred_footnotes: list[dict[str, Any]] = []
    seen_zh_footer = False
    for blk in pdict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        bx0, by0, bx1, by1 = blk.get("bbox", (0.0, 0.0, 0.0, 0.0))
        lns: list[str] = []
        for ln in blk.get("lines", []):
            dir_vec = ln.get("dir", (1.0, 0.0))
            if abs(float(dir_vec[1])) > 0.7:
                if collect_vertical is not None:
                    vt = "".join(str(sp.get("text", "")) for sp in ln.get("spans", [])).strip()
                    if vt:
                        collect_vertical.append(_normalize_ligatures(vt))
                continue
            ft = _format_dict_line(ln.get("spans", []))
            if ft.strip():
                lns.append(ft.rstrip())
        if not lns:
            continue
        btxt = "\n".join(lns)
        bplain = _plain_text(btxt).strip()
        if (by1 <= ph * 0.085 or by0 >= ph * 0.915) and re.fullmatch(r"[-–—\s]*\d(?:\s*\d){0,3}[-–—\s]*", bplain):
            continue
        is_footer_meta = bool(re.match(r"^(?:【(?:收稿日期|基金项目|作者简介|通讯作者|修回日期)】|\^\{?[a-z]\)\})", btxt.strip()))
        is_footer_cont = seen_zh_footer and by0 >= ph * 0.84 and by1 <= ph * 0.92 and len(bplain) <= 80
        if by0 >= ph * 0.78 and (is_footer_meta or is_footer_cont):
            if re.match(r"^【(?:收稿日期|基金项目|作者简介|通讯作者|修回日期)】", btxt.strip()):
                seen_zh_footer = True
            deferred_footnotes.append({"bbox": (float(bx0), float(by0), float(bx1), float(by1)), "text": btxt})
            continue
        blocks_meta.append({"bbox": (float(bx0), float(by0), float(bx1), float(by1)), "text": btxt})
    if not blocks_meta:
        if deferred_footnotes:
            return "\n\n".join(b["text"] for b in deferred_footnotes)
        return _normalize_ligatures((page.get_text("text") or "").strip())
    wide = [
        b for b in blocks_meta
        if (b["bbox"][0] < pw * 0.35 and b["bbox"][2] > pw * 0.65)
        or (len(_plain_text(b["text"]).strip()) <= 40 and abs(((b["bbox"][0] + b["bbox"][2]) / 2.0) - pw / 2.0) < pw * 0.10 and (b["bbox"][2] - b["bbox"][0]) < pw * 0.35)
    ]
    cols = [b for b in blocks_meta if b not in wide]
    left = [b for b in cols if b["bbox"][2] <= pw * 0.54]
    right = [b for b in cols if b["bbox"][2] > pw * 0.54]
    if not (len(left) >= 2 and len(right) >= 2):
        ordered = [b["text"] for b in sorted(blocks_meta, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))]
        ordered.extend(b["text"] for b in sorted(deferred_footnotes, key=lambda b: (b["bbox"][1], b["bbox"][0])))
        return "\n\n".join(ordered)
    wide.sort(key=lambda b: ((b["bbox"][1] + b["bbox"][3]) / 2.0, b["bbox"][1], b["bbox"][0]))
    wide_cys = [(wb["bbox"][1] + wb["bbox"][3]) / 2.0 for wb in wide]
    b_left: list[list[dict[str, Any]]] = [[] for _ in range(len(wide) + 1)]
    b_right: list[list[dict[str, Any]]] = [[] for _ in range(len(wide) + 1)]
    for b in left:
        cy = (b["bbox"][1] + b["bbox"][3]) / 2.0
        b_left[sum(1 for wcy in wide_cys if cy >= wcy)].append(b)
    for b in right:
        cy = (b["bbox"][1] + b["bbox"][3]) / 2.0
        b_right[sum(1 for wcy in wide_cys if cy >= wcy)].append(b)
    out: list[str] = []
    for idx in range(len(wide) + 1):
        out.extend(b["text"] for b in sorted(b_left[idx], key=lambda b: (b["bbox"][1], b["bbox"][0])))
        out.extend(b["text"] for b in sorted(b_right[idx], key=lambda b: (b["bbox"][1], b["bbox"][0])))
        if idx < len(wide):
            out.append(wide[idx]["text"])
    if deferred_footnotes:
        deferred_footnotes.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
        out.extend(b["text"] for b in deferred_footnotes)
    return "\n\n".join(out)


def _tesseract_langs() -> list[str]:
    if not shutil.which("tesseract"):
        return []
    try:
        p = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, check=False, timeout=5)
        if p.returncode == 0:
            return [ln.strip() for ln in p.stdout.splitlines()[1:] if ln.strip()]
    except Exception:
        pass
    return []


def _triage_pdf_page(text: str, page_obj: Any | None = None) -> tuple[str, dict[str, Any]]:
    s = text.strip()
    chars = len(s)
    cjk_cnt = sum(1 for c in s if CJK_RE.match(c))
    tokens = s.split()
    short_cjk = sum(1 for t in tokens if t and all(CJK_RE.match(c) for c in t) and len(t) <= 2)
    any_cjk = sum(1 for t in tokens if any(CJK_RE.match(c) for c in t))
    cjk_spaced = (short_cjk / any_cjk) if any_cjk else 0.0
    alnum = sum(1 for c in s if c.isalnum() or CJK_RE.match(c) or c.isspace())
    alnum_ratio = alnum / max(chars, 1)
    bad_cnt = sum(1 for c in s if c == "\ufffd" or (0xE000 <= ord(c) <= 0xF8FF))
    bad_rate = bad_cnt / max(chars, 1)
    img_cov = 0.0
    if page_obj is not None:
        try:
            pw = float(page_obj.rect.width or 1.0)
            ph = float(page_obj.rect.height or 1.0)
            img_area = 0.0
            for im in page_obj.get_image_info():
                bx0, by0, bx1, by1 = im.get("bbox", (0, 0, 0, 0))
                ix0, iy0 = max(0.0, float(bx0)), max(0.0, float(by0))
                ix1, iy1 = min(pw, float(bx1)), min(ph, float(by1))
                if ix1 > ix0 and iy1 > iy0:
                    img_area += (ix1 - ix0) * (iy1 - iy0)
            img_cov = min(img_area / max(pw * ph, 1.0), 1.0)
        except Exception:
            img_cov = 0.0
    if chars < 10 and img_cov < 0.05:
        grade = "X"
    elif chars < 40:
        grade = "C"
    elif _looks_garbled_page(s) or bad_rate > 0.02 or alnum_ratio < 0.45 or (img_cov > 0.5 and chars < 800) or (cjk_cnt > 50 and cjk_spaced > 0.35):
        grade = "B"
    else:
        grade = "A"
    return grade, {"grade": grade, "chars": chars, "alnum_ratio": round(alnum_ratio, 3), "bad_char_rate": round(bad_rate, 4), "img_cov": round(img_cov, 3)}


def _parse_xml_formula_index(xml_paths: list[Path]) -> dict[str, dict[str, str]]:
    """Index JATS XML <p id="..."> elements containing <sup>/<sub>/<inline-formula>/<disp-formula>."""
    by_pid: dict[str, dict[str, str]] = {}

    def _render_with_markup(el: ET.Element) -> tuple[str, bool, list[str]]:
        parts: list[str] = []
        has_math = False
        snippets: list[str] = []
        if el.text:
            parts.append(el.text)
        for ch in el:
            ctag = ch.tag.split("}")[-1].lower()
            inner, ch_math, ch_snips = _render_with_markup(ch)
            has_math = has_math or ch_math
            snippets.extend(ch_snips)
            if ctag == "sup" and inner.strip():
                has_math = True
                tok = f"^{{{inner.strip()}}}"
                parts.append(tok)
                snippets.append(tok)
            elif ctag == "sub" and inner.strip():
                has_math = True
                tok = f"_{{{inner.strip()}}}"
                parts.append(tok)
                snippets.append(tok)
            elif ctag in ("inline-formula", "disp-formula", "tex-math", "math"):
                has_math = True
                clean_f = " ".join(inner.split()).strip()
                parts.append(f" [FORMULA: {clean_f}] " if clean_f else "")
                if clean_f:
                    snippets.append(clean_f)
            else:
                parts.append(inner)
            if ch.tail:
                parts.append(ch.tail)
        return "".join(parts), has_math, snippets

    for xp in xml_paths:
        if not xp.is_file():
            continue
        try:
            tree = ET.parse(str(xp))
            root = tree.getroot()
        except Exception:
            continue
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            if tag != "p":
                continue
            pid = elem.attrib.get("id") or elem.attrib.get("{http://www.w3.org/XML/1998/namespace}id") or ""
            rendered, has_math, snippets = _render_with_markup(elem)
            if not has_math:
                continue
            plain = " ".join("".join(elem.itertext()).split()).strip()
            rendered_clean = " ".join(rendered.split()).strip()
            note_items: list[str] = []
            # Capture localized surrounding token context around super/subscripts
            for m in re.finditer(r"([A-Za-z0-9()]+[\^_]\{[^}]+\}(?:[A-Za-z0-9()]*[\^_]\{[^}]+\})*)", rendered_clean):
                note_items.append(m.group(1))
            for sn in snippets:
                if not sn.startswith(("^{", "_{")) and sn not in note_items:
                    note_items.append(sn)
            note_items = list(dict.fromkeys(note_items))
            if pid and note_items:
                by_pid[pid] = {
                    "xml_file": xp.name,
                    "plain": plain,
                    "marked": rendered_clean,
                    "tokens": ", ".join(note_items[:12]),
                }
    return by_pid


def _discover_corpus(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> tuple[list[dict[str, Any]], list[Path], Path | None]:
    """Discover authoritative paper list without double-counting material.json or duplicate format files."""
    entries: list[dict[str, Any]] = []
    aux_xmls: list[Path] = []
    seen_paths: set[Path] = set()
    seen_ids: set[str] = set()
    existing_kg_path: Path | None = None

    for k in ("existing_kg", "existing_kg_path", "base_graph"):
        if isinstance(case_data.get(k), str) and case_data[k].strip():
            cand = _resolve_path(case_data[k].strip(), base_dir)
            if cand.is_file():
                existing_kg_path = cand
                break
    if existing_kg_path is None and base_dir.is_dir():
        for name in ("existing_kg.json", "base_graph.json"):
            if (base_dir / name).is_file():
                existing_kg_path = base_dir / name
                break

    def _add(p: Path, meta: dict[str, Any] | None = None) -> None:
        if not p.is_file():
            return
        rp = p.resolve()
        if existing_kg_path and rp == existing_kg_path.resolve():
            return
        m = meta or {}
        if p.name == "secondary-publisher.xml" or (p.suffix.lower() == ".xml" and bool(m.get("auxiliary_xml"))):
            if rp not in [x.resolve() for x in aux_xmls]:
                aux_xmls.append(p)
            return
        if rp in seen_paths:
            return
        sid = str(m.get("source_id") or m.get("id") or f"S{len(entries) + 1}").strip()
        doi = str(m.get("doi") or "").strip().lower()
        # Manifest dedup: same DOI or same source_id means duplicate format representation -> skip!
        dedup_tag = f"doi:{doi}" if doi else f"sid:{sid}"
        if (m.get("from_manifest") and dedup_tag in seen_ids) or (doi and dedup_tag in seen_ids):
            return
        seen_paths.add(rp)
        seen_ids.add(dedup_tag)
        auth = m.get("authors", "")
        if isinstance(auth, list):
            auth = ", ".join(str(x) for x in auth)
        entries.append({
            "path": p,
            "source_id": sid,
            "doi": str(m.get("doi") or ""),
            "title": str(m.get("title") or ""),
            "authors": str(auth or ""),
            "year": str(m.get("year") or ""),
            "license": str(m.get("license") or ""),
            "sha256": str(m.get("sha256") or m.get("source_hash") or ""),
        })

    if explicit and explicit.is_file():
        _add(explicit, {"source_id": "S1"})

    # Collect auxiliary XMLs anywhere in input dir first
    if base_dir.is_dir():
        for xp in sorted(base_dir.rglob("*.xml")):
            if xp.name == "secondary-publisher.xml":
                aux_xmls.append(xp)

    # 1. Authoritative corpus-manifest.json
    manifest_cands: list[Path] = []
    if isinstance(case_data.get("manifest_path"), str) and case_data["manifest_path"].strip():
        manifest_cands.append(_resolve_path(case_data["manifest_path"].strip(), base_dir))
    if base_dir.is_dir() and (base_dir / "corpus-manifest.json").is_file():
        manifest_cands.append(base_dir / "corpus-manifest.json")

    for mp in manifest_cands:
        if mp.is_file():
            try:
                mdata = json.loads(mp.read_text(encoding="utf-8"))
                items = mdata if isinstance(mdata, list) else (
                    mdata.get("papers") or mdata.get("documents") or mdata.get("sources")
                    or mdata.get("items") or mdata.get("entries") or mdata.get("materials") or mdata.get("corpus") or []
                )
                for idx, it in enumerate(items, start=1):
                    if not isinstance(it, dict):
                        continue
                    for xmlk in ("xml_path", "publisher_xml", "jats_xml"):
                        xv = it.get(xmlk)
                        if isinstance(xv, str) and xv.strip():
                            xp = _resolve_path(xv.strip(), mp.parent)
                            if xp.is_file() and xp.resolve() not in [x.resolve() for x in aux_xmls]:
                                aux_xmls.append(xp)
                    for dk in ("file", "path", "material_path", "json_path", "pdf_path", "text_path", "xml_path"):
                        dv = it.get(dk)
                        if isinstance(dv, str) and dv.strip():
                            _add(_resolve_path(dv.strip(), mp.parent), {**it, "from_manifest": True, "source_id": it.get("source_id") or it.get("id") or f"S{idx}"})
                            break
            except Exception:
                pass

    # 2. Explicit paths in case.json
    for k in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path", "document_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            _add(_resolve_path(v.strip(), base_dir))
    for lk in ("papers", "documents", "files", "materials", "sources", "inputs", "pdf_paths", "paths"):
        lv = case_data.get(lk)
        if isinstance(lv, list):
            for it in lv:
                if isinstance(it, str) and it.strip():
                    _add(_resolve_path(it.strip(), base_dir))
                elif isinstance(it, dict):
                    for dk in ("path", "file", "pdf_path", "source_path", "file_path", "text_path", "json_path", "xml_path"):
                        dv = it.get(dk)
                        if isinstance(dv, str) and dv.strip():
                            _add(_resolve_path(dv.strip(), base_dir), it)
                            break

    # 3. Fallback directory scan (prefer individual primary/secondary material JSONs over combined material.json)
    if not entries and base_dir.is_dir():
        prim = base_dir / "primary-material.json"
        sec = base_dir / "secondary-material.json"
        if prim.is_file() or sec.is_file():
            if prim.is_file():
                _add(prim, {"source_id": "primary-material"})
            if sec.is_file():
                _add(sec, {"source_id": "secondary-material"})
        else:
            skip = {
                "task.md", "case.json", "result.json", "knowledge_graph.json",
                "source_pages.json", "corpus_index.json", "corpus-manifest.json",
                "existing_kg.json", "base_graph.json", "secondary-publisher.xml",
            }
            for ext in ("*.pdf", "*.json", "*.xml", "*.md", "*.txt"):
                for p in sorted(base_dir.rglob(ext)):
                    if p.name not in skip:
                        _add(p)

    # Disambiguate duplicate source_ids
    seen_sids: set[str] = set()
    for idx, e in enumerate(entries, start=1):
        sid = e["source_id"]
        if sid in seen_sids:
            sid = f"S{idx}_{sid}"
            e["source_id"] = sid
        seen_sids.add(sid)
    return entries, aux_xmls, existing_kg_path


def _load_json_material(src: Path, meta: dict[str, Any]) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    data = json.loads(src.read_text(encoding="utf-8", errors="replace"))
    units: list[dict[str, Any]] = []

    def _push(pid: str | None, sec: str, text: str, idx: int) -> None:
        cleaned = _safe_dehyphenate(_normalize_ligatures(text)).strip()
        if cleaned:
            units.append({"page": None, "paragraph_id": pid or f"para_{idx}", "section": sec or "Body", "text": cleaned, "garbled": False, "grade": "A"})

    if isinstance(data, dict):
        if not meta.get("title") and isinstance(data.get("title"), str):
            meta["title"] = data["title"]
        if not meta.get("doi") and isinstance(data.get("doi"), str):
            meta["doi"] = data["doi"]
        if not meta.get("authors") and data.get("authors"):
            a = data["authors"]
            meta["authors"] = ", ".join(str(x) for x in a) if isinstance(a, list) else str(a)
        paras = data.get("paragraphs") or data.get("blocks") or []
        if isinstance(paras, list) and paras:
            for idx, it in enumerate(paras, start=1):
                if isinstance(it, dict):
                    _push(str(it.get("paragraph_id") or it.get("id") or f"para_{idx}"), str(it.get("section") or it.get("sec") or "Body"), str(it.get("text") or it.get("content") or ""), idx)
                elif isinstance(it, str):
                    _push(f"para_{idx}", "Body", it, idx)
        elif isinstance(data.get("sections"), list):
            cnt = 0
            for sec_obj in data["sections"]:
                if not isinstance(sec_obj, dict):
                    continue
                stitle = str(sec_obj.get("title") or sec_obj.get("heading") or "Body")
                for p in sec_obj.get("paragraphs", []):
                    cnt += 1
                    if isinstance(p, dict):
                        _push(str(p.get("paragraph_id") or p.get("id") or f"para_{cnt}"), stitle, str(p.get("text") or ""), cnt)
                    elif isinstance(p, str):
                        _push(f"para_{cnt}", stitle, p, cnt)
    elif isinstance(data, list):
        for idx, it in enumerate(data, start=1):
            if isinstance(it, dict):
                _push(str(it.get("paragraph_id") or it.get("id") or f"para_{idx}"), str(it.get("section") or "Body"), str(it.get("text") or it.get("content") or ""), idx)
    unc = [] if units else [{"page": None, "issue": "empty_json_material", "detail": f"No paragraphs in {src.name}."}]
    return units, "jats_json", unc


def _load_jats_xml(src: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    tree = ET.parse(str(src))
    root = tree.getroot()
    units: list[dict[str, Any]] = []

    def _render_elem(el: ET.Element) -> str:
        parts: list[str] = []
        if el.text:
            parts.append(el.text)
        for ch in el:
            ctag = ch.tag.split("}")[-1].lower()
            inner = _render_elem(ch)
            if ctag == "sup" and inner.strip():
                parts.append(f"^{{{inner.strip()}}}")
            elif ctag == "sub" and inner.strip():
                parts.append(f"_{{{inner.strip()}}}")
            else:
                parts.append(inner)
            if ch.tail:
                parts.append(ch.tail)
        return "".join(parts)

    def _walk(elem: ET.Element, cur_sec: str) -> None:
        tag = elem.tag.split("}")[-1].lower()
        if tag in ("ref-list", "ack", "fn-group"):
            return
        if tag == "sec":
            for ch in elem:
                if ch.tag.split("}")[-1].lower() == "title":
                    st = "".join(ch.itertext()).strip()
                    if st:
                        cur_sec = st
                    break
        if tag == "p":
            txt = _safe_dehyphenate(_normalize_ligatures(" ".join(_render_elem(elem).split()))).strip()
            if txt:
                pid = elem.attrib.get("id") or elem.attrib.get("{http://www.w3.org/XML/1998/namespace}id") or f"p_{len(units) + 1}"
                units.append({"page": None, "paragraph_id": pid, "section": cur_sec, "text": txt, "garbled": False, "grade": "A"})
            return
        for ch in elem:
            _walk(ch, cur_sec)

    _walk(root, "Body")
    return units, "jats_xml", []


def _load_source_pages(entry: dict[str, Any]) -> tuple[list[dict[str, Any]], str, str, list[dict[str, Any]], dict[str, Any]]:
    src: Path = entry["path"]
    ext = src.suffix.lower()
    uncertainty: list[dict[str, Any]] = []
    meta_hints: dict[str, Any] = {"vertical_lines": [], "page1_raw_lines": [], "pdf_metadata": {}, "page1_title_cands": [], "triage_summary": {}}

    if ext == ".json":
        units, backend, unc = _load_json_material(src, entry)
        return units, backend, "paragraph_id", unc, meta_hints
    if ext == ".xml":
        units, backend, unc = _load_jats_xml(src)
        return units, backend, "paragraph_id", unc, meta_hints
    if ext != ".pdf":
        raw_txt = _safe_dehyphenate(_normalize_ligatures(src.read_text(encoding="utf-8", errors="replace").strip()))
        garbled = _looks_garbled_page(raw_txt)
        if len(raw_txt) < 20:
            uncertainty.append({"page": None, "issue": "low_text_or_scanned_page", "detail": "Source text has <20 chars."})
        elif garbled:
            uncertainty.append({"page": None, "issue": "garbled_or_mojibake_text", "detail": "Source text appears corrupted."})
        lines = raw_txt.splitlines()
        paras: list[dict[str, Any]] = []
        buf: list[str] = []
        start_ln = 1
        cur_sec = "Body"
        for idx, ln in enumerate(lines, start=1):
            st = ln.strip()
            if not st:
                if buf:
                    paras.append({"page": None, "line_range": [start_ln, idx - 1], "paragraph_id": f"L{start_ln}-L{idx - 1}", "section": cur_sec, "text": " ".join(buf), "garbled": garbled, "grade": "B" if garbled else "A"})
                    buf = []
                start_ln = idx + 1
            elif st.startswith("#"):
                if buf:
                    paras.append({"page": None, "line_range": [start_ln, idx - 1], "paragraph_id": f"L{start_ln}-L{idx - 1}", "section": cur_sec, "text": " ".join(buf), "garbled": garbled, "grade": "B" if garbled else "A"})
                    buf = []
                cur_sec = st.lstrip("#").strip() or cur_sec
                start_ln = idx + 1
            else:
                if not buf:
                    start_ln = idx
                buf.append(st)
        if buf:
            paras.append({"page": None, "line_range": [start_ln, len(lines)], "paragraph_id": f"L{start_ln}-L{len(lines)}", "section": cur_sec, "text": " ".join(buf), "garbled": garbled, "grade": "B" if garbled else "A"})
        if not paras and raw_txt:
            paras = [{"page": None, "line_range": [1, max(1, len(lines))], "paragraph_id": f"L1-L{max(1, len(lines))}", "section": "Body", "text": raw_txt, "garbled": garbled, "grade": "B" if garbled else "A"}]
        meta_hints["page1_raw_lines"] = [ln.strip() for ln in raw_txt.splitlines()[:15] if ln.strip()]
        return paras, "plain_text", "line_range", uncertainty, meta_hints

    try:
        import fitz

        doc = fitz.open(str(src))
        if doc.is_encrypted and doc.needs_pass:
            return [], "fitz", "pdf_page", [{"page": None, "issue": "encrypted_pdf", "detail": f"Encrypted PDF: {src.name}."}], meta_hints
        meta_hints["pdf_metadata"] = {k: str(v).strip() for k, v in (doc.metadata or {}).items() if v}
        has_pdftotext = bool(shutil.which("pdftotext"))
        tess_langs = _tesseract_langs()
        has_tess = bool(tess_langs)
        ocr_used = 0
        ocr_elapsed = 0.0
        ocr_capped_pages: list[int] = []
        raw_pages: list[str] = []
        page_grades: list[dict[str, Any]] = []

        for i, p in enumerate(doc):
            pno = i + 1
            verts: list[str] = []
            raw = _extract_fitz_page_text(p, collect_vertical=verts if i == 0 else None)
            if i == 0:
                meta_hints["vertical_lines"] = verts
                h0 = float(p.rect.height or 1000.0)
                cands: list[tuple[float, float, str]] = []
                for blk in (p.get_text("dict") or {}).get("blocks", []):
                    if blk.get("type") != 0:
                        continue
                    for ln in blk.get("lines", []):
                        bb = ln.get("bbox", (0, 0, 0, 0))
                        dv = ln.get("dir", (1.0, 0.0))
                        if abs(float(dv[1])) > 0.7 or bb[1] > h0 * 0.50:
                            continue
                        t = _format_dict_line(ln.get("spans", [])).strip()
                        tp = _plain_text(t)
                        if len(tp) >= 4 and not re.match(r"^(?:doi:|http|arxiv:|©|vol\.|no\.|第\s*\d+\s*卷|【)", tp, re.I) and not PERMISSION_BOILERPLATE_RE.match(tp) and not MASTHEAD_RE.match(tp):
                            msz = max((float(sp.get("size", 0.0)) for sp in ln.get("spans", [])), default=0.0)
                            cands.append((round(msz, 1), bb[1], t))
                meta_hints["page1_title_cands"] = cands
            cleaned = _safe_dehyphenate(_normalize_ligatures(raw)).strip()
            if i == 0:
                meta_hints["page1_raw_lines"] = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
            grade, tinfo = _triage_pdf_page(cleaned, p)
            if grade == "B" and has_pdftotext:
                try:
                    pr = subprocess.run(["pdftotext", "-f", str(pno), "-l", str(pno), "-enc", "UTF-8", str(src), "-"], capture_output=True, text=True, check=False, timeout=8)
                    if pr.returncode == 0:
                        alt = _safe_dehyphenate(_normalize_ligatures(pr.stdout or "")).strip()
                        alt_grade, alt_info = _triage_pdf_page(alt, p)
                        if alt_grade == "A" or (alt_info["alnum_ratio"] > tinfo["alnum_ratio"] + 0.15 and not _looks_garbled_page(alt)):
                            cleaned = alt
                            grade, tinfo = alt_grade, alt_info
                            tinfo["repaired_via"] = "pdftotext"
                except Exception:
                    pass
            if grade == "C":
                if has_tess and ocr_used < OCR_MAX_PAGES and ocr_elapsed < OCR_TOTAL_BUDGET_S:
                    ocr_lang = "chi_sim+eng" if ("chi_sim" in tess_langs and any(CJK_RE.search(prev) for prev in raw_pages[-2:])) else "eng"
                    t0 = time.monotonic()
                    try:
                        img_bytes = p.get_pixmap(dpi=OCR_DPI).tobytes("png")
                        proc = subprocess.run(["tesseract", "stdin", "stdout", "-l", ocr_lang], input=img_bytes, capture_output=True, check=False, timeout=OCR_PAGE_TIMEOUT_S)
                        ocr_elapsed += time.monotonic() - t0
                        ocr_used += 1
                        if proc.returncode == 0:
                            ocr_txt = _safe_dehyphenate(_normalize_ligatures(proc.stdout.decode("utf-8", errors="replace"))).strip()
                            if len(ocr_txt) >= 20:
                                cleaned = ocr_txt
                                grade, tinfo = _triage_pdf_page(cleaned, p)
                                tinfo["ocr_derived"] = True
                                uncertainty.append({"page": pno, "issue": "ocr_derived", "detail": f"Page {pno} recovered via tesseract ({ocr_lang})."})
                            else:
                                uncertainty.append({"page": pno, "issue": "low_text_or_scanned_page", "detail": f"Page {pno} remains low-text after OCR."})
                    except Exception:
                        ocr_elapsed += time.monotonic() - t0
                        ocr_used += 1
                        uncertainty.append({"page": pno, "issue": "ocr_timeout_or_error", "detail": f"OCR timed out/failed on page {pno}."})
                else:
                    if ocr_used >= OCR_MAX_PAGES or ocr_elapsed >= OCR_TOTAL_BUDGET_S:
                        ocr_capped_pages.append(pno)
                    else:
                        uncertainty.append({"page": pno, "issue": "low_text_or_scanned_page", "detail": f"Page {pno} is scanned/image-only without OCR backend."})
            elif grade == "B":
                uncertainty.append({"page": pno, "issue": "garbled_or_mojibake_text", "detail": f"Page {pno} text layer appears corrupted or mojibake."})
            raw_pages.append(cleaned)
            page_grades.append({"page": pno, **tinfo})

        if ocr_capped_pages:
            uncertainty.append({"page": ocr_capped_pages[0], "issue": "unreadable_needs_ocr_budget_capped", "detail": f"OCR budget cap reached; skipped C-pages {ocr_capped_pages}."})
        grade_counts = {g: sum(1 for pg in page_grades if pg["grade"] == g) for g in ("A", "B", "C", "X")}
        meta_hints["triage_summary"] = {"counts": grade_counts, "total_pages": len(raw_pages)}
        rep_norms = _detect_running_headers_footers([t.splitlines() for t in raw_pages])
        pages: list[dict[str, Any]] = []
        for i, t in enumerate(raw_pages):
            g_info = page_grades[i]
            stripped = _strip_page_noise(t, rep_norms, i + 1).strip()
            pages.append({"page": i + 1, "text": stripped, "source": src.name, "grade": g_info["grade"], "garbled": g_info["grade"] == "B" and _looks_garbled_page(stripped), "ocr_derived": bool(g_info.get("ocr_derived"))})
        return pages, "fitz", "pdf_page", uncertainty, meta_hints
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
                cleaned = _safe_dehyphenate(_normalize_ligatures(t)).strip()
                g, _ = _triage_pdf_page(cleaned)
                if g == "C":
                    uncertainty.append({"page": i + 1, "issue": "low_text_or_scanned_page", "detail": "Page has <40 chars."})
                elif g == "B":
                    uncertainty.append({"page": i + 1, "issue": "garbled_or_mojibake_text", "detail": "Page text layer corrupted."})
                pages.append({"page": i + 1, "text": cleaned, "source": src.name, "grade": g, "garbled": g == "B" and _looks_garbled_page(cleaned)})
            if pages:
                meta_hints["page1_raw_lines"] = [ln.strip() for ln in pages[0]["text"].splitlines() if ln.strip()]
            return pages, "pdftotext", "pdf_page", uncertainty, meta_hints
    return [], "none", "pdf_page", [{"page": None, "issue": "missing_backend", "detail": "No PyMuPDF or pdftotext available."}], meta_hints


def _looks_like_heading(line: str, m: re.Match[str], next_line: str = "") -> bool:
    if len(line) > 90 or URL_OR_BIB_RE.search(line) or AXIS_UNIT_RE.search(line) or "_{" in line or "^{" in line:
        return False
    is_zh = bool(m.group(8) or (m.group(10) and re.search(r"[\u4e00-\u9fff]", m.group(10))))
    if line.endswith((".", ",", ";", "。", "，", "；", "-")) or (line.endswith((":", "：")) and not is_zh):
        return False
    if m.group(1):
        return True
    if m.group(10):
        raw_std = m.group(10).strip()
        if raw_std.lower() in {"method", "methods", "results", "discussion"} and next_line:
            nxt_words = re.sub(r"[^a-zA-Z0-9]+", " ", next_line).strip().lower().split()
            if len(next_line) <= 25 and ((nxt_words and nxt_words[0] in TABLE_HEADER_TOKENS) or (len(nxt_words) <= 2 and not next_line.endswith("."))):
                return False
        return True
    if m.group(8):
        return not ZH_UNIT_PREFIX_RE.match((m.group(9) or "").strip())
    num_str = (m.group(2) or m.group(4) or m.group(6) or "").strip()
    body = (m.group(3) or m.group(5) or m.group(7) or "").strip()
    if m.group(2):
        parts = [int(x) for x in num_str.split(".")]
        if parts[0] < 1 or parts[0] > 15 or any(p == 0 or p > 20 for p in parts[1:]):
            return False
        if ZH_UNIT_PREFIX_RE.match(body) or (re.search(r"[\u4e00-\u9fff]", body) and "." not in line.split()[0]):
            return False
        if "." not in num_str and (re.match(r"^[A-H]\s+", body) or (len(body.split()) == 1 and not body.isupper() and body.lower() not in STD_SINGLE_WORD_HEADINGS) or re.search(r"\b(?:Length|Tokens|Batch|Size|Layer|Epoch|Rate|Time|Step|Params)\b", body, re.I)):
            return False
    if m.group(6):
        has_dot = bool(re.match(r"^[A-H](?:\.\d{1,2})?\.\s", line))
        if (not has_dot and len(body.split()) < 2) or (has_dot and len(body.split()) == 1 and (len(body) < 5 or not body[0].isupper())):
            return False
        if re.match(r"^[A-Z]\.\s", body) or re.search(r",\s*\d{2,4}$", body):
            return False
    words = body.split()
    if not words or len(words) > 12 or words[0].rstrip(".,;:") in UNIT_TOKENS:
        return False
    if m.group(2) and "." not in num_str and len(words) >= 5 and sum(1 for w in words[1:] if w[:1].islower()) >= len(words) - 1:
        return False
    return words[-1].lower().strip(".,;:") not in STOP_TAIL_WORDS


def _merge_prefix_with_next(ln: str, nxt: str) -> str | None:
    if not nxt or len(nxt) < 3 or len(nxt) > 85 or URL_OR_BIB_RE.search(nxt) or nxt.endswith((".", ",", ";", "。", "，", "；", "-")) or not re.match(r"^[A-Z\u4e00-\u9fff]", nxt):
        return None
    if PREFIX_NUM_RE.match(ln):
        parts = [int(x) for x in ln.rstrip(".").split(".")]
        if 1 <= parts[0] <= 15 and all(1 <= p <= 20 for p in parts[1:]):
            if (re.search(r"[\u4e00-\u9fff]", nxt) and "." not in ln) or ("." not in ln and re.search(r"\b(?:Length|Tokens|Batch|Size|Layer|Epoch|Rate|Time|Step|Params)\b", nxt, re.I)):
                return None
            return f"{ln} {nxt}"
    elif PREFIX_ROMAN_RE.match(ln) or PREFIX_ALPHA_RE.match(ln) or PREFIX_ZH_RE.match(ln):
        return f"{ln} {nxt}"
    return None


def _is_table_block(text: str) -> bool:
    if re.match(r"^(?:Table|Tab\.|表)\s*\d+", text.strip(), re.I):
        return True
    if "|" in text and text.count("|") >= 4:
        return True
    lines = text.splitlines()
    if len(lines) >= 3:
        num_lines = sum(1 for ln in lines if len(re.findall(r"\b\d+(?:\.\d+)?%?\b", ln)) >= 3)
        if num_lines >= 2 and num_lines / len(lines) >= 0.5:
            return True
    return False


def _segment_pdf_units(pages: list[dict[str, Any]], source_id: str) -> list[dict[str, Any]]:
    raw_blocks: list[dict[str, Any]] = []
    cur_sec = "Opening / Abstract"
    in_non_content = False
    total_pages = len(pages)

    def _emit(pno: int, sec: str, lines_buf: list[str], is_ref: bool) -> None:
        if not lines_buf:
            return
        joined_nl = "\n".join(lines_buf).strip()
        is_tbl = _is_table_block(joined_nl)
        text = joined_nl if is_tbl else re.sub(r"\s+", " ", " ".join(lines_buf)).strip()
        if text:
            raw_blocks.append({
                "source_id": source_id, "location_type": "pdf_page", "page": pno, "section": sec,
                "is_table": is_tbl, "is_reference": is_ref,
                "figure_table_refs": sorted(set(FIG_TABLE_RE.findall(text))), "text": text,
            })

    for p in pages:
        if p.get("garbled"):
            continue
        pno = int(p["page"])
        lines = [ln.strip() for ln in p["text"].splitlines()]
        para_lines: list[str] = []
        idx = 0
        while idx < len(lines):
            ln = lines[idx]
            if not ln:
                _emit(pno, cur_sec, para_lines, in_non_content)
                para_lines = []
                idx += 1
                continue
            if PERMISSION_BOILERPLATE_RE.match(ln):
                idx += 1
                continue
            nxt = lines[idx + 1] if idx + 1 < len(lines) else ""
            merged = _merge_prefix_with_next(ln, nxt)
            if merged:
                _emit(pno, cur_sec, para_lines, in_non_content)
                para_lines = []
                cur_sec = merged
                in_non_content = bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                idx += 2
                continue
            inline_zh = INLINE_ZH_ABSTRACT_RE.match(ln)
            if inline_zh:
                _emit(pno, cur_sec, para_lines, in_non_content)
                cur_sec = "摘要"
                in_non_content = False
                para_lines = [inline_zh.group(1).strip()]
                idx += 1
                continue
            m = SECTION_RE.match(ln)
            if m and _looks_like_heading(ln, m, nxt):
                _emit(pno, cur_sec, para_lines, in_non_content)
                para_lines = []
                cur_sec = m.group(1).strip() if m.group(1) else ln
                in_non_content = False if APPENDIX_RESUME_RE.match(cur_sec) else bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                idx += 1
                continue
            if not in_non_content and pno >= max(2, int(total_pages * 0.55)):
                if PRL_REF_START_RE.match(ln) or AIP_REF_START_RE.match(ln):
                    _emit(pno, cur_sec, para_lines, in_non_content)
                    para_lines = []
                    cur_sec = "References"
                    in_non_content = True
            para_lines.append(ln)
            idx += 1
        _emit(pno, cur_sec, para_lines, in_non_content)
    return raw_blocks


def _scaffold_contract(case_data: dict[str, Any]) -> dict[str, Any]:
    res: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            if isinstance(v, dict):
                res[k] = {}
            elif isinstance(v, list):
                res[k] = []
            elif isinstance(v, bool):
                res[k] = False
            elif isinstance(v, (int, float)):
                res[k] = 0
            else:
                res[k] = ""
    return res


def _build_paper_meta(entry: dict[str, Any], pages: list[dict[str, Any]], loc_type: str, backend: str, meta_hints: dict[str, Any]) -> dict[str, Any]:
    src: Path = entry["path"]
    title = str(entry.get("title") or "").strip()
    if not title and meta_hints.get("page1_title_cands"):
        cands = meta_hints["page1_title_cands"]
        top_sz = max(c[0] for c in cands)
        title = " ".join(c[2] for c in sorted(cands, key=lambda x: x[1]) if c[0] >= top_sz - 0.8)[:220]
    if not title:
        raw_lines = meta_hints.get("page1_raw_lines") or []
        title = next((ln for ln in raw_lines if len(ln) >= 6 and not MASTHEAD_RE.match(ln)), src.stem)[:220]
    doi = str(entry.get("doi") or "").strip()
    if not doi and loc_type == "pdf_page":
        blob = "\n".join(meta_hints.get("vertical_lines", []) + meta_hints.get("page1_raw_lines", [])[:10])
        dm = DOI_RE.search(blob)
        am = ARXIV_RE.search(blob)
        ident = f"doi:{dm.group(1)}" if dm else (f"arXiv:{am.group(1)}" if am else f"file:{src.name}")
    else:
        ident = f"doi:{doi}" if doi else f"source:{entry['source_id']}"
    return {
        "source_id": entry["source_id"],
        "source_file": src.name,
        "location_type": loc_type,
        "backend": backend,
        "title": title,
        "authors": entry.get("authors") or meta_hints.get("pdf_metadata", {}).get("author") or "unknown",
        "doi": doi or "unknown",
        "identifier": ident,
        "license": entry.get("license") or "unknown",
        "triage_summary": meta_hints.get("triage_summary") or {"total_units": len(pages), "location_type": loc_type},
    }


def cmd_ingest(args: argparse.Namespace) -> int:
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    case_data: dict[str, Any] = json.loads(args.case_json.read_text(encoding="utf-8")) if args.case_json.is_file() else {}
    base_dir = args.case_json.parent if args.case_json else Path(".")

    sources, aux_xmls, existing_kg_path = _discover_corpus(case_data, base_dir, args.input)
    if not sources:
        res = _scaffold_contract(case_data)
        res["case_id"] = case_data.get("case_id", res.get("case_id", ""))
        res["status"] = "failed"
        res["sources"] = []
        res.setdefault("nodes", [])
        res.setdefault("edges", [])
        res.setdefault("queries", [])
        res["uncertainty"] = [{"page": None, "issue": "missing_source", "detail": "No valid input paper/material found."}]
        res["change_records"] = [{"step": "ingest", "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "summary": "No source file found."}]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": False, "status": "failed", "issue": "missing_source"}, ensure_ascii=False, indent=2))
        return 1

    xml_formula_index = _parse_xml_formula_index(aux_xmls)
    existing_nodes_preview: list[dict[str, Any]] = []
    if existing_kg_path and existing_kg_path.is_file():
        try:
            ekg = json.loads(existing_kg_path.read_text(encoding="utf-8"))
            existing_nodes_preview = [
                {"id": n.get("id"), "label": n.get("label"), "entity_type": n.get("entity_type"), "aliases": n.get("aliases", [])}
                for n in ekg.get("nodes", [])
            ]
        except Exception:
            existing_nodes_preview = []

    all_units: list[dict[str, Any]] = []
    all_pages_compat: list[dict[str, Any]] = []
    all_uncertainty: list[dict[str, Any]] = []
    source_records: list[dict[str, Any]] = []
    paper_meta: dict[str, dict[str, Any]] = {}
    unit_counter = 0
    xml_notes_attached = 0

    for entry in sources:
        sid = entry["source_id"]
        pages, backend, loc_type, unc, meta_hints = _load_source_pages(entry)
        for p in pages:
            p["source"] = entry["path"].name
            p["source_id"] = sid
        for u in unc:
            u_rec = dict(u)
            u_rec["source"] = entry["path"].name
            u_rec["source_id"] = sid
            all_uncertainty.append(u_rec)

        pm = _build_paper_meta(entry, pages, loc_type, backend, meta_hints)
        paper_meta[sid] = pm

        if loc_type == "pdf_page":
            raw_blocks = _segment_pdf_units(pages, sid)
        else:
            raw_blocks = []
            for p in pages:
                txt = p.get("text", "")
                sec = str(p.get("section", "Body"))
                pid = p.get("paragraph_id")
                xml_note = ""
                if pid and pid in xml_formula_index:
                    xinfo = xml_formula_index[pid]
                    if " ".join(txt.split()) != " ".join(xinfo["marked"].split()):
                        xml_note = f"XML preserves formula/sub-superscripts for {pid}: {xinfo['tokens']}"
                        xml_notes_attached += 1
                raw_blocks.append({
                    "source_id": sid, "location_type": loc_type, "page": None,
                    "paragraph_id": pid, "line_range": p.get("line_range"),
                    "section": sec, "is_table": _is_table_block(txt),
                    "is_reference": bool(NON_CONTENT_SECTION_RE.search(sec)),
                    "figure_table_refs": sorted(set(FIG_TABLE_RE.findall(txt))),
                    "xml_formula_note": xml_note or None, "text": txt,
                })

        for blk in raw_blocks:
            unit_counter += 1
            blk["unit_id"] = f"U{unit_counter:03d}"
            all_units.append(blk)
        all_pages_compat.extend(pages)
        source_records.append({
            "source_id": sid, "path": str(entry["path"]), "name": entry["path"].name,
            "location_type": loc_type, "backend": backend, "title": pm["title"],
            "authors": pm["authors"], "doi": pm["doi"], "identifier": pm["identifier"],
            "units": sum(1 for u in raw_blocks if not u.get("is_reference")),
        })

    corpus_index = {
        "schema_version": "2.0",
        "case_id": case_data.get("case_id", ""),
        "sources": source_records,
        "paper_meta": paper_meta,
        "auxiliary_xmls": [str(x) for x in aux_xmls],
        "existing_kg_path": str(existing_kg_path) if existing_kg_path else None,
        "pages": all_pages_compat,
        "units": all_units,
    }
    index_path = args.work_dir / "corpus_index.json"
    index_path.write_text(json.dumps(corpus_index, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build reading_pack.md
    extra_payload = {k: v for k, v in case_data.items() if k not in KNOWN_PATH_KEYS}
    contract = case_data.get("output_contract")
    contract_desc = {k: type(v).__name__ for k, v in contract.items()} if isinstance(contract, dict) else {}

    hdr = [
        "# Knowledge Graph Reading Pack & Task Brief",
        "",
        "## Output Contract & Task Brief",
        f"- `case_id`: `{case_data.get('case_id', '')}`",
        f"- `output_contract` fields: `{json.dumps(contract_desc, ensure_ascii=False)}`",
        f"- Task payload: `{json.dumps(extra_payload, ensure_ascii=False)[:2500]}`" if extra_payload else "- Mode: Construct grounded scientific KG + >=3 real queries + preserve cross-paper non-merge boundaries.",
        "",
        "## Isolated Per-Paper Manifest & Metadata (NEVER cross-contaminate Paper 1 DOI/authors onto Paper 2)",
    ]
    for sr in source_records:
        hdr.append(
            f"- **{sr['source_id']}** (`{sr['name']}` | `location_type={sr['location_type']}` | `doi={sr['doi']}` | `title={sr['title']}` | `authors={sr['authors']}` | active_units={sr['units']})"
        )
    if aux_xmls:
        hdr.append(f"- Auxiliary XML formula diff applied from: `{[x.name for x in aux_xmls]}` ({xml_notes_attached} paragraph(s) annotated with `[XML_FORMULA_NOTE]`).")
    if existing_nodes_preview:
        hdr += ["", f"## Existing KG Node Registry ({existing_kg_path.name}; MUST preserve IDs in merge)"]
        for en in existing_nodes_preview[:40]:
            hdr.append(f"- `{en['id']}`: {en['label']} (`{en['entity_type']}`, aliases={en.get('aliases', [])})")

    active_units = [u for u in all_units if not u.get("is_reference")]
    body_lines: list[str] = []
    for u in active_units:
        coord = f"p.{u['page']}" if u["location_type"] == "pdf_page" else (f"para:{u['paragraph_id']}" if u["location_type"] == "paragraph_id" else str(u.get("paragraph_id")))
        tag = f"[{u['unit_id']} | {u['source_id']} | {coord} | {u['section']}{' | TABLE' if u.get('is_table') else ''}]"
        entry_txt = f"{tag}\n{u['text']}"
        if u.get("xml_formula_note"):
            entry_txt += f"\n[XML_FORMULA_NOTE: {u['xml_formula_note']}]"
        body_lines.append(entry_txt + "\n")

    full_body = "\n".join(body_lines)
    pack_path = args.work_dir / "reading_pack.md"
    chunk_files: list[str] = []
    if len(full_body) <= CHUNK_THRESHOLD:
        pack_path.write_text("\n".join(hdr) + "\n\n## Content Units\n\n" + full_body, encoding="utf-8")
    else:
        cdir = args.work_dir / "chunks"
        cdir.mkdir(parents=True, exist_ok=True)
        cur_chunk, cur_chars, cidx, cmetas, fuid, luid, csecs = [], 0, 1, [], "", "", []
        for u, estr in zip(active_units, body_lines):
            if cur_chars + len(estr) > CHUNK_CHAR_LIMIT and cur_chunk:
                cp = cdir / f"chunk_{cidx:02d}.md"
                cp.write_text("\n".join(cur_chunk), encoding="utf-8")
                chunk_files.append(str(cp))
                cmetas.append(f"- `chunks/chunk_{cidx:02d}.md` ({fuid}..{luid}, ~{cur_chars} chars): sections={list(dict.fromkeys(csecs))[:8]}")
                cidx += 1
                cur_chunk, cur_chars, fuid, luid, csecs = [], 0, "", "", []
            if not fuid:
                fuid = u["unit_id"]
            luid = u["unit_id"]
            csecs.append(u["section"])
            cur_chunk.append(estr)
            cur_chars += len(estr)
        if cur_chunk:
            cp = cdir / f"chunk_{cidx:02d}.md"
            cp.write_text("\n".join(cur_chunk), encoding="utf-8")
            chunk_files.append(str(cp))
            cmetas.append(f"- `chunks/chunk_{cidx:02d}.md` ({fuid}..{luid}, ~{cur_chars} chars): sections={list(dict.fromkeys(csecs))[:8]}")
        pack_path.write_text("\n".join(hdr) + "\n\n## Reading Chunks\n" + "\n".join(cmetas) + "\n", encoding="utf-8")

    active_count = sum(1 for u in active_units if not u.get("garbled"))
    encrypted_only = any(u.get("issue") == "encrypted_pdf" for u in all_uncertainty) and active_count == 0
    init_status = "partial" if (encrypted_only or active_count == 0) else "in_progress"

    res = _scaffold_contract(case_data)
    res["case_id"] = case_data.get("case_id", res.get("case_id", ""))
    res["status"] = init_status
    res["sources"] = source_records
    res.setdefault("nodes", [])
    res.setdefault("edges", [])
    res.setdefault("queries", [])
    res["uncertainty"] = all_uncertainty
    res["change_records"] = [{"step": "ingest", "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "summary": f"Ingested {len(sources)} paper(s), {active_count} active unit(s), {xml_notes_attached} XML formula note(s); status={init_status!r}."}]
    (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "status": init_status,
        "papers": len(sources),
        "active_units": active_count,
        "xml_formula_notes": xml_notes_attached,
        "existing_kg": str(existing_kg_path) if existing_kg_path else None,
        "index_path": str(index_path),
        "reading_pack": str(pack_path),
        "chunks": chunk_files,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_locate(args: argparse.Namespace) -> int:
    if not args.index.is_file():
        print(json.dumps({"ok": False, "error": f"Missing corpus index: {args.index}"}))
        return 1
    idx_data = json.loads(args.index.read_text(encoding="utf-8"))
    units = [u for u in idx_data.get("units", []) if (args.include_refs or not u.get("is_reference")) and (not args.source or u.get("source_id") == args.source)]
    queries: list[str] = []
    if args.query:
        queries.append(args.query)
    if args.queries_file and args.queries_file.is_file():
        raw_qf = args.queries_file.read_text(encoding="utf-8").strip()
        queries.extend(json.loads(raw_qf) if raw_qf.startswith("[") else [ln.strip() for ln in raw_qf.splitlines() if ln.strip()])
    if not queries:
        print(json.dumps({"ok": False, "error": "Provide --query or --queries-file"}))
        return 1

    out = []
    for q in queries:
        nq = _norm_match(q)
        q_nums = set(re.findall(r"\d+(?:\.\d+)?%?", nq))
        q_toks = re.findall(r"[a-z0-9\u4e00-\u9fff]{2,}", nq)
        scored = []
        for u in units:
            nu = _norm_match(u.get("text", ""))
            if not nu:
                continue
            sc = 100.0 if nq in nu else (
                (sum(1 for t in q_toks if t in nu) / max(len(q_toks), 1)) * 10.0
                + (2.5 * len(q_nums & set(re.findall(r"\d+(?:\.\d+)?%?", nu))) / max(len(q_nums), 1) if q_nums else 0.0)
            )
            if sc > 1.0:
                scored.append((sc, u))
        scored.sort(key=lambda x: x[0], reverse=True)
        out.append({
            "query": q,
            "hits": [
                {
                    "unit_id": u["unit_id"], "source_id": u["source_id"], "location_type": u["location_type"],
                    "page": u.get("page"), "paragraph_id": u.get("paragraph_id"), "section": u.get("section"),
                    "xml_formula_note": u.get("xml_formula_note"), "exact_text": u["text"],
                }
                for _, u in scored[: max(1, args.top)]
            ],
        })
    print(json.dumps(out[0] if len(out) == 1 and args.query and not args.queries_file else {"queries": out}, ensure_ascii=False, indent=2))
    return 0


def _align_snippet(hint: str, full_text: str) -> str:
    if not hint or not hint.strip():
        return full_text[:320]
    if hint in full_text:
        return hint
    nh = _norm_match(hint)
    if nh in _norm_match(full_text):
        sents = re.split(r"(?<=[.!?。！？])\s+", full_text)
        for s in sents:
            if nh in _norm_match(s):
                return s.strip()
        return full_text if len(full_text) <= 500 else hint
    return hint


def _hydrate_prov(raw: dict[str, Any], unit_map: dict[str, dict[str, Any]], paper_meta: dict[str, Any], fallback_sid: str = "") -> dict[str, Any]:
    p_in = raw.get("provenance") if isinstance(raw.get("provenance"), dict) else raw
    uid = str(raw.get("unit_id") or p_in.get("unit_id") or "").strip()
    hint = str(raw.get("quote_hint") or p_in.get("quote_hint") or p_in.get("evidence_snippet") or raw.get("evidence_snippet") or "").strip()
    if uid and uid in unit_map:
        u = unit_map[uid]
        snip = _align_snippet(hint, u["text"])
        prov: dict[str, Any] = {
            "unit_id": uid,
            "source_id": u["source_id"],
            "location_type": u["location_type"],
            "section": str(p_in.get("section") or u.get("section") or "Body"),
            "evidence_snippet": snip,
        }
        if u["location_type"] == "pdf_page":
            prov["page"] = u["page"]
        elif u["location_type"] == "paragraph_id":
            prov["paragraph_id"] = u["paragraph_id"]
        else:
            prov["line_range"] = u.get("line_range")
            prov["paragraph_id"] = u.get("paragraph_id")
        return prov

    sid = str(p_in.get("source_id") or p_in.get("paper_id") or fallback_sid or "S1")
    loc_type = str(p_in.get("location_type") or paper_meta.get(sid, {}).get("location_type") or ("paragraph_id" if p_in.get("paragraph_id") else "pdf_page"))
    prov = {"unit_id": uid or None, "source_id": sid, "location_type": loc_type, "section": str(p_in.get("section") or "Body"), "evidence_snippet": hint}
    if loc_type == "paragraph_id":
        prov["paragraph_id"] = p_in.get("paragraph_id")
    elif loc_type == "pdf_page":
        prov["page"] = p_in.get("page")
    else:
        prov["line_range"] = p_in.get("line_range")
        prov["paragraph_id"] = p_in.get("paragraph_id")
    return prov


def _acronym_sig(text: str) -> str | None:
    s = text.strip()
    if re.fullmatch(r"[A-Z][A-Z0-9\-]{1,10}", s):
        return s
    m = re.search(r"\(([A-Z][A-Z0-9\-]{1,10})\)", s)
    return m.group(1) if m else None


def cmd_merge(args: argparse.Namespace) -> int:
    idx_data = json.loads(args.index.read_text(encoding="utf-8")) if args.index and args.index.is_file() else {}
    unit_map = {u["unit_id"]: u for u in idx_data.get("units", []) if "unit_id" in u}
    paper_meta = idx_data.get("paper_meta", {})

    base_data = json.loads(args.base.read_text(encoding="utf-8")) if args.base.is_file() else {}
    incoming_list = [json.loads(p.read_text(encoding="utf-8")) for p in (args.incoming or []) if p.is_file()]
    decisions = json.loads(args.decisions.read_text(encoding="utf-8")) if args.decisions and args.decisions.is_file() else {}

    # Preserve existing N_NNN nodes from base
    nodes_by_id: dict[str, dict[str, Any]] = {}
    local_to_global: dict[tuple[str, str], str] = {}
    label_type_to_id: dict[tuple[str, str], str] = {}
    next_n_num = 1

    def _alloc_nid() -> str:
        nonlocal next_n_num
        while f"N_{next_n_num:03d}" in nodes_by_id:
            next_n_num += 1
        nid = f"N_{next_n_num:03d}"
        next_n_num += 1
        return nid

    # Parse explicit merge & non-merge directives from merge_decisions.json
    explicit_non_merge_pairs: set[frozenset[str]] = set()
    non_merge_records: list[dict[str, Any]] = list(base_data.get("non_merge_records", []))
    merge_records: list[dict[str, Any]] = list(base_data.get("merge_records", []))
    homonym_conflicts: list[dict[str, Any]] = list(base_data.get("homonym_conflicts", []))

    for nm in decisions.get("non_merge_records", []):
        if isinstance(nm, dict):
            non_merge_records.append(nm)
            items = [str(x).strip() for x in (nm.get("labels_or_ids") or nm.get("nodes") or []) if str(x).strip()]
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    explicit_non_merge_pairs.add(frozenset([items[i], items[j]]))
                    explicit_non_merge_pairs.add(frozenset([_norm_match(items[i]), _norm_match(items[j])]))

    explicit_merge_groups: list[dict[str, Any]] = []
    for mg in decisions.get("merge_records", []):
        if isinstance(mg, dict):
            explicit_merge_groups.append(mg)

    # First index existing base N_NNN nodes verbatim
    base_sid = str(base_data.get("source_id") or "")
    for n in base_data.get("nodes", []):
        raw_id = str(n.get("id", "")).strip()
        provs = n.get("provenance") if isinstance(n.get("provenance"), list) else [_hydrate_prov(n, unit_map, paper_meta, base_sid)]
        # Re-hydrate if draft-style provenance
        hyd_provs = [_hydrate_prov(pr, unit_map, paper_meta, base_sid) if ("unit_id" in pr or "quote_hint" in pr) else pr for pr in provs]
        if re.fullmatch(r"N_\d{3,}", raw_id):
            nid = raw_id
            mnum = int(raw_id.split("_")[1])
            next_n_num = max(next_n_num, mnum + 1)
            local_to_global[(base_sid or "__base__", raw_id)] = nid
            nodes_by_id[nid] = {
                "id": nid,
                "label": str(n.get("label", "")).strip(),
                "entity_type": str(n.get("entity_type", "concept")).strip(),
                "aliases": list(dict.fromkeys([str(a) for a in n.get("aliases", []) if str(a).strip()] or [str(n.get("label", "")).strip()])),
                "provenance": hyd_provs,
            }
            label_type_to_id[(_norm_match(nodes_by_id[nid]["label"]), nodes_by_id[nid]["entity_type"])] = nid

    all_drafts: list[tuple[str, dict[str, Any]]] = []
    if base_data and any(not re.fullmatch(r"N_\d{3,}", str(n.get("id", ""))) for n in base_data.get("nodes", [])):
        all_drafts.append((base_sid or "S1", base_data))
    for i, inc in enumerate(incoming_list, start=2):
        all_drafts.append((str(inc.get("source_id") or f"S{i}"), inc))

    # Build lookup for explicit merge decisions
    id_to_merge_spec: dict[str, dict[str, Any]] = {}
    for mg in explicit_merge_groups:
        for tok in mg.get("labels_or_ids", mg.get("nodes", [])):
            id_to_merge_spec[str(tok).strip()] = mg
            id_to_merge_spec[_norm_match(str(tok))] = mg

    merge_spec_to_nid: dict[int, str] = {}
    added_nodes = 0
    merged_nodes = 0
    uncertain_relations = list(base_data.get("uncertain_relations", []))

    for d_sid, draft in all_drafts:
        for n in draft.get("nodes", []):
            raw_id = str(n.get("id", "")).strip()
            if (d_sid, raw_id) in local_to_global:
                continue
            lbl = str(n.get("label", "")).strip()
            etype = str(n.get("entity_type", "concept")).strip()
            aliases = list(dict.fromkeys([str(a) for a in n.get("aliases", []) if str(a).strip()] + ([lbl] if lbl else [])))
            hyd_p = _hydrate_prov(n, unit_map, paper_meta, d_sid) if not isinstance(n.get("provenance"), list) else n["provenance"]
            prov_list = hyd_p if isinstance(hyd_p, list) else [hyd_p]

            # 1. Check explicit merge decision
            mg_spec = id_to_merge_spec.get(raw_id) or id_to_merge_spec.get(_norm_match(lbl))
            target_nid: str | None = None
            if mg_spec is not None:
                # Check if any existing kept_id already matches or if group already allocated
                kept = str(mg_spec.get("kept_id", "")).strip()
                if kept and kept in nodes_by_id:
                    target_nid = kept
                elif id(mg_spec) in merge_spec_to_nid:
                    target_nid = merge_spec_to_nid[id(mg_spec)]
                else:
                    for tok in mg_spec.get("labels_or_ids", mg_spec.get("nodes", [])):
                        if tok in nodes_by_id:
                            target_nid = tok
                            break
                        for cand_nid, cand_n in nodes_by_id.items():
                            if _norm_match(cand_n["label"]) == _norm_match(str(tok)):
                                target_nid = cand_nid
                                break
                        if target_nid:
                            break
            # 2. Check conservative exact (norm_label, entity_type) auto-match ONLY if not blocked by non_merge_records
            if target_nid is None and (_norm_match(lbl), etype) in label_type_to_id:
                cand_nid = label_type_to_id[(_norm_match(lbl), etype)]
                cand_node = nodes_by_id[cand_nid]
                cand_sids = {p.get("source_id") for p in cand_node.get("provenance", [])}
                is_blocked = (
                    frozenset([raw_id, cand_nid]) in explicit_non_merge_pairs
                    or frozenset([_norm_match(lbl), _norm_match(cand_node["label"])]) in explicit_non_merge_pairs
                    or etype in ("experimental_condition", "sample_instance")
                )
                if not is_blocked and (d_sid in cand_sids or not explicit_non_merge_pairs):
                    # Safe intra-paper or non-conflicting canonical concept merge
                    target_nid = cand_nid

            if target_nid is not None and target_nid in nodes_by_id:
                existing = nodes_by_id[target_nid]
                existing["aliases"] = list(dict.fromkeys(existing.get("aliases", []) + aliases))
                existing["provenance"].extend(prov_list)
                if mg_spec is not None:
                    merge_spec_to_nid[id(mg_spec)] = target_nid
                    if mg_spec.get("canonical_label"):
                        existing["label"] = str(mg_spec["canonical_label"]).strip()
                    if not any(r.get("kept_id") == target_nid and raw_id in r.get("merged_from", []) for r in merge_records):
                        merge_records.append({
                            "kept_id": target_nid,
                            "canonical_label": existing["label"],
                            "merged_from": [x for x in mg_spec.get("labels_or_ids", mg_spec.get("nodes", [])) if x != target_nid],
                            "rationale": mg_spec.get("rationale", "Explicitly aligned across sources."),
                            "evidence_units": mg_spec.get("evidence_units", [p.get("unit_id") for p in prov_list if p.get("unit_id")]),
                        })
                local_to_global[(d_sid, raw_id)] = target_nid
                if lbl:
                    local_to_global[(d_sid, _norm_match(lbl))] = target_nid
                merged_nodes += 1
            else:
                new_nid = _alloc_nid()
                final_lbl = str(mg_spec.get("canonical_label")).strip() if (mg_spec and mg_spec.get("canonical_label")) else lbl
                nodes_by_id[new_nid] = {
                    "id": new_nid,
                    "label": final_lbl,
                    "entity_type": str(mg_spec.get("entity_type") if (mg_spec and mg_spec.get("entity_type")) else etype),
                    "aliases": aliases,
                    "provenance": prov_list,
                }
                if mg_spec is not None:
                    merge_spec_to_nid[id(mg_spec)] = new_nid
                local_to_global[(d_sid, raw_id)] = new_nid
                if lbl:
                    local_to_global[(d_sid, _norm_match(lbl))] = new_nid
                if (_norm_match(final_lbl), etype) not in label_type_to_id:
                    label_type_to_id[(_norm_match(final_lbl), etype)] = new_nid
                added_nodes += 1

    # Merge edges
    edges_list: list[dict[str, Any]] = []
    next_e_num = 1
    seen_edge_keys: set[tuple[str, str, str, str, str]] = set()
    # Keep existing base edges if base was already N_NNN/E_NNN KG
    for e in base_data.get("edges", []):
        if re.fullmatch(r"E_\d{3,}", str(e.get("id", ""))):
            hyd_ep = _hydrate_prov(e, unit_map, paper_meta, base_sid) if ("unit_id" in e or not e.get("provenance")) else e["provenance"]
            e_copy = dict(e)
            e_copy["provenance"] = hyd_ep
            edges_list.append(e_copy)
            mnum = int(e["id"].split("_")[1])
            next_e_num = max(next_e_num, mnum + 1)
            seen_edge_keys.add((e_copy["source"], e_copy["relation"], e_copy["target"], _norm_match(str(e_copy.get("conditions", ""))), str(hyd_ep.get("source_id", ""))))

    def _resolve_node_ref(ref: str, d_sid: str) -> str:
        if (d_sid, ref) in local_to_global:
            return local_to_global[(d_sid, ref)]
        nref = _norm_match(ref)
        if (d_sid, nref) in local_to_global:
            return local_to_global[(d_sid, nref)]
        if ref in nodes_by_id:
            return ref
        for nid, node in nodes_by_id.items():
            if _norm_match(node["label"]) == nref or any(_norm_match(a) == nref for a in node.get("aliases", [])):
                return nid
        return ref

    added_edges = 0
    for d_sid, draft in all_drafts:
        for e in draft.get("edges", []):
            if re.fullmatch(r"E_\d{3,}", str(e.get("id", ""))) and base_data is draft:
                continue
            src_id = _resolve_node_ref(str(e.get("source", "")).strip(), d_sid)
            tgt_id = _resolve_node_ref(str(e.get("target", "")).strip(), d_sid)
            rel = str(e.get("relation", "")).strip()
            cond = str(e.get("conditions", "") or "none_explicit").strip()
            hyd_ep = _hydrate_prov(e, unit_map, paper_meta, d_sid)
            ekey = (src_id, rel, tgt_id, _norm_match(cond), str(hyd_ep.get("source_id", d_sid)))
            if ekey in seen_edge_keys:
                continue
            seen_edge_keys.add(ekey)
            eid = f"E_{next_e_num:03d}"
            next_e_num += 1
            edges_list.append({
                "id": eid,
                "source": src_id,
                "target": tgt_id,
                "relation": rel,
                "conditions": cond,
                "attribution": str(e.get("attribution") or "author_claim"),
                "evidence_level": str(e.get("evidence_level") or "E1_direct_explicit"),
                "provenance": hyd_ep,
            })
            added_edges += 1
        for u in draft.get("uncertain_relations", []):
            if u not in uncertain_relations:
                u_copy = dict(u)
                u_copy["source"] = _resolve_node_ref(str(u.get("source", "")), d_sid)
                u_copy["target"] = _resolve_node_ref(str(u.get("target", "")), d_sid)
                uncertain_relations.append(u_copy)
        for hc in draft.get("homonym_conflicts", []):
            if hc not in homonym_conflicts:
                homonym_conflicts.append(hc)

    # Radar Scan (for both --audit and merge_log.conflicts)
    nodes_list = list(nodes_by_id.values())
    homonym_cands: list[dict[str, Any]] = []
    non_merge_cands: list[dict[str, Any]] = []
    acr_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    tok_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for n in nodes_list:
        sids = sorted({p.get("source_id", "") for p in n.get("provenance", []) if p.get("source_id")})
        acr = _acronym_sig(n["label"])
        for a in n.get("aliases", []):
            acr = acr or _acronym_sig(a)
        if acr:
            acr_groups[acr].append({"id": n["id"], "label": n["label"], "type": n["entity_type"], "sources": sids})
        core = re.sub(r"\s*\[[^\]]+\]$", "", _norm_match(n["label"]))
        if core:
            tok_groups[core].append({"id": n["id"], "label": n["label"], "type": n["entity_type"], "sources": sids})

    for acr, grp in acr_groups.items():
        distinct_lbls = {re.sub(r"\s*\[[^\]]+\]$", "", _norm_match(x["label"])) for x in grp}
        if len(distinct_lbls) > 1 or len({x["type"] for x in grp}) > 1:
            homonym_cands.append({"acronym": acr, "nodes": grp, "recommendation": "Keep separate and record in homonym_conflicts / non_merge_records."})

    for core, grp in tok_groups.items():
        all_sids = {s for x in grp for s in x["sources"]}
        if len(all_sids) >= 2 and len(grp) >= 2:
            non_merge_cands.append({"shared_term": core, "nodes": grp, "recommendation": "Verify whether distinct physical samples/conditions prevent merging; document in non_merge_records or merge_records."})

    # Edge conflict scan (opposing relation or reciprocal outperforms)
    conflict_cands: list[dict[str, Any]] = []
    edge_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for e in edges_list:
        edge_by_pair[(e["source"], e["target"])].append(e)
    seen_conf_pairs: set[frozenset[str]] = set()
    for e1 in edges_list:
        for e2 in edge_by_pair.get((e1["source"], e1["target"]), []):
            if e1["id"] >= e2["id"]:
                continue
            if (e1["relation"], e2["relation"]) in OPPOSITE_REL_PAIRS:
                conflict_cands.append({"edge_ids": [e1["id"], e2["id"]], "type": "opposing_relation", "pair": [nodes_by_id.get(e1["source"], {}).get("label"), nodes_by_id.get(e1["target"], {}).get("label")], "conditions": [e1["conditions"], e2["conditions"]]})
        if e1["relation"] == "outperforms":
            for e2 in edge_by_pair.get((e1["target"], e1["source"]), []):
                if e2["relation"] == "outperforms":
                    fp = frozenset([e1["id"], e2["id"]])
                    if fp not in seen_conf_pairs:
                        seen_conf_pairs.add(fp)
                        conflict_cands.append({"edge_ids": sorted([e1["id"], e2["id"]]), "type": "reciprocal_outperforms", "pair": [nodes_by_id.get(e1["source"], {}).get("label"), nodes_by_id.get(e1["target"], {}).get("label")], "conditions": [e1["conditions"], e2["conditions"]]})

    alias_map = [{"node_id": n["id"], "canonical": n["label"], "entity_type": n["entity_type"], "aliases": n.get("aliases", [])} for n in nodes_list]
    kg_out = {
        "schema_version": "2.0",
        "sources": idx_data.get("sources", []),
        "nodes": nodes_list,
        "edges": edges_list,
        "alias_map": alias_map,
        "merge_records": merge_records,
        "non_merge_records": non_merge_records,
        "homonym_conflicts": homonym_conflicts,
        "uncertain_relations": uncertain_relations,
        "queries": base_data.get("queries", []),
        "merge_log": {
            "added_nodes": added_nodes,
            "merged_nodes": merged_nodes,
            "non_merged_nodes": len(non_merge_records),
            "added_edges": added_edges,
            "conflicts": conflict_cands,
            "homonym_conflicts": homonym_conflicts,
        },
    }

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(kg_out, ensure_ascii=False, indent=2), encoding="utf-8")

    audit_obj = {
        "nodes": len(nodes_list),
        "edges": len(edges_list),
        "homonym_candidates": homonym_cands,
        "non_merge_candidates": non_merge_cands,
        "conflict_candidates": conflict_cands,
        "merge_log": kg_out["merge_log"],
        "out_kg": str(args.out) if args.out else None,
    }
    if args.audit:
        audit_dir = args.index.parent if args.index else (args.out.parent if args.out else Path("."))
        (audit_dir / "merge_audit.json").write_text(json.dumps(audit_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(audit_obj, ensure_ascii=False, indent=2))
    return 0


def _resolve_kg_node(query_ref: str, nodes: list[dict[str, Any]]) -> list[str]:
    q = str(query_ref or "").strip()
    if not q:
        return []
    nids = {n["id"] for n in nodes}
    if q in nids:
        return [q]
    nq = _norm_match(q)
    exact = [n["id"] for n in nodes if _norm_match(n["label"]) == nq or any(_norm_match(a) == nq for a in n.get("aliases", []))]
    if exact:
        return exact
    return [n["id"] for n in nodes if nq in _norm_match(n["label"]) or any(nq in _norm_match(a) for a in n.get("aliases", []))]


def _execute_single_query(qspec: dict[str, Any], kg: dict[str, Any], idx: int) -> dict[str, Any]:
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])
    nmap = {n["id"]: n for n in nodes}
    emap = {e["id"]: e for e in edges}
    op = str(qspec.get("op") or "neighbors").strip().lower()
    qid = str(qspec.get("query_id") or f"Q{idx}").strip()
    question = str(qspec.get("question") or f"Graph query ({op})").strip()

    matched_nids: list[str] = []
    matched_eids: list[str] = []
    paths_out: list[list[str]] = []
    extra_notes: list[Any] = []

    if op == "neighbors":
        seed = str(qspec.get("node") or qspec.get("seed") or "")
        hops = max(1, int(qspec.get("hops", 1) or 1))
        rel_f = qspec.get("relation")
        rel_set = {rel_f} if isinstance(rel_f, str) and rel_f else (set(rel_f) if isinstance(rel_f, list) else set())
        sid_f = str(qspec.get("source_id") or "").strip()
        frontier = set(_resolve_kg_node(seed, nodes))
        visited = set(frontier)
        for _ in range(hops):
            nxt_f: set[str] = set()
            for e in edges:
                if rel_set and e.get("relation") not in rel_set:
                    continue
                if sid_f and e.get("provenance", {}).get("source_id") != sid_f:
                    continue
                if e["source"] in frontier:
                    matched_eids.append(e["id"])
                    nxt_f.add(e["target"])
                elif e["target"] in frontier:
                    matched_eids.append(e["id"])
                    nxt_f.add(e["source"])
            visited |= nxt_f
            frontier = nxt_f
        matched_nids = sorted(visited)
        matched_eids = list(dict.fromkeys(matched_eids))

    elif op == "shortest-path":
        src_cands = set(_resolve_kg_node(str(qspec.get("source") or qspec.get("from") or ""), nodes))
        tgt_cands = set(_resolve_kg_node(str(qspec.get("target") or qspec.get("to") or ""), nodes))
        adj: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for e in edges:
            adj[e["source"]].append((e["target"], e["id"]))
            if not qspec.get("directed"):
                adj[e["target"]].append((e["source"], e["id"]))
        found_path: list[tuple[str, str | None]] | None = None
        for s in src_cands:
            dq: deque[tuple[str, list[tuple[str, str | None]]]] = deque([(s, [(s, None)])])
            seen = {s}
            while dq:
                cur, path = dq.popleft()
                if cur in tgt_cands:
                    found_path = path
                    break
                for nxt, eid in adj.get(cur, []):
                    if nxt not in seen:
                        seen.add(nxt)
                        dq.append((nxt, path + [(nxt, eid)]))
            if found_path:
                break
        if found_path:
            matched_nids = [step[0] for step in found_path]
            matched_eids = [step[1] for step in found_path if step[1] is not None]
            paths_out.append([nmap[nid]["label"] for nid in matched_nids if nid in nmap])

    elif op == "filter-edges":
        rel_f = qspec.get("relation")
        rel_set = {rel_f} if isinstance(rel_f, str) and rel_f else (set(rel_f) if isinstance(rel_f, list) else set())
        sid_f = str(qspec.get("source_id") or "").strip()
        attr_f = str(qspec.get("attribution") or "").strip()
        cond_sub = _norm_match(str(qspec.get("condition_contains") or ""))
        for e in edges:
            if rel_set and e.get("relation") not in rel_set:
                continue
            if sid_f and e.get("provenance", {}).get("source_id") != sid_f:
                continue
            if attr_f and e.get("attribution") != attr_f:
                continue
            if cond_sub and cond_sub not in _norm_match(str(e.get("conditions", ""))):
                continue
            matched_eids.append(e["id"])
            matched_nids.extend([e["source"], e["target"]])
        matched_nids = list(dict.fromkeys(matched_nids))

    elif op == "cross-paper-bridge":
        shared_nids = {n["id"] for n in nodes if len({p.get("source_id", "") for p in n.get("provenance", []) if p.get("source_id")}) >= 2}
        nm_pairs = []
        for nm in kg.get("non_merge_records", []):
            toks = nm.get("labels_or_ids") or nm.get("nodes") or []
            for t in toks:
                shared_nids.update(_resolve_kg_node(str(t), nodes))
            nm_pairs.append(nm)
        for e in edges:
            if e["source"] in shared_nids or e["target"] in shared_nids:
                matched_eids.append(e["id"])
                matched_nids.extend([e["source"], e["target"]])
        matched_nids = list(dict.fromkeys(list(shared_nids) + matched_nids))
        extra_notes.extend(nm_pairs)

    elif op == "conflicts":
        for c in kg.get("merge_log", {}).get("conflicts", []):
            for eid in c.get("edge_ids", []):
                if eid in emap:
                    matched_eids.append(eid)
                    matched_nids.extend([emap[eid]["source"], emap[eid]["target"]])
        matched_eids = list(dict.fromkeys(matched_eids))
        matched_nids = list(dict.fromkeys(matched_nids))
        extra_notes.extend(kg.get("homonym_conflicts", []))
        extra_notes.extend(kg.get("uncertain_relations", []))

    matched_edges_objs = []
    ev_list = []
    for eid in matched_eids:
        e = emap.get(eid)
        if not e:
            continue
        matched_edges_objs.append({
            "id": eid,
            "source": e["source"],
            "source_label": nmap.get(e["source"], {}).get("label", e["source"]),
            "relation": e["relation"],
            "target": e["target"],
            "target_label": nmap.get(e["target"], {}).get("label", e["target"]),
            "conditions": e.get("conditions", ""),
        })
        ev_list.append(e.get("provenance", {}))

    status = "answered" if (matched_nids or matched_edges_objs or extra_notes) else "no_matching_relations_reported"
    return {
        "query_id": qid,
        "question": question,
        "op": op,
        "params": {k: v for k, v in qspec.items() if k not in ("query_id", "question", "op")},
        "status": status,
        "matched_node_ids": matched_nids,
        "matched_node_labels": [nmap[nid]["label"] for nid in matched_nids if nid in nmap],
        "matched_edges": matched_edges_objs,
        "paths": paths_out,
        "supporting_evidence": ev_list,
        "unanswered_or_uncertain": extra_notes if extra_notes else [],
    }


def cmd_query(args: argparse.Namespace) -> int:
    if not args.kg.is_file():
        print(json.dumps({"ok": False, "error": f"Missing KG: {args.kg}"}))
        return 1
    kg = json.loads(args.kg.read_text(encoding="utf-8"))
    specs: list[dict[str, Any]] = []

    if args.spec and args.spec.is_file():
        raw = json.loads(args.spec.read_text(encoding="utf-8"))
        specs = raw if isinstance(raw, list) else raw.get("queries", [])
    elif args.preset:
        nodes = kg.get("nodes", [])
        edges_kg = kg.get("edges", [])
        deg = Counter()
        rel_cnt = Counter()
        for e in edges_kg:
            deg[e["source"]] += 1
            deg[e["target"]] += 1
            rel_cnt[e.get("relation", "")] += 1
        top_node = deg.most_common(1)[0][0] if deg else (nodes[0]["id"] if nodes else "")
        top_rel = rel_cnt.most_common(1)[0][0] if rel_cnt else ""
        is_multi = len(kg.get("sources", [])) >= 2 or bool(kg.get("non_merge_records"))
        if args.preset in ("all", "cross-paper"):
            if top_node:
                specs.append({"query_id": "Q1", "question": "Core entity neighborhood & conditions", "op": "neighbors", "node": top_node, "hops": 2})
            if is_multi or args.preset == "cross-paper":
                specs.append({"query_id": "Q2", "question": "Cross-paper shared bridge & non-merge comparison", "op": "cross-paper-bridge"})
            else:
                specs.append({"query_id": "Q2", "question": f"Primary typed relation subgraph ({top_rel or 'all'})", "op": "filter-edges", "relation": top_rel or None})
        if args.preset in ("all", "conflicts"):
            specs.append({"query_id": "Q3", "question": "Conflicting edges, homonyms & uncertain relations", "op": "conflicts"})
    elif args.op:
        specs.append({
            "query_id": args.query_id or "Q1",
            "question": args.question or f"Ad-hoc {args.op} query",
            "op": args.op,
            "node": args.node,
            "source": args.source_node,
            "target": args.target_node,
            "hops": args.hops,
            "relation": args.relation,
            "source_id": args.source_id,
            "condition_contains": args.condition,
        })

    if not specs:
        print(json.dumps({"ok": False, "error": "Provide --spec, --preset, or --op"}))
        return 1

    executed = [_execute_single_query(sp, kg, i) for i, sp in enumerate(specs, start=1)]
    if args.update_kg:
        kg["queries"] = executed
        args.kg.write_text(json.dumps(kg, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"queries": executed}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "queries_executed": len(executed), "queries": executed}, ensure_ascii=False, indent=2))
    return 0


def _write_graphml(kg: dict[str, Any], out_path: Path) -> None:
    root = ET.Element("graphml", {"xmlns": "http://graphml.graphdrawing.org/xmlns"})
    for kid, kfor, kname, ktype in [
        ("d0", "node", "label", "string"),
        ("d1", "node", "entity_type", "string"),
        ("d2", "node", "sources", "string"),
        ("d3", "edge", "relation", "string"),
        ("d4", "edge", "conditions", "string"),
        ("d5", "edge", "attribution", "string"),
        ("d6", "edge", "source_id", "string"),
    ]:
        ET.SubElement(root, "key", {"id": kid, "for": kfor, "attr.name": kname, "attr.type": ktype})
    graph = ET.SubElement(root, "graph", {"id": "LiteratureKG", "edgedefault": "directed"})
    for n in kg.get("nodes", []):
        nel = ET.SubElement(graph, "node", {"id": str(n["id"])})
        ET.SubElement(nel, "data", {"key": "d0"}).text = str(n.get("label", ""))
        ET.SubElement(nel, "data", {"key": "d1"}).text = str(n.get("entity_type", ""))
        srcs = ",".join(sorted({str(p.get("source_id", "")) for p in n.get("provenance", []) if p.get("source_id")}))
        ET.SubElement(nel, "data", {"key": "d2"}).text = srcs
    for e in kg.get("edges", []):
        eel = ET.SubElement(graph, "edge", {"id": str(e["id"]), "source": str(e["source"]), "target": str(e["target"])})
        ET.SubElement(eel, "data", {"key": "d3"}).text = str(e.get("relation", ""))
        ET.SubElement(eel, "data", {"key": "d4"}).text = str(e.get("conditions", ""))
        ET.SubElement(eel, "data", {"key": "d5"}).text = str(e.get("attribution", ""))
        ET.SubElement(eel, "data", {"key": "d6"}).text = str(e.get("provenance", {}).get("source_id", ""))
    ET.ElementTree(root).write(str(out_path), encoding="utf-8", xml_declaration=True)


def cmd_export(args: argparse.Namespace) -> int:
    if not args.kg.is_file():
        print(json.dumps({"ok": False, "error": f"Missing KG: {args.kg}"}))
        return 1
    kg = json.loads(args.kg.read_text(encoding="utf-8"))
    case_data = json.loads(args.case_json.read_text(encoding="utf-8")) if args.case_json and args.case_json.is_file() else {}
    draft_answers = json.loads(args.draft_answers.read_text(encoding="utf-8")) if args.draft_answers and args.draft_answers.is_file() else {}

    out_dir = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    kg_out_path = out_dir / "knowledge_graph.json"
    graphml_path = out_dir / "knowledge_graph.graphml"
    summary_path = out_dir / "kg_summary.md"

    kg_out_path.write_text(json.dumps(kg, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_graphml(kg, graphml_path)

    nmap = {n["id"]: n["label"] for n in kg.get("nodes", [])}
    lines = [
        "# Literature Knowledge Graph Summary",
        "",
        f"- **Nodes:** {len(kg.get('nodes', []))} | **Edges:** {len(kg.get('edges', []))} | **Queries:** {len(kg.get('queries', []))}",
        f"- **Merge Records:** {len(kg.get('merge_records', []))} | **Non-Merge Guardrail Records:** {len(kg.get('non_merge_records', []))} | **Conflicts:** {len(kg.get('merge_log', {}).get('conflicts', []))}",
        "",
        "## Executed Queries",
    ]
    for q in kg.get("queries", []):
        lines.append(f"- **{q.get('query_id')}** (`{q.get('status')}`): {q.get('question')} -> nodes={len(q.get('matched_node_ids', []))}, edges={len(q.get('matched_edges', []))}")
    if kg.get("non_merge_records"):
        lines += ["", "## Non-Merge Guardrail Log"]
        for nm in kg["non_merge_records"]:
            lines.append(f"- `{nm.get('labels_or_ids', nm.get('nodes'))}` ({nm.get('reason', 'distinct')}): {nm.get('rationale', '')}")
    if kg.get("edges"):
        lines += ["", "## Grounded Edges"]
        for e in kg["edges"][:40]:
            p = e.get("provenance", {})
            loc = f"para:{p.get('paragraph_id')}" if p.get("location_type") == "paragraph_id" else f"p.{p.get('page')}"
            lines.append(f"- `{e['id']}`: **{nmap.get(e['source'], e['source'])}** —[{e['relation']} | {e.get('conditions', '')}]→ **{nmap.get(e['target'], e['target'])}** (`{p.get('source_id')}` {loc})")
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    existing_res_path = out_dir / "result.json"
    res = json.loads(existing_res_path.read_text(encoding="utf-8")) if existing_res_path.is_file() else _scaffold_contract(case_data)
    for k, v in _scaffold_contract(case_data).items():
        res.setdefault(k, v)
    res["case_id"] = case_data.get("case_id") or res.get("case_id") or ""
    res["status"] = args.status or ("completed" if (kg.get("nodes") and kg.get("queries")) else "partial")
    for k in ("sources", "nodes", "edges", "alias_map", "merge_records", "non_merge_records", "homonym_conflicts", "uncertain_relations", "queries", "merge_log"):
        if k in kg and kg[k] is not None:
            res[k] = kg[k]
    if isinstance(draft_answers.get("output_contract_answers"), dict):
        for k, v in draft_answers["output_contract_answers"].items():
            res[k] = v
    else:
        for k, v in draft_answers.items():
            res[k] = v
    res["kg_path"] = "knowledge_graph.json"
    res["graphml_path"] = "knowledge_graph.graphml"
    res["summary_path"] = "kg_summary.md"
    res.setdefault("uncertainty", [])
    res.setdefault("change_records", []).append({
        "step": "export",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": f"Exported KG ({len(kg.get('nodes', []))} nodes, {len(kg.get('edges', []))} edges, {len(kg.get('queries', []))} queries), GraphML, and result.json (status={res['status']}).",
    })
    existing_res_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"ok": True, "status": res["status"], "nodes": len(res.get("nodes", [])), "edges": len(res.get("edges", [])), "queries": len(res.get("queries", [])), "graphml": str(graphml_path)}, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Knowledge Graph CLI: ingest, locate, merge, query, export.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ing = sub.add_parser("ingest", help="Ingest manifest/JATS/XML/PDF into unit-indexed corpus + XML formula notes.")
    p_ing.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    p_ing.add_argument("--input", type=Path, default=None)
    p_ing.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_ing.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_ing.set_defaults(func=cmd_ingest)

    p_loc = sub.add_parser("locate", help="Deterministically locate units matching query/queries.")
    p_loc.add_argument("--index", type=Path, default=Path("/app/work/corpus_index.json"))
    p_loc.add_argument("--query", type=str, default=None)
    p_loc.add_argument("--queries-file", type=Path, default=None)
    p_loc.add_argument("--source", type=str, default=None)
    p_loc.add_argument("--top", type=int, default=5)
    p_loc.add_argument("--include-refs", action="store_true")
    p_loc.set_defaults(func=cmd_locate)

    p_mrg = sub.add_parser("merge", help="Hydrate & merge per-paper KG drafts or increment existing KG (+ --audit radar).")
    p_mrg.add_argument("--base", type=Path, required=True, help="First draft (kg_S1.json) or existing knowledge_graph.json.")
    p_mrg.add_argument("--incoming", type=Path, nargs="*", default=[], help="Additional draft JSON(s).")
    p_mrg.add_argument("--decisions", type=Path, default=None, help="merge_decisions.json with merge/non-merge rationales.")
    p_mrg.add_argument("--index", type=Path, default=Path("/app/work/corpus_index.json"))
    p_mrg.add_argument("--out", type=Path, default=None)
    p_mrg.add_argument("--audit", action="store_true", help="Emit cross-paper homonym/non-merge/conflict radar.")
    p_mrg.set_defaults(func=cmd_merge)

    p_qry = sub.add_parser("query", help="Run real graph-algorithm queries (neighbors, shortest-path, filter-edges, cross-paper-bridge, conflicts).")
    p_qry.add_argument("--kg", type=Path, default=Path("/app/output/knowledge_graph.json"))
    p_qry.add_argument("--spec", type=Path, default=None)
    p_qry.add_argument("--preset", type=str, default=None, choices=["all", "cross-paper", "conflicts"])
    p_qry.add_argument("--op", type=str, default=None, choices=["neighbors", "shortest-path", "filter-edges", "cross-paper-bridge", "conflicts"])
    p_qry.add_argument("--query-id", type=str, default=None)
    p_qry.add_argument("--question", type=str, default=None)
    p_qry.add_argument("--node", type=str, default=None)
    p_qry.add_argument("--source-node", type=str, default=None)
    p_qry.add_argument("--target-node", type=str, default=None)
    p_qry.add_argument("--hops", type=int, default=1)
    p_qry.add_argument("--relation", type=str, default=None)
    p_qry.add_argument("--source-id", type=str, default=None)
    p_qry.add_argument("--condition", type=str, default=None)
    p_qry.add_argument("--out", type=Path, default=None)
    p_qry.add_argument("--update-kg", action="store_true")
    p_qry.set_defaults(func=cmd_query)

    p_exp = sub.add_parser("export", help="Export knowledge_graph.json, GraphML, summary Markdown, and result.json.")
    p_exp.add_argument("--kg", type=Path, default=Path("/app/output/knowledge_graph.json"))
    p_exp.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    p_exp.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_exp.add_argument("--draft-answers", type=Path, default=None)
    p_exp.add_argument("--status", type=str, default=None, choices=["partial", "completed"])
    p_exp.set_defaults(func=cmd_export)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
