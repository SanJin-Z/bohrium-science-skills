#!/usr/bin/env python3
"""Shared stdlib-only parsing, multi-source fusion, citation indexing, and contract helpers for writing-08."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import time
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

UNALIGNED_ANCHORS = {"", "pending", "tbd", "todo", "unverified", "none", "n/a"}

PLACEHOLDER_VALUES = {
    "tbd",
    "todo",
    "pending",
    "n/a",
    "[translation_pending]",
    "[pending]",
    "placeholder",
    "...",
}

CONTRACT_ALIASES: dict[str, list[str]] = {
    "introduction_text": ["introduction", "intro_text", "intro"],
    "related_work_text": ["related_work", "literature_review", "related_works"],
    "synthesis_matrix": ["literature_matrix", "comparison_matrix", "related_work_groups"],
    "research_gaps": ["gaps", "identified_gaps"],
    "contributions": ["contribution_list", "claims"],
    "citation_map": ["references", "bibliography", "citations"],
}

COMBINED_PROSE_KEYS = ("draft_text", "manuscript_text", "revised_manuscript")

BIB_HEADER_KEYS = {
    "title",
    "author",
    "authors",
    "year",
    "doi",
    "ref_id",
    "id",
    "key",
    "venue",
    "journal",
    "booktitle",
    "method_family",
    "group",
    "limitation",
    "limitations",
    "problem_setting",
    "data_and_eval",
    "conclusion",
    "applicability",
}

ANCHOR_PATTERNS = [
    re.compile(r"\b(Section|Sec\.?|Table|Tab\.?|Figure|Fig\.?|Algorithm|Alg\.?|Appendix|App\.?|Equation|Eq\.?)\s+([A-Za-z]?\d+(?:\.\d+)*)\b"),
    re.compile(r"(第\s*\d+(?:\.\d+)*\s*[章节条]|表\s*\d+(?:\.\d+)*|图\s*\d+(?:\.\d+)*|算法\s*\d+|附录\s*[A-Za-z\d]+)"),
]

LATEX_ACCENT_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\{\\['´`^~\"=.uvHtcdb]\s*\{?([A-Za-z])\}?\}|\\['`^~\"=]\s*\{?([A-Za-z])\}?"), r"\1\2"),
    (re.compile(r"\{\\c\s*\{?([CcSsTt])\}?\}|\\c\s*\{?([CcSsTt])\}?"), r"\1\2"),
    (re.compile(r"\\o\b"), "o"),
    (re.compile(r"\\O\b"), "O"),
    (re.compile(r"\\aa\b"), "a"),
    (re.compile(r"\\AA\b"), "A"),
    (re.compile(r"\\ae\b"), "ae"),
    (re.compile(r"\\AE\b"), "AE"),
    (re.compile(r"\\ss\b"), "ss"),
    (re.compile(r"\\l\b"), "l"),
    (re.compile(r"\\L\b"), "L"),
]

COMPOUND_PREFIXES = {
    "van", "von", "der", "den", "de", "la", "le", "del", "della", "di", "da", "dos", "das", "el", "al", "bin", "ibn", "st", "st."
}

BIB_AT_RE = re.compile(r"@([A-Za-z]+)\s*([{(])")
BIB_FIELD_RE = re.compile(r"([A-Za-z][A-Za-z0-9_:-]*)\s*=\s*")
NON_BIB_STEM_RE = re.compile(r"(?:experiment|ablation|metric|benchmark|result|score|hyperparam|our_work|readme|method)", re.I)


def read_text_safe(path: Path) -> tuple[str, list[str]]:
    """Read text file trying utf-8-sig, utf-8, gb18030, and latin-1, returning (text, warnings)."""
    raw = path.read_bytes()
    warnings: list[str] = []
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            if enc == "gb18030":
                warnings.append(f"encoding_fallback:{path.name}:gb18030")
            return text, warnings
        except UnicodeDecodeError:
            continue
    warnings.append(f"encoding_fallback:{path.name}:latin-1")
    return raw.decode("latin-1", errors="replace"), warnings


def read_docx_text(path: Path) -> tuple[str, list[str]]:
    """Extract paragraph-joined text from .docx including footnotes and endnotes via stdlib."""
    warnings: list[str] = []
    chunks: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            for member in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml"):
                if member not in zf.namelist():
                    continue
                xml_bytes = zf.read(member)
                root = ET.fromstring(xml_bytes)
                for p in root.iter():
                    if p.tag.endswith("}p") or p.tag == "p":
                        runs = [
                            t.text
                            for t in p.iter()
                            if (t.tag.endswith("}t") or t.tag == "t") and t.text
                        ]
                        line = "".join(runs).strip()
                        if line:
                            chunks.append(line)
    except Exception as exc:
        warnings.append(f"docx_parse_error:{path.name}:{type(exc).__name__}")
    return "\n\n".join(chunks), warnings


def strip_tex_comments(tex_text: str) -> str:
    """Strip unescaped % LaTeX comments line-by-line."""
    out_lines: list[str] = []
    for ln in tex_text.splitlines():
        i = 0
        cut = len(ln)
        while i < len(ln):
            if ln[i] == "%" and (i == 0 or ln[i - 1] != "\\"):
                cut = i
                break
            i += 1
        out_lines.append(ln[:cut])
    return "\n".join(out_lines)


def read_tex_text(path: Path) -> tuple[str, list[str], list[str]]:
    """Read .tex file, strip comments, and extract section/table/figure labels."""
    raw, warnings = read_text_safe(path)
    clean = strip_tex_comments(raw)
    labels: list[str] = []
    for m in re.finditer(r"\\label\{([^}]+)\}", clean):
        lbl = m.group(1).strip()
        if lbl:
            labels.append(lbl)
    for m in re.finditer(r"\\(?:sub)*section\*?\{([^}]+)\}", clean):
        sec = m.group(1).strip()
        if sec:
            labels.append(sec)
    return clean, labels, warnings


def read_pdf_text_optional(path: Path, max_pages: int = 30, timeout_sec: int = 20) -> tuple[str, str, list[str]]:
    """Probe optional pdftotext / fitz / pypdf for .pdf extraction without hard dependencies."""
    warnings: list[str] = []
    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        try:
            proc = subprocess.run(
                [pdftotext_bin, "-l", str(max_pages), str(path), "-"],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
            )
            txt = (proc.stdout or "").strip()
            if proc.returncode == 0 and len(txt) >= 40:
                return txt, "ok", warnings
            warnings.append(f"pdftotext_empty_or_rc:{path.name}:rc={proc.returncode}")
        except Exception as exc:
            warnings.append(f"pdftotext_error:{path.name}:{type(exc).__name__}")

    try:
        import fitz  # type: ignore

        doc = fitz.open(str(path))
        try:
            if getattr(doc, "needs_pass", False):
                warnings.append(f"pdf_encrypted:{path.name}")
                return "", "partial", warnings
            pages = []
            t0 = time.monotonic()
            for idx in range(min(len(doc), max_pages)):
                if time.monotonic() - t0 > timeout_sec:
                    warnings.append(f"pdf_timeout_capped:{path.name}:{idx}/{len(doc)}")
                    break
                pages.append(doc[idx].get_text("text"))
            txt = "\n".join(pages).strip()
            if len(txt) >= 40:
                if len(doc) > max_pages:
                    warnings.append(f"pdf_page_capped:{path.name}:{max_pages}/{len(doc)}")
                return txt, "ok", warnings
        finally:
            doc.close()
    except ImportError:
        pass
    except Exception as exc:
        warnings.append(f"fitz_error:{path.name}:{type(exc).__name__}")

    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(path))
        if getattr(reader, "is_encrypted", False):
            warnings.append(f"pdf_encrypted:{path.name}")
            return "", "partial", warnings
        pages = []
        t0 = time.monotonic()
        for idx in range(min(len(reader.pages), max_pages)):
            if time.monotonic() - t0 > timeout_sec:
                warnings.append(f"pdf_timeout_capped:{path.name}:{idx}/{len(reader.pages)}")
                break
            pages.append(reader.pages[idx].extract_text() or "")
        txt = "\n".join(pages).strip()
        if len(txt) >= 40:
            if len(reader.pages) > max_pages:
                warnings.append(f"pdf_page_capped:{path.name}:{max_pages}/{len(reader.pages)}")
            return txt, "ok", warnings
    except ImportError:
        pass
    except Exception as exc:
        warnings.append(f"pypdf_error:{path.name}:{type(exc).__name__}")

    warnings.append(f"unparsed_pdf:{path.name}")
    return "", "partial", warnings


def extract_anchors_from_text(text: str, extra_labels: list[str] | None = None) -> list[str]:
    """Extract normalized Section/Table/Figure/Algorithm/Appendix anchors from manuscript text."""
    seen: dict[str, str] = {}
    for pat in ANCHOR_PATTERNS:
        for m in pat.finditer(text):
            raw = re.sub(r"\s+", " ", m.group(0)).strip()
            norm = normalize_anchor_token(raw)
            if norm and norm not in seen:
                seen[norm] = raw
    for lbl in extra_labels or []:
        norm = normalize_anchor_token(lbl)
        if norm and norm not in seen:
            seen[norm] = lbl
    return list(seen.values())


def normalize_anchor_token(anchor: str) -> str:
    """Normalize an anchor like 'Tab. 2' / 'Table 2' / '表 2' for contradiction checks."""
    s = re.sub(r"\s+", " ", anchor.strip())
    low = s.lower()
    low = re.sub(r"^sec\.\s*", "section ", low)
    low = re.sub(r"^tab\.\s*", "table ", low)
    low = re.sub(r"^fig\.\s*", "figure ", low)
    low = re.sub(r"^alg\.\s*", "algorithm ", low)
    low = re.sub(r"^app\.\s*", "appendix ", low)
    low = re.sub(r"^eq\.\s*", "equation ", low)
    low = re.sub(r"^(第|表|图|算法|附录)\s+", r"\1", low)
    return low


def decode_latex_accents(text: str) -> str:
    """Convert common LaTeX accent escapes into plain Unicode/ASCII characters."""
    s = text
    for pat, repl in LATEX_ACCENT_MAP:
        s = pat.sub(repl, s)
    s = s.replace("{", "").replace("}", "")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip()


def normalize_title(title: str) -> str:
    """Normalize paper title for deduplication and cross-source fusion."""
    t = decode_latex_accents(title).lower()
    t = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", t)
    return t


def normalize_doi(doi: str) -> str:
    """Normalize DOI string by stripping prefixes and whitespace."""
    d = doi.strip().lower()
    d = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", d)
    d = re.sub(r"^doi\s*:\s*", "", d)
    return d.strip()


def _strip_bib_comments(text: str) -> str:
    """Remove % comment lines outside braces cleanly."""
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("%"))


def _read_balanced_block(text: str, start_idx: int, open_ch: str, close_ch: str) -> tuple[str, int]:
    """Read a balanced {...} or (...) block starting at start_idx (which holds open_ch)."""
    depth = 0
    in_quotes = False
    i = start_idx
    n = len(text)
    while i < n:
        ch = text[i]
        prev = text[i - 1] if i > 0 else ""
        if ch == '"' and prev != "\\" and depth <= 1:
            in_quotes = not in_quotes
        elif not in_quotes:
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return text[start_idx + 1 : i], i + 1
        i += 1
    return text[start_idx + 1 :], n


def _eval_bib_value(raw_val: str, macros: dict[str, str]) -> str:
    """Evaluate a BibTeX field value supporting # concatenation, {...}, "...", and @string macros."""
    parts: list[str] = []
    i = 0
    n = len(raw_val)
    while i < n:
        while i < n and raw_val[i] in " \t\r\n#":
            i += 1
        if i >= n:
            break
        if raw_val[i] == "{":
            blk, nxt = _read_balanced_block(raw_val, i, "{", "}")
            parts.append(blk)
            i = nxt
        elif raw_val[i] == '"':
            j = i + 1
            buf: list[str] = []
            while j < n:
                if raw_val[j] == '"' and raw_val[j - 1] != "\\":
                    j += 1
                    break
                buf.append(raw_val[j])
                j += 1
            parts.append("".join(buf))
            i = j
        else:
            j = i
            while j < n and raw_val[j] not in "#,\r\n":
                j += 1
            tok = raw_val[i:j].strip()
            parts.append(macros.get(tok.lower(), tok))
            i = j
    joined = "".join(parts).replace('\\"', '"')
    return re.sub(r"\s+", " ", decode_latex_accents(joined)).strip()


def _parse_bib_fields(body: str, macros: dict[str, str]) -> dict[str, str]:
    """Parse key = value pairs inside a single balanced BibTeX entry body (zero-copy regex)."""
    fields: dict[str, str] = {}
    i = 0
    n = len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break
        m = BIB_FIELD_RE.match(body, i)
        if not m:
            i += 1
            continue
        fname = m.group(1).lower()
        i = m.end()
        val_start = i
        depth = 0
        in_quotes = False
        while i < n:
            ch = body[i]
            prev = body[i - 1] if i > 0 else ""
            if ch == '"' and prev != "\\" and depth == 0:
                in_quotes = not in_quotes
            elif not in_quotes:
                if ch == "{":
                    depth += 1
                elif ch == "}" and depth > 0:
                    depth -= 1
                elif ch == "," and depth == 0:
                    break
            i += 1
        raw_val = body[val_start:i].strip()
        fields[fname] = _eval_bib_value(raw_val, macros)
        if i < n and body[i] == ",":
            i += 1
    return fields


def parse_bib_refs(bib_text: str) -> list[dict[str, Any]]:
    """Parse BibTeX entries using balanced delimiters (zero cross-entry bleed, O(N))."""
    clean = _strip_bib_comments(bib_text)
    macros: dict[str, str] = {}
    refs: list[dict[str, Any]] = []
    i = 0
    n = len(clean)
    while i < n:
        at_idx = clean.find("@", i)
        if at_idx == -1:
            break
        m = BIB_AT_RE.match(clean, at_idx)
        if not m:
            i = at_idx + 1
            continue
        etype = m.group(1).lower()
        open_ch = m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        blk_start = m.end() - 1
        blk_body, next_idx = _read_balanced_block(clean, blk_start, open_ch, close_ch)
        i = next_idx

        if etype in ("comment", "preamble"):
            continue
        if etype == "string":
            sm = re.match(r"\s*([A-Za-z0-9_:-]+)\s*=\s*(.+)$", blk_body, re.S)
            if sm:
                macros[sm.group(1).lower()] = _eval_bib_value(sm.group(2).strip(), macros)
            continue

        comma_idx = blk_body.find(",")
        if comma_idx == -1:
            continue
        key = blk_body[:comma_idx].strip()
        if not key or not re.match(r"^[A-Za-z0-9_.:/+-]+$", key):
            continue
        fields = _parse_bib_fields(blk_body[comma_idx + 1 :], macros)
        title = fields.get("title") or key
        year_m = re.search(r"(?:19|20)\d{2}[a-z]?", fields.get("year", ""))
        year = year_m.group(0) if year_m else fields.get("year", "")
        authors = fields.get("author", "")
        venue = fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or ""
        doi = normalize_doi(fields.get("doi", ""))
        kw_raw = fields.get("keywords", "")
        keywords = [k.strip() for k in re.split(r"[;,]", kw_raw) if k.strip()] if kw_raw else []
        abstract = fields.get("abstract", "")

        entry: dict[str, Any] = {
            "id": key,
            "citation_label": f"[{key}]",
            "title": title,
            "problem_setting": f"BibTeX {etype} ({year if year else 'n.d.'})",
            "method_family": "unclassified_needs_grouping",
            "data_and_eval": "see_source_paper",
            "applicability": "see_source_paper",
            "limitation": "limitation_not_reported",
            "entry_type": etype,
        }
        if authors:
            entry["authors"] = authors
        if year:
            entry["year"] = year
        if venue:
            entry["venue"] = venue
        if doi:
            entry["doi"] = doi
        if fields.get("url"):
            entry["url"] = fields["url"]
        if abstract:
            entry["abstract"] = abstract[:500]
        if keywords:
            entry["candidate_keywords"] = keywords[:8]
        refs.append(entry)
    return refs


def parse_ris_refs(ris_text: str) -> list[dict[str, Any]]:
    """Parse RIS bibliography entries with multi-line repeating tag accumulation."""
    refs: list[dict[str, Any]] = []
    cur: dict[str, list[str]] = defaultdict(list)
    last_tag = ""

    def _flush() -> None:
        if not cur:
            return
        title = (cur.get("TI") or cur.get("T1") or cur.get("CT") or [""])[0]
        if not title and not cur.get("AU") and not cur.get("A1"):
            cur.clear()
            return
        authors_list = cur.get("AU") or cur.get("A1") or []
        authors = " and ".join(authors_list)
        py_raw = (cur.get("PY") or cur.get("Y1") or cur.get("DA") or [""])[0]
        ym = re.search(r"(?:19|20)\d{2}", py_raw)
        year = ym.group(0) if ym else ""
        venue = (cur.get("JO") or cur.get("JF") or cur.get("T2") or cur.get("BT") or [""])[0]
        doi = normalize_doi((cur.get("DO") or [""])[0])
        cid = (cur.get("ID") or cur.get("AN") or [""])[0]
        if not cid:
            surname = _extract_first_surname(authors) if authors else "ref"
            cid = f"{surname.lower()}{year or len(refs) + 1}"
            cid = re.sub(r"[^a-z0-9_.-]+", "", cid) or f"RIS_{len(refs) + 1:03d}"
        kws = cur.get("KW") or []
        ab = " ".join(cur.get("AB") or cur.get("N2") or [])
        entry: dict[str, Any] = {
            "id": cid,
            "citation_label": f"[{cid}]",
            "title": title or cid,
            "problem_setting": f"RIS entry ({year if year else 'n.d.'})",
            "method_family": "unclassified_needs_grouping",
            "data_and_eval": "see_source_paper",
            "applicability": "see_source_paper",
            "limitation": "limitation_not_reported",
        }
        if authors:
            entry["authors"] = authors
        if year:
            entry["year"] = year
        if venue:
            entry["venue"] = venue
        if doi:
            entry["doi"] = doi
        if ab:
            entry["abstract"] = ab[:500]
        if kws:
            entry["candidate_keywords"] = kws[:8]
        refs.append(entry)
        cur.clear()

    for ln in ris_text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s{1,2}-\s*(.*)$", ln)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            if tag == "ER":
                _flush()
                last_tag = ""
            else:
                if val:
                    cur[tag].append(val)
                last_tag = tag
        elif last_tag and ln.strip():
            if cur[last_tag]:
                cur[last_tag][-1] = f"{cur[last_tag][-1]} {ln.strip()}"
            else:
                cur[last_tag].append(ln.strip())
    _flush()
    return refs


def parse_csl_json_refs(data: Any) -> list[dict[str, Any]]:
    """Parse CSL-JSON bare list[dict] or {'items': [...]} into normalized references."""
    items = data if isinstance(data, list) else (data.get("items") if isinstance(data, dict) else None)
    if not isinstance(items, list):
        return []
    refs: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict) or not any(k in item for k in ("title", "author", "issued", "DOI", "id")):
            continue
        cid = str(item.get("id") or f"CSL_{idx:03d}")
        title = str(item.get("title") or cid).strip()
        auth_parts: list[str] = []
        for a in item.get("author", []) if isinstance(item.get("author"), list) else []:
            if isinstance(a, dict):
                if a.get("literal"):
                    auth_parts.append(str(a["literal"]).strip())
                elif a.get("family"):
                    fam = str(a["family"]).strip()
                    giv = str(a.get("given") or "").strip()
                    auth_parts.append(f"{fam}, {giv}" if giv else fam)
        authors = " and ".join(auth_parts)
        year = ""
        issued = item.get("issued")
        if isinstance(issued, dict) and isinstance(issued.get("date-parts"), list) and issued["date-parts"]:
            dp0 = issued["date-parts"][0]
            if isinstance(dp0, list) and dp0:
                year = str(dp0[0])
        venue = str(item.get("container-title") or item.get("publisher") or "").strip()
        doi = normalize_doi(str(item.get("DOI") or item.get("doi") or ""))
        entry: dict[str, Any] = {
            "id": cid,
            "citation_label": f"[{cid}]",
            "title": title,
            "problem_setting": f"CSL-JSON entry ({year if year else 'n.d.'})",
            "method_family": str(item.get("method_family") or "unclassified_needs_grouping"),
            "data_and_eval": str(item.get("data_and_eval") or "see_source_paper"),
            "applicability": str(item.get("applicability") or "see_source_paper"),
            "limitation": str(item.get("limitation") or "limitation_not_reported"),
        }
        if authors:
            entry["authors"] = authors
        if year:
            entry["year"] = year
        if venue:
            entry["venue"] = venue
        if doi:
            entry["doi"] = doi
        if item.get("abstract"):
            entry["abstract"] = str(item["abstract"])[:500]
        refs.append(entry)
    return refs


def _normalize_col_name(col: str) -> str:
    c = col.strip().lower()
    mapping = {
        "ref_id": "id",
        "key": "id",
        "cite_key": "id",
        "文献编号": "id",
        "编号": "id",
        "标题": "title",
        "作者": "authors",
        "author": "authors",
        "年份": "year",
        "期刊": "venue",
        "会议": "venue",
        "来源": "venue",
        "source": "venue",
        "journal": "venue",
        "booktitle": "venue",
        "方法": "method_family",
        "路线": "method_family",
        "技术路线": "method_family",
        "方法路线": "method_family",
        "group": "method_family",
        "问题设定": "problem_setting",
        "setting": "problem_setting",
        "数据与评价": "data_and_eval",
        "数据": "data_and_eval",
        "评价": "data_and_eval",
        "eval": "data_and_eval",
        "结论": "conclusion",
        "适用条件": "applicability",
        "applicable_conditions": "applicability",
        "局限": "limitation",
        "局限性": "limitation",
        "不足": "limitation",
        "limit": "limitation",
        "limitations": "limitation",
    }
    return mapping.get(c, c)


def is_bibliographic_headers(headers: list[str]) -> bool:
    """Strict header gate so experiment CSVs (e.g. id, setting, limit, f1) are never treated as refs."""
    normed = {_normalize_col_name(h) for h in headers if h.strip()}
    hits = normed & BIB_HEADER_KEYS
    return (("title" in normed or "doi" in normed or "authors" in normed) and len(hits) >= 2) or len(hits) >= 3


def parse_tabular_refs(text: str, delimiter: str = ",") -> list[dict[str, Any]]:
    """Parse CSV/TSV bibliography only when bibliographic headers are confirmed."""
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        return []
    raw_headers = rows[0]
    if not is_bibliographic_headers(raw_headers):
        return []
    headers = [_normalize_col_name(h) for h in raw_headers]
    refs: list[dict[str, Any]] = []
    for idx, row in enumerate(rows[1:], start=1):
        rec: dict[str, str] = {}
        for j, val in enumerate(row):
            if j < len(headers) and val.strip():
                rec[headers[j]] = val.strip()
        if not rec.get("title") and not rec.get("id") and not rec.get("authors"):
            continue
        cid = rec.get("id") or f"REF_{idx:03d}"
        entry: dict[str, Any] = {
            "id": cid,
            "citation_label": f"[{cid}]",
            "title": rec.get("title") or cid,
            "problem_setting": rec.get("problem_setting") or "from_table",
            "method_family": rec.get("method_family") or "unclassified_needs_grouping",
            "data_and_eval": rec.get("data_and_eval") or "see_notes",
            "applicability": rec.get("applicability") or "see_notes",
            "limitation": rec.get("limitation") or "limitation_not_reported",
        }
        for k in ("authors", "year", "venue", "doi", "conclusion"):
            if rec.get(k):
                entry[k] = normalize_doi(rec[k]) if k == "doi" else rec[k]
        refs.append(entry)
    return refs


def parse_md_notes(md_text: str) -> list[dict[str, Any]]:
    """Parse Markdown bullet notes, heading-per-paper blocks, and Markdown reference tables safely."""
    refs: list[dict[str, Any]] = []
    tag_re = re.compile(
        r"^(group|method_family|方法路线|技术路线|方法|路线|"
        r"limit|limitation|limitations|局限|局限性|不足|"
        r"setting|problem_setting|问题设定|"
        r"eval|data_and_eval|数据与评价|数据|评价|"
        r"applicability|applicable_conditions|适用条件|"
        r"authors|author|作者|year|年份|venue|source|期刊|会议|来源|doi|conclusion|结论)\s*[:：]\s*(.+)$",
        re.I,
    )
    skip_bracket_re = re.compile(
        r"^(?:\s*|x|todo|tbd|done|pass|fail|c\d+|gap_\d+|table\s*\d+|fig(?:ure)?\.?\s*\d+|section\s*\d+|sec\.?\s*\d+|表\s*\d+|图\s*\d+)$",
        re.I,
    )

    def _apply_tag(k_raw: str, v_raw: str, parsed: dict[str, str]) -> None:
        k = _normalize_col_name(k_raw)
        v = v_raw.strip()
        if k == "doi":
            v = normalize_doi(v)
        if v:
            parsed[k] = v

    # 1. Bullet items: - [R1] Title | group: ... | limitation: ... (gated against checklists/anchors)
    for ln in md_text.splitlines():
        m = re.match(r"^[-*]\s*\[([^\]]*)\]\s*(.+)$", ln.strip())
        if not m:
            continue
        cid, body = m.group(1).strip(), m.group(2).strip()
        if not cid or skip_bracket_re.match(cid):
            continue
        parts = [p.strip() for p in re.split(r"\s*[|;；]\s*", body) if p.strip()]
        title_parts: list[str] = []
        parsed: dict[str, str] = {}
        saw_tag = False
        for part in parts:
            tm = tag_re.match(part)
            if tm:
                saw_tag = True
                _apply_tag(tm.group(1), tm.group(2), parsed)
            elif not saw_tag:
                title_parts.append(part)

        has_bib_cue = saw_tag or bool(re.search(r"\b(?:19|20)\d{2}\b|et\s+al\.|10\.\d{4,9}/", body))
        if not has_bib_cue:
            continue

        title = " | ".join(title_parts) if title_parts else (parts[0] if parts else cid)
        entry: dict[str, Any] = {
            "id": cid,
            "citation_label": f"[{cid}]",
            "title": title[:200],
            "problem_setting": parsed.get("problem_setting", "from_markdown_notes"),
            "method_family": parsed.get("method_family", "unclassified_needs_grouping"),
            "data_and_eval": parsed.get("data_and_eval", "see_notes"),
            "applicability": parsed.get("applicability", "see_notes"),
            "limitation": parsed.get("limitation", "limitation_not_reported"),
        }
        for opt_key in ("authors", "year", "venue", "doi", "conclusion"):
            if parsed.get(opt_key):
                entry[opt_key] = parsed[opt_key]
        refs.append(entry)

    # 2. Heading blocks: ### R1: Title or ### [R1] Title followed by tagged bullets
    lines = md_text.splitlines()
    i = 0
    seen_ids = {r["id"] for r in refs}
    while i < len(lines):
        hm = re.match(r"^#{2,4}\s*(?:\[([^\]]+)\]|([A-Za-z][A-Za-z0-9_.-]{0,30}))\s*[:：\-]?\s*(.*)$", lines[i].strip())
        if hm:
            cid = (hm.group(1) or hm.group(2) or "").strip()
            title_h = hm.group(3).strip()
            j = i + 1
            parsed_h: dict[str, str] = {}
            while j < len(lines) and not re.match(r"^#{1,4}\s+", lines[j].strip()):
                sub = re.match(r"^\s*[-*]\s*(.+)$", lines[j])
                if sub:
                    tm = tag_re.match(sub.group(1).strip())
                    if tm:
                        _apply_tag(tm.group(1), tm.group(2), parsed_h)
                j += 1
            if cid and not skip_bracket_re.match(cid) and cid not in seen_ids and parsed_h:
                seen_ids.add(cid)
                entry_h: dict[str, Any] = {
                    "id": cid,
                    "citation_label": f"[{cid}]",
                    "title": (title_h or parsed_h.get("title") or cid)[:200],
                    "problem_setting": parsed_h.get("problem_setting", "from_markdown_notes"),
                    "method_family": parsed_h.get("method_family", "unclassified_needs_grouping"),
                    "data_and_eval": parsed_h.get("data_and_eval", "see_notes"),
                    "applicability": parsed_h.get("applicability", "see_notes"),
                    "limitation": parsed_h.get("limitation", "limitation_not_reported"),
                }
                for opt_key in ("authors", "year", "venue", "doi", "conclusion"):
                    if parsed_h.get(opt_key):
                        entry_h[opt_key] = parsed_h[opt_key]
                refs.append(entry_h)
            i = j
            continue
        i += 1

    # 3. Markdown reference tables (strictly gated by bibliographic headers)
    table_lines: list[str] = []
    for ln in lines + [""]:
        if ln.strip().startswith("|") and ln.strip().endswith("|"):
            table_lines.append(ln.strip())
        else:
            if len(table_lines) >= 3:
                hdr = [c.strip() for c in table_lines[0].strip("|").split("|")]
                if is_bibliographic_headers(hdr):
                    norm_hdr = [_normalize_col_name(c) for c in hdr]
                    for row_ln in table_lines[2:]:
                        cells = [c.strip() for c in row_ln.strip("|").split("|")]
                        rec = {norm_hdr[k]: cells[k] for k in range(min(len(norm_hdr), len(cells))) if cells[k]}
                        cid = rec.get("id") or f"TBL_{len(refs) + 1:03d}"
                        if cid in seen_ids:
                            continue
                        if not (rec.get("title") or rec.get("authors") or rec.get("limitation")):
                            continue
                        seen_ids.add(cid)
                        entry_t: dict[str, Any] = {
                            "id": cid,
                            "citation_label": f"[{cid}]",
                            "title": rec.get("title") or cid,
                            "problem_setting": rec.get("problem_setting") or "from_markdown_table",
                            "method_family": rec.get("method_family") or "unclassified_needs_grouping",
                            "data_and_eval": rec.get("data_and_eval") or "see_notes",
                            "applicability": rec.get("applicability") or "see_notes",
                            "limitation": rec.get("limitation") or "limitation_not_reported",
                        }
                        for opt_key in ("authors", "year", "venue", "doi", "conclusion"):
                            if rec.get(opt_key):
                                entry_t[opt_key] = normalize_doi(rec[opt_key]) if opt_key == "doi" else rec[opt_key]
                        refs.append(entry_t)
            table_lines = []
    return refs


def _is_generic_placeholder(field: str, val: str) -> bool:
    v = val.strip().lower()
    if not v:
        return True
    generic_prefixes = (
        "bibtex ",
        "ris entry",
        "csl-json entry",
        "from_markdown",
        "from_table",
        "see_source_paper",
        "see_notes",
        "limitation_not_reported",
        "unclassified_needs_grouping",
        "not_reported",
    )
    return any(v.startswith(gp) for gp in generic_prefixes)


def merge_multi_source_refs(raw_refs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Fuse multi-source reference records (e.g. .bib metadata + .md notes) cleanly without silent data loss."""
    merged: list[dict[str, Any]] = []
    by_id: dict[str, int] = {}
    by_doi: dict[str, int] = {}
    by_title: dict[str, int] = {}
    field_conflicts: list[dict[str, Any]] = []
    duplicate_ref_ids: list[str] = []

    for idx, r in enumerate(raw_refs, start=1):
        cid = str(r.get("id") or r.get("key") or r.get("ref_id") or f"REF_{idx:03d}").strip()
        title = str(r.get("title") or "").strip()
        doi = normalize_doi(str(r.get("doi") or ""))
        norm_t = normalize_title(title) if title and title.lower() != cid.lower() else ""

        match_idx: int | None = None
        if cid in by_id:
            match_idx = by_id[cid]
        elif doi and doi in by_doi:
            match_idx = by_doi[doi]
        elif norm_t and len(norm_t) >= 12 and norm_t in by_title:
            match_idx = by_title[norm_t]

        if match_idx is None:
            rec = dict(r)
            rec["id"] = cid
            if doi:
                rec["doi"] = doi
            pos = len(merged)
            merged.append(rec)
            by_id[cid] = pos
            if doi:
                by_doi[doi] = pos
            if norm_t and len(norm_t) >= 12:
                by_title[norm_t] = pos
            continue

        existing = merged[match_idx]
        if cid != existing["id"]:
            duplicate_ref_ids.append(f"{cid}->{existing['id']}")
        elif r.get("_source_file") == existing.get("_source_file"):
            duplicate_ref_ids.append(cid)

        for field in (
            "title",
            "authors",
            "year",
            "venue",
            "doi",
            "url",
            "abstract",
            "problem_setting",
            "method_family",
            "data_and_eval",
            "applicability",
            "limitation",
            "conclusion",
        ):
            inc_val = str(
                r.get(field)
                or (r.get("limitations") if field == "limitation" else "")
                or (r.get("group") if field == "method_family" else "")
                or ""
            ).strip()
            if not inc_val or _is_generic_placeholder(field, inc_val):
                continue
            cur_val = str(existing.get(field) or "").strip()
            if not cur_val or _is_generic_placeholder(field, cur_val):
                existing[field] = inc_val
            elif cur_val != inc_val:
                if field == "title" and len(inc_val) > len(cur_val) and existing.get("id") == cur_val:
                    existing[field] = inc_val
                else:
                    field_conflicts.append({"ref_id": existing["id"], "field": field, "kept": cur_val, "incoming": inc_val})

        if r.get("citation_label") and existing.get("citation_label") in (None, "", f"[{existing['id']}]"):
            existing["citation_label"] = r["citation_label"]

        kws = list(existing.get("candidate_keywords") or [])
        for kw in r.get("candidate_keywords") or []:
            if kw not in kws:
                kws.append(kw)
        if kws:
            existing["candidate_keywords"] = kws[:10]

    return merged, field_conflicts, sorted(set(duplicate_ref_ids))


def _split_author_list(authors_str: str) -> list[str]:
    """Split multi-author strings cleanly across 'and', ';', '&', CJK '和/、', or 'First Last, First2 Last2'."""
    clean_auth = decode_latex_accents(authors_str).strip()
    if not clean_auth:
        return []
    author_list = [a.strip() for a in re.split(r"\s+and\s+|;\s*|\s*&\s*", clean_auth) if a.strip()]
    if len(author_list) == 1 and "," in author_list[0]:
        parts = [p.strip() for p in author_list[0].split(",") if p.strip()]
        # Detect "First Last, First2 Last2" (multiple multi-word names, no initials like "A.") vs "Last, First"
        if len(parts) >= 2 and all(len(p.split()) >= 2 and not re.search(r"\b[A-Za-z]\.$", p) for p in parts[:2]):
            author_list = parts
    if len(author_list) == 1 and re.search(r"[\u4e00-\u9fff]", author_list[0]) and re.search(r"[、，,]|\s和\s|[\u4e00-\u9fff]和[\u4e00-\u9fff]", author_list[0]):
        author_list = [
            a.strip()
            for a in re.split(r"[、，,]+|\s+和\s+|(?<=[\u4e00-\u9fff])和(?=[\u4e00-\u9fff])", author_list[0])
            if a.strip()
        ]
    return author_list


def extract_first_surname(authors_str: str) -> str:
    """Extract normalized primary surname (handling multi-token compound prefixes) from EN/ZH authors."""
    return _extract_first_surname(authors_str)


def _extract_first_surname(authors_str: str) -> str:
    authors = _split_author_list(authors_str)
    if not authors:
        return ""
    first = authors[0]
    if re.search(r"[\u4e00-\u9fff]", first):
        cjk = re.sub(r"[^\u4e00-\u9fff]", "", first)
        return cjk[:4]
    if "," in first:
        return first.split(",", 1)[0].strip()
    tokens = first.split()
    if not tokens:
        return ""
    idx = len(tokens) - 1
    while idx > 1 and tokens[idx - 1].lower() in COMPOUND_PREFIXES:
        idx -= 1
    return " ".join(tokens[idx:]).strip()


def build_author_year_variants(entry: dict[str, Any]) -> set[str]:
    """Generate valid parenthetical and bracketed author-year citation strings (EN/ZH/mixed)."""
    variants: set[str] = set()
    auth = str(entry.get("authors") or "").strip()
    yr = str(entry.get("year") or "").strip()
    if not auth or not yr:
        return variants
    clean_auth = decode_latex_accents(auth)
    author_list = _split_author_list(auth)

    surnames = [_extract_first_surname(a) for a in author_list if _extract_first_surname(a)]
    s1 = surnames[0] if surnames else ""
    s1_variants = [s1]
    if s1 and " " in s1:
        s1_variants.append(s1[0].upper() + s1[1:])

    forms: set[str] = {f"{clean_auth}, {yr}"}
    for sv in s1_variants:
        if not sv:
            continue
        forms.add(f"{sv}, {yr}")
        forms.add(f"{sv} et al., {yr}")
        forms.add(f"{sv}等, {yr}")
        forms.add(f"{sv} 等, {yr}")
    if len(surnames) == 2:
        s2 = surnames[1]
        for sv in s1_variants:
            forms.add(f"{sv} & {s2}, {yr}")
            forms.add(f"{sv} and {s2}, {yr}")
            forms.add(f"{sv}和{s2}, {yr}")
            forms.add(f"{sv}、{s2}, {yr}")
    for fm in forms:
        variants.add(f"({fm})")
        variants.add(f"[{fm}]")
    return variants


def audit_reference_metadata(refs: list[dict[str, Any]]) -> dict[str, Any]:
    """Check metadata completeness, DOI syntax, and plausible publication years."""
    issues: list[dict[str, Any]] = []
    for r in refs:
        cid = r.get("ref_id") or r.get("id") or ""
        if not r.get("authors"):
            issues.append({"ref_id": cid, "issue": "missing_authors"})
        yr = str(r.get("year") or "").strip()
        if not yr:
            issues.append({"ref_id": cid, "issue": "missing_year"})
        else:
            ym = re.match(r"^(\d{4})[a-z]?$", yr)
            if not ym or not (1900 <= int(ym.group(1)) <= 2028):
                issues.append({"ref_id": cid, "issue": "implausible_year", "value": yr})
        doi = str(r.get("doi") or "").strip()
        if doi and not re.match(r"^10\.\d{4,9}/\S+$", doi):
            issues.append({"ref_id": cid, "issue": "malformed_doi", "value": doi})
    return {"issue_count": len(issues), "issues": issues}


def compute_bib_snapshot_sha256(citation_map: dict[str, Any]) -> str:
    """Compute stable SHA-256 over canonical citation_map."""
    canonical = json.dumps(citation_map, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def detect_language(text_blobs: list[str]) -> str:
    """Detect primary language ('en' | 'zh' | 'bilingual') from case inputs and task.md."""
    joined = "\n".join(t for t in text_blobs if t)
    zh_chars = len(re.findall(r"[\u4e00-\u9fff]", joined))
    en_words = len(re.findall(r"\b[A-Za-z]{3,}\b", joined))
    if zh_chars >= 20 and en_words >= 40:
        return "bilingual" if zh_chars < en_words * 1.5 else "zh"
    if zh_chars >= 15 and zh_chars >= en_words:
        return "zh"
    return "en"


def detect_citation_style(refs: list[dict[str, Any]], context_text: str) -> str:
    """Detect preferred citation style without false-triggering on math like R^{2} or 10^{3}."""
    low = context_text.lower()
    if "\\cite" in context_text or "latex" in low or ".tex" in low:
        return "latex"
    has_prose_sup = bool(re.search(r"(?:[a-z]{2,}|[\u4e00-\u9fff.,;)])\^\{[0-9,\s\-–]+\}", context_text))
    if "superscript" in low or "上标" in context_text or "<sup>" in context_text or has_prose_sup:
        return "superscript"
    if "author-year" in low or "author year" in low or "apa" in low or "作者-年份" in context_text:
        return "author_year"
    labels = [str(r.get("citation_label") or "") for r in refs]
    if labels and all(re.fullmatch(r"\[\d+\]", lb) for lb in labels):
        return "numeric_bracket"
    if labels and any(re.fullmatch(r"\([^)]+,\s*(?:19|20)\d{2}[a-z]?\)", lb) for lb in labels):
        return "author_year"
    return "key_bracket"


def collect_corpus_numbers(text_blobs: list[str], max_items: int = 1500) -> list[float]:
    """Collect sorted unique floats across all readable /input/ texts and data tables."""
    nums: set[float] = set()
    joined = "\n".join(t for t in text_blobs if t)
    for m in re.finditer(r"(?<![A-Za-z0-9_.])(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)(%?)(?!\d)", joined):
        raw = m.group(1).replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        nums.add(val)
        if m.group(2) == "%":
            nums.add(round(val / 100.0, 8))
        elif 0.0 < abs(val) < 1.0:
            nums.add(round(val * 100.0, 6))
        if len(nums) >= max_items:
            break
    return sorted(nums)


def is_number_grounded(val: float, is_pct: bool, sorted_corpus_nums: list[float]) -> bool:
    """Check whether val matches sorted_corpus_nums via O(log N) bisect with 1e-4 / % / comma equivalences."""
    if not sorted_corpus_nums:
        return False
    candidates = [val]
    if is_pct:
        candidates.append(val / 100.0)
    elif 0.0 < abs(val) < 1.0:
        candidates.append(val * 100.0)
    lo, hi = 0, len(sorted_corpus_nums)
    n = hi
    for c in candidates:
        l_idx, r_idx = 0, hi
        while l_idx < r_idx:
            mid = (l_idx + r_idx) // 2
            if sorted_corpus_nums[mid] < c:
                l_idx = mid + 1
            else:
                r_idx = mid
        pos = l_idx
        for idx in (pos - 1, pos, pos + 1):
            if 0 <= idx < n:
                ref_v = sorted_corpus_nums[idx]
                tol = max(1e-6, abs(ref_v) * 0.005)
                if abs(c - ref_v) <= tol:
                    return True
    return False


def suggest_closest(token: str, candidates: list[str], n: int = 3) -> list[str]:
    """Return top-n closest valid candidates for low-friction error recovery."""
    if not candidates:
        return []
    low = token.lower().strip("[]()")
    t_grams = {low[i : i + 2] for i in range(max(0, len(low) - 1))} or {low}
    scored: list[tuple[float, str]] = []
    for cand in candidates:
        clow = cand.lower().strip("[]()")
        c_grams = {clow[i : i + 2] for i in range(max(0, len(clow) - 1))} or {clow}
        jac = len(t_grams & c_grams) / max(1, len(t_grams | c_grams))
        bonus = 0.25 if (low and (low in clow or clow in low)) else 0.0
        score = jac + bonus
        if score >= 0.2:
            scored.append((score, cand))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [c for _, c in scored[:n]]


def mirror_contract_aliases(result: dict[str, Any], output_contract: dict[str, Any] | None, prefer_aliases: bool = False) -> None:
    """Auto-mirror canonical keys and declared output_contract alias keys at root of result.json."""
    if not isinstance(output_contract, dict):
        output_contract = {}
    for canonical, aliases in CONTRACT_ALIASES.items():
        if prefer_aliases:
            for al in aliases:
                if al in output_contract and result.get(al):
                    result[canonical] = result[al]
                    break
        if not result.get(canonical):
            for al in aliases:
                if result.get(al):
                    result[canonical] = result[al]
                    break
        for al in aliases:
            if al in output_contract and (prefer_aliases or not result.get(al)) and result.get(canonical) is not None:
                result[al] = result[canonical]

    for ckey in COMBINED_PROSE_KEYS:
        if ckey in output_contract and not str(result.get(ckey) or "").strip():
            intro = str(result.get("introduction_text") or "").strip()
            rw = str(result.get("related_work_text") or "").strip()
            combined = "\n\n".join(part for part in (intro, rw) if part)
            if combined:
                result[ckey] = combined


def _extract_our_work_from_case(case_data: dict[str, Any]) -> dict[str, Any]:
    for key in ("our_work", "paper_info", "method_summary", "experiment_summary", "author_notes"):
        val = case_data.get(key)
        if isinstance(val, dict) and any(bool(v) for v in val.values()):
            return dict(val)
    return {}


def _extract_refs_from_case(case_data: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("references", "literature", "papers", "refs", "bibliography", "cited_works"):
        val = case_data.get(key)
        if isinstance(val, list) and val and isinstance(val[0], dict):
            return [dict(x) for x in val if isinstance(x, dict)]
    return []


def discover_and_load_inputs(
    case_data: dict[str, Any],
    base_dir: Path,
    explicit_input: Path | None = None,
    explicit_draft: Path | None = None,
) -> dict[str, Any]:
    """Role-gated discovery and multi-source fusion across case.json, task.md, and /input/ files."""
    raw_refs: list[dict[str, Any]] = []
    sources: list[str] = []
    doc_sources: list[dict[str, Any]] = []
    parse_warnings: list[str] = []
    unparsed_pdfs: list[str] = []
    text_blobs: list[str] = []
    manuscript_blobs: list[str] = []
    extra_labels: list[str] = []
    existing_draft = ""
    task_md_text = ""

    case_refs = _extract_refs_from_case(case_data)
    if case_refs:
        for r in case_refs:
            r.setdefault("_source_file", "case.json:references")
        raw_refs.extend(case_refs)
        sources.append("case.json:references")
        text_blobs.append(json.dumps(case_refs, ensure_ascii=False))

    our_work = _extract_our_work_from_case(case_data)
    if our_work:
        sources.append("case.json:our_work")
        text_blobs.append(json.dumps(our_work, ensure_ascii=False))

    for dkey in ("draft", "existing_draft", "manuscript_text"):
        if isinstance(case_data.get(dkey), str) and case_data[dkey].strip():
            existing_draft = case_data[dkey].strip()
            manuscript_blobs.append(existing_draft)
            text_blobs.append(existing_draft)
            sources.append(f"case.json:{dkey}")
            break

    for pkey in ("prompt", "context", "materials", "instructions"):
        if isinstance(case_data.get(pkey), str) and case_data[pkey].strip():
            text_blobs.append(case_data[pkey].strip())

    candidate_paths: list[Path] = []
    if explicit_input and explicit_input.is_file():
        candidate_paths.append(explicit_input)
    if explicit_draft and explicit_draft.is_file():
        candidate_paths.append(explicit_draft)

    for ptr_key in ("bib_file", "notes_file", "manuscript_path", "draft_path", "pdf_path"):
        pv = case_data.get(ptr_key)
        if isinstance(pv, str) and pv.strip():
            p = Path(pv)
            if not p.is_absolute():
                p = base_dir / p
            if p.is_file():
                candidate_paths.append(p)
    if isinstance(case_data.get("input_files"), list):
        for pv in case_data["input_files"]:
            if isinstance(pv, str) and pv.strip():
                p = Path(pv)
                if not p.is_absolute():
                    p = base_dir / p
                if p.is_file():
                    candidate_paths.append(p)

    if base_dir.is_dir():
        for p in sorted(base_dir.rglob("*")):
            if p.is_file() and len(p.relative_to(base_dir).parts) <= 2:
                candidate_paths.append(p)

    seen_paths: set[Path] = set()
    ordered_paths: list[Path] = []
    for p in candidate_paths:
        rp = p.resolve()
        if rp not in seen_paths:
            seen_paths.add(rp)
            ordered_paths.append(p)

    has_any_nonempty_material = bool(case_refs or our_work or existing_draft)
    pdf_start_t = time.monotonic()

    for p in ordered_paths:
        name_low = p.name.lower()
        if name_low == "case.json" or p.name.startswith("."):
            continue
        if name_low == "task.md":
            txt, w = read_text_safe(p)
            parse_warnings.extend(w)
            task_md_text = txt.strip()
            if task_md_text:
                text_blobs.append(task_md_text)
                sources.append(str(p))
                has_any_nonempty_material = True
                doc_sources.append(
                    {"source_id": f"S{len(doc_sources) + 1}", "path": str(p), "role": "task_md", "parse_status": "ok"}
                )
            continue

        suf = p.suffix.lower()
        is_explicit_in = explicit_input is not None and p.resolve() == explicit_input.resolve()
        is_explicit_draft = explicit_draft is not None and p.resolve() == explicit_draft.resolve()
        looks_like_draft = is_explicit_draft or any(tok in name_low for tok in ("draft", "intro", "manuscript", "paper_text"))
        looks_non_bib = (not is_explicit_in) and bool(NON_BIB_STEM_RE.search(p.stem))

        if suf == ".bib":
            txt, w = read_text_safe(p)
            parse_warnings.extend(w)
            parsed = parse_bib_refs(txt)
            for r in parsed:
                r["_source_file"] = str(p)
            raw_refs.extend(parsed)
            text_blobs.append(txt)
            if parsed:
                sources.append(str(p))
                has_any_nonempty_material = True
            doc_sources.append(
                {
                    "source_id": f"S{len(doc_sources) + 1}",
                    "path": str(p),
                    "role": "bibliography",
                    "parse_status": "ok",
                    "ref_count": len(parsed),
                }
            )
        elif suf == ".ris":
            txt, w = read_text_safe(p)
            parse_warnings.extend(w)
            parsed = parse_ris_refs(txt)
            for r in parsed:
                r["_source_file"] = str(p)
            raw_refs.extend(parsed)
            text_blobs.append(txt)
            if parsed:
                sources.append(str(p))
                has_any_nonempty_material = True
            doc_sources.append(
                {
                    "source_id": f"S{len(doc_sources) + 1}",
                    "path": str(p),
                    "role": "bibliography",
                    "parse_status": "ok",
                    "ref_count": len(parsed),
                }
            )
        elif suf == ".json":
            txt, w = read_text_safe(p)
            parse_warnings.extend(w)
            try:
                obj = json.loads(txt)
            except Exception as exc:
                parse_warnings.append(f"json_parse_error:{p.name}:{type(exc).__name__}")
                continue
            text_blobs.append(txt)
            ref_added = 0
            contributed_work = False
            if isinstance(obj, list):
                parsed = parse_csl_json_refs(obj)
                for r in parsed:
                    r["_source_file"] = str(p)
                raw_refs.extend(parsed)
                ref_added += len(parsed)
            elif isinstance(obj, dict):
                if isinstance(obj.get("items"), list):
                    parsed = parse_csl_json_refs(obj)
                    for r in parsed:
                        r["_source_file"] = str(p)
                    raw_refs.extend(parsed)
                    ref_added += len(parsed)
                elif isinstance(obj.get("references"), list):
                    for r in obj["references"]:
                        if isinstance(r, dict):
                            r = dict(r)
                            r["_source_file"] = str(p)
                            raw_refs.append(r)
                            ref_added += 1
                if not our_work and isinstance(obj.get("our_work"), dict) and any(bool(v) for v in obj["our_work"].values()):
                    our_work = dict(obj["our_work"])
                    contributed_work = True
                    has_any_nonempty_material = True
            if ref_added > 0 or contributed_work:
                sources.append(str(p))
                has_any_nonempty_material = True
            doc_sources.append(
                {
                    "source_id": f"S{len(doc_sources) + 1}",
                    "path": str(p),
                    "role": "bibliography" if ref_added else "json_data",
                    "parse_status": "ok",
                    "ref_count": ref_added,
                }
            )
        elif suf in (".csv", ".tsv"):
            txt, w = read_text_safe(p)
            parse_warnings.extend(w)
            text_blobs.append(txt)
            parsed = [] if looks_non_bib else parse_tabular_refs(txt, "\t" if suf == ".tsv" else ",")
            if parsed:
                for r in parsed:
                    r["_source_file"] = str(p)
                raw_refs.extend(parsed)
                sources.append(str(p))
                has_any_nonempty_material = True
                role = "bibliography"
            else:
                role = "data_table"
                if txt.strip():
                    sources.append(str(p))
                    has_any_nonempty_material = True
            doc_sources.append(
                {
                    "source_id": f"S{len(doc_sources) + 1}",
                    "path": str(p),
                    "role": role,
                    "parse_status": "ok",
                    "ref_count": len(parsed),
                }
            )
        elif suf in (".md", ".markdown", ".txt"):
            txt, w = read_text_safe(p)
            parse_warnings.extend(w)
            text_blobs.append(txt)
            parsed = [] if (is_explicit_draft or looks_like_draft or looks_non_bib) else parse_md_notes(txt)
            if parsed:
                for r in parsed:
                    r["_source_file"] = str(p)
                raw_refs.extend(parsed)
            if looks_like_draft and txt.strip():
                if not existing_draft:
                    existing_draft = txt.strip()
                manuscript_blobs.append(txt)
                role = "manuscript"
            elif parsed:
                role = "notes"
            else:
                manuscript_blobs.append(txt)
                role = "context_doc"
            if txt.strip():
                sources.append(str(p))
                has_any_nonempty_material = True
            doc_sources.append(
                {
                    "source_id": f"S{len(doc_sources) + 1}",
                    "path": str(p),
                    "role": role,
                    "parse_status": "ok",
                    "ref_count": len(parsed),
                }
            )
        elif suf == ".tex":
            clean_tex, lbls, w = read_tex_text(p)
            parse_warnings.extend(w)
            extra_labels.extend(lbls)
            if clean_tex.strip():
                text_blobs.append(clean_tex)
                manuscript_blobs.append(clean_tex)
                if looks_like_draft and not existing_draft:
                    existing_draft = clean_tex.strip()
                sources.append(str(p))
                has_any_nonempty_material = True
            doc_sources.append(
                {"source_id": f"S{len(doc_sources) + 1}", "path": str(p), "role": "manuscript_tex", "parse_status": "ok"}
            )
        elif suf == ".docx":
            dtxt, w = read_docx_text(p)
            parse_warnings.extend(w)
            if dtxt.strip():
                text_blobs.append(dtxt)
                manuscript_blobs.append(dtxt)
                if looks_like_draft and not existing_draft:
                    existing_draft = dtxt.strip()
                sources.append(str(p))
                has_any_nonempty_material = True
            doc_sources.append(
                {
                    "source_id": f"S{len(doc_sources) + 1}",
                    "path": str(p),
                    "role": "manuscript_docx",
                    "parse_status": "ok" if dtxt.strip() else "partial",
                }
            )
        elif suf == ".pdf":
            has_any_nonempty_material = True
            sources.append(str(p))
            if time.monotonic() - pdf_start_t > 120.0:
                ptxt, pstat = "", "partial"
                parse_warnings.append(f"pdf_global_budget_capped:{p.name}")
            else:
                ptxt, pstat, w = read_pdf_text_optional(p)
                parse_warnings.extend(w)
            if ptxt.strip():
                text_blobs.append(ptxt)
                manuscript_blobs.append(ptxt)
            else:
                unparsed_pdfs.append(str(p))
            doc_sources.append(
                {
                    "source_id": f"S{len(doc_sources) + 1}",
                    "path": str(p),
                    "role": "pdf_paper",
                    "parse_status": pstat,
                }
            )

    fused_refs, field_conflicts, duplicate_ref_ids = merge_multi_source_refs(raw_refs)

    if isinstance(our_work.get("anchors"), list):
        extra_labels.extend(str(a) for a in our_work["anchors"] if str(a).strip())
    discovered_anchors = extract_anchors_from_text("\n".join(manuscript_blobs), extra_labels=extra_labels)

    corpus_numbers = collect_corpus_numbers(text_blobs)
    parse_status = "failed" if not has_any_nonempty_material else ("partial" if unparsed_pdfs else "ok")
    detected_lang = detect_language(text_blobs)
    detected_style = detect_citation_style(fused_refs, "\n".join([task_md_text, existing_draft] + text_blobs[:3]))

    return {
        "refs": fused_refs,
        "our_work": our_work,
        "sources": list(dict.fromkeys(sources)),
        "document_structure": {"source_count": len(doc_sources), "sources": doc_sources},
        "field_conflicts": field_conflicts,
        "duplicate_ref_ids": duplicate_ref_ids,
        "parse_warnings": parse_warnings,
        "unparsed_pdfs": unparsed_pdfs,
        "parse_status": parse_status,
        "has_any_material": has_any_nonempty_material,
        "detected_language": detected_lang,
        "detected_citation_style": detected_style,
        "discovered_anchors": discovered_anchors,
        "corpus_numbers": corpus_numbers,
        "existing_draft": existing_draft,
        "task_md_text": task_md_text,
    }
