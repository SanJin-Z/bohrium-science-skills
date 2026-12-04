#!/usr/bin/env python3
"""Shared bibliography parsing, formatting, citation extraction, and alignment helpers."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Constants & Shared Patterns
# ---------------------------------------------------------------------------

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/\S+$")
NUM_CITE_BRACKET_RE = re.compile(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]")
ALL_NUM_CITE_RE = re.compile(
    r"(?P<caret_brace>\^\{(?P<s1>\d+(?:\s*[-–—,]\s*\d+)*)\})"
    r"|(?P<caret_brack>\^\[(?P<s2>\d+(?:\s*[-–—,]\s*\d+)*)\])"
    r"|(?P<sup_tag><sup>\s*(?P<s3>\[?\d+(?:\s*[-–—,]\s*\d+)*\]?)\s*</sup>)"
    r"|(?P<tex_sup>\\textsuperscript\{\s*(?P<s4>\[?\d+(?:\s*[-–—,]\s*\d+)*\]?)\s*\})"
    r"|(?P<brack>\[(?P<s5>\d+(?:\s*[-–—,]\s*\d+)*)\])",
    re.I,
)
LATEX_CITE_RE = re.compile(
    r"\\(?:cite[a-zA-Z*]*|textcite|parencite|autocite|footcite|nocite)\s*(?:\[[^\]]*\]\s*)*\{([^}]+)\}"
)
REF_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s+(.+)$", re.M)
TRAILING_REF_HEADING_RE = re.compile(
    r"(?m)^(?:#{1,6}\s*(?:References|Bibliography|参考文献|引用文献)\s*$"
    r"|\\(?:section|chapter)\*?\{(?:References|Bibliography|参考文献)\}\s*$"
    r"|(?:References|Bibliography|参考文献)\s*$)"
)
NEXT_SECTION_HEADING_RE = re.compile(
    r"(?m)^(?:#{1,6}\s+\S.*|\\(?:section|chapter|appendix)\*?\{[^}]+\}.*|(?:Appendix|APPENDIX|附录)\b.*)$"
)
TOPIC_STOPWORDS = {
    "this", "that", "these", "those", "their", "there", "where", "which", "while",
    "with", "from", "into", "about", "after", "before", "during", "using", "based",
    "prior", "previous", "work", "study", "studies", "paper", "method", "methods",
    "model", "models", "approach", "results", "show", "shows", "showed", "shown",
    "also", "more", "than", "under", "between", "across", "within", "achieve", "achieves",
}
CAPTION_OR_HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s+|\\(?:section|subsection|chapter|caption)\b|(?:Figure|Fig\.?|Table|Tab\.?|Algorithm|Listing)\s*[S]?\d+\s*[:.]|图\s*\d+|表\s*\d+)",
    re.I,
)

SURNAME_PARTICLES = {"von", "van", "der", "den", "de", "del", "della", "la", "le", "di", "da", "dos", "du"}
CORPORATE_KEYWORDS = {
    "organization", "organisation", "institute", "committee", "consortium", "team",
    "group", "association", "ministry", "department", "university", "lab", "labs",
    "openai", "deepmind", "anthropic", "google", "meta", "microsoft", "who", "ieee", "nist",
}
NON_AUTHOR_WORDS = {
    "section", "table", "figure", "fig", "eq", "equation", "chapter", "appendix",
    "page", "vol", "no", "see", "jan", "feb", "mar", "apr", "may", "jun", "jul",
    "aug", "sep", "sept", "oct", "nov", "dec", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday", "model", "version", "release",
    "year", "since", "during", "after", "before", "about", "around", "circa",
    "spring", "summer", "autumn", "fall", "winter", "benchmark", "dataset",
    "china", "usa", "beijing", "shanghai", "london", "paris", "tokyo", "boston",
    "chicago", "berlin", "oxford", "cambridge", "springer", "elsevier", "wiley",
    "nature", "science", "cell", "lancet", "arxiv", "github", "zenodo",
    "figshare", "preprint", "press", "edition", "revised", "updated", "accessed",
}

KNOWN_UPPER_ACR_TOKENS = {
    "LLM", "LLMS", "GNN", "CNN", "RNN", "LSTM", "GPT", "BERT", "NLP", "NLU", "NLG",
    "OCR", "VLM", "RAG", "RLHF", "DPO", "PPO", "LORA", "PEFT", "RNA", "DNA", "MRI",
    "FMRI", "DFT", "XRD", "XPS", "NMR", "API", "GPU", "CPU", "CUDA", "JSON", "YAML",
    "SOTA", "BLEU", "ROUGE", "AUC", "RMSE", "MAE", "GLUE", "MMLU", "WMT",
}


# ---------------------------------------------------------------------------
# Encoding-Safe Input Reader
# ---------------------------------------------------------------------------

def read_text_robust(path: Path) -> tuple[str, list[dict[str, str]]]:
    """Read .docx or text/BibTeX/RIS/EndNote/CNKI files with encoding anomaly tracking."""
    anomalies: list[dict[str, str]] = []
    if not path.is_file():
        return "", [{"issue": "missing_file", "detail": f"File does not exist: {path}"}]

    if path.suffix.lower() == ".docx":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if "word/document.xml" not in zf.namelist():
                    return "", [{"issue": "invalid_docx", "detail": f"Missing word/document.xml in {path.name}"}]
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras: list[str] = []
            for p_elem in root.findall(".//w:p", ns):
                runs = [t.text for t in p_elem.findall(".//w:t", ns) if t.text]
                line = "".join(runs).strip()
                if line:
                    paras.append(line)
            return "\n\n".join(paras), anomalies
        except Exception as exc:  # pragma: no cover
            return "", [{"issue": "docx_read_error", "detail": f"Failed to parse {path.name}: {exc}"}]

    raw = path.read_bytes()
    decoded: str | None = None
    used_enc = "utf-8"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encs = ["utf-16", "utf-8-sig", "utf-8", "gb18030"]
    else:
        encs = ["utf-8-sig", "utf-8", "gb18030", "utf-16"]

    for enc in encs:
        try:
            decoded = raw.decode(enc, errors="strict")
            used_enc = enc
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        decoded = raw.decode("utf-8", errors="replace")
        used_enc = "utf-8-replace"
        anomalies.append({"issue": "encoding_anomaly", "detail": f"Decoded {path.name} with replacement characters."})
    elif used_enc not in ("utf-8", "utf-8-sig"):
        anomalies.append({"issue": "encoding_anomaly", "detail": f"Normalized {path.name} from {used_enc} to UTF-8."})

    decoded = decoded.replace("\r\n", "\n").replace("\r", "\n")
    if "\ufffd" in decoded and not any(a["issue"] == "encoding_anomaly" for a in anomalies):
        anomalies.append({"issue": "encoding_anomaly", "detail": f"Replacement character U+FFFD found in {path.name}."})
    return decoded, anomalies


# ---------------------------------------------------------------------------
# Basic Field & LaTeX Text Cleaning
# ---------------------------------------------------------------------------

def clean_doi(doi: str) -> str:
    val = str(doi or "").strip()
    if not val:
        return ""
    val = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", val, flags=re.I)
    val = re.sub(r"^doi:\s*", "", val, flags=re.I)
    val = val.rstrip(".,; ")
    return val.strip()


def clean_pages(pages: str) -> str:
    val = str(pages or "").strip()
    if not val:
        return ""
    val = re.sub(r"\s*[–—-]{1,2}\s*", "-", val)
    return val


def clean_latex_text(text: str) -> str:
    s = str(text or "")
    replacements = [
        (r'\\"\{?u\}?', "ü"), (r'\\"\{?U\}?', "Ü"),
        (r'\\"\{?o\}?', "ö"), (r'\\"\{?O\}?', "Ö"),
        (re.compile(r'\\"\{?a\}?'), "ä"), (re.compile(r'\\"\{?A\}?'), "Ä"),
        (re.compile(r"\\'\{?a\}?"), "á"), (re.compile(r"\\'\{?e\}?"), "é"),
        (re.compile(r"\\'\{?(?:i|\\i)\}?"), "í"), (re.compile(r"\\'\{?o\}?"), "ó"),
        (re.compile(r"\\'\{?u\}?"), "ú"), (re.compile(r"\\~\{?n\}?"), "ñ"),
        (re.compile(r"\\c\{c\}"), "ç"), (re.compile(r"\\&"), "&"),
    ]
    for pat, rep in replacements:
        if isinstance(pat, str):
            s = re.sub(pat, rep, s)
        else:
            s = pat.sub(rep, s)
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def norm_title(title: str) -> str:
    cleaned = clean_latex_text(title)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", cleaned.lower())


# ---------------------------------------------------------------------------
# Author Parsing & Multi-Style Author Formatting
# ---------------------------------------------------------------------------

def _is_corporate_token(raw_tok: str, clean_tok: str, corporate_hint: set[str] | None = None) -> bool:
    if corporate_hint and clean_tok in corporate_hint:
        return True
    stripped_raw = raw_tok.strip()
    if stripped_raw.startswith("{") and stripped_raw.endswith("}"):
        return True
    low = clean_tok.lower()
    words = re.findall(r"[A-Za-z0-9-]+", low)
    if any(w in CORPORATE_KEYWORDS for w in words):
        return True
    if not CJK_RE.search(clean_tok) and "," not in clean_tok and len(words) == 1:
        return True
    return False


def _split_initials(given: str) -> list[str]:
    inits: list[str] = []
    for part in re.split(r"[\s.-]+", given.strip()):
        if not part:
            continue
        if part.isupper() and len(part) <= 3 and part.isalpha():
            inits.extend(list(part))
        elif part[0].isalpha():
            inits.append(part[0].upper())
    return inits


def parse_authors(author_str: str, corporate_hint: set[str] | None = None) -> list[dict[str, Any]]:
    """Parse BibTeX/RIS/CJK author string into structured author dicts."""
    raw = str(author_str or "").strip()
    if not raw:
        return []
    if re.search(r"\s+and\s+", raw, flags=re.I) and ";" not in raw:
        parts = re.split(r"\s+and\s+", raw, flags=re.I)
    elif ";" in raw:
        parts = [p.strip() for p in raw.split(";") if p.strip()]
    elif CJK_RE.search(raw) and ("、" in raw or "，" in raw):
        parts = [p.strip() for p in re.split(r"[、，]", raw) if p.strip()]
    else:
        parts = [raw]

    authors: list[dict[str, Any]] = []
    for p in parts:
        cleaned = clean_latex_text(p)
        if not cleaned:
            continue
        if _is_corporate_token(p, cleaned, corporate_hint):
            authors.append({"raw": cleaned, "is_corporate": True, "is_cjk": bool(CJK_RE.search(cleaned)), "surname": cleaned, "initials": []})
            continue
        if CJK_RE.search(cleaned):
            authors.append({"raw": cleaned, "is_corporate": False, "is_cjk": True, "surname": cleaned, "initials": []})
            continue

        if "," in cleaned:
            surname_part, given_part = [x.strip() for x in cleaned.split(",", 1)]
            initials = _split_initials(given_part)
        else:
            toks = cleaned.split()
            if len(toks) == 1:
                surname_part, initials = toks[0], []
            else:
                # Detect surname particles like 'van der Waals'
                split_idx = len(toks) - 1
                while split_idx > 1 and toks[split_idx - 1].lower() in SURNAME_PARTICLES:
                    split_idx -= 1
                given_part = " ".join(toks[:split_idx])
                surname_part = " ".join(toks[split_idx:])
                initials = _split_initials(given_part)

        authors.append({
            "raw": cleaned,
            "is_corporate": False,
            "is_cjk": False,
            "surname": surname_part,
            "initials": initials,
        })
    return authors


def first_author_surname(ent: dict[str, Any]) -> str:
    corp = set(ent.get("corporate_authors") or [])
    auths = parse_authors(ent.get("author", ""), corp)
    if not auths:
        return ""
    s = auths[0]["surname"]
    return s if auths[0]["is_cjk"] else s.lower()


def _format_gbt_single(a: dict[str, Any]) -> str:
    if a["is_corporate"] or a["is_cjk"]:
        return a["raw"]
    inits = " ".join(a["initials"])
    sur = a["surname"].upper()
    return f"{sur} {inits}".strip() if inits else sur


def _format_apa_single(a: dict[str, Any]) -> str:
    if a["is_corporate"] or a["is_cjk"]:
        return a["raw"]
    inits = " ".join(f"{i}." for i in a["initials"])
    return f"{a['surname']}, {inits}".strip() if inits else a["surname"]


def _format_ieee_single(a: dict[str, Any]) -> str:
    if a["is_corporate"] or a["is_cjk"]:
        return a["raw"]
    inits = " ".join(f"{i}." for i in a["initials"])
    return f"{inits} {a['surname']}".strip() if inits else a["surname"]


def format_authors_gbt7714(author_str: str, corporate_hint: set[str] | None = None) -> str:
    auths = parse_authors(author_str, corporate_hint)
    if not auths:
        return "[Author Unknown]"
    has_cjk = any(a["is_cjk"] for a in auths)
    rendered = [_format_gbt_single(a) for a in auths[:3]]
    joined = ", ".join(rendered)
    if len(auths) > 3:
        joined += ", 等" if has_cjk else ", et al"
    return joined


def format_authors_apa(author_str: str, corporate_hint: set[str] | None = None) -> str:
    auths = parse_authors(author_str, corporate_hint)
    if not auths:
        return "Author Unknown"
    rendered = [_format_apa_single(a) for a in auths]
    if len(rendered) == 1:
        return rendered[0]
    if len(rendered) == 2:
        return f"{rendered[0]}, & {rendered[1]}"
    if len(rendered) <= 20:
        return ", ".join(rendered[:-1]) + f", & {rendered[-1]}"
    return ", ".join(rendered[:19]) + f", ... {rendered[-1]}"


def format_authors_ieee(author_str: str, corporate_hint: set[str] | None = None) -> str:
    auths = parse_authors(author_str, corporate_hint)
    if not auths:
        return "Author Unknown"
    rendered = [_format_ieee_single(a) for a in auths]
    if len(rendered) == 1:
        return rendered[0]
    if len(rendered) == 2:
        return f"{rendered[0]} and {rendered[1]}"
    if len(rendered) <= 6:
        return ", ".join(rendered[:-1]) + f", and {rendered[-1]}"
    return f"{rendered[0]} et al."


def format_authors_bibtex(author_str: str) -> str:
    raw = str(author_str or "").strip()
    if not raw:
        return ""
    if ";" in raw and not re.search(r"\s+and\s+", raw, flags=re.I):
        return " and ".join(p.strip() for p in raw.split(";") if p.strip())
    return raw


# ---------------------------------------------------------------------------
# Multi-Format Parsers: BibTeX, RIS, EndNote, CNKI, Numbered
# ---------------------------------------------------------------------------

BIB_HEADER_RE = re.compile(r"@(\w+)\s*([{(])")


def _read_bibtex_value(body: str, v_start: int, macros: dict[str, str]) -> tuple[str, int, bool]:
    """Read BibTeX field value supporting {...}, "...", bare @string macros, and # concatenation."""
    blen = len(body)
    j = v_start
    segs: list[tuple[str, bool]] = []
    saw_braced = False
    while j < blen:
        while j < blen and body[j].isspace():
            j += 1
        if j >= blen:
            break
        ch = body[j]
        if ch == "{":
            d = 0
            k = j
            while k < blen:
                if body[k] == "{":
                    d += 1
                elif body[k] == "}":
                    d -= 1
                    if d == 0:
                        break
                k += 1
            segs.append((body[j + 1 : k], True))
            saw_braced = True
            j = k + 1
        elif ch == '"':
            k = j + 1
            while k < blen and not (body[k] == '"' and body[k - 1] != "\\"):
                k += 1
            segs.append((body[j + 1 : k], False))
            j = k + 1
        else:
            jm = re.match(r"([A-Za-z0-9_.-]+)", body[j:])
            if not jm:
                break
            tok = jm.group(1)
            j += len(tok)
            segs.append((macros.get(tok.lower(), tok), False))

        while j < blen and body[j].isspace():
            j += 1
        if j < blen and body[j] == "#":
            j += 1
            continue
        break
    return "".join(s for s, _ in segs), j, saw_braced


def parse_bibtex_with_diagnostics(text: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Brace/paren-balanced BibTeX parser with @string macro expansion and syntax diagnostics."""
    entries: list[dict[str, Any]] = []
    diags: list[dict[str, str]] = []
    macros: dict[str, str] = {}
    pos = 0
    n = len(text)
    while pos < n:
        m = BIB_HEADER_RE.search(text, pos)
        if not m:
            break
        etype = m.group(1).lower()
        open_ch = m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        start_delim = m.end() - 1
        depth = 0
        i = start_delim
        while i < n:
            if text[i] == open_ch:
                depth += 1
            elif text[i] == close_ch:
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if depth != 0:
            diags.append({
                "issue": "malformed_bibtex_unbalanced_braces",
                "detail": f"Unbalanced delimiters in @{etype} entry near offset {m.start()}.",
            })
        inner = text[start_delim + 1 : i]
        pos = i + 1

        if etype in ("preamble", "comment"):
            continue
        if etype == "string":
            sm = re.search(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*", inner)
            if sm:
                m_val, _, _ = _read_bibtex_value(inner, sm.end(), macros)
                macros[sm.group(1).lower()] = clean_latex_text(m_val)
            continue

        comma_idx = inner.find(",")
        if comma_idx == -1:
            continue
        key = inner[:comma_idx].strip()
        body = inner[comma_idx + 1 :]

        fields: dict[str, str] = {}
        corporate_authors: list[str] = []
        f_idx = 0
        blen = len(body)
        while f_idx < blen:
            fm = re.search(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*", body[f_idx:])
            if not fm:
                break
            fname = fm.group(1).lower()
            v_start = f_idx + fm.end()
            if v_start >= blen:
                break
            raw_val, f_idx, _ = _read_bibtex_value(body, v_start, macros)

            if fname == "author":
                for tok in re.split(r"\s+and\s+", raw_val.strip(), flags=re.I):
                    ts = tok.strip()
                    if ts.startswith("{") and ts.endswith("}"):
                        ct = clean_latex_text(ts)
                        if ct:
                            corporate_authors.append(ct)

            cleaned_val = clean_latex_text(raw_val)
            if fname == "pages":
                cleaned_val = clean_pages(cleaned_val)
            elif fname == "abstract" and len(cleaned_val) > 300:
                cleaned_val = cleaned_val[:300]
            fields[fname] = cleaned_val

        venue = (
            fields.get("journal")
            or fields.get("booktitle")
            or fields.get("howpublished")
            or fields.get("publisher")
            or fields.get("school")
            or fields.get("institution")
            or fields.get("organization")
            or ""
        )
        if not venue and fields.get("eprint"):
            prefix = fields.get("archiveprefix") or "arXiv"
            venue = f"{prefix}:{fields['eprint']}"

        entries.append(
            {
                "key": key,
                "entry_type": etype,
                "author": fields.get("author", ""),
                "corporate_authors": corporate_authors,
                "title": fields.get("title", ""),
                "year": fields.get("year", ""),
                "venue": venue,
                "doi": clean_doi(fields.get("doi", "")),
                "url": fields.get("url", ""),
                "isbn": fields.get("isbn", ""),
                "pmid": fields.get("pmid", ""),
                "eprint": fields.get("eprint", ""),
                "address": fields.get("address") or fields.get("location", ""),
                "urldate": fields.get("urldate") or fields.get("accessdate", ""),
                "raw_fields": fields,
            }
        )
    return entries, diags


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    entries, _ = parse_bibtex_with_diagnostics(text)
    return entries


def parse_csl_json(text: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Parse CSL-JSON array or {'items': [...]} export into unified entry dicts."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], [{"issue": "malformed_csl_json", "detail": f"Invalid CSL-JSON: {exc}"}]

    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], [{"issue": "malformed_csl_json", "detail": "CSL-JSON must be a list or contain an 'items' list."}]

    csl_type_map = {
        "article-journal": "article",
        "article-magazine": "article",
        "article-newspaper": "article",
        "paper-conference": "inproceedings",
        "chapter": "incollection",
        "book": "book",
        "thesis": "phdthesis",
        "report": "techreport",
        "patent": "patent",
        "standard": "standard",
        "webpage": "misc",
        "post-weblog": "misc",
    }
    entries: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        raw_type = str(item.get("type", "article")).lower()
        etype = csl_type_map.get(raw_type, "misc")
        corp_list: list[str] = []
        auth_parts: list[str] = []
        for a in item.get("author", []) or []:
            if not isinstance(a, dict):
                continue
            if a.get("literal"):
                lit = str(a["literal"]).strip()
                auth_parts.append(lit)
                corp_list.append(lit)
            elif a.get("family"):
                fam = str(a["family"]).strip()
                giv = str(a.get("given", "")).strip()
                auth_parts.append(f"{fam}, {giv}" if giv else fam)
        yr = ""
        issued = item.get("issued")
        if isinstance(issued, dict) and isinstance(issued.get("date-parts"), list) and issued["date-parts"]:
            dp0 = issued["date-parts"][0]
            if isinstance(dp0, list) and dp0:
                yr = str(dp0[0])
        rf: dict[str, str] = {}
        for ck, rk in (("volume", "volume"), ("issue", "number"), ("abstract", "abstract"), ("note", "note"), ("publisher", "publisher")):
            if item.get(ck):
                val_s = str(item[ck])
                rf[rk] = val_s[:300] if rk == "abstract" and len(val_s) > 300 else val_s
        if item.get("page"):
            rf["pages"] = clean_pages(str(item["page"]))
        venue = str(item.get("container-title") or item.get("publisher") or "").strip()
        if str(item.get("genre", "")).lower() == "preprint" and not venue:
            venue = "Preprint"
        entries.append({
            "key": str(item.get("id") or f"csl_{idx}"),
            "entry_type": etype,
            "author": " and ".join(auth_parts),
            "corporate_authors": corp_list,
            "title": str(item.get("title", "")).strip(),
            "year": yr,
            "venue": venue,
            "doi": clean_doi(str(item.get("DOI", ""))),
            "url": str(item.get("URL", "")).strip(),
            "isbn": str(item.get("ISBN", "")).strip(),
            "pmid": str(item.get("PMID", "")).strip(),
            "eprint": "",
            "address": str(item.get("publisher-place", "")).strip(),
            "urldate": "",
            "raw_fields": rf,
        })
    return entries, []


def format_csl_json(ent: dict[str, Any]) -> str:
    """Render a unified entry dict as a CSL-JSON item string."""
    etype = (ent.get("entry_type") or "misc").lower()
    rev_type = {
        "article": "article-journal",
        "jour": "article-journal",
        "inproceedings": "paper-conference",
        "conference": "paper-conference",
        "conf": "paper-conference",
        "book": "book",
        "phdthesis": "thesis",
        "mastersthesis": "thesis",
        "techreport": "report",
        "patent": "patent",
        "standard": "standard",
    }.get(etype, "article")
    corp = set(ent.get("corporate_authors") or [])
    csl_authors: list[dict[str, str]] = []
    for a in parse_authors(ent.get("author", ""), corp):
        if a["is_corporate"] or a["is_cjk"]:
            csl_authors.append({"literal": a["raw"]})
        else:
            inits = " ".join(f"{i}." for i in a["initials"])
            obj: dict[str, str] = {"family": a["surname"]}
            if inits:
                obj["given"] = inits
            csl_authors.append(obj)
    rf = ent.get("raw_fields") or {}
    out: dict[str, Any] = {
        "id": ent.get("key", "unknown"),
        "type": rev_type,
        "title": clean_latex_text(ent.get("title", "")),
        "author": csl_authors,
    }
    if ent.get("venue"):
        out["container-title"] = clean_latex_text(ent["venue"])
    if str(ent.get("year", "")).isdigit():
        out["issued"] = {"date-parts": [[int(ent["year"])]]}
    if rf.get("volume"):
        out["volume"] = rf["volume"]
    if rf.get("number"):
        out["issue"] = rf["number"]
    if rf.get("pages"):
        out["page"] = clean_pages(rf["pages"])
    doi = clean_doi(ent.get("doi", ""))
    if doi:
        out["DOI"] = doi
    url = (ent.get("url") or rf.get("url") or "").strip()
    if url:
        out["URL"] = url
    return json.dumps(out, ensure_ascii=False)


def _flush_ris_record(cur: dict[str, Any], idx: int) -> dict[str, Any]:
    raw_fields: dict[str, str] = {}
    for src_k, dst_k in (("volume", "volume"), ("number", "number"), ("abstract", "abstract"), ("note", "note"), ("publisher", "publisher")):
        if cur.get(src_k):
            val_s = str(cur[src_k])
            raw_fields[dst_k] = val_s[:300] if dst_k == "abstract" and len(val_s) > 300 else val_s
    sp = cur.get("start_page", "")
    ep = cur.get("end_page", "")
    if sp and ep:
        raw_fields["pages"] = clean_pages(f"{sp}-{ep}")
    elif sp:
        raw_fields["pages"] = clean_pages(sp)
    return {
        "key": cur.get("key") or f"ris_{idx}",
        "entry_type": cur.get("entry_type", "misc"),
        "author": "; ".join(cur.get("authors", [])),
        "corporate_authors": [],
        "title": cur.get("title", ""),
        "year": cur.get("year", ""),
        "venue": cur.get("venue") or cur.get("bt_venue") or cur.get("publisher", ""),
        "doi": clean_doi(cur.get("doi", "")),
        "url": cur.get("url", ""),
        "raw_fields": raw_fields,
    }


def parse_ris(text: str) -> list[dict[str, Any]]:
    """RIS parser supporting standard TY..ER fields."""
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] = {"authors": []}
    in_record = False
    for ln in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", ln)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            if in_record and (cur.get("title") or cur.get("authors") or cur.get("doi")):
                entries.append(_flush_ris_record(cur, len(entries) + 1))
            cur = {"authors": [], "entry_type": val.lower()}
            in_record = True
        elif tag in ("AU", "A1", "A2"):
            in_record = True
            cur["authors"].append(val)
        elif tag in ("TI", "T1"):
            in_record = True
            cur["title"] = val
        elif tag in ("PY", "Y1"):
            in_record = True
            ym = re.search(r"\d{4}", val)
            cur["year"] = ym.group(0) if ym else val
        elif tag in ("JO", "JF", "T2"):
            in_record = True
            cur["venue"] = val
        elif tag == "BT":
            in_record = True
            cur["bt_venue"] = val
        elif tag == "PB":
            in_record = True
            cur["publisher"] = val
        elif tag == "VL":
            in_record = True
            cur["volume"] = val
        elif tag == "IS":
            in_record = True
            cur["number"] = val
        elif tag == "SP":
            in_record = True
            cur["start_page"] = val
        elif tag == "EP":
            in_record = True
            cur["end_page"] = val
        elif tag == "DO":
            in_record = True
            cur["doi"] = val
        elif tag == "UR":
            in_record = True
            cur["url"] = val
        elif tag == "AB":
            in_record = True
            cur["abstract"] = val
        elif tag == "N1":
            in_record = True
            cur["note"] = val
        elif tag == "ID":
            in_record = True
            cur["key"] = val
        elif tag == "ER":
            if in_record:
                entries.append(_flush_ris_record(cur, len(entries) + 1))
            cur = {"authors": []}
            in_record = False
    if in_record and (cur.get("title") or cur.get("authors") or cur.get("doi")):
        entries.append(_flush_ris_record(cur, len(entries) + 1))
    return entries


def parse_endnote(text: str) -> list[dict[str, Any]]:
    """Parse EndNote tagged format (%0, %A, %T, %J, %B, %D, %V, %N, %P, %R, %U, %F)."""
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] = {"authors": [], "raw_fields": {}}
    in_rec = False

    def flush() -> None:
        nonlocal cur, in_rec
        if in_rec and (cur.get("title") or cur.get("authors") or cur.get("doi")):
            rf = cur["raw_fields"]
            etype_raw = cur.get("etype", "").lower()
            etype = "inproceedings" if "conference" in etype_raw else ("book" if "book" in etype_raw else ("phdthesis" if "thesis" in etype_raw else "article"))
            entries.append({
                "key": cur.get("key") or f"enw_{len(entries) + 1}",
                "entry_type": etype,
                "author": "; ".join(cur["authors"]),
                "corporate_authors": [],
                "title": cur.get("title", ""),
                "year": cur.get("year", ""),
                "venue": cur.get("venue") or cur.get("publisher", ""),
                "doi": clean_doi(cur.get("doi", "")),
                "url": cur.get("url", ""),
                "raw_fields": rf,
            })
        cur = {"authors": [], "raw_fields": {}}
        in_rec = False

    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            flush()
            continue
        m = re.match(r"^%([A-Za-z0-9])\s+(.*)$", s)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "0":
            flush()
            cur["etype"] = val
            in_rec = True
        else:
            in_rec = True
            if tag == "A":
                cur["authors"].append(val)
            elif tag == "T":
                cur["title"] = val
            elif tag in ("J", "B"):
                cur["venue"] = val
            elif tag == "I":
                cur["publisher"] = val
            elif tag == "D":
                ym = re.search(r"\d{4}", val)
                cur["year"] = ym.group(0) if ym else val
            elif tag == "V":
                cur["raw_fields"]["volume"] = val
            elif tag == "N":
                cur["raw_fields"]["number"] = val
            elif tag == "P":
                cur["raw_fields"]["pages"] = clean_pages(val)
            elif tag == "R":
                cur["doi"] = val
            elif tag == "U":
                cur["url"] = val
            elif tag == "X":
                cur["raw_fields"]["abstract"] = val[:300] if len(val) > 300 else val
            elif tag == "F":
                cur["key"] = val
    flush()
    return entries


def parse_cnki(text: str) -> list[dict[str, Any]]:
    """Parse CNKI RefWorks (RT/A1/T1/JF/YR/...) and NoteExpress ({Reference Type}:...) exports."""
    entries: list[dict[str, Any]] = []
    if "{Reference Type}:" in text:
        cur: dict[str, Any] = {"authors": [], "raw_fields": {}}
        in_rec = False

        def flush_ne() -> None:
            nonlocal cur, in_rec
            if in_rec and (cur.get("title") or cur.get("authors")):
                entries.append({
                    "key": cur.get("key") or f"cnki_{len(entries) + 1}",
                    "entry_type": cur.get("etype", "article"),
                    "author": "; ".join(cur["authors"]),
                    "corporate_authors": [],
                    "title": cur.get("title", ""),
                    "year": cur.get("year", ""),
                    "venue": cur.get("venue", ""),
                    "doi": clean_doi(cur.get("doi", "")),
                    "url": cur.get("url", ""),
                    "raw_fields": cur["raw_fields"],
                })
            cur = {"authors": [], "raw_fields": {}}
            in_rec = False

        for ln in text.splitlines():
            s = ln.strip()
            if not s:
                flush_ne()
                continue
            m = re.match(r"^\{([^}]+)\}:\s*(.*)$", s)
            if not m:
                continue
            tag, val = m.group(1).strip().lower(), m.group(2).strip()
            if tag == "reference type":
                flush_ne()
                et = "inproceedings" if "conference" in val.lower() else ("phdthesis" if "thesis" in val.lower() else "article")
                cur["etype"] = et
                in_rec = True
            else:
                in_rec = True
                if tag == "author":
                    cur["authors"].extend([x.strip() for x in re.split(r"[;；、]", val) if x.strip()])
                elif tag == "title":
                    cur["title"] = val
                elif tag in ("journal", "booktitle"):
                    cur["venue"] = val
                elif tag == "year":
                    ym = re.search(r"\d{4}", val)
                    cur["year"] = ym.group(0) if ym else val
                elif tag == "volume":
                    cur["raw_fields"]["volume"] = val
                elif tag == "issue":
                    cur["raw_fields"]["number"] = val
                elif tag == "pages":
                    cur["raw_fields"]["pages"] = clean_pages(val)
                elif tag == "doi":
                    cur["doi"] = val
                elif tag == "url":
                    cur["url"] = val
        flush_ne()

    if not re.search(r"^RT\s+", text, re.M):
        return entries

    # CNKI RefWorks style: RT / A1 / T1 / JF / YR / VO / IS / OP / DO / LK
    cur = {"authors": [], "raw_fields": {}}
    in_rec = False

    def flush_rw() -> None:
        nonlocal cur, in_rec
        if in_rec and (cur.get("title") or cur.get("authors")):
            entries.append({
                "key": cur.get("key") or f"cnki_{len(entries) + 1}",
                "entry_type": cur.get("etype", "article"),
                "author": "; ".join(cur["authors"]),
                "corporate_authors": [],
                "title": cur.get("title", ""),
                "year": cur.get("year", ""),
                "venue": cur.get("venue", ""),
                "doi": clean_doi(cur.get("doi", "")),
                "url": cur.get("url", ""),
                "raw_fields": cur["raw_fields"],
            })
        cur = {"authors": [], "raw_fields": {}}
        in_rec = False

    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            flush_rw()
            continue
        m = re.match(r"^([A-Z][A-Z0-9])\s+(.*)$", s)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "RT":
            flush_rw()
            et = "inproceedings" if "conference" in val.lower() else ("phdthesis" if "thesis" in val.lower() else "article")
            cur["etype"] = et
            in_rec = True
        elif in_rec and not val.startswith("- "):
            if tag in ("A1", "AU"):
                cur["authors"].extend([x.strip() for x in re.split(r"[;；]", val) if x.strip()])
            elif tag in ("T1", "TI"):
                cur["title"] = val
            elif tag in ("JF", "JO", "T2"):
                cur["venue"] = val
            elif tag == "YR":
                ym = re.search(r"\d{4}", val)
                cur["year"] = ym.group(0) if ym else val
            elif tag == "VO":
                cur["raw_fields"]["volume"] = val
            elif tag == "IS":
                cur["raw_fields"]["number"] = val
            elif tag in ("OP", "PP"):
                cur["raw_fields"]["pages"] = clean_pages(val)
            elif tag == "DO":
                cur["doi"] = val
            elif tag in ("LK", "UL"):
                cur["url"] = val
    flush_rw()
    return entries


def parse_numbered_refs(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for num, body in REF_LINE_RE.findall(text):
        year_m = re.search(r"\b(1[89]\d{2}|20[0-3]\d)\b", body)
        doi_m = re.search(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b", body)
        entries.append(
            {
                "key": num,
                "entry_type": "misc",
                "author": body.split(".", 1)[0].strip() if "." in body else "",
                "corporate_authors": [],
                "title": body.strip(),
                "year": year_m.group(1) if year_m else "",
                "venue": "",
                "doi": clean_doi(doi_m.group(1)) if doi_m else "",
                "url": "",
                "raw": body.strip(),
                "raw_fields": {},
            }
        )
    return entries


def is_preprint_entry(ent: dict[str, Any]) -> bool:
    rf = ent.get("raw_fields") or {}
    haystack = " ".join(
        str(x)
        for x in (
            ent.get("doi", ""),
            ent.get("venue", ""),
            ent.get("url", ""),
            rf.get("archiveprefix", ""),
            rf.get("eprint", ""),
            rf.get("howpublished", ""),
            rf.get("note", ""),
            rf.get("url", ""),
        )
    ).lower()
    return any(tok in haystack for tok in ("arxiv", "biorxiv", "medrxiv", "ssrn", "preprint", "10.48550/arxiv"))


# ---------------------------------------------------------------------------
# Style Formatters: GB/T 7714-2015, APA 7th, IEEE, BibTeX, RIS
# ---------------------------------------------------------------------------

def _ensure_single_period(s: str) -> str:
    return re.sub(r"\.\.+", ".", s.rstrip())


def format_gbt7714(ent: dict[str, Any], idx: int | None = None) -> str:
    prefix = f"[{idx}] " if idx is not None else ""
    corp = set(ent.get("corporate_authors") or [])
    author = format_authors_gbt7714(ent.get("author", ""), corp)
    title = clean_latex_text(ent.get("title") or "[Title Unknown]").rstrip(".")
    venue = clean_latex_text(ent.get("venue") or "").rstrip(".")
    year = (ent.get("year") or "n.d.").strip()
    rf = ent.get("raw_fields") or {}
    etype = (ent.get("entry_type") or "").lower()
    url = (ent.get("url") or rf.get("url") or "").strip()

    if etype in ("inproceedings", "conference", "conf", "cpaper") or rf.get("booktitle"):
        type_tag = "[C]"
    elif etype in ("book", "monograph"):
        type_tag = "[M]"
    elif etype in ("phdthesis", "mastersthesis", "thes"):
        type_tag = "[D]"
    elif etype in ("patent",):
        type_tag = "[P]"
    elif etype in ("standard",):
        type_tag = "[S]"
    elif etype in ("techreport", "rprt"):
        type_tag = "[R]"
    elif is_preprint_entry(ent) or (etype in ("misc", "online", "elec") and url):
        type_tag = "[EB/OL]"
    elif venue:
        type_tag = "[J]"
    else:
        type_tag = "[Z]"

    pub_detail = year
    vol = str(rf.get("volume", "")).strip()
    num = str(rf.get("number", "")).strip()
    pages = clean_pages(str(rf.get("pages", "")))
    if vol and num:
        pub_detail += f", {vol}({num})"
    elif vol:
        pub_detail += f", {vol}"
    elif num:
        pub_detail += f", ({num})"
    if pages:
        pub_detail += f": {pages}"

    doi = clean_doi(ent.get("doi", ""))
    doi_part = f". DOI:{doi}" if doi else ""
    urldate = (ent.get("urldate") or rf.get("urldate") or "").strip()
    date_tag = f"[{urldate}]" if (type_tag == "[EB/OL]" and urldate) else ""
    url_part = f". {url}" if (type_tag == "[EB/OL]" and url and url not in venue) else ""
    address = (ent.get("address") or rf.get("address") or "").strip()

    if type_tag == "[C]" and venue:
        core = f"{prefix}{author}. {title}{type_tag}//{venue}. {pub_detail}{doi_part}."
    elif type_tag in ("[M]", "[D]") and address and venue:
        core = f"{prefix}{author}. {title}{type_tag}. {address}: {venue}, {pub_detail}{doi_part}."
    else:
        venue_part = f"{venue}, " if venue else ""
        core = f"{prefix}{author}. {title}{type_tag}. {venue_part}{pub_detail}{date_tag}{url_part}{doi_part}."
    return _ensure_single_period(core)


def format_apa(ent: dict[str, Any]) -> str:
    corp = set(ent.get("corporate_authors") or [])
    author = format_authors_apa(ent.get("author", ""), corp).rstrip()
    year = (ent.get("year") or "n.d.").strip()
    title = clean_latex_text(ent.get("title") or "Untitled").rstrip(".")
    venue = clean_latex_text(ent.get("venue") or "").rstrip(".")
    rf = ent.get("raw_fields") or {}
    vol = str(rf.get("volume", "")).strip()
    num = str(rf.get("number", "")).strip()
    pages = clean_pages(str(rf.get("pages", "")))
    doi = clean_doi(ent.get("doi", ""))
    url = (ent.get("url") or rf.get("url") or "").strip()

    venue_part = ""
    if venue:
        venue_part = f" {venue}"
        if vol and num:
            venue_part += f", {vol}({num})"
        elif vol:
            venue_part += f", {vol}"
        if pages:
            venue_part += f", {pages}"
        venue_part += "."
    elif pages:
        venue_part = f" pp. {pages}."

    locator = f" https://doi.org/{doi}" if doi else (f" {url}" if url else "")
    return _ensure_single_period(f"{author} ({year}). {title}.{venue_part}{locator}".strip())


def format_ieee(ent: dict[str, Any], idx: int) -> str:
    corp = set(ent.get("corporate_authors") or [])
    author = format_authors_ieee(ent.get("author", ""), corp)
    title = clean_latex_text(ent.get("title") or "Untitled").rstrip(".")
    venue = clean_latex_text(ent.get("venue") or "").rstrip(".")
    year = (ent.get("year") or "n.d.").strip()
    rf = ent.get("raw_fields") or {}
    url = (ent.get("url") or rf.get("url") or "").strip()
    parts = [f'[{idx}] {author}, "{title},"']
    if venue:
        parts.append(venue)
    if rf.get("volume"):
        parts.append(f"vol. {rf['volume']}")
    if rf.get("number"):
        parts.append(f"no. {rf['number']}")
    if rf.get("pages"):
        parts.append(f"pp. {clean_pages(rf['pages'])}")
    parts.append(year)
    doi = clean_doi(ent.get("doi", ""))
    if doi:
        parts.append(f"doi: {doi}")
    elif url:
        parts.append(f"[Online]. Available: {url}")
    return _ensure_single_period(f"{parts[0]} {', '.join(parts[1:])}.")


def format_bibtex(ent: dict[str, Any]) -> str:
    etype = (ent.get("entry_type") or "misc").lower()
    type_map = {"jour": "article", "conf": "inproceedings", "cpaper": "inproceedings", "thes": "phdthesis", "rprt": "techreport", "elec": "misc"}
    etype = type_map.get(etype, etype)
    key = ent.get("key") or "unknown"
    rf = ent.get("raw_fields") or {}
    fields: list[tuple[str, str]] = []
    if ent.get("author"):
        fields.append(("author", format_authors_bibtex(ent["author"])))
    if ent.get("title"):
        fields.append(("title", ent["title"]))
    if ent.get("venue"):
        v_field = "booktitle" if (etype == "inproceedings" or rf.get("booktitle")) else ("publisher" if etype == "book" else "journal")
        fields.append((v_field, ent["venue"]))
    if ent.get("year"):
        fields.append(("year", ent["year"]))
    for fk in ("volume", "number", "pages"):
        if rf.get(fk):
            fields.append((fk, clean_pages(rf[fk]) if fk == "pages" else rf[fk]))
    doi = clean_doi(ent.get("doi", ""))
    if doi:
        fields.append(("doi", doi))
    url = (ent.get("url") or rf.get("url") or "").strip()
    if url:
        fields.append(("url", url))
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields)
    return f"@{etype}{{{key},\n{body}\n}}" if body else f"@{etype}{{{key}}}"


def format_ris(ent: dict[str, Any]) -> str:
    etype = (ent.get("entry_type") or "misc").lower()
    ty_map = {"article": "JOUR", "inproceedings": "CONF", "conference": "CONF", "book": "BOOK", "phdthesis": "THES", "techreport": "RPRT", "misc": "GEN"}
    ty = ty_map.get(etype, "JOUR" if ent.get("venue") else "GEN")
    lines = [f"TY  - {ty}", f"ID  - {ent.get('key', 'unknown')}"]
    for a in parse_authors(ent.get("author", ""), set(ent.get("corporate_authors") or [])):
        lines.append(f"AU  - {a['raw']}")
    if ent.get("title"):
        lines.append(f"TI  - {clean_latex_text(ent['title'])}")
    if ent.get("venue"):
        lines.append(f"JO  - {clean_latex_text(ent['venue'])}")
    if ent.get("year"):
        lines.append(f"PY  - {ent['year']}")
    rf = ent.get("raw_fields") or {}
    if rf.get("volume"):
        lines.append(f"VL  - {rf['volume']}")
    if rf.get("number"):
        lines.append(f"IS  - {rf['number']}")
    if rf.get("pages"):
        pgs = clean_pages(rf["pages"])
        if "-" in pgs:
            sp, ep = pgs.split("-", 1)
            lines.append(f"SP  - {sp}")
            lines.append(f"EP  - {ep}")
        else:
            lines.append(f"SP  - {pgs}")
    doi = clean_doi(ent.get("doi", ""))
    if doi:
        lines.append(f"DO  - {doi}")
    url = (ent.get("url") or rf.get("url") or "").strip()
    if url:
        lines.append(f"UR  - {url}")
    lines.append("ER  -")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Manuscript Splitting, Range Expansion, Author-Year & Alignment Audit
# ---------------------------------------------------------------------------

def split_manuscript_and_refs(text: str) -> tuple[str, str, str, str]:
    """Split manuscript into (before_refs, ref_heading_line, ref_block, after_refs)."""
    m = TRAILING_REF_HEADING_RE.search(text)
    if not m:
        return text, "", "", ""
    before = text[: m.start()].rstrip()
    header = m.group(0).strip()
    tail = text[m.end() :]
    nm = NEXT_SECTION_HEADING_RE.search(tail)
    if nm:
        ref_block = tail[: nm.start()].strip()
        after = tail[nm.start() :].strip()
    else:
        ref_block = tail.strip()
        after = ""
    return before, header, ref_block, after


def extract_all_numeric_cite_keys(text: str) -> list[str]:
    """Extract numeric citation keys from bracket and superscript formats in appearance order."""
    keys: list[str] = []
    for m in ALL_NUM_CITE_RE.finditer(text):
        spec = (m.group("s1") or m.group("s2") or m.group("s3") or m.group("s4") or m.group("s5") or "").strip("[] ")
        keys.extend(expand_num_spec(spec))
    return keys


def replace_all_numeric_cites(text: str, mapper_fn: Any) -> str:
    """Replace bracket and superscript numeric citations while preserving wrapper markup."""
    def _repl(m: re.Match[str]) -> str:
        raw_spec = (m.group("s1") or m.group("s2") or m.group("s3") or m.group("s4") or m.group("s5") or "")
        had_inner_brack = raw_spec.strip().startswith("[")
        clean_spec = raw_spec.strip("[] ")
        mapped = mapper_fn(expand_num_spec(clean_spec))
        compressed = compress_num_list(mapped)
        if m.group("caret_brace") is not None:
            return f"^{{{compressed}}}"
        if m.group("caret_brack") is not None:
            return f"^[{compressed}]"
        if m.group("sup_tag") is not None:
            inner = f"[{compressed}]" if had_inner_brack else compressed
            return f"<sup>{inner}</sup>"
        if m.group("tex_sup") is not None:
            inner = f"[{compressed}]" if had_inner_brack else compressed
            return f"\\textsuperscript{{{inner}}}"
        return f"[{compressed}]"

    return ALL_NUM_CITE_RE.sub(_repl, text)


def extract_arxiv_id(ent: dict[str, Any]) -> str:
    rf = ent.get("raw_fields") or {}
    hay = " ".join(str(x) for x in (ent.get("eprint", ""), rf.get("eprint", ""), ent.get("doi", ""), ent.get("venue", ""), ent.get("url", "")))
    m = re.search(r"(?:arxiv[:/]|10\.48550/arxiv\.)([a-z-]+/\d{7}|\d{4}\.\d{4,5})(?:v\d+)?", hay, re.I)
    return m.group(1).lower() if m else ""


def title_similarity(t1: str, t2: str) -> float:
    """JabRef-inspired combined Dice-bigram + token-Jaccard similarity over normalized titles."""
    n1 = norm_title(t1)
    n2 = norm_title(t2)
    if not n1 or not n2:
        return 0.0
    if n1 == n2:
        return 1.0
    bg1 = Counter(n1[i : i + 2] for i in range(max(len(n1) - 1, 0)))
    bg2 = Counter(n2[i : i + 2] for i in range(max(len(n2) - 1, 0)))
    inter_bg = sum((bg1 & bg2).values())
    tot_bg = sum(bg1.values()) + sum(bg2.values())
    dice = (2.0 * inter_bg / tot_bg) if tot_bg else 0.0

    def _norm_tok(tok: str) -> str:
        t = re.sub(r"is(e|ing|ed|ation)$", r"iz\1", tok)
        t = re.sub(r"([bcdfghjklmnpqrstvwxyz])our$", r"\1or", t)
        return t

    w1 = {_norm_tok(t) for t in extract_claim_tokens(clean_latex_text(t1))}
    w2 = {_norm_tok(t) for t in extract_claim_tokens(clean_latex_text(t2))}
    jac = (len(w1 & w2) / len(w1 | w2)) if (w1 or w2) else dice
    return round(0.65 * dice + 0.35 * jac, 4)


def types_compatible(t1: str, t2: str) -> bool:
    """Return True unless entries belong to incompatible monograph vs article classes."""
    mono = {"book", "monograph", "phdthesis", "mastersthesis", "thes"}
    art = {"article", "jour", "inproceedings", "conference", "conf", "cpaper"}
    a, b = (t1 or "").lower(), (t2 or "").lower()
    if (a in mono and b in art) or (b in mono and a in art):
        return False
    return True


def assign_author_year_suffixes(entries: list[dict[str, Any]]) -> dict[str, str]:
    """Assign deterministic 2020a/2020b disambiguation suffixes for same-author same-year works."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        sur = first_author_surname(e)
        yr = str(e.get("year", "")).strip()
        if sur and yr:
            groups[(sur, yr)].append(e)
    assigned: dict[str, str] = {}
    for (sur, yr), grp in groups.items():
        if len(grp) > 1:
            for idx, e in enumerate(grp):
                suf = f"{yr}{chr(ord('a') + idx)}"
                e["year_disambig"] = suf
                assigned[str(e["key"])] = suf
    return assigned


def expand_num_spec(spec: str) -> list[str]:
    out: list[str] = []
    for part in spec.split(","):
        part = part.strip()
        dash_m = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
        if dash_m:
            a, b = int(dash_m.group(1)), int(dash_m.group(2))
            if a <= b and (b - a) <= 200:
                out.extend(str(n) for n in range(a, b + 1))
        elif part.isdigit():
            out.append(part)
    return out


def compress_num_list(nums: list[str]) -> str:
    """Compress consecutive sorted integers >=3 into ranges (e.g., 1,2,3 -> 1-3)."""
    if not nums or not all(n.isdigit() for n in nums):
        return ",".join(nums)
    ordered = sorted({int(n) for n in nums})
    parts: list[str] = []
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and ordered[j + 1] == ordered[j] + 1:
            j += 1
        if j - i >= 2:
            parts.append(f"{ordered[i]}-{ordered[j]}")
        elif j == i + 1:
            parts.append(str(ordered[i]))
            parts.append(str(ordered[j]))
        else:
            parts.append(str(ordered[i]))
        i = j + 1
    return ",".join(parts)


PAREN_ANY_RE = re.compile(r"[（(]([^()（）]{4,140})[）)]")
EN_AY_SEG_RE = re.compile(
    r"^(?:(?:see|cf\.?|e\.g\.?,?)\s+)?([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]{1,30})"
    r"(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+))?,?\s*((?:19|20)\d{2}[a-z]?)$"
)
ZH_AY_SEG_RE = re.compile(
    r"^([\u4e00-\u9fff]{2,4}?)(?:\s*(?:等|[、，]\s*[\u4e00-\u9fff]{2,4}))*\s*[,，]?\s*((?:19|20)\d{2}[a-z]?)$"
)
EN_NARRATIVE_AY_RE = re.compile(
    r"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]{1,30})\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+)\s*\(((?:19|20)\d{2}[a-z]?)\)"
)
ZH_NARRATIVE_AY_RE = re.compile(
    r"([\u4e00-\u9fff]{2,4}?)\s*等\s*[（(]((?:19|20)\d{2}[a-z]?)[）)]"
)


def extract_author_year_mentions(text: str) -> list[dict[str, str]]:
    """Extract English and Chinese parenthetical/narrative author-year citations safely."""
    mentions: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for m in PAREN_ANY_RE.finditer(text):
        inner = m.group(1).strip()
        for seg in re.split(r"[;；]", inner):
            seg = seg.strip()
            em = EN_AY_SEG_RE.match(seg)
            if em:
                sur, yr = em.group(1), em.group(2)
                if sur.lower() in NON_AUTHOR_WORDS or sur.isupper():
                    continue
                sig = (sur.lower(), yr.lower())
                if sig not in seen:
                    seen.add(sig)
                    mentions.append({"raw": seg, "surname": sur.lower(), "year": yr.lower()})
                continue
            zm = ZH_AY_SEG_RE.match(seg)
            if zm:
                sur, yr = zm.group(1), zm.group(2)
                if sur.endswith("等") and len(sur) >= 3:
                    sur = sur[:-1]
                sig = (sur, yr.lower())
                if sig not in seen:
                    seen.add(sig)
                    mentions.append({"raw": seg, "surname": sur, "year": yr.lower()})

    explicit_follow_re = re.compile(r"^\s*(?:\\(?:cite|textcite|parencite|autocite|footcite)|\[|\^|<sup>)", re.I)

    for m in EN_NARRATIVE_AY_RE.finditer(text):
        if explicit_follow_re.match(text[m.end() : m.end() + 20]):
            continue
        sur, yr = m.group(1), m.group(2)
        if sur.lower() in NON_AUTHOR_WORDS or sur.isupper():
            continue
        sig = (sur.lower(), yr.lower())
        if sig not in seen:
            seen.add(sig)
            mentions.append({"raw": m.group(0), "surname": sur.lower(), "year": yr.lower()})

    for m in ZH_NARRATIVE_AY_RE.finditer(text):
        if explicit_follow_re.match(text[m.end() : m.end() + 20]):
            continue
        sur, yr = m.group(1), m.group(2)
        sig = (sur, yr.lower())
        if sig not in seen:
            seen.add(sig)
            mentions.append({"raw": m.group(0), "surname": sur, "year": yr.lower()})

    return mentions


def resolve_author_year(surname: str, year: str, entries: list[dict[str, Any]]) -> list[str]:
    """Match normalized (surname, year[a|b]) against bibliography entries."""
    yr_low = year.strip().lower()
    has_suffix = bool(re.match(r"^\d{4}[a-z]$", yr_low))
    yr_base = re.sub(r"[a-z]$", "", yr_low)
    matches: list[str] = []
    for e in entries:
        e_yr = str(e.get("year", "")).strip().lower()
        if e_yr != yr_base:
            continue
        if first_author_surname(e) != surname:
            continue
        e_dis = str(e.get("year_disambig", "")).strip().lower()
        if has_suffix and e_dis and e_dis != yr_low:
            continue
        matches.append(str(e["key"]))
    return matches


def is_heading_or_caption(sentence: str) -> bool:
    return bool(CAPTION_OR_HEADING_RE.match(sentence))


def extract_claim_tokens(text: str) -> set[str]:
    tokens = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", text)}
    for acr in re.findall(r"\b([A-Z]{2,8})\b", text):
        if acr in KNOWN_UPPER_ACR_TOKENS or len(acr) >= 3:
            tokens.add(acr.lower())
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for i in range(len(run) - 1):
            tokens.add(run[i : i + 2])
    return tokens


def check_entry_metadata_sanity(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect malformed DOIs or implausible publication years without fabricating values."""
    issues: list[dict[str, Any]] = []
    for e in entries:
        key = str(e.get("key", "?"))
        doi = clean_doi(e.get("doi", ""))
        if doi and not DOI_VALID_RE.match(doi):
            issues.append({"issue": "malformed_doi", "key": key, "value": doi})
        yr = str(e.get("year", "")).strip()
        if yr:
            if not yr.isdigit() or not (1800 <= int(yr) <= 2035):
                issues.append({"issue": "implausible_year", "key": key, "value": yr})
    return issues


def audit_claim_citation_alignment(
    body_text: str, entry_map: dict[str, dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Audit EN/ZH prose author/year mismatches and sentence-level topical support overlap."""
    mismatches: list[dict[str, Any]] = []
    claim_audit: list[dict[str, Any]] = []
    norm = re.sub(r"\s+", " ", body_text).strip()
    if not norm:
        return mismatches, claim_audit
    protected = re.sub(r"\b(et\s+al|e\.g|i\.e|Fig|Figs|Eq|Eqs|vs|Dr|Prof)\.", r"\1<DOT>", norm, flags=re.I)
    for raw_sent in re.split(r"(?<=[.!?])\s+|(?<=[。！？])\s*", protected):
        sent = raw_sent.replace("<DOT>", ".").strip()
        if not sent:
            continue
        cited_keys: list[str] = []
        for grp in LATEX_CITE_RE.findall(sent):
            cited_keys.extend(k.strip() for k in grp.split(",") if k.strip())
        cited_keys.extend(extract_all_numeric_cite_keys(sent))
        if not cited_keys:
            continue

        # Check explicit EN or ZH narrative surname + year against immediately adjacent citation group
        cite_group_pat = (
            r"(?P<cgrp>(?:\\(?:cite[a-zA-Z*]*|textcite|parencite|autocite|footcite|nocite)\s*(?:\[[^\]]*\]\s*)*\{[^}]+\})"
            r"|(?:\^\{\d+(?:\s*[-–—,]\s*\d+)*\})|(?:\^\[\d+(?:\s*[-–—,]\s*\d+)*\])"
            r"|(?:<sup>\s*\[?\d+(?:\s*[-–—,]\s*\d+)*\]?\s*</sup>)"
            r"|(?:\\textsuperscript\{\s*\[?\d+(?:\s*[-–—,]\s*\d+)*\]?\s*\})"
            r"|(?:\[\d+(?:\s*[-–—,]\s*\d+)*\]))"
        )
        en_cue = re.search(
            rf"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]{{1,30}})(?:\s+et\s+al\.)?\s*\(((?:19|20)\d{{2}})\)[^{{.\n!?\[\]]{{0,25}}{cite_group_pat}",
            sent,
        )
        zh_cue = re.search(
            rf"([\u4e00-\u9fff]{{2,4}}?)\s*等?\s*[（(]((?:19|20)\d{{2}})[）)][^。！？\n\[\]]{{0,15}}{cite_group_pat}",
            sent,
        )
        for cue in (en_cue, zh_cue):
            if not cue:
                continue
            raw_sur = cue.group(1)
            cue_sur = raw_sur if CJK_RE.search(raw_sur) else raw_sur.lower()
            if CJK_RE.search(cue_sur) and cue_sur.endswith("等") and len(cue_sur) >= 3:
                cue_sur = cue_sur[:-1]
            cue_yr = cue.group(2)
            adj_raw = cue.group("cgrp")
            adj_keys: list[str] = []
            for grp in LATEX_CITE_RE.findall(adj_raw):
                adj_keys.extend(k.strip() for k in grp.split(",") if k.strip())
            adj_keys.extend(extract_all_numeric_cite_keys(adj_raw))
            adj_ents = [(ck, entry_map[ck]) for ck in adj_keys if ck in entry_map]
            if not adj_ents:
                continue
            any_match = any(
                (not first_author_surname(ent) or first_author_surname(ent) == cue_sur)
                and (not str(ent.get("year", "")).strip() or str(ent.get("year", "")).strip() == cue_yr)
                for _, ent in adj_ents
            )
            if not any_match:
                first_ck, first_ent = adj_ents[0]
                mismatches.append({
                    "issue": "citation_metadata_mismatch",
                    "key": first_ck,
                    "prose_cue": f"{cue_sur} ({cue_yr})",
                    "entry_cue": f"{first_author_surname(first_ent) or '?'} ({str(first_ent.get('year', '')).strip() or '?'})",
                    "sentence": sent[:180],
                })

        # Claim-to-entry topical lexical overlap audit on substantive sentences (strip cite keys first)
        sent_prose = LATEX_CITE_RE.sub(" ", sent)
        sent_prose = ALL_NUM_CITE_RE.sub(" ", sent_prose)
        sent_toks = extract_claim_tokens(sent_prose) - TOPIC_STOPWORDS
        if len(sent_toks) >= 6:
            valid_ents = [entry_map[k] for k in cited_keys if k in entry_map]
            if valid_ents:
                best_overlap = 0
                for ent in valid_ents:
                    rf = ent.get("raw_fields") or {}
                    ref_blob = " ".join(
                        str(x)
                        for x in (ent.get("title", ""), ent.get("venue", ""), ent.get("author", ""), rf.get("abstract", ""), rf.get("note", ""))
                    )
                    ref_toks = extract_claim_tokens(ref_blob) - TOPIC_STOPWORDS
                    best_overlap = max(best_overlap, len(sent_toks & ref_toks))
                claim_audit.append({
                    "sentence": sent[:180],
                    "cited_keys": list(dict.fromkeys(cited_keys)),
                    "overlap_tokens": best_overlap,
                    "support_level": "aligned" if best_overlap > 0 else "potential_topic_mismatch",
                })
    return mismatches, claim_audit
