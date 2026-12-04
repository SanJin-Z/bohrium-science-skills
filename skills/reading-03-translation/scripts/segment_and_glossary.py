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

IUPAC_ELEMENTS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
    "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
    "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
    "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
}
UNIT_TOKENS_EXCLUDED = {"GeV", "MeV", "keV", "eV", "THz", "GHz", "MHz", "kHz", "Hz", "MPa", "GPa", "kPa"}
ROMAN_NUMERALS = {"II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII"}
STOPWORDS = {
    "the", "a", "an", "of", "in", "on", "for", "to", "by", "with", "from",
    "as", "at", "via", "using", "and", "or", "our", "this", "that", "these",
    "those", "such", "both", "its", "their",
}
CAP_TERM_NOISE = {
    "In Fig", "In Table", "In Eq", "In Sec", "In Ref", "Grant No", "End Matter",
    "Physical Review", "Physical Review Letters", "Nature Physics", "Modern Physics",
    "Rev Lett", "Phys Rev", "Appl Phys", "Nat Phys", "Infrared Millim", "New Journal",
    "Science Advances", "Opt Express", "Appl Opt", "Nat Mater", "Surf Interfaces",
    "Status Solidi", "Proc Natl", "Terahertz Waves", "Universidade Federal",
    "Universidade de", "Author Contributions", "Conflict of Interest",
    "Data Availability", "Front Matter", "United States", "European Union",
    "Weizmann Institute", "Yale University", "Sichuan University", "Vanderbilt University",
}
LOWER_NOISE_WORDS = {
    "the", "a", "an", "of", "in", "on", "for", "to", "by", "with", "from", "as", "at",
    "via", "using", "used", "and", "or", "but", "not", "no", "is", "are", "was", "were",
    "be", "been", "being", "has", "have", "had", "can", "may", "will", "would", "could",
    "should", "our", "we", "they", "their", "its", "this", "that", "these", "those",
    "such", "both", "each", "all", "more", "most", "less", "than", "then", "when", "where",
    "which", "while", "also", "only", "here", "there", "between", "within", "through",
    "above", "below", "same", "other", "first", "second", "three", "two", "one", "figure",
    "fig", "table", "eq", "equation", "section", "sec", "ref", "shown", "show", "shows",
    "find", "found", "see", "note", "since", "because", "however", "therefore", "thus",
    "respectively", "against", "across", "near", "around", "under", "over", "into",
}
PROSE_UNIT_AFTER_NUM_RE = re.compile(
    r"^(?:THz|GHz|MHz|kHz|Hz|nm|um|µm|mm|cm|m|km|ps|ns|ms|s|min|h|K|eV|meV|MeV|GeV|V|mV|A|mA|W|mW|kW|Pa|kPa|MPa|GPa|mol|mM|uM|mg|g|kg|%|Ω|Ω)(?:[^A-Za-z]|$)"
)
ZH_DATE_COUNTER_RE = re.compile(r"^(?:年|月|日|世纪|个|次|条|种|项|章|节|页|倍|%|％|来|方面)")
MASTHEAD_RE = re.compile(
    r"(?:^第\s*\d+\s*卷|\bVol[\.．]\s*\d+|\bNo[\.．]\s*\d+|^\d{4}\s*年\s*\d+\s*月|"
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[\.．,，\s]+\d{4}|"
    r"^Studies\s+in\s+|^Journal\s+of\s+|^科学技术哲学研究$|^China\s+Academic\s+Journal)",
    re.I,
)

ACRONYM_RE = re.compile(r"([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){1,6})\s*\(([A-Z][A-Za-z0-9-]{1,10})\)")
CAP_TERM_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b")
HYPHEN_NAMED_RE = re.compile(r"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ]{2,}[–—-][A-Z][A-Za-zÀ-ÖØ-öø-ÿ]{2,})\b")
LOWER_PHRASE_RE = re.compile(r"\b([a-z][a-z\-]{2,}\s+[a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,})?)\b")
ZH_KW_RE = re.compile(r"^(?:[【［]?\s*关键词\s*[】］]?|Key\s*words)\s*[:：]\s*(.+)$", re.I)
ZH_BILINGUAL_RE = re.compile(r"(?:^|[\s，、；。的在和是与])([\u4e00-\u9fff]{2,6})\s*[（(]\s*([A-Za-z][A-Za-z0-9\s\-–]{2,35})\s*[)）]")
ZH_QUOTED_TERM_RE = re.compile(r"[“《]([\u4e00-\u9fff]{2,10})[”》]")
ZH_DOMAIN_STOP = {"自然科学", "自然世界", "神圣世界", "哲学家们", "自然哲学"}
NUM_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:%|％|ms|s|min|h|Hz|kHz|MHz|GHz|THz|nm|um|µm|mm|cm|m|km|mg|g|kg|mol|mM|uM|K|°C|eV|meV|GeV|MeV|V|mV|A|mA|W|mW|kW|Pa|kPa|MPa|GPa|ps|ns|Ω|Ω|bits|bytes|KB|MB|GB|TB|fps|tokens))?"
)
CITE_RE = re.compile(
    r"(\[\d+(?:\s*[-\u2013\u2014\u2212,]\s*\d+)*\]|"
    r"(?<=[A-Za-z0-9.,;\)])\^\{([1-9]\d*(?:\s*[,\-\u2013\u2014]\s*[1-9]\d*)+)\}|"
    r"(?:(?<=[.,;\)])|(?<=[A-Za-z]{2}))\^\{([1-9]\d*)\}|"
    r"\([A-Z][A-Za-z-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?"
    r"(?:;\s*[A-Z][A-Za-z-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?)*\))"
)
CHEM_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z][a-z]?(?:\d+(?:(?<=0)\.\d+|\.\d+(?=[A-Z]))?)?){2,}(?![A-Za-z0-9])")
CHEM_PART_RE = re.compile(r"([A-Z][a-z]?)(\d+(?:\.\d+)?)?")
REF_LABEL_RE = re.compile(r"\b(?:Table|Tab\.?|Fig\.?|Figure|Eq\.?|Equation|Section|Sec\.?)\s*\d+(?:\.\d+)*|表\s*\d+|图\s*\d+|式\s*[（(]\d+[)）]", re.I)
NEG_RE = re.compile(
    r"\b(?:not|never|no|neither|nor|without|cannot|can't|doesn't|don't|didn't|won't|isn't|aren't|wasn't|weren't|fail(?:s|ed)?|unable|absent|lack(?:s|ed)?)\b"
    r"|不|未|无|没有|并非|绝非|无法|不能|未能|并未|尚未|缺乏|缺少|难以|无需|无须|毫不",
    re.I,
)
CAPTION_START_RE = re.compile(
    r"^(?:Table|Tab\.?|Fig\.?|Figure|表|图)\s*(?:\d+(?:\.\d+)?|[IVX]{1,5})\s*(?:[.:：—–-]|(?=\s*\([a-z]\)))",
    re.I,
)
STANDALONE_HEADING_RE = re.compile(
    r"^(?:Abstract|Introduction|Background|Related\s+Work|Methods?|Methodology|Theory|Experiments?|Experimental(?:\s+Setup)?|Results?(?:\s+and\s+Discussion)?|Discussion|Conclusions?|Acknowledgments?|Acknowledgements?|References|Bibliography|Appendix(?:\s+[A-Z0-9]+)?|End\s+Matter|Author\s+Declarations|Data\s+Availability|[【［]?\s*(?:摘要|引言|绪论|方法|实验|结果|讨论|结论|致谢|参考文献)\s*[】］]?)$",
    re.I,
)
ARABIC_HEADING_RE = re.compile(r"^(\d+(?:\.\d+){0,2})\s+([A-Z\u4e00-\u9fff][^\n]{1,75})$")
ROMAN_HEADING_RE = re.compile(r"^[IVX]{1,4}\.\s+[A-Z][^\n]{1,65}$")
LETTER_HEADING_RE = re.compile(r"^[A-H]\.\s+[A-Z][^\n]{1,65}$")
ZH_NUM_HEADING_RE = re.compile(r"^([一二三四五六七八九十]+)(?:、|\s{1,4})([^\n]{1,48})$")
PRL_RUNIN_RE = re.compile(r"^([A-Z][^\n]{3,65})\.\s*[—–-]{1,2}\s+(.+)$")
MARKDOWN_HEADING_RE = re.compile(r"^#{1,4}\s+.+$")
ARXIV_STAMP_RE = re.compile(r"^arXiv:\d{4}\.\d{4,5}(?:v\d+)?\s+\[[^\]]+\].*$")
LONE_MARKER_MERGE_RE = re.compile(r"(?m)^((?:[IVX]{1,4}|[A-H]|\d+(?:\.\d+){0,2})\.|[一二三四五六七八九十]+)\s*\n+\s*([A-Z\u4e00-\u9fff][^\n]{1,75})$")
REF_SECTION_RE = re.compile(r"^(?:References|Bibliography|参考文献)\b", re.I)
NON_BODY_SECTION_RE = re.compile(r"^(?:References|Bibliography|参考文献|Acknowledgments?|Acknowledgements?|Author\s+Declarations|Data\s+Availability|End\s+Matter)\b", re.I)
AIP_REF_START_RE = re.compile(r"^(?:\^\{)?\d{1,3}(?:\})?\s*[A-Z]\.\s+[A-Z]")
PRL_REF_START_RE = re.compile(r"^\[1\]\s+[A-Z\u4e00-\u9fff]")
META_LINE_RE = re.compile(
    r"^(?:[【［]?\s*摘\s*要\s*[】］]?\s*[:：]?|[【［]?\s*关键词\s*[】］]?\s*[:：]|中图分类号|文献标识码|文章编号|【收稿日期】|【基金项目】|\[基金项目\]|【作者简介】|[\(（]\s*Dated:|Key\s*words\s*[:：]|\^\{?\d+\)?\}|arXiv:)",
    re.I,
)


SUP_SUB_STRIP_RE = re.compile(r"[\^_]\{([^}]*)\}")


def _plain_text(text: str) -> str:
    return SUP_SUB_STRIP_RE.sub(r"\1", text)


def _normalize_zh_split_labels(text: str) -> str:
    """Rejoin wide-spaced Chinese section labels split across consecutive lines."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        cur = lines[i].strip()
        nxt = lines[i + 1].strip() if i + 1 < n else ""
        nxt2 = lines[i + 2].strip() if i + 2 < n else ""
        if cur == "摘" and re.match(r"^要\s*[:：]?", nxt):
            out.append(f"摘要{nxt[1:].lstrip()}")
            i += 2
            continue
        if cur == "关" and nxt == "键" and re.match(r"^词\s*[:：]?", nxt2):
            out.append(f"关键词{nxt2[1:].lstrip()}")
            i += 3
            continue
        if cur == "关键" and re.match(r"^词\s*[:：]?", nxt):
            out.append(f"关键词{nxt[1:].lstrip()}")
            i += 2
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def extract_chemical_formulas(text: str) -> list[str]:
    """Extract tokens that decompose completely into >= 2 valid IUPAC element symbols with at least one digit."""
    plain = _plain_text(text)
    formulas: list[str] = []
    seen: set[str] = set()
    for m in CHEM_CANDIDATE_RE.finditer(plain):
        tok = m.group(0)
        if tok in UNIT_TOKENS_EXCLUDED or not any(ch.isdigit() for ch in tok):
            continue
        parts = CHEM_PART_RE.findall(tok)
        if len(parts) < 2:
            continue
        if "".join(el + num for el, num in parts) != tok:
            continue
        if all(el in IUPAC_ELEMENTS for el, _ in parts) and tok not in seen:
            seen.add(tok)
            formulas.append(tok)
    return formulas


def _is_heading_line(line: str) -> bool:
    s = _plain_text(line).strip()
    if not s or len(s) > 90 or s.endswith((".", "。", ",", "，", ";", "；", "-")):
        return False
    if CAPTION_START_RE.match(s) or MASTHEAD_RE.search(s):
        return False
    if MARKDOWN_HEADING_RE.match(s) or STANDALONE_HEADING_RE.match(s):
        return True
    zm = ZH_NUM_HEADING_RE.match(s)
    if zm:
        body_z = zm.group(2).strip()
        if "、" not in s:
            if len(s) > 35 or ZH_DATE_COUNTER_RE.match(body_z) or re.search(r"[，。；！？]", body_z):
                return False
        elif len(s) > 55 or re.search(r"[。！？]", body_z):
            return False
        return True
    if ROMAN_HEADING_RE.match(s) or LETTER_HEADING_RE.match(s):
        if re.match(r"^[A-Z]\.\s+[A-Z]\.", s):
            return False
        if len(s.split()) <= 12 and "(Fig." not in s and "(Table" not in s and re.search(r"\b[A-Za-z]{3,}\b", s):
            return True
        return False
    m = ARABIC_HEADING_RE.match(s)
    if m:
        num_str = m.group(1)
        rest = m.group(2).strip()
        first_num = int(num_str.split(".")[0]) if num_str.split(".")[0].isdigit() else 0
        if num_str.startswith("0") or first_num >= 1900 or ZH_DATE_COUNTER_RE.match(rest):
            return False
        if "." not in num_str and first_num >= 15:
            return False
        cjk_cnt = sum(1 for c in rest if "\u4e00" <= c <= "\u9fff")
        if cjk_cnt >= 8 and (len(rest) > 26 or re.search(r"[，。；！？]", rest) or rest.endswith(("的", "了", "着", "和", "与"))):
            return False
        first_tok = rest.split()[0] if rest.split() else ""
        if PROSE_UNIT_AFTER_NUM_RE.match(first_tok):
            return False
        if len(rest.split()) > 10 or rest.endswith((",", ";")):
            return False
        if re.search(r"\((?:Fig\.?|Table)\b", rest, re.I):
            return False
        return True
    return False


def _find_source_files(case_data: dict[str, Any], case_dir: Path, explicit_input: Path | None) -> list[Path]:
    found: list[Path] = []
    raw_items: list[str] = []
    if explicit_input and explicit_input.is_file():
        found.append(explicit_input)
    for key in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path", "document_path"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            raw_items.append(val.strip())
    for lkey in ("papers", "documents", "files", "materials", "sources", "inputs", "pdf_paths"):
        lval = case_data.get(lkey)
        if isinstance(lval, list):
            for it in lval:
                if isinstance(it, str) and it.strip():
                    raw_items.append(it.strip())
                elif isinstance(it, dict):
                    for dk in ("path", "pdf_path", "source_path", "text_path", "file_path"):
                        dv = it.get(dk)
                        if isinstance(dv, str) and dv.strip():
                            raw_items.append(dv.strip())
    for raw in raw_items:
        p = Path(raw)
        if not p.is_absolute():
            rel = case_dir / p
            p = rel if rel.exists() else (Path("/input") / p if (Path("/input") / p).exists() else rel)
        if p.is_file() and p not in found:
            found.append(p)
    if not found and case_dir.is_dir():
        skip_names = {"task.md", "case.json", "result.json", "segments.json", "glossary_draft.json"}
        for ext in ("*.pdf", "*.md", "*.txt"):
            for p in sorted(case_dir.rglob(ext)):
                if p.name not in skip_names and p not in found:
                    found.append(p)
    return found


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
            kind = tagged[-1][0]
        tagged.append((kind, raw))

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
    return "".join(parts).rstrip()


def _detect_running_headers_footers(pages_lines: list[list[str]]) -> set[str]:
    if len(pages_lines) < 3:
        return set()
    norm_counts: Counter[str] = Counter()
    for lines in pages_lines:
        non_empty = [ln.strip() for ln in lines if ln.strip()]
        edge_lines = non_empty[:2] + non_empty[-2:]
        seen_on_page: set[str] = set()
        for ln in edge_lines:
            if len(ln) > 120:
                continue
            norm = re.sub(r"\d+", "#", _plain_text(ln))
            if norm not in seen_on_page:
                seen_on_page.add(norm)
                norm_counts[norm] += 1
    threshold = max(3, len(pages_lines) // 3)
    return {norm for norm, cnt in norm_counts.items() if cnt >= threshold}


def _strip_headers_footers(text: str, repeated_norms: set[str], page_num: int = 0) -> str:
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


def _extract_fitz_page_text(page: Any) -> str:
    pw = float(page.rect.width or 1.0)
    ph = float(page.rect.height or 1.0)
    pdict = page.get_text("dict") or {}
    blocks_meta: list[dict[str, Any]] = []
    deferred_footnotes: list[dict[str, Any]] = []
    seen_zh_footer_meta = False
    for blk in pdict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        bx0, by0, bx1, by1 = blk.get("bbox", (0.0, 0.0, 0.0, 0.0))
        lns: list[str] = []
        for ln in blk.get("lines", []):
            dir_vec = ln.get("dir", (1.0, 0.0))
            if abs(float(dir_vec[1])) > 0.7:
                continue
            ft = _format_dict_line(ln.get("spans", []))
            if ft.strip():
                lns.append(ft.rstrip())
        if not lns:
            continue
        btxt = "\n".join(lns)
        bplain = _plain_text(btxt).strip()
        # Drop isolated running page-number blocks at the extreme top or bottom margins
        if (by1 <= ph * 0.085 or by0 >= ph * 0.915) and re.fullmatch(r"[-–—\s]*\d(?:\s*\d){0,3}[-–—\s]*", bplain):
            continue
        # Defer bottom-of-page footnote/metadata blocks after column prose so they don't split left->right reading flow
        is_footer_meta = bool(re.match(r"^(?:【(?:收稿日期|基金项目|作者简介|通讯作者|修回日期)】|\^\{?[a-z]\)\})", btxt.strip()))
        is_footer_cont = seen_zh_footer_meta and by0 >= ph * 0.84 and by1 <= ph * 0.92 and len(bplain) <= 80
        if by0 >= ph * 0.78 and (is_footer_meta or is_footer_cont):
            if re.match(r"^【(?:收稿日期|基金项目|作者简介|通讯作者|修回日期)】", btxt.strip()):
                seen_zh_footer_meta = True
            deferred_footnotes.append({"bbox": (float(bx0), float(by0), float(bx1), float(by1)), "text": btxt})
            continue
        blocks_meta.append({"bbox": (float(bx0), float(by0), float(bx1), float(by1)), "text": btxt})
    if not blocks_meta:
        if deferred_footnotes:
            return "\n\n".join(b["text"] for b in deferred_footnotes)
        return (page.get_text("text") or "").strip()
    wide = [b for b in blocks_meta if b["bbox"][0] < pw * 0.35 and b["bbox"][2] > pw * 0.65]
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


def _looks_garbled_page(txt: str) -> bool:
    """Detect corrupted PDF text layers containing raw PDF operators or symbol/replacement spam."""
    s = txt.strip()
    if len(s) < 10:
        return False
    if re.search(r"/F\d+\s+\d+(?:\.\d+)?\s+Tf\b", s):
        return True
    if len(re.findall(r"\b(?:Tj|TJ|Td|Tm|Tf|Tw|Tc)\b", s)) >= 3:
        return True
    if len(re.findall(r"(?:###|@@@|\$\$\$|%%%|···)", s)) >= 3:
        return True
    bad_chars = sum(1 for ch in s if ch == "\ufffd" or ord(ch) < 9 or (14 <= ord(ch) < 32))
    if bad_chars / len(s) > 0.05:
        return True
    spam_chars = sum(1 for ch in s if ch in "#@$%·\ufffd")
    if spam_chars / len(s) > 0.15:
        return True
    return False


def _load_pages(src_path: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    uncertainty: list[dict[str, Any]] = []
    if src_path.suffix.lower() != ".pdf":
        text = src_path.read_text(encoding="utf-8", errors="replace")
        chunks = [c.strip() for c in re.split(r"\[\[p\.(\d+)\]\]", text)]
        pages: list[dict[str, Any]] = []
        if "[[p." in text:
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
        raw_texts: list[str] = []
        has_tess = bool(shutil.which("tesseract"))
        for i, p in enumerate(doc, start=1):
            txt = _extract_fitz_page_text(p)
            if len(txt.strip()) < 15 and has_tess and i <= 12:
                try:
                    img_bytes = p.get_pixmap(dpi=160).tobytes("png")
                    proc = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng"], input=img_bytes, capture_output=True, check=False)
                    if proc.returncode == 0 and proc.stdout.decode("utf-8", errors="replace").strip():
                        txt = proc.stdout.decode("utf-8", errors="replace").strip()
                        uncertainty.append({"page": i, "issue": "ocr_derived", "detail": f"Page {i} recovered via tesseract OCR."})
                except Exception:
                    pass
            if len(txt.strip()) < 15:
                uncertainty.append({"page": i, "issue": "sparse_or_image_page", "detail": f"Page {i} has minimal text layer."})
            elif _looks_garbled_page(txt):
                uncertainty.append({"page": i, "issue": "garbled_or_mojibake_text", "detail": f"Page {i} text layer appears corrupted or mojibake."})
            raw_texts.append(txt.strip())
        repeated_norms = _detect_running_headers_footers([t.splitlines() for t in raw_texts])
        pages = [{"page": i + 1, "text": _strip_headers_footers(t, repeated_norms, page_num=i + 1).strip()} for i, t in enumerate(raw_texts)]
        return pages, "fitz", uncertainty
    except Exception:
        pass

    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src_path), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            raw_pages = proc.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            repeated_norms = _detect_running_headers_footers([t.splitlines() for t in raw_pages])
            return [{"page": i + 1, "text": _strip_headers_footers(txt, repeated_norms, page_num=i + 1).strip()} for i, txt in enumerate(raw_pages)], "pdftotext", uncertainty

    uncertainty.append({"page": None, "issue": "pdf_backend_missing", "detail": "No fitz or pdftotext available."})
    return [], "none", uncertainty


def extract_invariants(text: str) -> dict[str, Any]:
    nums = [m.group(0).strip() for m in NUM_UNIT_RE.finditer(text) if any(ch.isdigit() for ch in m.group(0))]
    cites = ["".join(g for g in m) if isinstance(m, tuple) else m for m in CITE_RE.findall(text)]
    # Normalize captured superscript citation groups into ^{...} markers
    norm_cites: list[str] = []
    for m in CITE_RE.finditer(text):
        tok = m.group(2) or m.group(3)
        norm_cites.append(f"^{{{tok}}}" if tok else m.group(1))
    labels = REF_LABEL_RE.findall(text)
    negs = NEG_RE.findall(text)
    chems = extract_chemical_formulas(text)
    return {
        "numbers_units": nums[:30],
        "chemical_formulas": chems[:20],
        "citations": norm_cites[:20],
        "labels": labels[:20],
        "negation_count": len(negs),
        "negation_cues": negs[:10],
    }


def _clean_page_text(raw_text: str, page_no: int) -> str:
    normed = _normalize_zh_split_labels(raw_text)
    lines = normed.splitlines()
    while lines and lines[0].strip() == str(page_no):
        lines.pop(0)
    while lines and lines[-1].strip() == str(page_no):
        lines.pop()
    cleaned_lines = [ln for ln in lines if not ARXIV_STAMP_RE.match(ln.strip()) and not MASTHEAD_RE.match(ln.strip())]
    joined = "\n".join(cleaned_lines)
    joined = re.sub(r"-\s*\n\s*", "", joined)
    joined = LONE_MARKER_MERGE_RE.sub(r"\1 \2", joined)
    # Merge wrapped 2-line ALL-CAPS headings (e.g. 'III. EXTRACTED QUANTITIES AND THE LIMITS OF' + 'PARAMETRIZATION')
    merged_lines = joined.splitlines()
    rebuilt: list[str] = []
    idx = 0
    while idx < len(merged_lines):
        cur = merged_lines[idx].strip()
        pcur = _plain_text(cur)
        letters = [c for c in pcur if c.isalpha()]
        is_all_caps = bool(letters) and (sum(1 for c in letters if c.isupper()) / len(letters)) >= 0.75
        dangling = pcur.rstrip().upper().endswith((" OF", " THE", " TO", " AND", " IN", " FOR", " ON", " WITH", " FROM"))
        if _is_heading_line(pcur) and (is_all_caps or dangling) and idx + 1 < len(merged_lines):
            nxt = merged_lines[idx + 1].strip()
            pnxt = _plain_text(nxt)
            caps_m = re.match(r"^([A-Z][A-Z0-9\s\-–/:,]{1,50}?)(?:\s+([A-Z][a-z].*)|\s*$)", pnxt)
            if caps_m and (dangling or len(caps_m.group(1).split()) >= 2) and not CAPTION_START_RE.match(pnxt):
                rebuilt.append(f"{cur} {caps_m.group(1).strip()}")
                if caps_m.group(2):
                    rebuilt.append(nxt[len(caps_m.group(1)):].strip())
                idx += 2
                continue
        rebuilt.append(merged_lines[idx])
        idx += 1
    return "\n".join(rebuilt)


def _merge_intra_page_paras(paras: list[str], is_p1: bool, in_refs: bool) -> list[str]:
    """Merge PDF line-fragment blocks on the same page into coherent paragraphs."""
    if not paras or in_refs:
        return paras
    merged: list[str] = []
    seen_body_cue = not is_p1
    for blk in paras:
        clean = re.sub(r"\s+", " ", blk).strip()
        if not clean:
            continue
        pclean = _plain_text(clean)
        if re.match(r"^(?:\[\d{1,3}\]|\^\{\d{1,3}\}[A-Z]\.|\d{1,3}\s+[A-Z]\.)", clean):
            merged.append(clean)
            continue
        is_abs_lead = bool(re.match(r"^(?:[【［]?\s*摘\s*要\s*[】］]?\s*[:：]|Abstract\s*[:：.—-])", pclean, re.I))
        if _is_heading_line(clean) or CAPTION_START_RE.match(pclean) or (META_LINE_RE.match(pclean) and not is_abs_lead) or PRL_RUNIN_RE.match(pclean):
            if re.search(r"^(?:摘要|Abstract|[一二三四五六七八九十]+|1[\.\s]+|I\.)", pclean, re.I):
                seen_body_cue = True
            merged.append(clean)
            continue
        if is_abs_lead:
            seen_body_cue = True
            merged.append(clean)
            continue
        cjk_n = sum(1 for c in pclean if "\u4e00" <= c <= "\u9fff")
        if is_p1 and not seen_body_cue and len(pclean) < 85:
            merged.append(clean)
            continue
        seen_body_cue = True
        if not merged:
            merged.append(clean)
            continue
        prev = merged[-1]
        pprev = _plain_text(prev)
        prev_is_abs = bool(re.match(r"^(?:[【［]?\s*摘\s*要\s*[】］]?\s*[:：]|Abstract\s*[:：.—-])", pprev, re.I))
        if _is_heading_line(prev) or CAPTION_START_RE.match(pprev) or (META_LINE_RE.match(pprev) and not prev_is_abs) or re.match(r"^(?:\[\d{1,3}\]|\^\{\d{1,3}\}[A-Z]\.|\d{1,3}\s+[A-Z]\.)", prev):
            merged.append(clean)
            continue
        if prev_is_abs and cjk_n >= 6 and not prev.endswith(("。", "！", "？")):
            merged[-1] = f"{prev}{clean}"
            continue
        if prev_is_abs and cjk_n >= 6 and len(prev) + len(clean) <= 600 and not re.match(r"^(?:关键词|中图分类号)", pclean):
            merged[-1] = f"{prev}{clean}"
            continue
        if is_p1 and len(pprev) < 85 and not re.search(r"[，。；,.;]$", pprev) and cjk_n > 0 and sum(1 for c in pprev if "\u4e00" <= c <= "\u9fff") < 18:
            merged.append(clean)
            continue
        cap_lim = 600 if cjk_n >= 8 else 1200
        if len(prev) + len(clean) > cap_lim:
            merged.append(clean)
            continue
        if prev.endswith((".", "!", "?", "。", "！", "？")) and (cjk_n >= 8 or len(prev) >= 200):
            merged.append(clean)
            continue
        sep = "" if (cjk_n >= 6 and sum(1 for c in pprev if "\u4e00" <= c <= "\u9fff") >= 6) else " "
        merged[-1] = f"{prev}{sep}{clean}"
    return merged


def build_segments(pages: list[dict[str, Any]], max_chars: int = 1200) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    current_section = "Opening"
    in_references = False
    seen_refs_once = False
    explicit_refs_heading = False
    total_pages = len(pages)
    for p in pages:
        pno = p["page"]
        clean_p = _clean_page_text(p["text"], pno)
        raw_paras = [blk.strip() for blk in re.split(r"\n\s*\n", clean_p) if blk.strip()]
        # Split fused inline footnotes/AIP reference starts out of trailing prose blocks
        expanded_raw: list[str] = []
        for blk in raw_paras:
            parts = re.split(r"(?<=[\.\?!。])\s+(?=(?:\^\{1\}[A-Z]\.\s+[A-Z]|【(?:收稿日期|基金项目|作者简介)】|\^\{?a\)\}These\s+authors))", blk)
            for pt in parts:
                if pt.strip():
                    expanded_raw.append(pt.strip())
        paras: list[str] = []
        for blk in expanded_raw:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            has_inline_split = len(lines) > 1 and any(
                _is_heading_line(ln) or CAPTION_START_RE.match(_plain_text(ln)) or PRL_RUNIN_RE.match(_plain_text(ln)) or META_LINE_RE.match(_plain_text(ln)) or re.match(r"^(?:\[\d{1,3}\]|\^\{\d{1,3}\}[A-Z]\.|\d{1,3}\s+[A-Z]\.)", ln)
                for ln in lines
            )
            if has_inline_split or len(blk) > max_chars:
                buf: list[str] = []
                cur_len = 0
                for ln in lines:
                    pln = _plain_text(ln)
                    if _is_heading_line(ln) or META_LINE_RE.match(pln):
                        if buf:
                            paras.append(" ".join(buf))
                            buf, cur_len = [], 0
                        paras.append(ln)
                        continue
                    if CAPTION_START_RE.match(pln) or PRL_RUNIN_RE.match(pln) or re.match(r"^(?:\[\d{1,3}\]|\^\{\d{1,3}\}[A-Z]\.|\d{1,3}\s+[A-Z]\.)", ln):
                        if buf:
                            paras.append(" ".join(buf))
                            buf, cur_len = [], 0
                        buf.append(ln)
                        cur_len = len(ln)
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

        paras = _merge_intra_page_paras(paras, is_p1=(pno == 1), in_refs=in_references)

        for para in paras:
            first_line = para.splitlines()[0].strip()
            clean_para = re.sub(r"\s+", " ", para).strip()
            if not clean_para:
                continue
            plain_para = _plain_text(clean_para)

            if not in_references and total_pages >= 2 and pno >= max(2, int(total_pages * 0.45)):
                if PRL_REF_START_RE.match(plain_para) or AIP_REF_START_RE.match(clean_para) or (
                    seen_refs_once and re.match(r"^\[\d{1,3}\]\s+[A-Z\u4e00-\u9fff]", plain_para) and re.search(r"\b(?:19|20)\d{2}\b", plain_para)
                ):
                    in_references = True
                    seen_refs_once = True
                    current_section = "References"

            is_heading = _is_heading_line(clean_para) or (len(clean_para) < 90 and _is_heading_line(first_line))
            is_caption = bool(CAPTION_START_RE.match(plain_para))
            starts_ref_key = bool(re.match(r"^(?:\[\d{1,3}\]|\^\{\d{1,3}\}[A-Z]\.)", clean_para))
            prl_m = None if (is_heading or is_caption or starts_ref_key) else PRL_RUNIN_RE.match(plain_para)
            if is_heading:
                current_section = clean_para[:100]
                if REF_SECTION_RE.match(plain_para):
                    in_references = True
                    seen_refs_once = True
                    explicit_refs_heading = True
                elif in_references and (NON_BODY_SECTION_RE.match(plain_para) or re.match(r"^(?:End\s+Matter|Appendix)", plain_para, re.I)):
                    in_references = False
                    explicit_refs_heading = False
            elif prl_m and len(prl_m.group(1).split()) <= 8:
                in_references = False
                explicit_refs_heading = False
                current_section = prl_m.group(1).strip()[:100]
            elif in_references and not explicit_refs_heading and not starts_ref_key:
                if re.match(r"^(?:\d+\s+)?[a-z]", plain_para) or (
                    re.match(r"^(?:We|In|Here|This|The|For|As|By|Thus|Hence)\b", plain_para)
                    and not re.search(r"\b(?:19|20)\d{2}\b", plain_para)
                ):
                    in_references = False

            # Cross-page continuation join: previous segment ended mid-sentence & current starts lowercase/continuation
            if (
                segments
                and not is_heading
                and not is_caption
                and not in_references
                and not prl_m
                and not segments[-1]["is_heading"]
                and not segments[-1]["is_caption"]
                and not segments[-1].get("is_reference")
                and segments[-1]["page"] == pno - 1
                and not segments[-1]["source_text"].endswith((".", "!", "?", "。", "！", "？", ":", "："))
                and (clean_para[0].islower() or clean_para[0] in (",", ";", ")") or ("\u4e00" <= clean_para[0] <= "\u9fff" and sum(1 for c in clean_para if "\u4e00" <= c <= "\u9fff") >= 6))
            ):
                sep_cp = "" if ("\u4e00" <= clean_para[0] <= "\u9fff" and "\u4e00" <= segments[-1]["source_text"][-1] <= "\u9fff") else " "
                joined = segments[-1]["source_text"] + sep_cp + clean_para
                segments[-1]["source_text"] = joined
                segments[-1]["page_range"] = [segments[-1]["page"], pno]
                segments[-1]["cross_page_joined"] = True
                segments[-1]["invariants"] = extract_invariants(joined)
                continue

            is_ref_seg = in_references and not is_heading
            if is_ref_seg:
                seen_refs_once = True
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
                    "is_reference": is_ref_seg,
                    "source_text": clean_para,
                    "invariants": extract_invariants(clean_para),
                }
            )
    return segments


def _clean_acronym_phrase(raw_full: str, acr: str) -> str | None:
    words = raw_full.strip().split()
    while words and words[0].lower() in STOPWORDS:
        words.pop(0)
    if len(words) < 2:
        return None
    acr_caps = [ch for ch in acr if ch.isupper()]
    if len(acr_caps) < 2 or acr in ROMAN_NUMERALS:
        return None
    # Trim prefix words before the first word matching acr_caps[0], if >= 2 words remain
    for pos, w in enumerate(words):
        sub_inits = [sw[0].upper() for sw in re.split(r"[-/]", w) if sw and sw[0].isalpha()]
        if acr_caps[0] in sub_inits and len(words) - pos >= 2:
            words = words[pos:]
            break
    # Collect word and hyphen-subword initials in order
    initials: list[str] = []
    for w in words:
        subwords = [sw for sw in re.split(r"[-/]", w) if sw]
        for sw in subwords:
            if sw[0].isalpha():
                initials.append(sw[0].upper())
    # Verify at least 2 uppercase acronym letters appear in order among word initials
    matched = 0
    idx = 0
    for cap in acr_caps:
        while idx < len(initials) and initials[idx] != cap:
            idx += 1
        if idx < len(initials):
            matched += 1
            idx += 1
    if matched < 2:
        return None
    return " ".join(words)


def _is_clean_lower_phrase(ph: str) -> bool:
    ws = ph.split()
    if len(ws) < 2 or len(ws) > 3:
        return False
    if ws[0] in LOWER_NOISE_WORDS or ws[-1] in LOWER_NOISE_WORDS:
        return False
    if any(w in {"et", "al", "show", "shows", "find", "using", "used", "such", "also", "when", "where", "which", "this", "that", "these", "those", "both", "each", "more", "than", "well", "can", "may"} for w in ws):
        return False
    if all(len(w) <= 3 for w in ws):
        return False
    return True


def _looks_like_author_name(phrase: str, surrounding: str) -> bool:
    if phrase in CAP_TERM_NOISE:
        return True
    if all(len(w) <= 2 for w in phrase.split()):
        return True
    if any(cue in phrase for cue in ("Institute", "University", "Department", "Laboratory", "College", "Foundation", "Journal", "Review", "Letters", "Physics", "Optics")):
        return True
    if re.search(re.escape(phrase) + r"\s*(?:,?\s*\d|et\s+al\.|and\s+[A-Z]|:)", surrounding):
        return True
    if re.search(r"[A-Z]\.\s*" + re.escape(phrase), surrounding):
        return True
    return False


def extract_glossary_candidates(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    acronyms: dict[str, dict[str, Any]] = {}
    cap_counts: Counter[str] = Counter()
    cap_first_page: dict[str, int] = {}
    chem_counts: Counter[str] = Counter()
    chem_first_page: dict[str, int] = {}
    hyphen_counts: Counter[str] = Counter()
    hyphen_first_page: dict[str, int] = {}
    lower_counts: Counter[str] = Counter()
    lower_first_page: dict[str, int] = {}
    zh_kw_entries: dict[str, dict[str, Any]] = {}
    zh_bi_entries: dict[str, dict[str, Any]] = {}
    zh_quoted_counts: Counter[str] = Counter()
    zh_quoted_page: dict[str, int] = {}

    for seg in segments:
        txt = seg["source_text"]
        ptxt = _plain_text(txt)
        sec = seg.get("section", "")
        if seg.get("is_reference") or NON_BODY_SECTION_RE.match(sec) or re.match(r"^(?:\[\d+\]|\^\{?\d+\}?[A-Z]\.|\d{1,3}\s+[A-Z]\.)", txt):
            continue
        is_opening_meta = (sec == "Opening" and seg.get("page") == 1 and len(ptxt) < 120 and not re.search(r"^(?:摘要|Abstract)", ptxt, re.I))

        # 1. English Full Name (ACR)
        for raw_full, acr in ACRONYM_RE.findall(ptxt):
            cleaned = _clean_acronym_phrase(raw_full, acr)
            if not cleaned:
                continue
            acronyms.setdefault(
                acr,
                {"term": cleaned, "acronym": acr, "target_term": "", "first_page": seg["page"], "count": 0, "locked": False},
            )
            acronyms[acr]["count"] += 1

        # 2. Chinese explicit 关键词 + inline bilingual term pairs 中文（English）
        kw_m = ZH_KW_RE.match(ptxt)
        if kw_m:
            raw_kws = re.split(r"[；;、,，]+", kw_m.group(1).strip().rstrip("。.;"))
            for kw in raw_kws:
                kw = kw.strip()
                if 2 <= len(kw) <= 18 and kw not in zh_kw_entries:
                    zh_kw_entries[kw] = {"term": kw, "acronym": "", "target_term": "", "first_page": seg["page"], "count": 1, "locked": False}
        for zh_t, en_t in ZH_BILINGUAL_RE.findall(ptxt):
            if en_t.strip().lower() not in {"fig", "table", "eq"} and zh_t not in zh_bi_entries:
                zh_bi_entries[zh_t] = {"term": zh_t, "acronym": "", "target_term": en_t.strip(), "first_page": seg["page"], "count": 1, "locked": False}
        for zq in ZH_QUOTED_TERM_RE.findall(ptxt):
            if zq not in ZH_DOMAIN_STOP:
                zh_quoted_counts[zq] += 1
                zh_quoted_page.setdefault(zq, seg["page"])

        if is_opening_meta:
            continue

        # 3. Chemical formulas & hyphenated named laws/models
        for cf in extract_chemical_formulas(txt):
            chem_counts[cf] += 1
            chem_first_page.setdefault(cf, seg["page"])
        for hm in HYPHEN_NAMED_RE.findall(ptxt):
            hyphen_counts[hm] += 1
            hyphen_first_page.setdefault(hm, seg["page"])

        # 4. Title-case non-author domain phrases
        for m in CAP_TERM_RE.findall(ptxt):
            if len(m) >= 5 and not _looks_like_author_name(m, ptxt):
                cap_counts[m] += 1
                cap_first_page.setdefault(m, seg["page"])

        # 5. High-frequency lowercase technical bigrams/trigrams
        for lm in LOWER_PHRASE_RE.findall(ptxt):
            if _is_clean_lower_phrase(lm):
                lower_counts[lm] += 1
                lower_first_page.setdefault(lm, seg["page"])

    entries: list[dict[str, Any]] = []
    seen_lower: set[str] = set()

    def _add(item: dict[str, Any]) -> None:
        k = item["term"].lower()
        if k not in seen_lower:
            seen_lower.add(k)
            entries.append(item)

    for e in sorted(acronyms.values(), key=lambda x: (-x["count"], x["first_page"] or 999)):
        _add(e)
    for e in zh_kw_entries.values():
        _add(e)
    for e in zh_bi_entries.values():
        _add(e)
    for term, cnt in chem_counts.most_common(12):
        if cnt >= 2:
            _add({"term": term, "acronym": "", "target_term": term, "first_page": chem_first_page.get(term), "count": cnt, "locked": False})
    for term, cnt in hyphen_counts.most_common(10):
        if cnt >= 2:
            _add({"term": term, "acronym": "", "target_term": "", "first_page": hyphen_first_page.get(term), "count": cnt, "locked": False})
    for term, cnt in zh_quoted_counts.most_common(12):
        if cnt >= 2:
            _add({"term": term, "acronym": "", "target_term": "", "first_page": zh_quoted_page.get(term), "count": cnt, "locked": False})
    for term, cnt in cap_counts.most_common(20):
        if cnt >= 2:
            _add({"term": term, "acronym": "", "target_term": "", "first_page": cap_first_page.get(term), "count": cnt, "locked": False})
    for term, cnt in lower_counts.most_common(30):
        if cnt >= 4:
            # Skip sub-bigram shadowed by a longer trigram or acronym expansion with equal/higher count
            if any(term != k and term in k for k in list(seen_lower)):
                continue
            _add({"term": term, "acronym": "", "target_term": "", "first_page": lower_first_page.get(term), "count": cnt, "locked": False})
    return entries[:60]


def _normalize_contract_dict(raw_contract: Any) -> dict[str, Any]:
    if isinstance(raw_contract, dict):
        fields = raw_contract.get("fields")
        if isinstance(fields, list) and len(raw_contract) <= 2:
            out: dict[str, Any] = {}
            for item in fields:
                if isinstance(item, str) and item.strip():
                    out[item.strip()] = ""
                elif isinstance(item, dict):
                    k = item.get("name") or item.get("key") or item.get("field")
                    if isinstance(k, str) and k.strip():
                        out[k.strip()] = ""
            if out:
                return out
        return raw_contract
    if isinstance(raw_contract, list):
        out = {}
        for item in raw_contract:
            if isinstance(item, str) and item.strip():
                out[item.strip()] = ""
            elif isinstance(item, dict):
                k = item.get("name") or item.get("key") or item.get("field")
                if isinstance(k, str) and k.strip():
                    out[k.strip()] = ""
        return out
    return {}


def _write_translation_plan_md(
    work_dir: Path,
    case_data: dict[str, Any],
    pages: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    glossary: list[dict[str, Any]],
    uncertainty: list[dict[str, Any]],
) -> None:
    ckeys = list(_normalize_contract_dict(case_data.get("output_contract")).keys())
    secs = list(dict.fromkeys(str(s.get("section", "")) for s in segments if s.get("section")))
    lines = [
        "# Translation Plan & Glossary Digest",
        f"- **Pages:** {len(pages)} | **Segments:** {len(segments)} | **Glossary Candidates:** {len(glossary)} | **Uncertainty Flags:** {len(uncertainty)}",
        f"- **Declared `output_contract` keys:** `{ckeys}`",
        f"- **Sections ({len(secs)}):** {secs[:12]}",
    ]
    if glossary:
        lines.append("- **Top Glossary Candidates (lock in `/app/work/glossary_locked.json`):**")
        for g in glossary[:12]:
            lines.append(f"  - `{g.get('term')}` ({g.get('acronym') or '-'}) p.{g.get('first_page')} count={g.get('count')}")
    (work_dir / "translation_plan.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _export_bilingual_files(output_dir: Path, result: dict[str, Any]) -> None:
    pairs = result.get("bilingual_pairs") if isinstance(result.get("bilingual_pairs"), list) else []
    glossary = result.get("glossary") if isinstance(result.get("glossary"), list) else []
    (output_dir / "glossary.json").write_text(json.dumps(glossary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not pairs:
        return
    bi_lines = ["# Bilingual Aligned Translation", "", "| seg_id | page | section | source_text | target_text | basis |", "|---|---|---|---|---|---|"]
    tr_lines = ["# Translated Document", ""]
    last_sec = ""
    for p in pairs:
        if not isinstance(p, dict):
            continue
        sid = str(p.get("seg_id", ""))
        pg = str(p.get("page_range") or p.get("page") or "")
        sec = str(p.get("section", ""))
        src = str(p.get("source_text", "")).replace("|", "\\|").replace("\n", " ")
        tgt_raw = str(p.get("target_text") or "").strip()
        tgt = tgt_raw.replace("|", "\\|").replace("\n", " ")
        basis = str(p.get("translation_basis", "")).replace("|", "\\|")
        bi_lines.append(f"| {sid} | {pg} | {sec} | {src} | {tgt} | {basis} |")
        if tgt_raw:
            if sec and sec != last_sec:
                tr_lines.append(f"\n## {sec}\n")
                last_sec = sec
            tr_lines.append(f"[[{sid} p.{pg}]] {tgt_raw}\n")
    (output_dir / "bilingual.md").write_text("\n".join(bi_lines) + "\n", encoding="utf-8")
    (output_dir / "translated.md").write_text("\n".join(tr_lines).strip() + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment paper and extract translation glossary/invariants.")
    parser.add_argument("--mode", choices=("prepare", "export"), default="prepare")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None, help="Optional explicit PDF/text source")
    parser.add_argument("--glossary", type=Path, default=None, help="Optional locked glossary JSON during export.")
    parser.add_argument("--draft", type=Path, default=None, help="Optional JSON of custom output_contract values.")
    parser.add_argument("--status", choices=("completed", "partial"), default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--result", type=Path, default=None)
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    if args.mode == "export":
        res_path = args.result or (args.output_dir / "result.json")
        if not res_path.is_file():
            print(json.dumps({"ok": False, "error": f"Missing result.json: {res_path}"}))
            return 1
        result = json.loads(res_path.read_text(encoding="utf-8"))
        gloss_path = args.glossary or (args.work_dir / "glossary_locked.json")
        if gloss_path.is_file():
            result["glossary"] = json.loads(gloss_path.read_text(encoding="utf-8"))
        if args.draft and args.draft.is_file():
            draft_obj = json.loads(args.draft.read_text(encoding="utf-8"))
            if isinstance(draft_obj, dict):
                for dk, dv in draft_obj.items():
                    if dv not in ("", None):
                        result[dk] = dv
        contract = _normalize_contract_dict(case_data.get("output_contract"))
        pairs = result.get("bilingual_pairs") or []
        tr_joined = "\n\n".join(str(p.get("target_text") or "").strip() for p in pairs if isinstance(p, dict) and str(p.get("target_text") or "").strip())
        for alias_k in ("translations", "translated_segments"):
            if alias_k in contract and not result.get(alias_k) and pairs:
                result[alias_k] = pairs
        for alias_t in ("translated_text", "translation", "target_text"):
            if alias_t in contract and not str(result.get(alias_t) or "").strip() and tr_joined:
                result[alias_t] = tr_joined
        if args.status:
            result["status"] = args.status
        elif result.get("status") == "in_progress":
            has_untrans = any(not str(p.get("target_text") or "").strip() or str(p.get("target_text") or "").strip().startswith("[UNTRANSLATED") for p in pairs if isinstance(p, dict))
            result["status"] = "partial" if has_untrans else "completed"
        records = result.get("change_records") if isinstance(result.get("change_records"), list) else []
        records.append({
            "step": "export_bilingual",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Exported {len(pairs)} bilingual pairs (status={result.get('status')}).",
        })
        result["change_records"] = records
        res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        _export_bilingual_files(args.output_dir, result)
        print(f"Exported bilingual deliverables ({len(pairs)} pairs, status={result.get('status')}) -> {res_path}")
        return 0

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
    _write_translation_plan_md(args.work_dir, case_data, pages, segments, glossary, uncertainty)

    # Preserve all output_contract keys
    result: dict[str, Any] = {}
    contract = _normalize_contract_dict(case_data.get("output_contract"))
    for k, v in contract.items():
        result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    # This is an intermediate draft, never a valid final deliverable.  The
    # strict verifier rejects this state until the agent supplies translations
    # and explicitly chooses completed/partial.
    result["status"] = "in_progress"
    result["sources"] = [{"path": str(s), "backend": backend, "pages": len(pages)} for s in sources]
    result["glossary"] = glossary
    result["bilingual_pairs"] = [
        {
            "seg_id": s["seg_id"],
            "page": s["page"],
            "page_range": s["page_range"],
            "section": s["section"],
            "source_text": s["source_text"],
            "target_text": s["source_text"] if s.get("is_reference") else "",
            "translation_basis": "preserve_reference_verbatim" if s.get("is_reference") else "pending_agent_translation",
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
