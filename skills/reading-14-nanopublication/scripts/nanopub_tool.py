#!/usr/bin/env python3
"""Nanopublication substrate & compiler CLI: adaptive ingest, deterministic locate, and hydrated export."""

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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.I)
YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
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
    "english", "french", "german", "chinese", "generator", "target", "task",
    "step", "shift", "sequence", "attention", "dot", "scale", "state", "layer",
    "rank", "data", "model", "large", "small", "inference", "feedback", "fold",
    "cap", "bare", "exact", "closed", "ground", "context", "rule", "type",
    "single", "double", "triple", "pair", "post",
}
COMPOUND_RIGHT_PREFIXES = (
    "to-", "of-", "in-", "on-", "based", "free", "like", "level", "time",
    "scale", "rate", "width", "length", "fold", "specific", "driven", "guided",
    "conditioned", "trained", "training", "tuned", "tuning", "consistent",
    "consistency", "agnostic", "layer", "dimensional", "order", "state",
    "stage", "step", "way", "body", "particle", "spin", "band", "film",
    "cap", "benchmark", "sequence", "reduce", "rank", "shot", "back", "term",
    "wise", "class",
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
    "manifest_path", "papers", "documents", "files", "materials", "sources", "inputs",
    "pdf_paths", "paths", "output_contract", "case_id",
}

OCR_MAX_PAGES = 6
OCR_PAGE_TIMEOUT_S = 15
OCR_TOTAL_BUDGET_S = 60.0
OCR_DPI = 200
HARD_UNREADABLE_ISSUES = {
    "missing_source",
    "encrypted_pdf",
    "garbled_or_mojibake_text",
    "low_text_or_scanned_page",
    "unreadable_needs_ocr_budget_capped",
    "ocr_timeout_or_error",
    "empty_json_material",
    "missing_backend",
}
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


def _fix_inline_broken_hyphens(text: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        left, right = m.group(1), m.group(2)
        if left.lower() in COMPOUND_LEFT or "-" in right or right.lower().startswith(COMPOUND_RIGHT_PREFIXES):
            return f"{left}-{right}"
        return f"{left}{right}"

    return re.sub(r"\b([A-Za-z]{2,})-\s+([A-Za-z]{2,})\b", _repl, text)


def _load_relation_vocabulary() -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    vp = Path(__file__).resolve().parent.parent / "references" / "relation_vocabulary.json"
    if vp.is_file():
        try:
            data = json.loads(vp.read_text(encoding="utf-8"))
            onto = data.get("canonical_ontology", {})
            v2c = data.get("verb_to_canonical", {})
            return (onto if isinstance(onto, dict) else {}), (v2c if isinstance(v2c, dict) else {})
        except Exception:
            pass
    return {}, {}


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

    merged_parts: list[str] = []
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
            marker = "^" if kind == "sup" else "_"
            merged_parts.append(f"{marker}{{{''.join(buf)}}}")
            idx = j
        else:
            merged_parts.append(val)
            idx += 1
    return "".join(merged_parts).rstrip()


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
        or (
            len(_plain_text(b["text"]).strip()) <= 40
            and abs(((b["bbox"][0] + b["bbox"][2]) / 2.0) - pw / 2.0) < pw * 0.10
            and (b["bbox"][2] - b["bbox"][0]) < pw * 0.35
        )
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
    """Classify page into philref-inspired grades: A(clean), B(degraded), C(image/scanned), X(blank)."""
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
    return grade, {
        "grade": grade,
        "chars": chars,
        "alnum_ratio": round(alnum_ratio, 3),
        "bad_char_rate": round(bad_rate, 4),
        "img_cov": round(img_cov, 3),
        "cjk_spaced": round(cjk_spaced, 3),
    }


def _discover_sources(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> tuple[list[dict[str, Any]], dict[str, Path]]:
    """Discover unique paper inputs (PDF, JATS XML/JSON, MD/TXT) without double-counting."""
    entries: list[dict[str, Any]] = []
    aux_xmls: dict[str, Path] = {}
    seen_paths: set[Path] = set()
    seen_ids: set[str] = set()

    def _add(p: Path, meta: dict[str, Any] | None = None) -> None:
        if not p.is_file():
            return
        rp = p.resolve()
        if rp in seen_paths:
            return
        m = meta or {}
        if p.name == "secondary-publisher.xml":
            aux_xmls[str(m.get("source_id") or "secondary")] = p
            return
        sid = str(m.get("source_id") or m.get("id") or f"S{len(entries) + 1}").strip()
        doi = str(m.get("doi") or "").strip().lower()
        dedup_tag = f"doi:{doi}" if doi else f"path:{rp}"
        if dedup_tag in seen_ids:
            return
        seen_paths.add(rp)
        seen_ids.add(dedup_tag)
        entries.append({
            "path": p,
            "source_id": sid,
            "doi": m.get("doi", ""),
            "title": m.get("title", ""),
            "authors": m.get("authors", ""),
            "year": str(m.get("year", "") or ""),
            "version": str(m.get("version", "") or ""),
        })

    if explicit and explicit.is_file():
        _add(explicit, {"source_id": "S1"})

    manifest_cands: list[Path] = []
    if isinstance(case_data.get("manifest_path"), str) and case_data["manifest_path"].strip():
        manifest_cands.append(_resolve_path(case_data["manifest_path"].strip(), base_dir))
    if base_dir.is_dir():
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
                    for dk in ("file", "path", "material_path", "json_path", "pdf_path", "text_path", "xml_path"):
                        dv = it.get(dk)
                        if isinstance(dv, str) and dv.strip():
                            _add(_resolve_path(dv.strip(), mp.parent), {**it, "source_id": it.get("source_id") or it.get("id") or f"S{idx}"})
                            break
            except Exception:
                pass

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

    if not entries and base_dir.is_dir():
        prim = base_dir / "primary-material.json"
        sec = base_dir / "secondary-material.json"
        if prim.is_file() or sec.is_file():
            if prim.is_file():
                _add(prim, {"source_id": "primary-material"})
            if sec.is_file():
                _add(sec, {"source_id": "secondary-material"})
            if (base_dir / "secondary-publisher.xml").is_file():
                aux_xmls["secondary-material"] = base_dir / "secondary-publisher.xml"
        else:
            skip = {
                "task.md", "case.json", "result.json", "nanopubs.jsonld", "nanopubs.trig",
                "source_pages.json", "corpus_index.json", "draft_nanopubs.json", "corpus-manifest.json",
            }
            for ext in ("*.pdf", "*.json", "*.xml", "*.md", "*.txt"):
                for p in sorted(base_dir.rglob(ext)):
                    if p.name not in skip:
                        _add(p)

    # Disambiguate duplicate source_ids if any
    seen_sids: set[str] = set()
    for idx, e in enumerate(entries, start=1):
        sid = e["source_id"]
        if sid in seen_sids:
            sid = f"S{idx}_{sid}"
            e["source_id"] = sid
        seen_sids.add(sid)
    return entries, aux_xmls


def _load_json_material(src: Path, meta: dict[str, Any]) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    data = json.loads(src.read_text(encoding="utf-8", errors="replace"))
    units: list[dict[str, Any]] = []

    def _push(pid: str | None, sec: str, text: str, idx: int) -> None:
        cleaned = _safe_dehyphenate(_normalize_ligatures(text)).strip()
        if cleaned:
            units.append({
                "page": None,
                "paragraph_id": pid or f"para_{idx}",
                "section": sec or "Body",
                "text": cleaned,
                "garbled": False,
                "grade": "A",
            })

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
                    _push(
                        str(it.get("paragraph_id") or it.get("id") or f"para_{idx}"),
                        str(it.get("section") or it.get("sec") or "Body"),
                        str(it.get("text") or it.get("content") or ""),
                        idx,
                    )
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
                _push(
                    str(it.get("paragraph_id") or it.get("id") or f"para_{idx}"),
                    str(it.get("section") or "Body"),
                    str(it.get("text") or it.get("content") or ""),
                    idx,
                )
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
            t_el = None
            for ch in elem:
                if ch.tag.split("}")[-1].lower() == "title":
                    t_el = ch
                    break
            if t_el is not None:
                st = "".join(t_el.itertext()).strip()
                if st:
                    cur_sec = st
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
            uncertainty.append({"page": None, "issue": "low_text_or_scanned_page", "detail": "Source text has <20 characters."})
        elif garbled:
            uncertainty.append({"page": None, "issue": "garbled_or_mojibake_text", "detail": "Source text appears corrupted or mojibake."})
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

    # PDF path with philref A/B/C/X triage + pdftotext/OCR bounded fallback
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
                        if (
                            len(tp) >= 4
                            and not re.match(r"^(?:doi:|http|arxiv:|©|vol\.|no\.|第\s*\d+\s*卷|【)", tp, re.I)
                            and not PERMISSION_BOILERPLATE_RE.match(tp)
                            and not MASTHEAD_RE.match(tp)
                        ):
                            msz = max((float(sp.get("size", 0.0)) for sp in ln.get("spans", [])), default=0.0)
                            cands.append((round(msz, 1), bb[1], t))
                meta_hints["page1_title_cands"] = cands

            cleaned = _safe_dehyphenate(_normalize_ligatures(raw)).strip()
            if i == 0:
                meta_hints["page1_raw_lines"] = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]

            grade, tinfo = _triage_pdf_page(cleaned, p)
            # For B (degraded) pages, test pdftotext to separate extractor glitch from corrupted layer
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

            # For C (image_only) pages, run bounded tesseract OCR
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
            uncertainty.append({
                "page": ocr_capped_pages[0],
                "issue": "unreadable_needs_ocr_budget_capped",
                "detail": f"OCR budget cap ({OCR_MAX_PAGES} pages / {int(OCR_TOTAL_BUDGET_S)}s) reached; skipped C-pages {ocr_capped_pages}.",
            })

        grade_counts = {g: sum(1 for pg in page_grades if pg["grade"] == g) for g in ("A", "B", "C", "X")}
        meta_hints["triage_summary"] = {"counts": grade_counts, "total_pages": len(raw_pages)}

        rep_norms = _detect_running_headers_footers([t.splitlines() for t in raw_pages])
        pages: list[dict[str, Any]] = []
        for i, t in enumerate(raw_pages):
            g_info = page_grades[i]
            stripped = _strip_page_noise(t, rep_norms, i + 1).strip()
            pages.append({
                "page": i + 1,
                "text": stripped,
                "source": src.name,
                "grade": g_info["grade"],
                "garbled": g_info["grade"] == "B" and _looks_garbled_page(stripped),
                "ocr_derived": bool(g_info.get("ocr_derived")),
            })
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
                    uncertainty.append({"page": i + 1, "issue": "garbled_or_mojibake_text", "detail": "Page text layer appears corrupted."})
                pages.append({"page": i + 1, "text": cleaned, "source": src.name, "grade": g, "garbled": g == "B" and _looks_garbled_page(cleaned)})
            if pages:
                meta_hints["page1_raw_lines"] = [ln.strip() for ln in pages[0]["text"].splitlines() if ln.strip()]
            return pages, "pdftotext", "pdf_page", uncertainty, meta_hints
    return [], "none", "pdf_page", [{"page": None, "issue": "missing_backend", "detail": "No PyMuPDF or pdftotext available."}], meta_hints


def _looks_like_junk_author_meta(val: str) -> bool:
    low = val.strip().lower()
    if len(low) < 2 or len(low) > 260:
        return True
    junk = {"cnki", "latex", "pdftex", "microsoft", "adobe", "arxiv", "admin", "user", "unknown", "readerex", "ttkn", "anonymous"}
    return any(tok in low for tok in junk)


def _extract_pubinfo(pages: list[dict[str, Any]], entry: dict[str, Any], meta_hints: dict[str, Any], location_type: str) -> dict[str, Any]:
    src: Path = entry["path"]
    manifest_title = str(entry.get("title") or "").strip()
    manifest_authors = str(entry.get("authors") or "").strip()
    manifest_doi = str(entry.get("doi") or "").strip()
    manifest_year = str(entry.get("year") or "").strip()
    manifest_ver = str(entry.get("version") or "").strip()

    if location_type in ("paragraph_id", "line_range"):
        ident = f"doi:{manifest_doi}" if manifest_doi else f"source:{entry['source_id']}"
        raw_head = "\n".join(p.get("text", "") for p in pages[:3])
        if not manifest_year:
            ym = YEAR_RE.search(raw_head[:300])
            manifest_year = ym.group(1) if ym else "unknown"
        return {
            "paper_title": manifest_title or src.stem,
            "authors": manifest_authors or "unknown",
            "year": manifest_year or "unknown",
            "version": manifest_ver or "unknown",
            "identifier": ident,
            "source_file": src.name,
            "source_id": entry["source_id"],
        }

    non_garbled = [p for p in pages if not p.get("garbled") and len(p.get("text", "").strip()) >= 20]
    if not non_garbled:
        return {
            "paper_title": manifest_title or src.stem,
            "authors": manifest_authors or "unknown",
            "year": manifest_year or "unknown",
            "version": manifest_ver or "unknown",
            "identifier": f"doi:{manifest_doi}" if manifest_doi else f"file:{src.name}",
            "source_file": src.name,
            "source_id": entry["source_id"],
        }

    head_text = non_garbled[0]["text"]
    raw_lines = meta_hints.get("page1_raw_lines") or [ln.strip() for ln in head_text.splitlines() if ln.strip()]
    verts = meta_hints.get("vertical_lines") or []
    pdf_meta = meta_hints.get("pdf_metadata") or {}
    meta_blob = " \n ".join(verts + raw_lines[:8] + raw_lines[-6:] + list(pdf_meta.values()))

    doi_m = DOI_RE.search(meta_blob)
    arxiv_m = ARXIV_RE.search(meta_blob)
    if manifest_doi:
        identifier = f"doi:{manifest_doi}"
    elif doi_m:
        identifier = f"doi:{doi_m.group(1)}"
    elif arxiv_m:
        identifier = f"arXiv:{arxiv_m.group(1)}"
    else:
        identifier = f"file:{src.name}"

    version = manifest_ver or "unknown"
    if version == "unknown":
        if arxiv_m and re.search(r"v\d+$", arxiv_m.group(1), re.I):
            version = re.search(r"(v\d+)$", arxiv_m.group(1), re.I).group(1).lower()
        else:
            vm = re.search(r"\(\s*Version\s*(\d+)\s*\)", "\n".join(raw_lines[:25]), re.I)
            if vm:
                version = f"v{vm.group(1)}"

    title = manifest_title
    title_lines_matched: list[str] = []
    if not title:
        cands = meta_hints.get("page1_title_cands") or []
        if cands and not pages[0].get("garbled"):
            top_sz = max(c[0] for c in cands)
            chosen = [c[2] for c in sorted(cands, key=lambda x: x[1]) if c[0] >= top_sz - 0.8]
            title_lines_matched = chosen
            joined = ""
            for part in chosen:
                p_clean = part.strip()
                if not joined:
                    joined = p_clean
                elif joined.endswith("-"):
                    left_tok = re.split(r"[^A-Za-z]+", joined[:-1])[-1].lower()
                    right_tok = re.split(r"[^A-Za-z-]+", p_clean)[0]
                    if left_tok in COMPOUND_LEFT or "-" in right_tok or right_tok.lower().startswith(COMPOUND_RIGHT_PREFIXES):
                        joined = f"{joined}{p_clean}"
                    else:
                        joined = f"{joined[:-1]}{p_clean}"
                else:
                    joined = f"{joined} {p_clean}"
            title = _fix_inline_broken_hyphens(joined)[:220]
        if not title:
            for ln in raw_lines:
                pln = _plain_text(ln)
                if len(pln) >= 6 and not re.match(r"^(?:doi:|http|vol\.|no\.|arXiv:|©|【|第\s*\d+\s*卷)", pln, re.I) and not MASTHEAD_RE.match(pln) and not PERMISSION_BOILERPLATE_RE.match(pln):
                    title = _fix_inline_broken_hyphens(ln)[:220]
                    title_lines_matched = [ln]
                    break
        if not title:
            title = src.stem

    year = manifest_year or "unknown"
    if year == "unknown":
        conf_lines = [ln for ln in raw_lines if re.search(r"(?:NIPS|NeurIPS|ICLR|ICML|ACL|EMNLP|NAACL|CVPR|©|Copyright|Phronesis|Elsevier|Springer|Wiley|\bVol\.|\d{4}\s*年|Dec|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov)", ln, re.I)]
        for ln in conf_lines:
            ym = YEAR_RE.search(ln)
            if ym:
                year = ym.group(1)
                break
        if year == "unknown":
            for v in verts:
                if "arxiv" in v.lower():
                    ym = YEAR_RE.search(v)
                    if ym:
                        year = ym.group(1)
                        break
        if year == "unknown" and arxiv_m:
            yy = int(arxiv_m.group(1)[:2])
            year = f"20{yy:02d}" if yy <= 39 else f"19{yy:02d}"

    authors = manifest_authors or "unknown"
    if authors == "unknown":
        meta_auth = pdf_meta.get("author", "")
        if meta_auth and not _looks_like_junk_author_meta(meta_auth):
            if ";" in meta_auth or "," in meta_auth or " and " in meta_auth.lower() or len(meta_auth.split()) >= 2:
                authors = re.sub(r"\s*;\s*", ", ", meta_auth)[:220]
    if authors == "unknown":
        title_plain_low = re.sub(r"\s+", " ", _plain_text(title)).lower()
        title_tokens = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", title_plain_low))
        affil_re = re.compile(r"(?:@|university|institute|department|college|corporation|google|microsoft|laboratory|lab\b|research|school|academy|center|centre|学校|学院|大学|研究所|研究院|^\d+\)?[A-Z])", re.I)
        start_idx = 0
        for idx, ln in enumerate(raw_lines[:20]):
            pln = re.sub(r"\s+", " ", _plain_text(ln)).lower().strip()
            ln_toks = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", pln))
            is_title_part = (
                (len(pln) >= 5 and pln in title_plain_low)
                or (len(ln_toks) >= 2 and len(ln_toks & title_tokens) / len(ln_toks) >= 0.75)
                or any(pln == re.sub(r"\s+", " ", _plain_text(t)).lower().strip() for t in title_lines_matched)
            )
            if is_title_part:
                start_idx = idx + 1
        collected: list[str] = []
        for ln in raw_lines[start_idx : start_idx + 35]:
            pln = _plain_text(ln).strip()
            if not pln:
                continue
            if re.match(r"^(?:abstract|introduction|1\.\s|I\.\s|[【［]?\s*摘\s*要|关键词)", pln, re.I):
                break
            if MASTHEAD_RE.match(pln) or PERMISSION_BOILERPLATE_RE.match(pln) or re.match(r"^【(?:收稿日期|基金项目|作者简介)", pln):
                continue
            if affil_re.search(pln) or re.search(r"[{}@]|https?://|[:：]", pln) or len(pln) > 120:
                continue
            cleaned_a = re.sub(r"[\*∗†‡§]+", "", _plain_text(ln)).strip()
            cleaned_a = re.sub(r"(?:(?<=[a-zA-Z\u4e00-\u9fff]),?\s*[0-9a-z]\)|(?<=[a-zA-Z])\d+(?:,\d+)*)\b", "", cleaned_a).strip(" ,;")
            if cleaned_a and len(cleaned_a) >= 2 and cleaned_a.lower() not in title_plain_low and cleaned_a not in collected:
                collected.append(cleaned_a)
            if len(collected) >= 12:
                break
        if collected:
            authors = ", ".join(collected)[:220]

    return {
        "paper_title": title,
        "authors": authors or "unknown",
        "year": year or "unknown",
        "version": version or "unknown",
        "identifier": identifier,
        "source_file": src.name,
        "source_id": entry["source_id"],
    }


def _looks_like_heading(line: str, m: re.Match[str], next_line: str = "") -> bool:
    if len(line) > 90 or URL_OR_BIB_RE.search(line) or AXIS_UNIT_RE.search(line) or "_{" in line or "^{" in line:
        return False
    is_zh_heading = bool(m.group(8) or (m.group(10) and re.search(r"[\u4e00-\u9fff]", m.group(10))))
    if line.endswith((".", ",", ";", "。", "，", "；", "-")) or (line.endswith((":", "：")) and not is_zh_heading):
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
        if ZH_UNIT_PREFIX_RE.match(body):
            return False
        if re.search(r"[\u4e00-\u9fff]", body) and "." not in line.split()[0]:
            return False
        if "." not in num_str and (
            re.match(r"^[A-H]\s+", body)
            or (len(body.split()) == 1 and not body.isupper() and body.lower() not in STD_SINGLE_WORD_HEADINGS)
            or re.search(r"\b(?:Length|Tokens|Batch|Size|Layer|Epoch|Rate|Time|Step|Params)\b", body, re.I)
        ):
            return False
    if m.group(6):
        has_dot = bool(re.match(r"^[A-H](?:\.\d{1,2})?\.\s", line))
        if not has_dot and len(body.split()) < 2:
            return False
        if has_dot and len(body.split()) == 1 and (len(body) < 5 or not body[0].isupper()):
            return False
        if re.match(r"^[A-Z]\.\s", body) or re.search(r",\s*\d{2,4}$", body):
            return False
    words = body.split()
    if not words or len(words) > 12 or words[0].rstrip(".,;:") in UNIT_TOKENS:
        return False
    if m.group(2) and "." not in num_str and len(words) >= 5:
        if sum(1 for w in words[1:] if w[:1].islower()) >= len(words) - 1:
            return False
    if words[-1].lower().strip(".,;:") in STOP_TAIL_WORDS:
        return False
    return True


def _merge_prefix_with_next(ln: str, nxt: str) -> str | None:
    if not nxt or len(nxt) < 3 or len(nxt) > 85 or URL_OR_BIB_RE.search(nxt):
        return None
    if nxt.endswith((".", ",", ";", "。", "，", "；", "-")) or not re.match(r"^[A-Z\u4e00-\u9fff]", nxt):
        return None
    if PREFIX_NUM_RE.match(ln):
        parts = [int(x) for x in ln.rstrip(".").split(".")]
        if 1 <= parts[0] <= 15 and all(1 <= p <= 20 for p in parts[1:]):
            if re.search(r"[\u4e00-\u9fff]", nxt) and "." not in ln:
                return None
            if "." not in ln and re.search(r"\b(?:Length|Tokens|Batch|Size|Layer|Epoch|Rate|Time|Step|Params)\b", nxt, re.I):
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
        # Preserve newlines inside table blocks; join prose lines smoothly
        joined_nl = "\n".join(lines_buf).strip()
        is_tbl = _is_table_block(joined_nl)
        text = joined_nl if is_tbl else re.sub(r"\s+", " ", " ".join(lines_buf)).strip()
        if not text:
            return
        raw_blocks.append({
            "source_id": source_id,
            "location_type": "pdf_page",
            "page": pno,
            "section": sec,
            "is_table": is_tbl,
            "is_reference": is_ref,
            "figure_table_refs": sorted(set(FIG_TABLE_RE.findall(text))),
            "text": text,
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

    # Mark cross-page continuation buffers (300-char bridge) between adjacent PDF pages
    for i in range(len(raw_blocks) - 1):
        b1, b2 = raw_blocks[i], raw_blocks[i + 1]
        if b1["is_reference"] or b2["is_reference"] or b1["is_table"] or b2["is_table"]:
            continue
        if b1["page"] + 1 == b2["page"]:
            t1, t2 = b1["text"], b2["text"]
            if t1 and t2 and t1[-1] not in ".!?。！？:" and (t2[0].islower() or CJK_RE.match(t2[0])):
                b1["cross_page_bridge"] = t2[:300]
                b1["cross_page_pair"] = [b1["page"], b2["page"]]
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


def _build_task_brief(case_data: dict[str, Any]) -> dict[str, Any]:
    extra_payload = {k: v for k, v in case_data.items() if k not in KNOWN_PATH_KEYS}
    contract = case_data.get("output_contract")
    contract_desc = {}
    if isinstance(contract, dict):
        for k, v in contract.items():
            contract_desc[k] = type(v).__name__
    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract_keys": contract_desc,
        "task_payload": extra_payload,
    }


def _format_coord(u: dict[str, Any]) -> str:
    loc_type = u.get("location_type")
    if loc_type == "pdf_page":
        return f"p.{u.get('page', '?')}"
    if loc_type == "paragraph_id":
        return f"para:{u.get('paragraph_id', '?')}"
    lr = u.get("line_range")
    if isinstance(lr, list) and len(lr) >= 2:
        return f"L{lr[0]}-L{lr[-1]}"
    return str(u.get("paragraph_id") or "doc")


def _compute_parse_status(
    sources_meta: list[dict[str, Any]],
    all_units: list[dict[str, Any]],
    all_uncertainty: list[dict[str, Any]],
) -> tuple[str, dict[str, str]]:
    per_source: dict[str, str] = {}
    for sm in sources_meta:
        sid = str(sm.get("source_id") or "")
        readable_cnt = sum(
            1
            for u in all_units
            if u.get("source_id") == sid
            and not u.get("is_reference")
            and not u.get("garbled")
            and len(str(u.get("text", "")).strip()) >= 10
        )
        hard_uncs = [
            u for u in all_uncertainty
            if u.get("source_id") == sid and u.get("issue") in HARD_UNREADABLE_ISSUES
        ]
        if readable_cnt == 0 or sm.get("backend") == "none":
            per_source[sid] = "failed"
        elif hard_uncs:
            per_source[sid] = "partial"
        else:
            per_source[sid] = "ok"
    if not per_source or all(st == "failed" for st in per_source.values()):
        overall = "failed"
    elif any(st in ("partial", "failed") for st in per_source.values()):
        overall = "partial"
    else:
        overall = "ok"
    return overall, per_source


def _build_document_structure(
    sources_meta: list[dict[str, Any]],
    all_units: list[dict[str, Any]],
    source_records: list[dict[str, Any]],
    per_source_parse_status: dict[str, str],
) -> dict[str, Any]:
    pages_by_sid = {sr["source_id"]: sr.get("pages") for sr in source_records}
    out_sources: list[dict[str, Any]] = []
    for sm in sources_meta:
        sid = str(sm.get("source_id") or "")
        src_units = [u for u in all_units if u.get("source_id") == sid and not u.get("is_reference")]
        abs_unit = next(
            (u for u in src_units if re.search(r"abstract|opening|摘要", str(u.get("section", "")), re.I)),
            src_units[0] if src_units else None,
        )
        abstract_preview = (abs_unit.get("text", "")[:500] if abs_unit else "")

        sec_order: list[str] = []
        sec_map: dict[str, list[dict[str, Any]]] = {}
        for u in src_units:
            sec = str(u.get("section") or "Body")
            if sec not in sec_map:
                if len(sec_order) >= 40:
                    continue
                sec_order.append(sec)
                sec_map[sec] = []
            sec_map[sec].append(u)

        sections_list: list[dict[str, Any]] = []
        for sec in sec_order:
            su = sec_map[sec]
            c_first = _format_coord(su[0])
            c_last = _format_coord(su[-1])
            coord_range = c_first if c_first == c_last else f"{c_first}..{c_last}"
            sections_list.append({
                "section": sec,
                "coord_range": coord_range,
                "unit_count": len(su),
                "first_unit_id": su[0]["unit_id"],
                "last_unit_id": su[-1]["unit_id"],
            })

        tables_and_figures: list[dict[str, Any]] = []
        seen_refs: set[str] = set()
        for u in src_units:
            for ref in u.get("figure_table_refs", []):
                ref_key = f"{sid}:{ref}"
                if ref_key in seen_refs or len(tables_and_figures) >= 30:
                    continue
                seen_refs.add(ref_key)
                tables_and_figures.append({
                    "ref": ref,
                    "unit_id": u["unit_id"],
                    "coord": _format_coord(u),
                    "caption_preview": u.get("text", "")[:140],
                })

        out_sources.append({
            "source_id": sid,
            "title": sm.get("paper_title", ""),
            "authors": sm.get("authors", ""),
            "identifier": sm.get("identifier", ""),
            "location_type": sm.get("location_type", ""),
            "total_pages": pages_by_sid.get(sid),
            "parse_status": per_source_parse_status.get(sid, "ok"),
            "abstract_preview": abstract_preview,
            "sections": sections_list,
            "tables_and_figures": tables_and_figures,
        })
    return {"source_count": len(out_sources), "sources": out_sources}


def _build_missing_information(all_uncertainty: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for u in all_uncertainty:
        issue = str(u.get("issue") or "")
        if issue not in HARD_UNREADABLE_ISSUES:
            continue
        scope = "source_corpus" if issue in ("missing_source", "encrypted_pdf", "empty_json_material", "missing_backend") else "page_or_section_content"
        loc = f"p.{u['page']}" if u.get("page") is not None else "document"
        rec = {
            "field_or_scope": scope,
            "source_id": str(u.get("source_id") or "S1"),
            "location": loc,
            "reason": str(u.get("detail") or issue),
            "issue_code": issue,
        }
        sig = json.dumps(rec, sort_keys=True, ensure_ascii=False)
        if sig not in seen:
            seen.add(sig)
            items.append(rec)
    return items


def _render_reading_pack(
    work_dir: Path,
    brief: dict[str, Any],
    sources_meta: list[dict[str, Any]],
    units: list[dict[str, Any]],
    ref_pages_by_source: dict[str, list[int]],
    parse_status: str = "ok",
    doc_structure: dict[str, Any] | None = None,
) -> tuple[Path, list[str]]:
    header_lines = [
        "# Reading Pack & Task Brief",
        "",
        "## Output Contract & Task Brief",
        f"- `case_id`: `{brief['case_id']}`",
        f"- `parse_status`: `{parse_status}`",
        f"- `output_contract` fields & expected types: `{json.dumps(brief['output_contract_keys'], ensure_ascii=False)}`",
    ]
    if brief["task_payload"]:
        header_lines.append(f"- Task-specific payload (`questions` / `candidate_claims` / mode hints): `{json.dumps(brief['task_payload'], ensure_ascii=False)[:2500]}`")
    else:
        header_lines.append("- Mode hint: Full-paper atomic Nanopublication extraction (`nanopubs` + `pubinfo` + all `output_contract` keys).")
    if doc_structure and doc_structure.get("sources"):
        sec_counts = {s["source_id"]: len(s.get("sections", [])) for s in doc_structure["sources"]}
        header_lines.append(f"- `document_structure` section index counts: `{json.dumps(sec_counts, ensure_ascii=False)}`")

    header_lines += ["", "## Isolated Per-Source Metadata & Text Quality"]
    for sm in sources_meta:
        tq = sm.get("triage_summary", {})
        header_lines.append(
            f"- **{sm['source_id']}** (`{sm['source_file']}` | `location_type={sm['location_type']}` | "
            f"`id={sm['identifier']}` | `year={sm['year']}` | `version={sm['version']}`)\n"
            f"  - Title: {sm['paper_title']}\n"
            f"  - Authors: {sm['authors']}\n"
            f"  - Triage/Units: {json.dumps(tq, ensure_ascii=False)} | Filtered Ref pages: {ref_pages_by_source.get(sm['source_id'], [])}"
        )

    table_units = [u for u in units if u.get("is_table")]
    if table_units:
        header_lines += ["", "## Table Blocks Index"]
        for tu in table_units[:20]:
            coord = f"p.{tu['page']}" if tu["location_type"] == "pdf_page" else f"para:{tu.get('paragraph_id', '?')}"
            preview = tu["text"].splitlines()[0][:100]
            header_lines.append(f"- `{tu['unit_id']}` ({tu['source_id']} | {coord} | {tu['section']}): {preview}")

    active_units = [u for u in units if not u.get("is_reference")]
    body_lines: list[str] = []
    for u in active_units:
        if u["location_type"] == "pdf_page":
            coord = f"p.{u['page']}"
        elif u["location_type"] == "paragraph_id":
            coord = f"para:{u['paragraph_id']}"
        else:
            coord = str(u.get("paragraph_id") or u.get("line_range"))
        tag = f"[{u['unit_id']} | {u['source_id']} | {coord} | {u['section']}{' | TABLE' if u.get('is_table') else ''}]"
        body_lines.append(f"{tag}\n{u['text']}\n")

    full_body = "\n".join(body_lines)
    pack_path = work_dir / "reading_pack.md"
    chunk_files: list[str] = []

    if len(full_body) <= CHUNK_THRESHOLD:
        pack_path.write_text("\n".join(header_lines) + "\n\n## Content Units\n\n" + full_body, encoding="utf-8")
    else:
        chunks_dir = work_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        cur_chunk: list[str] = []
        cur_chars = 0
        chunk_idx = 1
        chunk_metas: list[str] = []
        first_uid, last_uid = "", ""
        secs_in_chunk: list[str] = []

        def _flush() -> None:
            nonlocal cur_chunk, cur_chars, chunk_idx, first_uid, last_uid, secs_in_chunk
            if not cur_chunk:
                return
            cp = chunks_dir / f"chunk_{chunk_idx:02d}.md"
            cp.write_text("\n".join(cur_chunk), encoding="utf-8")
            chunk_files.append(str(cp))
            uniq_secs = list(dict.fromkeys(secs_in_chunk))[:8]
            chunk_metas.append(f"- `chunks/chunk_{chunk_idx:02d}.md` ({first_uid}..{last_uid}, ~{cur_chars} chars): sections={uniq_secs}")
            chunk_idx += 1
            cur_chunk, cur_chars, first_uid, last_uid, secs_in_chunk = [], 0, "", "", []

        for u, entry_str in zip(active_units, body_lines):
            if cur_chars + len(entry_str) > CHUNK_CHAR_LIMIT and cur_chunk:
                _flush()
            if not first_uid:
                first_uid = u["unit_id"]
            last_uid = u["unit_id"]
            secs_in_chunk.append(u["section"])
            cur_chunk.append(entry_str)
            cur_chars += len(entry_str)
        _flush()

        pack_path.write_text(
            "\n".join(header_lines)
            + "\n\n## Reading Chunks (Corpus > 30k chars; read chunks sequentially)\n"
            + "\n".join(chunk_metas)
            + "\n",
            encoding="utf-8",
        )
    return pack_path, chunk_files


def cmd_ingest(args: argparse.Namespace) -> int:
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))
    base_dir = args.case_json.parent if args.case_json else Path(".")

    sources, _ = _discover_sources(case_data, base_dir, args.input)
    if not sources:
        res = _scaffold_contract(case_data)
        contract = case_data.get("output_contract") if isinstance(case_data.get("output_contract"), dict) else {}
        res["case_id"] = case_data.get("case_id", res.get("case_id", ""))
        res["status"] = "failed"
        res["sources"] = []
        res.setdefault("nanopubs", [])
        res["uncertainty"] = [{"page": None, "issue": "missing_source", "detail": "No valid input source file found."}]
        if "parse_status" in contract:
            res["parse_status"] = "failed"
        if "case_status" in contract:
            res["case_status"] = "failed"
        if "document_structure" in contract:
            res["document_structure"] = {"source_count": 0, "sources": []}
        if "missing_information" in contract:
            res["missing_information"] = _build_missing_information(res["uncertainty"])
        res["change_records"] = [{"step": "ingest", "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "summary": "No source file found."}]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": False, "status": "failed", "parse_status": "failed", "issue": "missing_source"}, ensure_ascii=False, indent=2))
        return 1

    all_pages: list[dict[str, Any]] = []
    all_units: list[dict[str, Any]] = []
    all_uncertainty: list[dict[str, Any]] = []
    sources_meta: list[dict[str, Any]] = []
    source_records: list[dict[str, Any]] = []
    ref_pages_by_source: dict[str, list[int]] = {}
    pubinfo_by_source: dict[str, dict[str, Any]] = {}
    unit_counter = 0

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

        pubinfo = _extract_pubinfo(pages, entry, meta_hints, loc_type)
        pubinfo_by_source[sid] = pubinfo

        if loc_type == "pdf_page":
            raw_blocks = _segment_pdf_units(pages, sid)
        else:
            raw_blocks = []
            for p in pages:
                txt = p.get("text", "")
                sec = str(p.get("section", "Body"))
                is_ref = bool(NON_CONTENT_SECTION_RE.search(sec))
                raw_blocks.append({
                    "source_id": sid,
                    "location_type": loc_type,
                    "page": None,
                    "paragraph_id": p.get("paragraph_id"),
                    "line_range": p.get("line_range"),
                    "section": sec,
                    "is_table": _is_table_block(txt),
                    "is_reference": is_ref,
                    "figure_table_refs": sorted(set(FIG_TABLE_RE.findall(txt))),
                    "text": txt,
                })

        ref_pages: set[int] = set()
        for blk in raw_blocks:
            unit_counter += 1
            blk["unit_id"] = f"U{unit_counter:03d}"
            if blk.get("is_reference") and isinstance(blk.get("page"), int):
                ref_pages.add(int(blk["page"]))
            all_units.append(blk)

        ref_pages_by_source[sid] = sorted(ref_pages)
        all_pages.extend(pages)
        triage_sum = meta_hints.get("triage_summary") or {"total_units": len(pages), "location_type": loc_type}
        sources_meta.append({**pubinfo, "location_type": loc_type, "backend": backend, "triage_summary": triage_sum})
        source_records.append({
            "source_id": sid,
            "path": str(entry["path"]),
            "name": entry["path"].name,
            "location_type": loc_type,
            "backend": backend,
            "pages": len(pages) if loc_type == "pdf_page" else None,
            "units": sum(1 for u in raw_blocks if not u.get("is_reference")),
            "paper_title": pubinfo["paper_title"],
            "identifier": pubinfo["identifier"],
        })

    parse_status, per_source_ps = _compute_parse_status(sources_meta, all_units, all_uncertainty)
    doc_structure = _build_document_structure(sources_meta, all_units, source_records, per_source_ps)
    missing_info = _build_missing_information(all_uncertainty)

    corpus_index = {
        "schema_version": "3.0",
        "case_id": case_data.get("case_id", ""),
        "parse_status": parse_status,
        "sources": source_records,
        "pubinfo_by_source": pubinfo_by_source,
        "paper_meta": {m["source_id"]: m for m in sources_meta},
        "document_structure": doc_structure,
        "missing_information": missing_info,
        "pages": all_pages,
        "units": all_units,
    }
    index_path = args.work_dir / "corpus_index.json"
    index_path.write_text(json.dumps(corpus_index, ensure_ascii=False, indent=2), encoding="utf-8")

    brief = _build_task_brief(case_data)
    pack_path, chunk_files = _render_reading_pack(
        args.work_dir, brief, sources_meta, all_units, ref_pages_by_source,
        parse_status=parse_status, doc_structure=doc_structure,
    )

    # Determine initial skeleton status: encrypted/completely empty -> partial, otherwise in_progress (NEVER fake completed!)
    active_count = sum(1 for u in all_units if not u.get("is_reference") and not u.get("garbled"))
    encrypted_only = any(u.get("issue") == "encrypted_pdf" for u in all_uncertainty) and active_count == 0
    all_unreadable = active_count == 0
    init_status = "partial" if (encrypted_only or all_unreadable) else "in_progress"
    init_case_status = "blocked" if all_unreadable else "in_progress"

    res = _scaffold_contract(case_data)
    contract = case_data.get("output_contract") if isinstance(case_data.get("output_contract"), dict) else {}
    res["case_id"] = case_data.get("case_id", res.get("case_id", ""))
    res["status"] = init_status
    res["sources"] = source_records
    res["pubinfo"] = next(iter(pubinfo_by_source.values()))
    if len(pubinfo_by_source) > 1:
        res["pubinfo_list"] = list(pubinfo_by_source.values())
    res.setdefault("nanopubs", [])
    res["uncertainty"] = all_uncertainty
    if "parse_status" in contract:
        res["parse_status"] = parse_status
    if "case_status" in contract:
        res["case_status"] = init_case_status
    if "document_structure" in contract:
        res["document_structure"] = doc_structure
    if "missing_information" in contract:
        res["missing_information"] = missing_info
    res["change_records"] = [
        {
            "step": "ingest",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": (
                f"Ingested {len(sources)} source(s) into {len(all_units)} indexed units "
                f"({active_count} content units); status={init_status!r}."
            ),
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "status": init_status,
        "parse_status": parse_status,
        "sources": len(sources),
        "active_units": active_count,
        "index_path": str(index_path),
        "reading_pack": str(pack_path),
        "chunks": chunk_files,
        "uncertainty_count": len(all_uncertainty),
        "missing_information_count": len(missing_info),
    }, ensure_ascii=False, indent=2))
    return 0


def _score_unit_match(query: str, unit_text: str) -> float:
    nq = _norm_match(query)
    nu = _norm_match(unit_text)
    if not nq or not nu:
        return 0.0
    if nq in nu:
        return 100.0 + min(len(nq), 100) / 100.0
    q_nums = set(re.findall(r"\d+(?:\.\d+)?%?", nq))
    u_nums = set(re.findall(r"\d+(?:\.\d+)?%?", nu))
    q_toks = [t for t in re.findall(r"[a-z0-9\u4e00-\u9fff]{2,}", nq)]
    if not q_toks and not q_nums:
        return 0.0
    tok_hits = sum(1 for t in q_toks if t in nu)
    num_hits = len(q_nums & u_nums)
    tok_ratio = tok_hits / max(len(q_toks), 1)
    num_bonus = (2.5 * num_hits / len(q_nums)) if q_nums else 0.0
    return tok_ratio * 10.0 + num_bonus


def cmd_locate(args: argparse.Namespace) -> int:
    if not args.index.is_file():
        print(json.dumps({"ok": False, "error": f"Missing corpus index: {args.index}"}))
        return 1
    idx_data = json.loads(args.index.read_text(encoding="utf-8"))
    units: list[dict[str, Any]] = idx_data.get("units", [])
    if args.source:
        units = [u for u in units if u.get("source_id") == args.source]
    if not args.include_refs:
        units = [u for u in units if not u.get("is_reference")]

    queries: list[str] = []
    if args.query:
        queries.append(args.query)
    if args.queries_file and args.queries_file.is_file():
        raw_qf = args.queries_file.read_text(encoding="utf-8").strip()
        if raw_qf.startswith("["):
            parsed = json.loads(raw_qf)
            queries.extend(str(x) for x in parsed if str(x).strip())
        else:
            queries.extend(ln.strip() for ln in raw_qf.splitlines() if ln.strip())

    if not queries:
        print(json.dumps({"ok": False, "error": "Provide --query or --queries-file"}))
        return 1

    results = []
    for q in queries:
        scored = []
        for u in units:
            sc = _score_unit_match(q, u.get("text", ""))
            if sc > 1.0:
                scored.append((sc, u))
        scored.sort(key=lambda x: x[0], reverse=True)
        hits = []
        for sc, u in scored[: max(1, args.top)]:
            hits.append({
                "unit_id": u["unit_id"],
                "source_id": u["source_id"],
                "location_type": u["location_type"],
                "page": u.get("page"),
                "paragraph_id": u.get("paragraph_id"),
                "line_range": u.get("line_range"),
                "section": u.get("section"),
                "figure_table_refs": u.get("figure_table_refs", []),
                "score": round(sc, 3),
                "exact_text": u["text"],
            })
        results.append({"query": q, "hits": hits})

    out_obj = results[0] if len(results) == 1 and args.query and not args.queries_file else {"queries": results}
    print(json.dumps(out_obj, ensure_ascii=False, indent=2))
    return 0


SENT_ABBREV_RE = re.compile(
    r"(?:et\s+al|fig|figs|tab|eq|vs|i\.e|e\.g|no|vol|dr|prof|ca|approx|ref|refs|sec|\b[A-Z])$",
    re.I,
)
EVIDENCE_RANK = {
    "E1_direct_explicit": 4,
    "E2_table_or_derived": 3,
    "E3_secondary_reported": 2,
    "E4_speculative": 1,
}
OVERBROAD_COMPOUND_RE = re.compile(
    r"(?:\b(?:whereas|however|although|furthermore|moreover)\b|;\s*[a-zA-Z\u4e00-\u9fff]|然而|但是|并且)",
    re.I,
)
UNIVERSAL_OVERCLAIM_RE = re.compile(
    r"\b(?:always|universally|proves\s+definitively|in\s+all\s+cases|all\s+systems|100%\s+guarantee)\b",
    re.I,
)
HEDGE_TEXT_RE = re.compile(
    r"(?:\b(?:may|might|could|suggests?|preliminary|potentially|appears?\s+to|likely|tentative)\b|可能|或许|初步|提示)",
    re.I,
)
CORRELATION_CUE_RE = re.compile(
    r"(?:\b(?:correlates?\s+with|associated\s+with|co-occurs?\s+with)\b|相关|关联)",
    re.I,
)
AUDIT_THIRD_PARTY_RE = re.compile(
    r"([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+)?\s+et\s+al\.(?:\s*\(\d{4}[a-z]?\)|\s*\[\d+\])?|"
    r"\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?\))\s+(?:showed|reported|found|demonstrated|argued|observed)\b",
    re.I,
)
AUDIT_NEG_CUE_RE = re.compile(
    r"(?:\b(?:do\s+not|does\s+not|did\s+not|cannot|never|fail(?:s|ed)?\s+to|no\s+(?:effect|inhibition|significant|increase|decrease|difference))\b|"
    r"并未|未能|并不|不显著|无明显|无法|未发现)",
    re.I,
)
AUDIT_ANY_NEG_RE = re.compile(
    r"(?:\b(?:not|no|never|without|cannot|fail|lack|absent|unable|negligible)\b|不|未|无|非|否|没|缺)",
    re.I,
)
AUDIT_WEAK_PRONOUNS = {
    "we", "our", "it", "they", "this", "these", "that", "those",
    "this paper", "this study", "this work", "the authors", "我们", "本文", "本研究", "该研究",
}


def _split_sentences_verbatim(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    start = 0
    for m in re.finditer(r"[.!?。！？]+", text):
        tok = m.group(0)
        end_pos = m.end()
        if "." in tok:
            if end_pos < len(text) and text[end_pos].isdigit():
                continue
            prefix = text[start : m.start()].rstrip()
            if SENT_ABBREV_RE.search(prefix):
                continue
            if end_pos < len(text) and not text[end_pos].isspace() and tok == ".":
                continue
        raw_seg = text[start:end_pos]
        trimmed = raw_seg.strip()
        if trimmed:
            l_off = len(raw_seg) - len(raw_seg.lstrip())
            r_off = len(raw_seg.rstrip())
            spans.append((start + l_off, start + r_off, trimmed))
        start = end_pos
    if start < len(text):
        tail_raw = text[start:]
        tail_trim = tail_raw.strip()
        if tail_trim:
            l_off = len(tail_raw) - len(tail_raw.lstrip())
            r_off = len(tail_raw.rstrip())
            spans.append((start + l_off, start + r_off, tail_trim))
    return spans


def _extract_minimal_evidence_span(
    full_text: str,
    subject: str,
    predicate: str,
    obj: str,
    conditions: str,
    is_table: bool = False,
) -> str:
    """Extract the shortest verbatim 1-2 sentence (or contiguous table line) span grounding an assertion."""
    if not full_text or len(full_text) <= 220:
        return full_text

    claim_all = f"{subject} {predicate} {obj} {conditions}"
    norm_claim = _norm_match(claim_all)
    claim_nums = set(re.findall(r"\d+(?:\.\d+)?", norm_claim.replace(",", "")))
    claim_toks = [
        t for t in re.findall(r"[a-z0-9\u4e00-\u9fff]{2,}", _norm_match(f"{subject} {obj} {conditions}"))
        if t not in {"none_explicit", "reported_in_source_unit", "positive", "negative"}
    ]

    def _score_span(cand_text: str) -> tuple[int, float]:
        nc = _norm_match(cand_text)
        c_nums = set(re.findall(r"\d+(?:\.\d+)?", nc.replace(",", "")))
        num_hits = len(claim_nums & c_nums)
        tok_hits = sum(1 for t in claim_toks if t in nc)
        return num_hits, num_hits * 4.0 + tok_hits * 1.0

    if is_table:
        if len(full_text) <= 360:
            return full_text
        line_spans: list[tuple[int, int, str]] = []
        pos = 0
        for raw_ln in full_text.splitlines(keepends=True):
            ln_clean = raw_ln.strip()
            if ln_clean:
                lo = len(raw_ln) - len(raw_ln.lstrip())
                ro = len(raw_ln.rstrip())
                line_spans.append((pos + lo, pos + ro, ln_clean))
            pos += len(raw_ln)
        best_tbl: tuple[int, float, int, str] | None = None
        for i in range(len(line_spans)):
            for w in (1, 2):
                if i + w > len(line_spans):
                    continue
                s0 = line_spans[i][0]
                e0 = line_spans[i + w - 1][1]
                sub = full_text[s0:e0].strip()
                nh, sc = _score_span(sub)
                cand_key = (nh, sc, -len(sub))
                if best_tbl is None or cand_key > (best_tbl[0], best_tbl[1], best_tbl[2]):
                    best_tbl = (nh, sc, -len(sub), sub)
        if best_tbl and best_tbl[1] > 0:
            return best_tbl[3]
        return full_text

    sents = _split_sentences_verbatim(full_text)
    if len(sents) <= 1:
        return full_text

    singles: list[tuple[int, float, int, str]] = []
    pairs: list[tuple[int, float, int, str]] = []
    for i, (s_start, s_end, s_txt) in enumerate(sents):
        nh, sc = _score_span(s_txt)
        singles.append((nh, sc, len(s_txt), full_text[s_start:s_end]))
        if i + 1 < len(sents):
            p_start = s_start
            p_end = sents[i + 1][1]
            p_sub = full_text[p_start:p_end].strip()
            p_nh, p_sc = _score_span(p_sub)
            pairs.append((p_nh, p_sc, len(p_sub), p_sub))

    best_single = max(singles, key=lambda x: (x[0], x[1], -x[2]))
    best_pair = max(pairs, key=lambda x: (x[0], x[1], -x[2])) if pairs else best_single
    if best_single[1] <= 0 and best_pair[1] <= 0:
        return full_text
    if best_single[0] >= best_pair[0] and best_single[1] >= 0.8 * best_pair[1]:
        return best_single[3]
    return best_pair[3]


def _align_quote_in_text(hint: str, full_text: str) -> str:
    """Resolve minor punctuation/whitespace/ligature drift in hint to an exact verbatim substring of full_text."""
    if not hint or not hint.strip():
        return full_text
    if hint in full_text:
        return hint
    # Try normalized sentence/clause window match inside full_text
    nh = _norm_match(hint)
    if nh in _norm_match(full_text):
        # Find best sentence or direct span preserving original characters
        sents = [s for _, _, s in _split_sentences_verbatim(full_text)]
        for s in sents:
            if nh in _norm_match(s):
                return s.strip()
        # Window over two adjacent sentences
        for i in range(len(sents) - 1):
            pair = f"{sents[i]} {sents[i + 1]}".strip()
            if nh in _norm_match(pair):
                return pair
        return full_text if len(full_text) <= 600 else hint
    return hint


def _safe_trig_id(raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", str(raw_id or "NP_000"))
    return cleaned if cleaned and cleaned[0].isalnum() else f"np_{cleaned}"


def _write_exports(nanopubs: list[dict[str, Any]], output_dir: Path, onto: dict[str, dict[str, Any]]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    jsonld = {
        "@context": {
            "np": "http://www.nanopub.org/nschema#",
            "prov": "http://www.w3.org/ns/prov#",
            "dce": "http://purl.org/dc/elements/1.1/",
            "pav": "http://purl.org/pav/",
            "ex": "urn:nanopub:",
            "subject": "ex:subject",
            "predicate": "ex:predicate",
            "canonical_relation": "ex:canonical_relation",
            "relation_uri": "ex:relation_uri",
            "object": "ex:object",
            "conditions": "ex:conditions",
            "scope": "ex:scope",
            "polarity": "ex:polarity",
            "unit_id": "ex:unit_id",
            "source_id": "ex:source_id",
            "location_type": "ex:location_type",
            "evidence_quote": "prov:value",
            "page": "ex:page",
            "paragraph_id": "ex:paragraph_id",
            "line_range": "ex:line_range",
            "section": "ex:section",
            "figure_table_refs": "ex:figure_table_refs",
            "table_anchor": "ex:table_anchor",
            "additional_evidence": "ex:additional_evidence",
            "evidence_level": "ex:evidence_level",
            "confidence": "ex:confidence",
            "confidence_basis": "ex:confidence_basis",
            "owner": "ex:owner",
            "reported_by": "ex:reported_by",
            "transmission": "ex:transmission",
            "paper_title": "dce:title",
            "authors": "dce:creator",
            "year": "dce:date",
            "version": "pav:version",
            "identifier": "dce:identifier",
            "source_file": "ex:source_file",
        },
        "@graph": nanopubs,
    }
    (output_dir / "nanopubs.jsonld").write_text(json.dumps(jsonld, ensure_ascii=False, indent=2), encoding="utf-8")

    trig_lines = [
        "@prefix np: <http://www.nanopub.org/nschema#> .",
        "@prefix prov: <http://www.w3.org/ns/prov#> .",
        "@prefix dce: <http://purl.org/dc/elements/1.1/> .",
        "@prefix pav: <http://purl.org/pav/> .",
        "@prefix ex: <urn:nanopub:> .",
        "",
    ]
    md_rows = [
        "# Nanopublications Report",
        "",
        "| ID | Subject | Canonical Relation | Object | Conditions | Polarity | Attribution (owner / transmission) | Level | Location |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for u in nanopubs:
        uid = _safe_trig_id(u.get("id", "NP_000"))
        a = u.get("assertion", {})
        p = u.get("provenance", {})
        pub = u.get("pubinfo", {})
        crel = str(a.get("canonical_relation", ""))
        rel_uri = str(a.get("relation_uri") or onto.get(crel, {}).get("uri") or "")
        if not rel_uri and crel.startswith("domain:"):
            rel_uri = f"urn:nanopub:domain:{re.sub(r'[^A-Za-z0-9_-]', '_', crel.split(':', 1)[1])}"
        rel_uri_triple = f"ex:canonical_relation_uri <{rel_uri}> ; " if rel_uri else ""

        loc_type = str(p.get("location_type") or ("paragraph_id" if p.get("paragraph_id") else "pdf_page"))
        if loc_type == "paragraph_id":
            loc_triple = f"ex:paragraph_id {json.dumps(str(p.get('paragraph_id', 'unknown')), ensure_ascii=False)} ; "
            loc_str = f"{p.get('source_id', 'S1')}:{p.get('paragraph_id', '?')}"
        elif loc_type == "line_range":
            loc_triple = f"ex:line_range {json.dumps(str(p.get('line_range', p.get('paragraph_id', '?'))), ensure_ascii=False)} ; "
            loc_str = f"{p.get('source_id', 'S1')}:{p.get('paragraph_id', p.get('line_range', '?'))}"
        else:
            pg = p.get("page")
            if isinstance(pg, list):
                loc_triple = f"ex:page_range {json.dumps(','.join(str(x) for x in pg), ensure_ascii=False)} ; "
                loc_str = f"{p.get('source_id', 'S1')}:pp.{pg[0]}-{pg[-1]}"
            else:
                loc_triple = f"ex:page {int(pg or 0)} ; "
                loc_str = f"{p.get('source_id', 'S1')}:p.{int(pg or 0)}"

        trig_lines.append(
            f"ex:{uid}_head {{ ex:{uid} a np:Nanopublication ; "
            f"np:hasAssertion ex:{uid}_assertion ; "
            f"np:hasProvenance ex:{uid}_prov ; "
            f"np:hasPublicationInfo ex:{uid}_pubinfo . }}"
        )
        trig_lines.append(
            f"ex:{uid}_assertion {{ ex:{uid}_stmt ex:subject {json.dumps(str(a.get('subject', '')), ensure_ascii=False)} ; "
            f"ex:predicate {json.dumps(str(a.get('predicate', '')), ensure_ascii=False)} ; "
            f"ex:canonical_relation {json.dumps(crel, ensure_ascii=False)} ; "
            f"{rel_uri_triple}"
            f"ex:object {json.dumps(str(a.get('object', '')), ensure_ascii=False)} ; "
            f"ex:conditions {json.dumps(str(a.get('conditions', 'none_explicit')), ensure_ascii=False)} ; "
            f"ex:scope {json.dumps(str(a.get('scope', 'reported_in_source_unit')), ensure_ascii=False)} ; "
            f"ex:polarity {json.dumps(str(a.get('polarity', 'positive')), ensure_ascii=False)} . }}"
        )
        trig_lines.append(
            f"ex:{uid}_prov {{ ex:{uid}_assertion prov:value {json.dumps(str(p.get('evidence_quote', '')), ensure_ascii=False)} ; "
            f"ex:source_id {json.dumps(str(p.get('source_id', 'S1')), ensure_ascii=False)} ; "
            f"{loc_triple}"
            f"ex:section {json.dumps(str(p.get('section', 'unknown')), ensure_ascii=False)} ; "
            f"ex:evidence_level {json.dumps(str(p.get('evidence_level', 'E1_direct_explicit')), ensure_ascii=False)} ; "
            f"ex:confidence_basis {json.dumps(str(p.get('confidence_basis', '')), ensure_ascii=False)} ; "
            f"ex:owner {json.dumps(str(p.get('owner', 'paper_authors')), ensure_ascii=False)} ; "
            f"ex:reported_by {json.dumps(str(p.get('reported_by', 'paper_authors')), ensure_ascii=False)} ; "
            f"ex:transmission {json.dumps(str(p.get('transmission', 'direct')), ensure_ascii=False)} . }}"
        )
        trig_lines.append(
            f"ex:{uid}_pubinfo {{ ex:{uid} dce:title {json.dumps(str(pub.get('paper_title', 'unknown')), ensure_ascii=False)} ; "
            f"dce:creator {json.dumps(str(pub.get('authors', 'unknown')), ensure_ascii=False)} ; "
            f"dce:identifier {json.dumps(str(pub.get('identifier', 'unknown')), ensure_ascii=False)} ; "
            f"dce:date {json.dumps(str(pub.get('year', 'unknown')), ensure_ascii=False)} ; "
            f"pav:version {json.dumps(str(pub.get('version', 'unknown')), ensure_ascii=False)} . }}"
        )

        ta = p.get("table_anchor")
        if isinstance(ta, dict) and ta.get("table_id"):
            loc_str = f"{loc_str} ({ta.get('table_id')}: {ta.get('row', '')}/{ta.get('column', '')}={ta.get('value', '')})"

        esc = lambda x: str(x).replace("|", "\\|").replace("\n", " ")[:90]
        md_rows.append(
            f"| {u.get('id', uid)} | {esc(a.get('subject', ''))} | `{crel}` | {esc(a.get('object', ''))} | "
            f"{esc(a.get('conditions', ''))} | {a.get('polarity', '')} | "
            f"{esc(p.get('owner', ''))} (`{p.get('transmission', '')}`) | `{p.get('evidence_level', '')}` | {loc_str} |"
        )

    (output_dir / "nanopubs.trig").write_text("\n".join(trig_lines) + "\n", encoding="utf-8")
    (output_dir / "nanopubs_report.md").write_text("\n".join(md_rows) + "\n", encoding="utf-8")


def _hydrate_nanopub(
    raw: dict[str, Any],
    idx: int,
    unit_map: dict[str, dict[str, Any]],
    pubinfo_by_source: dict[str, dict[str, Any]],
    onto: dict[str, dict[str, Any]],
    v2c: dict[str, str],
) -> dict[str, Any]:
    np_id = str(raw.get("id") or f"NP_{idx:03d}").strip()
    a_in = raw.get("assertion") if isinstance(raw.get("assertion"), dict) else raw
    p_in = raw.get("provenance") if isinstance(raw.get("provenance"), dict) else raw

    # Resolve unit reference(s)
    unit_ids: list[str] = []
    if isinstance(raw.get("unit_ids"), list):
        unit_ids = [str(x).strip() for x in raw["unit_ids"] if str(x).strip()]
    elif isinstance(p_in.get("unit_ids"), list):
        unit_ids = [str(x).strip() for x in p_in["unit_ids"] if str(x).strip()]
    elif raw.get("unit_id") or p_in.get("unit_id"):
        unit_ids = [str(raw.get("unit_id") or p_in.get("unit_id")).strip()]

    matched_units = [unit_map[uid] for uid in unit_ids if uid in unit_map]
    primary_u = matched_units[0] if matched_units else None

    subj = str(a_in.get("subject", "")).strip()
    pred = str(a_in.get("predicate", "")).strip()
    crel = str(a_in.get("canonical_relation", "")).strip()
    if not crel and pred:
        crel = v2c.get(pred.lower().strip(), "")
    obj = str(a_in.get("object", "")).strip()
    cond = str(a_in.get("conditions", "") or "none_explicit").strip()
    scope = str(a_in.get("scope", "") or "reported_in_source_unit").strip()
    pol = str(a_in.get("polarity", "") or "positive").strip().lower()

    onto_entry = onto.get(crel, {})
    rel_uri = onto_entry.get("uri")
    if not rel_uri and crel.startswith("domain:"):
        rel_uri = f"urn:nanopub:domain:{re.sub(r'[^A-Za-z0-9_-]', '_', crel.split(':', 1)[1])}"

    assertion: dict[str, Any] = {
        "subject": subj,
        "predicate": pred or crel,
        "canonical_relation": crel,
        "relation_uri": rel_uri or "",
        "opposite_relation": onto_entry.get("opposite"),
        "object": obj,
        "conditions": cond,
        "scope": scope,
        "polarity": pol,
    }

    hint = str(raw.get("quote_hint") or p_in.get("quote_hint") or p_in.get("evidence_quote") or raw.get("evidence_quote") or "").strip()
    if primary_u is not None:
        combined_text = " ".join(u["text"] for u in matched_units)
        if not hint and primary_u.get("cross_page_bridge"):
            combined_full = combined_text
        else:
            combined_full = (combined_text + " " + str(primary_u.get("cross_page_bridge", ""))).strip()
        if hint:
            quote = _align_quote_in_text(hint, combined_full)
        else:
            quote = _extract_minimal_evidence_span(
                combined_text, subj, pred, obj, cond, is_table=bool(primary_u.get("is_table"))
            )
        sid = primary_u["source_id"]
        loc_type = primary_u["location_type"]
        sec = str(p_in.get("section") or primary_u.get("section") or "Body")
        ft_refs = list(dict.fromkeys(list(p_in.get("figure_table_refs") or []) + [r for u in matched_units for r in u.get("figure_table_refs", [])] + FIG_TABLE_RE.findall(quote)))
        pub = dict(pubinfo_by_source.get(sid, {}))
    else:
        quote = hint
        sid = str(p_in.get("source_id") or "S1")
        loc_type = str(p_in.get("location_type") or ("paragraph_id" if p_in.get("paragraph_id") else "pdf_page"))
        sec = str(p_in.get("section") or "Body")
        ft_refs = list(dict.fromkeys(list(p_in.get("figure_table_refs") or []) + FIG_TABLE_RE.findall(quote)))
        pub = dict(raw.get("pubinfo") or pubinfo_by_source.get(sid) or (next(iter(pubinfo_by_source.values()), {})))

    trans = str(p_in.get("transmission") or "direct").strip().lower()
    owner = str(p_in.get("owner") or ("paper_authors" if trans == "direct" else "")).strip()
    rep_by = str(p_in.get("reported_by") or "paper_authors").strip()
    ev_level = str(p_in.get("evidence_level") or ("E3_secondary_reported" if trans == "secondary" else ("E2_table_or_derived" if (primary_u and primary_u.get("is_table")) else "E1_direct_explicit"))).strip()
    default_conf = {"E1_direct_explicit": 0.92, "E2_table_or_derived": 0.86, "E3_secondary_reported": 0.78, "E4_speculative": 0.45}.get(ev_level, 0.85)
    conf_val = p_in.get("confidence", default_conf)
    conf_basis = str(p_in.get("confidence_basis") or ("Reported secondary literature claim grounded verbatim." if trans == "secondary" else "Explicit empirical claim grounded verbatim in source unit.")).strip()

    prov: dict[str, Any] = {
        "unit_id": unit_ids[0] if len(unit_ids) == 1 else (unit_ids if unit_ids else None),
        "source_id": sid,
        "location_type": loc_type,
        "section": sec,
        "figure_table_refs": ft_refs,
        "evidence_quote": quote,
        "owner": owner,
        "reported_by": rep_by,
        "transmission": trans,
        "evidence_level": ev_level,
        "confidence": conf_val,
        "confidence_basis": conf_basis,
    }
    raw_ta = raw.get("table_anchor") or p_in.get("table_anchor")
    if isinstance(raw_ta, dict) and any(str(raw_ta.get(k, "")).strip() for k in ("table_id", "row", "column", "value")):
        ta_norm = dict(raw_ta)
        for tk in ("table_id", "row", "column", "value"):
            if tk in ta_norm and ta_norm[tk] is not None:
                ta_norm[tk] = str(ta_norm[tk]).strip()
        prov["table_anchor"] = ta_norm
        tid = ta_norm.get("table_id", "")
        if tid and tid not in ft_refs:
            ft_refs.append(tid)
            prov["figure_table_refs"] = ft_refs
    if loc_type == "pdf_page":
        if matched_units:
            pages_u = sorted({int(u["page"]) for u in matched_units if isinstance(u.get("page"), int)})
            prov["page"] = pages_u[0] if len(pages_u) == 1 else (pages_u if pages_u else p_in.get("page"))
            if isinstance(prov.get("page"), int) and primary_u and primary_u.get("cross_page_bridge") and hint and hint not in primary_u["text"]:
                prov["page"] = primary_u.get("cross_page_pair", prov["page"])
        else:
            prov["page"] = p_in.get("page")
    elif loc_type == "paragraph_id":
        prov["paragraph_id"] = primary_u.get("paragraph_id") if primary_u else p_in.get("paragraph_id")
    else:
        prov["line_range"] = primary_u.get("line_range") if primary_u else p_in.get("line_range")
        prov["paragraph_id"] = primary_u.get("paragraph_id") if primary_u else p_in.get("paragraph_id")

    digest = hashlib.sha256(f"{np_id}|{subj}|{crel}|{obj}|{quote}".encode("utf-8")).hexdigest()[:10]
    return {
        "@id": f"urn:nanopub:{np_id}_{digest}",
        "id": np_id,
        "assertion": assertion,
        "provenance": prov,
        "pubinfo": pub,
    }


def _extract_claim_list(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    for key in ("nanopubs", "assertions", "claims", "units"):
        val = payload.get(key)
        if isinstance(val, list) and val:
            return val, key
    val = payload.get("nanopubs")
    return (val if isinstance(val, list) else []), "nanopubs"


def _suggest_units_for_missing(
    item: dict[str, Any],
    bad_uid: str,
    unit_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    a_in = item.get("assertion") if isinstance(item.get("assertion"), dict) else item
    p_in = item.get("provenance") if isinstance(item.get("provenance"), dict) else item
    q_text = " ".join(
        str(x or "")
        for x in (
            item.get("quote_hint"),
            p_in.get("quote_hint"),
            p_in.get("evidence_quote"),
            a_in.get("subject"),
            a_in.get("object"),
        )
    ).strip()
    scored: list[tuple[float, dict[str, Any]]] = []
    bad_num_m = re.search(r"(\d+)", str(bad_uid))
    bad_num = int(bad_num_m.group(1)) if bad_num_m else 0
    for u in unit_map.values():
        if u.get("is_reference"):
            continue
        sc = _score_unit_match(q_text, u.get("text", "")) if q_text else 0.0
        u_num_m = re.search(r"(\d+)", str(u.get("unit_id", "")))
        u_num = int(u_num_m.group(1)) if u_num_m else 0
        dist_bonus = 1.0 / (1.0 + abs(u_num - bad_num)) if bad_num_m else 0.0
        scored.append((sc + dist_bonus, u))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "unit_id": u["unit_id"],
            "coord": _format_coord(u),
            "section": u.get("section", ""),
            "preview": u.get("text", "")[:90],
        }
        for _, u in scored[:3]
    ]


def _merge_missing_info(*lists: Any) -> list[dict[str, Any]]:
    merged_list: list[dict[str, Any]] = []
    seen: set[str] = set()
    for lst in lists:
        if not isinstance(lst, list):
            continue
        for item in lst:
            sig = json.dumps(item, sort_keys=True, ensure_ascii=False) if isinstance(item, dict) else str(item)
            if sig not in seen:
                seen.add(sig)
                if isinstance(item, dict):
                    merged_list.append(item)
                elif str(item).strip():
                    merged_list.append({"field_or_scope": "reported", "reason": str(item).strip()})
    return merged_list


def _norm_salient_nums(text: str) -> tuple[str, ...]:
    nums = [n.replace(",", "").lower() for n in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?(?:e[+-]?\d+)?%?", text, re.I)]
    return tuple(sorted(set(nums)))


def _token_jaccard(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9\u4e00-\u9fff]{2,}", _norm_match(a)))
    tb = set(re.findall(r"[a-z0-9\u4e00-\u9fff]{2,}", _norm_match(b)))
    if not ta or not tb:
        return 1.0 if _norm_match(a) == _norm_match(b) else 0.0
    return len(ta & tb) / max(len(ta | tb), 1)


def _dedup_and_merge_nanopubs(hydrated: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministically deduplicate semantically equivalent claims and aggregate provenance into additional_evidence."""
    kept: list[dict[str, Any]] = []
    merge_log: list[dict[str, Any]] = []

    def _ev_score(np_item: dict[str, Any]) -> tuple[int, float]:
        p = np_item.get("provenance", {})
        rk = EVIDENCE_RANK.get(str(p.get("evidence_level", "")), 0)
        cf = float(p.get("confidence", 0.0) or 0.0)
        return rk, cf

    def _prov_snapshot(np_item: dict[str, Any]) -> dict[str, Any]:
        p = np_item.get("provenance", {})
        snap: dict[str, Any] = {
            "source_id": p.get("source_id", "S1"),
            "location_type": p.get("location_type", "pdf_page"),
            "section": p.get("section", "Body"),
            "evidence_quote": p.get("evidence_quote", ""),
            "evidence_level": p.get("evidence_level", "E1_direct_explicit"),
        }
        if p.get("unit_id") is not None:
            snap["unit_id"] = p["unit_id"]
        for ck in ("page", "paragraph_id", "line_range"):
            if p.get(ck) is not None:
                snap[ck] = p[ck]
        return snap

    for idx_in, cand in enumerate(hydrated):
        ca = cand["assertion"]
        cp = cand["provenance"]
        c_nums = _norm_salient_nums(f"{ca.get('subject', '')} {ca.get('object', '')} {ca.get('conditions', '')}")
        c_base = (
            _norm_match(ca.get("subject", "")),
            ca.get("canonical_relation", ""),
            ca.get("polarity", "positive"),
            _norm_match(ca.get("conditions", "")),
            _norm_match(cp.get("owner", "")),
            cp.get("transmission", "direct"),
        )
        matched_pos: int | None = None
        basis = "exact_triple_signature"
        for k_pos, ex in enumerate(kept):
            ea = ex["assertion"]
            ep = ex["provenance"]
            e_base = (
                _norm_match(ea.get("subject", "")),
                ea.get("canonical_relation", ""),
                ea.get("polarity", "positive"),
                _norm_match(ea.get("conditions", "")),
                _norm_match(ep.get("owner", "")),
                ep.get("transmission", "direct"),
            )
            if c_base != e_base:
                continue
            e_nums = _norm_salient_nums(f"{ea.get('subject', '')} {ea.get('object', '')} {ea.get('conditions', '')}")
            if c_nums != e_nums:
                continue
            eo = _norm_match(ea.get("object", ""))
            co = _norm_match(ca.get("object", ""))
            if eo[:60] == co[:60]:
                matched_pos = k_pos
                basis = "exact_triple_signature"
                break
            if _token_jaccard(eo, co) >= 0.85:
                matched_pos = k_pos
                basis = "high_overlap_object"
                break

        if matched_pos is None:
            kept.append(cand)
            continue

        cur_canon = kept[matched_pos]
        if _ev_score(cand) > _ev_score(cur_canon):
            winner, loser = cand, cur_canon
            old_add = winner["provenance"].get("additional_evidence", [])
            carried = cur_canon["provenance"].get("additional_evidence", [])
            winner["provenance"]["additional_evidence"] = list(old_add) + list(carried)
            kept[matched_pos] = winner
        else:
            winner, loser = cur_canon, cand

        w_prov = winner["provenance"]
        add_list = w_prov.setdefault("additional_evidence", [])
        seen_snaps = {
            (
                str(w_prov.get("source_id", "")),
                str(w_prov.get("unit_id", "")),
                str(w_prov.get("page", w_prov.get("paragraph_id", ""))),
                _norm_match(str(w_prov.get("evidence_quote", "")))[:60],
            )
        }
        for s_item in add_list:
            seen_snaps.add((
                str(s_item.get("source_id", "")),
                str(s_item.get("unit_id", "")),
                str(s_item.get("page", s_item.get("paragraph_id", ""))),
                _norm_match(str(s_item.get("evidence_quote", "")))[:60],
            ))
        l_snap = _prov_snapshot(loser)
        l_key = (
            str(l_snap.get("source_id", "")),
            str(l_snap.get("unit_id", "")),
            str(l_snap.get("page", l_snap.get("paragraph_id", ""))),
            _norm_match(str(l_snap.get("evidence_quote", "")))[:60],
        )
        if l_key not in seen_snaps:
            add_list.append(l_snap)
        for lr in loser["provenance"].get("figure_table_refs", []):
            if lr not in w_prov.setdefault("figure_table_refs", []):
                w_prov["figure_table_refs"].append(lr)

        merge_log.append({
            "kept_id": winner.get("id", f"NP_{matched_pos + 1:03d}"),
            "merged_id": loser.get("id", f"NP_{idx_in + 1:03d}"),
            "basis": basis,
            "evidence_count": 1 + len(add_list),
        })

    return kept, merge_log


def cmd_export(args: argparse.Namespace) -> int:
    onto, v2c = _load_relation_vocabulary()
    case_data: dict[str, Any] = json.loads(args.case_json.read_text(encoding="utf-8")) if args.case_json and args.case_json.is_file() else {}
    idx_data: dict[str, Any] = json.loads(args.index.read_text(encoding="utf-8")) if args.index and args.index.is_file() else {}
    unit_map = {u["unit_id"]: u for u in idx_data.get("units", []) if "unit_id" in u}
    pubinfo_by_source = idx_data.get("pubinfo_by_source", {})

    raw_src = args.draft if args.draft is not None else args.result
    if raw_src is None or not raw_src.is_file():
        print(json.dumps({"ok": False, "error": f"Missing draft/result JSON: {raw_src}"}))
        return 1
    payload = json.loads(raw_src.read_text(encoding="utf-8"))
    out_dir = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # Preserve existing result.json fields when exporting/re-syncing
    existing_res_path = out_dir / "result.json"
    base_res = json.loads(existing_res_path.read_text(encoding="utf-8")) if existing_res_path.is_file() else _scaffold_contract(case_data)

    if isinstance(payload, list):
        draft_nps = payload
        draft_meta: dict[str, Any] = {}
        claim_source_key = "nanopubs"
    else:
        draft_nps, claim_source_key = _extract_claim_list(payload)
        draft_meta = payload

    # Check unresolved unit_ids when index is provided and provide nearest candidates
    missing_units: list[str] = []
    suggestions: dict[str, list[dict[str, Any]]] = {}
    for i, item in enumerate(draft_nps, start=1):
        p_in = item.get("provenance") if isinstance(item.get("provenance"), dict) else {}
        uids_raw = item.get("unit_ids") or p_in.get("unit_ids")
        if isinstance(uids_raw, list) and uids_raw:
            uids = [str(x).strip() for x in uids_raw if str(x).strip()]
        else:
            single_uid = item.get("unit_id") or p_in.get("unit_id")
            uids = [str(single_uid).strip()] if single_uid else []
        for uid in uids:
            if unit_map and uid not in unit_map:
                err_key = f"{item.get('id', f'NP_{i:03d}')}:{uid}"
                missing_units.append(err_key)
                suggestions[err_key] = _suggest_units_for_missing(item, uid, unit_map)
    if missing_units:
        sorted_uids = sorted(unit_map.keys())
        uid_range = f"{sorted_uids[0]}..{sorted_uids[-1]}" if sorted_uids else "none"
        print(json.dumps({
            "ok": False,
            "error": f"Unknown unit_id reference(s): {missing_units}",
            "valid_unit_id_range": uid_range,
            "suggestions": suggestions,
        }, ensure_ascii=False, indent=2))
        return 1

    hydrated = [_hydrate_nanopub(item, idx, unit_map, pubinfo_by_source, onto, v2c) for idx, item in enumerate(draft_nps, start=1)]
    merge_log: list[dict[str, Any]] = []
    if not getattr(args, "no_dedup_merge", False):
        hydrated, merge_log = _dedup_and_merge_nanopubs(hydrated)

    # Scan candidate opposite-relation conflicts for audit convenience
    pair_seen: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
    cand_conflicts: list[dict[str, Any]] = []
    for u in hydrated:
        a = u["assertion"]
        crel = a["canonical_relation"]
        opp = onto.get(crel, {}).get("opposite")
        pkey = (_norm_match(a["subject"]), _norm_match(a["object"])[:50])
        if opp:
            for prev_id, prev_rel, prev_cond in pair_seen.get(pkey, []):
                if prev_rel == opp:
                    cand_conflicts.append({
                        "pair": [prev_id, u["id"]],
                        "relations": [prev_rel, crel],
                        "conditions": [prev_cond, a["conditions"]],
                    })
        pair_seen.setdefault(pkey, []).append((u["id"], crel, a["conditions"]))

    _write_exports(hydrated, out_dir, onto)

    merged = dict(base_res)
    contract = case_data.get("output_contract")
    contract_dict = contract if isinstance(contract, dict) else {}
    if isinstance(contract, dict):
        for k, v in _scaffold_contract(case_data).items():
            merged.setdefault(k, v)
    # Apply explicit overrides or top-level contract answers from draft
    skip_draft_keys = {"nanopubs", "assertions", "claims", "units", "output_contract_answers", "unit_map", "missing_information"}
    for k, v in draft_meta.items():
        if k in skip_draft_keys:
            continue
        merged[k] = v
    answers_dict = draft_meta.get("output_contract_answers")
    if isinstance(answers_dict, dict):
        for k, v in answers_dict.items():
            if k == "missing_information":
                continue
            merged[k] = v

    merged["case_id"] = case_data.get("case_id") or merged.get("case_id") or ""
    if args.status:
        merged["status"] = args.status
    elif not merged.get("status") or merged.get("status") == "in_progress":
        merged["status"] = "completed"
    merged["nanopubs"] = hydrated
    if isinstance(contract, dict):
        for alias_k in ("assertions", "claims"):
            if isinstance(contract.get(alias_k), list) and not merged.get(alias_k):
                merged[alias_k] = hydrated
    elif claim_source_key in ("assertions", "claims") and isinstance(merged.get(claim_source_key), list):
        merged[claim_source_key] = hydrated

    # Emit v3 optional metadata only when requested by output_contract or explicitly present
    if ("document_structure" in contract_dict or "document_structure" in merged) and idx_data.get("document_structure") and not merged.get("document_structure"):
        merged["document_structure"] = idx_data["document_structure"]
    has_missing_req = (
        "missing_information" in contract_dict
        or "missing_information" in draft_meta
        or (isinstance(answers_dict, dict) and "missing_information" in answers_dict)
        or "missing_information" in base_res
    )
    if has_missing_req:
        merged["missing_information"] = _merge_missing_info(
            base_res.get("missing_information"),
            idx_data.get("missing_information"),
            draft_meta.get("missing_information"),
            answers_dict.get("missing_information") if isinstance(answers_dict, dict) else None,
        )
    if "parse_status" in contract_dict or "parse_status" in base_res or "parse_status" in draft_meta:
        merged["parse_status"] = idx_data.get("parse_status") or base_res.get("parse_status") or "ok"
    if "case_status" in contract_dict or "case_status" in base_res or "case_status" in draft_meta:
        ps_val = merged.get("parse_status") or idx_data.get("parse_status") or "ok"
        if merged["status"] == "failed" or ps_val == "failed":
            merged["case_status"] = "failed"
        elif merged["status"] == "completed":
            merged["case_status"] = "complete"
        else:
            merged["case_status"] = "incomplete"

    if merge_log:
        merged["merge_log"] = merge_log
    elif "merge_log" in contract_dict:
        merged["merge_log"] = []

    merged["jsonld_path"] = "nanopubs.jsonld"
    merged["trig_path"] = "nanopubs.trig"
    merged["report_path"] = "nanopubs_report.md"
    if cand_conflicts:
        merged["candidate_conflicts"] = cand_conflicts
    if idx_data.get("sources") and not merged.get("sources"):
        merged["sources"] = idx_data["sources"]
    if pubinfo_by_source and not merged.get("pubinfo"):
        merged["pubinfo"] = next(iter(pubinfo_by_source.values()))
    merged.setdefault("uncertainty", [])
    merged.setdefault("change_records", []).append({
        "step": "export",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": (
            f"Hydrated & exported {len(hydrated)} nanopubs (status={merged['status']}"
            + (f", merged_duplicates={len(merge_log)}" if merge_log else "")
            + "); synced JSON-LD, TriG, and report."
        ),
    })
    (out_dir / "result.json").write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "status": merged["status"],
        "nanopubs_exported": len(hydrated),
        "merged_duplicates": len(merge_log),
        "candidate_conflicts": len(cand_conflicts),
        "result_path": str(out_dir / "result.json"),
        "jsonld_path": str(out_dir / "nanopubs.jsonld"),
        "trig_path": str(out_dir / "nanopubs.trig"),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    """Run deterministic 5-dimension quality diagnostics on candidate scientific claims."""
    onto, _ = _load_relation_vocabulary()
    canonical_rels = set(onto.keys())
    idx_data: dict[str, Any] = json.loads(args.index.read_text(encoding="utf-8")) if args.index and args.index.is_file() else {}
    units: list[dict[str, Any]] = idx_data.get("units", [])
    unit_map = {str(u.get("unit_id", "")): u for u in units if u.get("unit_id")}
    paper_meta: dict[str, Any] = idx_data.get("paper_meta", {})

    case_data: dict[str, Any] = json.loads(args.case_json.read_text(encoding="utf-8")) if args.case_json and args.case_json.is_file() else {}
    claims_raw: list[Any] = []
    if args.claims and args.claims.is_file():
        loaded = json.loads(args.claims.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            claims_raw = loaded
        elif isinstance(loaded, dict):
            claims_raw = (
                loaded.get("candidate_claims")
                or loaded.get("claims")
                or loaded.get("assertions")
                or loaded.get("nanopubs")
                or []
            )
    if not claims_raw and case_data:
        claims_raw = case_data.get("candidate_claims") or case_data.get("claims") or []
    if not claims_raw and args.result and args.result.is_file():
        res_data = json.loads(args.result.read_text(encoding="utf-8"))
        claims_raw, _ = _extract_claim_list(res_data)

    dims_all = (
        "overbroad_or_compound",
        "insufficient_or_ungrounded_evidence",
        "relation_or_direction_error",
        "subject_or_attribution_confusion",
        "missing_provenance_or_metadata",
    )
    dim_counts = {d: 0 for d in dims_all}
    verdict_counts = {"pass": 0, "needs_revision": 0, "reject": 0}
    audit_items: list[dict[str, Any]] = []
    salient_num_re = re.compile(
        r"(?:\d+(?:,\d{3})*(?:\.\d+)?(?:e[+-]?\d+)?\s*(?:%|fold|x|×|K|mK|eV|meV|THz|GHz|MHz|kHz|Hz|nm|um|μm|mm|cm|mg|kg|mM|μM|nM|ms|hrs|dB|°C)\b|"
        r"(?<![A-Za-z0-9_.])\d+\.\d+(?![A-Za-z0-9_.]))",
        re.I,
    )

    for idx_i, raw in enumerate(claims_raw, start=1):
        if isinstance(raw, str):
            raw_obj: dict[str, Any] = {"claim": raw}
        elif isinstance(raw, dict):
            raw_obj = raw
        else:
            continue
        cid = str(raw_obj.get("id") or f"C_{idx_i:03d}")
        a = raw_obj.get("assertion") if isinstance(raw_obj.get("assertion"), dict) else raw_obj
        p = raw_obj.get("provenance") if isinstance(raw_obj.get("provenance"), dict) else raw_obj
        pub = raw_obj.get("pubinfo") if isinstance(raw_obj.get("pubinfo"), dict) else {}

        subj = str(a.get("subject", "")).strip()
        pred = str(a.get("predicate", "")).strip()
        crel = str(a.get("canonical_relation", "")).strip()
        obj = str(a.get("object", "")).strip()
        cond = str(a.get("conditions", "")).strip()
        pol = str(a.get("polarity", "positive")).strip().lower()
        free_claim = str(raw_obj.get("claim") or raw_obj.get("text") or "").strip()
        claim_text = free_claim or " ".join(x for x in (subj, pred, obj, cond) if x)

        quote = str(p.get("evidence_quote") or p.get("quote_hint") or "").strip()
        uid_ref = p.get("unit_id")
        uid_list = [str(x).strip() for x in uid_ref] if isinstance(uid_ref, list) else ([str(uid_ref).strip()] if uid_ref else [])
        matched_units = [unit_map[u] for u in uid_list if u in unit_map]
        if not matched_units and units and (claim_text or quote):
            q_probe = quote or claim_text
            scored_u = sorted(
                ((_score_unit_match(q_probe, str(u.get("text", ""))), u) for u in units if not u.get("is_reference")),
                key=lambda x: x[0],
                reverse=True,
            )
            matched_units = [u for sc, u in scored_u[:2] if sc > 1.0]

        issues: list[dict[str, str]] = []
        src_joined = " ".join(str(u.get("text", "")) for u in matched_units)
        backing = f"{quote} {src_joined}".strip()
        focus_text = quote if quote else src_joined

        # 1. overbroad_or_compound
        if len(claim_text) > 220 or len(_split_sentences_verbatim(claim_text)) >= 2 or OVERBROAD_COMPOUND_RE.search(f"{obj} {free_claim}"):
            issues.append({
                "dimension": "overbroad_or_compound",
                "severity": "major",
                "reproducible_basis": "Claim contains multi-sentence, semicolon, or contrast/compound markers requiring atomic splitting.",
                "suggested_fix": "Split into separate atomic propositions referencing the same source unit_id.",
            })
        elif UNIVERSAL_OVERCLAIM_RE.search(claim_text) and cond in ("", "none_explicit"):
            issues.append({
                "dimension": "overbroad_or_compound",
                "severity": "major",
                "reproducible_basis": "Universal qualifier ('always'/'in all cases'/etc.) used without explicit scope or conditions.",
                "suggested_fix": "Add exact experimental/dataset conditions and narrow quantifier to source scope.",
            })

        # 2. insufficient_or_ungrounded_evidence
        if not quote and not matched_units:
            issues.append({
                "dimension": "insufficient_or_ungrounded_evidence",
                "severity": "critical",
                "reproducible_basis": "No evidence_quote provided and no matching source unit found in corpus_index.json.",
                "suggested_fix": "Locate grounded unit via nanopub_tool.py locate or mark claim unsupported.",
            })
        else:
            if quote and src_joined:
                nq = _norm_match(quote)
                ns = _norm_match(src_joined)
                if nq not in ns and (len(nq) < 60 or nq[:40] not in ns or nq[-40:] not in ns):
                    issues.append({
                        "dimension": "insufficient_or_ungrounded_evidence",
                        "severity": "critical",
                        "reproducible_basis": "Provided evidence_quote is not grounded verbatim in the matched source unit.",
                        "suggested_fix": "Replace with exact minimal substring from matched source unit.",
                    })
            if len(quote) > 450 and len(_split_sentences_verbatim(quote)) >= 3:
                issues.append({
                    "dimension": "insufficient_or_ungrounded_evidence",
                    "severity": "minor",
                    "reproducible_basis": f"evidence_quote spans {len(quote)} chars (>=3 sentences) instead of minimal sufficient span.",
                    "suggested_fix": "Trim quote_hint to the 1-2 sentences directly supporting this assertion.",
                })
            claim_nums = [re.sub(r"[^0-9.eE+-]", "", m.group(0)).lower() for m in salient_num_re.finditer(claim_text)]
            if claim_nums and backing:
                norm_back = _norm_match(backing).replace(",", "")
                miss_n = [n for n in claim_nums if n and n.rstrip("0").rstrip(".") not in norm_back and n not in norm_back]
                if miss_n and str(p.get("evidence_level", "")) != "E2_table_or_derived":
                    issues.append({
                        "dimension": "insufficient_or_ungrounded_evidence",
                        "severity": "critical",
                        "reproducible_basis": f"Salient number(s) {miss_n} absent from matched source evidence.",
                        "suggested_fix": "Align numbers with source text or mark unsupported/derived.",
                    })
            ev_lvl = str(p.get("evidence_level", "")).strip()
            conf = p.get("confidence")
            if HEDGE_TEXT_RE.search(focus_text) and (
                crel in ("causes", "demonstrates") or (isinstance(conf, (int, float)) and conf >= 0.8 and ev_lvl != "E4_speculative")
            ):
                issues.append({
                    "dimension": "insufficient_or_ungrounded_evidence",
                    "severity": "major",
                    "reproducible_basis": "Source evidence contains hedging cues (may/suggests/preliminary), inflated to definitive/high-confidence assertion.",
                    "suggested_fix": "Downgrade evidence_level to E4_speculative (confidence < 0.8) and preserve tentative modality.",
                })

        # 3. relation_or_direction_error
        if crel and canonical_rels and (crel not in canonical_rels and not re.match(r"^domain:[a-z][a-z0-9_]{1,48}$", crel)):
            issues.append({
                "dimension": "relation_or_direction_error",
                "severity": "major",
                "reproducible_basis": f"canonical_relation {crel!r} is outside the 29-relation ontology and 'domain:<snake_case>'.",
                "suggested_fix": "Map predicate to an ontology relation in references/relation_vocabulary.json.",
            })
        if pol == "positive" and focus_text and AUDIT_NEG_CUE_RE.search(focus_text) and not AUDIT_ANY_NEG_RE.search(claim_text):
            issues.append({
                "dimension": "relation_or_direction_error",
                "severity": "major",
                "reproducible_basis": "Positive polarity claimed against evidence containing explicit negation ('does not'/'fails to'/'并未').",
                "suggested_fix": "Verify main-predicate polarity or split contrastive clauses cleanly.",
            })
        elif pol == "negative" and focus_text and not AUDIT_ANY_NEG_RE.search(focus_text):
            issues.append({
                "dimension": "relation_or_direction_error",
                "severity": "major",
                "reproducible_basis": "Negative polarity claimed despite absence of negation cues in evidence text.",
                "suggested_fix": "Change polarity to 'positive' or re-check source unit.",
            })
        if crel in ("causes", "prevents") and focus_text and CORRELATION_CUE_RE.search(focus_text) and not re.search(r"\bcaus|induc|driv|led\s+to", focus_text, re.I):
            issues.append({
                "dimension": "relation_or_direction_error",
                "severity": "major",
                "reproducible_basis": "Causal relation ('causes'/'prevents') asserted from purely correlational phrasing.",
                "suggested_fix": "Change canonical_relation to 'correlates_with'.",
            })

        # 4. subject_or_attribution_confusion
        if subj.lower() in AUDIT_WEAK_PRONOUNS or obj.lower() in AUDIT_WEAK_PRONOUNS:
            issues.append({
                "dimension": "subject_or_attribution_confusion",
                "severity": "critical",
                "reproducible_basis": f"Generic pronoun entity used in subject/object ({subj!r} / {obj!r}).",
                "suggested_fix": "Resolve pronoun to specific method, material, or entity name.",
            })
        owner = str(p.get("owner", "")).strip()
        trans = str(p.get("transmission", "")).strip().lower()
        tp_m = AUDIT_THIRD_PARTY_RE.search(focus_text) if focus_text else None
        if tp_m and (owner == "paper_authors" or trans == "direct") and crel not in ("outperforms", "differs_from", "contradicts", "agrees_with"):
            issues.append({
                "dimension": "subject_or_attribution_confusion",
                "severity": "major",
                "reproducible_basis": f"Source text attributes finding to third-party work ({tp_m.group(1)}), conflicting with owner={owner!r}/transmission={trans!r}.",
                "suggested_fix": f"Set owner='{tp_m.group(1)}', transmission='secondary', evidence_level='E3_secondary_reported'.",
            })

        # 5. missing_provenance_or_metadata
        sid = str(p.get("source_id") or pub.get("source_id") or (matched_units[0]["source_id"] if matched_units else "")).strip()
        meta_src = paper_meta.get(sid, {})
        loc_type = str(p.get("location_type") or meta_src.get("location_type") or "").strip()
        has_coord = bool(p.get("unit_id") or p.get("page") is not None or p.get("paragraph_id") or matched_units)
        sec_val = str(p.get("section") or (matched_units[0].get("section") if matched_units else "")).strip()
        if not has_coord or not sec_val or sec_val == "see_page_context":
            issues.append({
                "dimension": "missing_provenance_or_metadata",
                "severity": "major",
                "reproducible_basis": "Missing valid coordinate (unit_id/page/paragraph_id) or section anchor.",
                "suggested_fix": "Bind to a valid unit_id from corpus_index.json.",
            })
        if loc_type == "paragraph_id" and p.get("page") is not None:
            issues.append({
                "dimension": "missing_provenance_or_metadata",
                "severity": "critical",
                "reproducible_basis": f"JATS/paragraph_id source {sid!r} fabricated PDF page={p.get('page')!r}.",
                "suggested_fix": "Remove 'page' and cite 'source_id' + 'paragraph_id' only.",
            })
        if pub and (not pub.get("paper_title") or not pub.get("identifier") or not pub.get("authors")):
            issues.append({
                "dimension": "missing_provenance_or_metadata",
                "severity": "major",
                "reproducible_basis": "pubinfo is missing paper_title, authors, or identifier.",
                "suggested_fix": "Hydrate pubinfo deterministically from corpus_index.json via export.",
            })

        for iss in issues:
            dim_counts[iss["dimension"]] += 1
        sevs = {iss["severity"] for iss in issues}
        verdict = "reject" if "critical" in sevs else ("needs_revision" if issues else "pass")
        verdict_counts[verdict] += 1

        unit_hints = []
        for u in matched_units[:2]:
            min_q = _extract_minimal_evidence_span(
                str(u.get("text", "")), subj or free_claim, pred, obj, cond, is_table=bool(u.get("is_table"))
            )
            unit_hints.append({
                "unit_id": u["unit_id"],
                "source_id": u.get("source_id"),
                "coord": _format_coord(u),
                "section": u.get("section"),
                "minimal_quote": min_q,
            })

        audit_items.append({
            "id": cid,
            "verdict": verdict,
            "issues": issues,
            "matched_units": unit_hints,
        })

    out_report = {
        "ok": True,
        "total_claims": len(audit_items),
        "verdict_counts": verdict_counts,
        "summary_by_dimension": dim_counts,
        "items": audit_items,
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out_report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out_report, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Nanopublication substrate & compiler CLI (ingest, locate, audit, export).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ing = sub.add_parser("ingest", help="Ingest PDF/JATS/Markdown inputs into unit-indexed corpus & skeleton result.")
    p_ing.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    p_ing.add_argument("--input", type=Path, default=None)
    p_ing.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_ing.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_ing.set_defaults(func=cmd_ingest)

    p_loc = sub.add_parser("locate", help="Deterministically locate verbatim units matching query/queries.")
    p_loc.add_argument("--index", type=Path, default=Path("/app/work/corpus_index.json"))
    p_loc.add_argument("--query", type=str, default=None)
    p_loc.add_argument("--queries-file", type=Path, default=None)
    p_loc.add_argument("--source", type=str, default=None)
    p_loc.add_argument("--top", type=int, default=5)
    p_loc.add_argument("--include-refs", action="store_true")
    p_loc.set_defaults(func=cmd_locate)

    p_aud = sub.add_parser("audit", help="Run 5-dimension quality diagnostics on candidate claims or existing exports.")
    p_aud.add_argument("--claims", type=Path, default=None, help="JSON file of candidate claims (list or dict).")
    p_aud.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    p_aud.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    p_aud.add_argument("--index", type=Path, default=Path("/app/work/corpus_index.json"))
    p_aud.add_argument("--out", type=Path, default=None)
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Hydrate compact draft, auto-trim minimal quotes, dedup-merge, and sync JSON-LD/TriG.")
    p_exp.add_argument("--draft", type=Path, default=None, help="Compact LLM draft JSON with unit_id references.")
    p_exp.add_argument("--result", type=Path, default=None, help="Existing result.json to normalize & re-sync.")
    p_exp.add_argument("--index", type=Path, default=Path("/app/work/corpus_index.json"))
    p_exp.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    p_exp.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_exp.add_argument("--status", type=str, default=None, choices=["partial", "completed"])
    p_exp.add_argument("--no-dedup-merge", action="store_true", help="Disable deterministic deduplication and multi-evidence merge.")
    p_exp.set_defaults(func=cmd_export)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
