#!/usr/bin/env python3
"""Extract pubinfo, section-anchored atomic Nanopublication units, JSON-LD, TriG, and result.json."""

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

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.I)
YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
SUP_SUB_STRIP_RE = re.compile(r"[\^_]\{([^}]*)\}")

# --- Safe ligature & compound-preserving dehyphenation ---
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
    "english", "french", "german", "chinese",
    "generator", "target", "task", "step", "shift", "sequence",
    "attention", "dot", "scale", "state", "layer", "rank", "data", "model",
    "large", "small", "inference", "feedback", "fold", "cap", "bare", "exact",
    "closed", "ground", "context", "rule", "type", "single",
    "double", "triple", "pair", "post",
}
COMPOUND_RIGHT_PREFIXES = (
    "to-", "of-", "in-", "on-", "based", "free", "like", "level", "time",
    "scale", "rate", "width", "length", "fold", "specific", "driven", "guided",
    "conditioned", "trained", "training", "tuned", "tuning", "consistent", "consistency", "agnostic",
    "layer", "dimensional", "order", "state", "stage", "step", "way", "body",
    "particle", "spin", "band", "film", "cap", "benchmark", "sequence", "reduce",
    "rank", "shot", "back", "term", "wise", "class",
)

# --- PDF page noise & section heading detection ---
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
PRL_RUNIN_RE = re.compile(r"^([A-Z][^\n]{3,65})\.\s*[—–-]{1,2}\s*(.*)$")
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

# --- Claim parsing, attribution & condition patterns ---
ABBREV_DOT_RE = re.compile(
    r"\b(et\s+al|Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Secs|Tab|Tabs|Vol|No|Dr|Prof|vs|i\.e|e\.g|cf|ca|etc|St|App|Suppl|pp?)\.",
    re.I,
)
DECIMAL_DOT_RE = re.compile(r"(?<=\d)\.(?=\d)")

def _load_ontology() -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    vp = Path(__file__).resolve().parent.parent / "references" / "relation_vocabulary.json"
    if vp.is_file():
        try:
            data = json.loads(vp.read_text(encoding="utf-8"))
            return data.get("verb_to_canonical", {}), data.get("canonical_ontology", {})
        except Exception:
            pass
    return {}, {}


_VOCAB_INIT, _ONTOLOGY_INIT = _load_ontology()
_EXCLUDED_BARE_STEMS = {"lower", "bound", "consistent", "scale", "treat"}
_EN_VERBS_LIST = sorted(
    [k for k in _VOCAB_INIT if re.fullmatch(r"[A-Za-z]+", k) and k.lower() not in _EXCLUDED_BARE_STEMS],
    key=len,
    reverse=True,
)
_ZH_VERBS_LIST = sorted(
    [k for k in _VOCAB_INIT if re.search(r"[\u4e00-\u9fff]", k)],
    key=len,
    reverse=True,
)
EN_CLAIM_VERBS = "|".join(re.escape(v) for v in _EN_VERBS_LIST) or "increases?|decreases?|demonstrates?|shows?"
ZH_CLAIM_VERBS = "|".join(re.escape(v) for v in _ZH_VERBS_LIST) or "提高|降低|表明|导致"
CLAIM_VERB_RE = re.compile(rf"(\b(?:{EN_CLAIM_VERBS})\b|(?:{ZH_CLAIM_VERBS}))", re.I)

AMBIGUOUS_NOUN_VERBS = {
    "cause", "causes", "increase", "increases", "decrease", "decreases", "show", "shows",
    "measure", "measures", "support", "supports", "yield", "yields", "produce", "produces",
    "trigger", "triggers", "boost", "boosts", "block", "blocks", "display", "displays",
    "require", "requires", "achieve", "achieves", "reduce", "reduces", "improve", "improves",
}
NOUN_DET_BEFORE_RE = re.compile(
    r"(?:\b(?:a|an|the|this|that|these|those|its|their|our|my|his|her|such|any|some|each|every|"
    r"at|of|for|in|on|as|from|by|with|into|to|"
    r"efficient|final|root|main|primary|direct|net|total|overall|slight|large|small|significant|relative|"
    r"upper|lower|high|higher|low|further|increased|decreased|reduced|enhanced)\s+)$",
    re.I,
)

SPLIT_CLAUSE_RE = re.compile(
    rf"(?:;\s+|,\s*(?:whereas|while|however|but|yet)\s+|"
    rf"，\s*(?:而|然而|但是|但|相反|与之相对)\s*|"
    rf",\s+and\s+(?=[A-Z][A-Za-z0-9\-]{{1,25}}(?:\s+[A-Za-z0-9\-]{{1,20}}){{0,4}}\s+(?:{EN_CLAIM_VERBS})\b))"
)

REPORT_FRAME_EN_RE = re.compile(
    r"^((?:[A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?\s*\(\d{4}[a-z]?\))|"
    r"(?:Prior|Previous|Earlier)\s+(?:work|studies|evaluations|methods|literature)(?:\s*(?:\([^)]{4,60}\)|\[\d+(?:,\s*\d+)*\]))?|"
    r"\[\d+(?:,\s*\d+)*\])\s+"
    r"(?:have\s+)?(?:showed|shown|reported|demonstrated|found|argued|observed|proposed|noted|claimed|indicated|suggested)\s+"
    r"(?:that\s+)?(.+)$"
)
REPORT_FRAME_ZH_RE = re.compile(
    r"^([A-Za-z\u4e00-\u9fff·\-]{2,28}(?:\s*等)?\s*[（(]\d{4}[a-z]?[)）]|先前研究|已有研究|前人研究)\s*"
    r"(?:研究)?(?:表明|指出|发现|证明|报道|显示)\s*[:：，,]?\s*(.+)$"
)
CITE_CUE_RE = re.compile(
    r"(\([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?(?:;\s*[^)]{3,80})?\)|"
    r"[A-Z][A-Za-z\-]+\s+et\s+al\.(?:\s*\(\d{4}[a-z]?\))?|"
    r"[A-Za-z\u4e00-\u9fff·\-]{2,20}\s*等\s*[（(]\d{4}[)）]|"
    r"\[\d+(?:,\s*\d+)*\])"
)
DIRECT_SELF_CUE_RE = re.compile(
    r"\b(?:we|our|this\s+(?:paper|study|work|framework|method|model|approach)|"
    r"table\s+\d+|fig(?:ure)?\.?\s*\d+|appendix)\b|本文|本研究|我们",
    re.I,
)
COMPARATIVE_CUE_RE = re.compile(
    r"\b(?:outperforms?|surpasses?|exceeds?|improves?\s+[^.]{0,40}\s+over|"
    r"faster\s+than|better\s+than|versus|compared\s+(?:to|with)|in\s+contrast\s+to|"
    r"previously\s+leading|state-of-the-art|sota)\b|优于|超过|胜过|高于|相比",
    re.I,
)

COND_LEAD_RE = re.compile(
    r"^((?:(?:Under|At|When|With|During|Within|Across|In\s+the\s+[a-z\-]+\s+(?:limit|regime)|"
    r"On\s+[A-Z0-9][A-Za-z0-9\-]+(?:\s+[A-Za-z0-9\-]+){0,3}|"
    r"For\s+(?:large\s+enough\s+N|[a-zA-Z]\s*[<>=≤≥][^,]{1,20}))[^,;]{2,65}),\s+)(.+)$"
)
COND_ZH_LEAD_RE = re.compile(
    r"^((?:在[^，。]{2,32}(?:下|中|内|条件下)|当[^，。]{2,32}时|对于[^，。]{2,32})[，,]\s*)(.+)$"
)
COND_INLINE_RE = re.compile(
    r"\b((?:[Uu]nder|[Aa]t|[Ww]hen|[Ww]ith|[Dd]uring|[Ww]ithin|[Oo]n\s+(?:[A-Z0-9][A-Za-z0-9\-]+|the\s+[^,;]{3,35}))\s+[^,;]{3,55})"
)
FIG_TABLE_RE = re.compile(r"\b(?:Table|Tab\.|Fig\.|Figure|Eq\.|Equation)\s*\d+[a-zA-Z]?\b|表\s*\d+|图\s*\d+")

DISCOURSE_LEAD_RE = re.compile(
    r"^(?:[•▪●\-–—]\s*|\^\{[^}]+\}\s*|"
    r"(?:Here,?\s+instead,|Here,|First,|Second,|Third,|Finally,|Furthermore,|Moreover,|"
    r"What['’]s\s+more,|Notably,|Remarkably,|Specifically,|Thus,|Therefore,|Next,|"
    r"In\s+addition,|Indeed,|Importantly,|Consequently,|However,|Conversely,|Instead,)\s*)+",
    re.I,
)
TRAIL_MODAL_NEG_RE = re.compile(
    r"\s+(?P<neg>does\s+not|do\s+not|did\s+not|doesn't|don't|didn't|cannot|can't|never|fails?\s+to|failed\s+to|"
    r"did\s+never|neither)|"
    r"\s+(?P<mod>can|could|may|might|will|would|shall|should|must|is\s+able\s+to|"
    r"is\s+the\s+first\s+method\s+to|has\s+been\s+shown\s+to|also|further|consistently|"
    r"significantly|substantially|dramatically|effectively|reliably)$",
    re.I,
)
TRAIL_ZH_NEG_RE = re.compile(r"(?:并未|未能|并不|不会|不能|无法|没有显著|无明显|不显著|不)$")

WEAK_SUBJECTS = {
    "we", "our", "our results", "our method", "our model", "our framework", "our approach",
    "this", "these", "that", "those", "this paper", "this study", "this work",
    "it", "they", "here", "here we", "we also", "we further", "doing so", "to further",
    "in this case", "in such cases", "in that case", "here, instead",
    "我们", "本文", "本研究", "该研究", "其", "它",
}
PRONOUN_ONLY_RE = re.compile(r"^(?:this|that|it|they|them|these|those|so|such|which)$", re.I)

NEG_PRED_RE = re.compile(
    r"(?:\b(?:do\s+not|does\s+not|did\s+not|don't|doesn't|didn't|cannot|can't|never|neither|nor|"
    r"no\s+(?:effect|inhibition|significant|improvement|increase|decrease|difference|gain|change|evidence)|"
    r"fails?\s+to|failed\s+to|unable\s+to|"
    r"not\s+(?:significantly\s+)?(?:increase|decrease|reduce|improve|inhibit|cause|outperform|correlate|achieve|depend|require|affect|alter|change|show|demonstrate|enhance|suppress|activate|bind|catalyze|enable|prevent|exhibit|yield))\b|"
    r"(?:并未|未能|并不|不会|不能|无法|没有显著|无明显|不显著|不导致|不提高|不降低|不抑制|不产生|未发现|未观察到))",
    re.I,
)
REPORT_VERBS = {"show", "shows", "showed", "demonstrate", "demonstrates", "demonstrated", "find", "finds", "found", "observe", "observes", "indicate", "indicates", "reveal", "reveals", "表明", "证明", "说明", "发现", "揭示"}


def _plain_text(s: str) -> str:
    return SUP_SUB_STRIP_RE.sub(r"\1", s)


def _normalize_ligatures(s: str) -> str:
    for k, v in LIGATURES.items():
        if k in s:
            s = s.replace(k, v)
    return s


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


def _find_sources(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> list[Path]:
    found: list[Path] = []
    raw_items: list[str] = []
    if explicit and explicit.is_file():
        found.append(explicit)
    for k in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path", "document_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            raw_items.append(v.strip())
    for lk in ("papers", "documents", "files", "materials", "sources", "inputs", "pdf_paths"):
        lv = case_data.get(lk)
        if isinstance(lv, list):
            for it in lv:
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
            rel = base_dir / p
            p = rel if rel.exists() else (Path("/input") / p if (Path("/input") / p).exists() else rel)
        if p.is_file() and p not in found:
            found.append(p)
    if not found and base_dir.is_dir():
        skip_names = {"task.md", "case.json", "result.json", "nanopubs.jsonld", "nanopubs.trig", "source_pages.json"}
        for ext in ("*.pdf", "*.md", "*.txt"):
            for p in sorted(base_dir.rglob(ext)):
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
    bad_chars = sum(1 for ch in s if ch == "\ufffd" or ord(ch) < 9 or (14 <= ord(ch) < 32))
    if bad_chars / len(s) > 0.05:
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


def _load_pages(src: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]], dict[str, Any]]:
    uncertainty: list[dict[str, Any]] = []
    meta_hints: dict[str, Any] = {"vertical_lines": [], "page1_raw_lines": [], "pdf_metadata": {}, "page1_title_cands": []}
    if src.suffix.lower() != ".pdf":
        raw_txt = _safe_dehyphenate(_normalize_ligatures(src.read_text(encoding="utf-8", errors="replace").strip()))
        garbled = _looks_garbled_page(raw_txt)
        if len(raw_txt) < 20:
            uncertainty.append({"page": 1, "issue": "low_text_or_scanned_page", "detail": "Source text has <20 characters."})
        elif garbled:
            uncertainty.append({"page": 1, "issue": "garbled_or_mojibake_text", "detail": "Source text appears corrupted or mojibake."})
        meta_hints["page1_raw_lines"] = [ln.strip() for ln in raw_txt.splitlines()[:15] if ln.strip()]
        return [{"page": 1, "text": raw_txt, "source": src.name, "garbled": garbled}], "plain_text", uncertainty, meta_hints

    try:
        import fitz

        doc = fitz.open(str(src))
        if doc.is_encrypted and doc.needs_pass:
            return [], "fitz", [{"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF."}], meta_hints
        meta_hints["pdf_metadata"] = {k: str(v).strip() for k, v in (doc.metadata or {}).items() if v}
        raw_pages: list[str] = []
        garbled_flags: list[bool] = []
        has_tess = bool(shutil.which("tesseract"))
        ocr_used = 0
        for i, p in enumerate(doc):
            verts: list[str] = []
            raw = _extract_fitz_page_text(p, collect_vertical=verts if i == 0 else None)
            if i == 0:
                meta_hints["vertical_lines"] = verts
                # Extract Page 1 upper lines with font sizes for accurate title detection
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
            if len(cleaned) < 20 and has_tess and ocr_used < 6:
                try:
                    img_bytes = p.get_pixmap(dpi=150).tobytes("png")
                    proc = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng"], input=img_bytes, capture_output=True, check=False, timeout=20)
                    ocr_used += 1
                    if proc.returncode == 0 and proc.stdout.decode("utf-8", errors="replace").strip():
                        cleaned = _safe_dehyphenate(_normalize_ligatures(proc.stdout.decode("utf-8", errors="replace"))).strip()
                        uncertainty.append({"page": i + 1, "issue": "ocr_derived", "detail": f"Page {i + 1} recovered via tesseract OCR."})
                except Exception:
                    pass
            is_garbled = _looks_garbled_page(cleaned)
            if len(cleaned) < 20:
                uncertainty.append({"page": i + 1, "issue": "low_text_or_scanned_page", "detail": "Page has <20 extracted characters; may be scanned or figure-only."})
            elif is_garbled:
                uncertainty.append({"page": i + 1, "issue": "garbled_or_mojibake_text", "detail": f"Page {i + 1} text layer appears corrupted or mojibake."})
            raw_pages.append(cleaned)
            garbled_flags.append(is_garbled)

        rep_norms = _detect_running_headers_footers([t.splitlines() for t in raw_pages])
        pages: list[dict[str, Any]] = []
        for i, t in enumerate(raw_pages):
            stripped = _strip_page_noise(t, rep_norms, i + 1).strip()
            pages.append({"page": i + 1, "text": stripped, "source": src.name, "garbled": garbled_flags[i]})
        return pages, "fitz", uncertainty, meta_hints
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
                is_garbled = _looks_garbled_page(cleaned)
                if len(cleaned) < 20:
                    uncertainty.append({"page": i + 1, "issue": "low_text_or_scanned_page", "detail": "Page has <20 extracted characters."})
                elif is_garbled:
                    uncertainty.append({"page": i + 1, "issue": "garbled_or_mojibake_text", "detail": f"Page {i + 1} text layer appears corrupted or mojibake."})
                pages.append({"page": i + 1, "text": cleaned, "source": src.name, "garbled": is_garbled})
            if pages:
                meta_hints["page1_raw_lines"] = [ln.strip() for ln in pages[0]["text"].splitlines() if ln.strip()]
            return pages, "pdftotext", uncertainty, meta_hints
    return [], "none", [{"page": None, "issue": "missing_backend", "detail": "No fitz or pdftotext available."}], meta_hints


def _looks_like_junk_author_meta(val: str) -> bool:
    low = val.strip().lower()
    if len(low) < 2 or len(low) > 260:
        return True
    junk = {"cnki", "latex", "pdftex", "microsoft", "adobe", "arxiv", "admin", "user", "unknown", "readerex", "ttkn", "anonymous"}
    return any(tok in low for tok in junk)


def _extract_pubinfo(pages: list[dict[str, Any]], src: Path, meta_hints: dict[str, Any]) -> dict[str, Any]:
    non_garbled = [p for p in pages if not p.get("garbled") and len(p.get("text", "").strip()) >= 20]
    if not non_garbled:
        return {
            "paper_title": src.stem,
            "authors": "unknown",
            "year": "unknown",
            "version": "unknown",
            "identifier": f"file:{src.name}",
            "source_file": src.name,
        }

    head_text = non_garbled[0]["text"]
    raw_lines = meta_hints.get("page1_raw_lines") or [ln.strip() for ln in head_text.splitlines() if ln.strip()]
    verts = meta_hints.get("vertical_lines") or []
    pdf_meta = meta_hints.get("pdf_metadata") or {}
    meta_blob = " \n ".join(verts + raw_lines[:8] + raw_lines[-6:] + list(pdf_meta.values()))

    # 1. Identifier & Version
    doi_m = DOI_RE.search(meta_blob)
    arxiv_m = ARXIV_RE.search(meta_blob)
    if doi_m:
        identifier = f"doi:{doi_m.group(1)}"
    elif arxiv_m:
        identifier = f"arXiv:{arxiv_m.group(1)}"
    else:
        identifier = f"file:{src.name}"

    version = "unknown"
    if arxiv_m and re.search(r"v\d+$", arxiv_m.group(1), re.I):
        version = re.search(r"(v\d+)$", arxiv_m.group(1), re.I).group(1).lower()
    else:
        vm = re.search(r"\(\s*Version\s*(\d+)\s*\)", "\n".join(raw_lines[:25]), re.I)
        if vm:
            version = f"v{vm.group(1)}"

    # 2. Title (font-size candidates on Page 1 first, skipping boilerplate/garbled lines)
    title_lines_matched: list[str] = []
    title = ""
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

    # 3. Year (explicit conference/masthead/date -> vertical arXiv stamp -> arXiv YYMM -> header fallback)
    year = "unknown"
    conf_or_date_lines = [
        ln for ln in raw_lines
        if re.search(r"(?:NIPS|NeurIPS|ICLR|ICML|ACL|EMNLP|NAACL|CVPR|ICCV|AAAI|IJCAI|Dated:|©|Copyright|Koninklijke|Brill|Phronesis|Elsevier|Springer|Wiley|\bVol\.|\d{4}\s*年|Dec|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov)", ln, re.I)
    ]
    for ln in conf_or_date_lines:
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
    if year == "unknown" and src.suffix.lower() != ".pdf":
        ym = YEAR_RE.search("\n".join(raw_lines[:3]))
        if ym:
            year = ym.group(1)

    # 4. Authors (PDF metadata if clean, else Page 1 block after ALL title lines and before Abstract)
    authors = "unknown"
    meta_auth = pdf_meta.get("author", "")
    if meta_auth and not _looks_like_junk_author_meta(meta_auth):
        if ";" in meta_auth or "," in meta_auth or " and " in meta_auth.lower() or len(meta_auth.split()) >= 2:
            authors = re.sub(r"\s*;\s*", ", ", meta_auth)[:220]

    if authors == "unknown":
        title_plain_low = re.sub(r"\s+", " ", _plain_text(title)).lower()
        title_tokens = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", title_plain_low))
        affil_re = re.compile(
            r"(?:@|university|institute|department|college|corporation|google|microsoft|laboratory|lab\b|"
            r"research|school|academy|center|centre|brazil|israel|china|usa|spain|germany|france|taiyuan|"
            r"学校|学院|大学|研究所|研究院|太原|北京|上海|^\d+\)?[A-Z])",
            re.I,
        )
        # Find where the title ends in raw_lines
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

        collected_auth: list[str] = []
        for ln in raw_lines[start_idx : start_idx + 35]:
            pln = _plain_text(ln).strip()
            if not pln:
                continue
            if re.match(r"^(?:abstract|introduction|1\.\s|I\.\s|[【［]?\s*摘\s*要|摘$|要\s*[:：]|关键词|中图分类号)", pln, re.I):
                break
            if re.match(r"^\(?\s*(?:Dated|Version|Preprint):", pln, re.I) or re.match(r"^\(\s*Version\s+\d+\s*\)$", pln, re.I):
                continue
            if MASTHEAD_RE.match(pln) or PERMISSION_BOILERPLATE_RE.match(pln) or re.match(r"^【(?:收稿日期|基金项目|作者简介)", pln):
                continue
            if affil_re.search(pln) or re.search(r"[{}@]|https?://|[:：]", pln):
                continue
            if re.search(r"[\u4e00-\u9fff]", pln) and len(pln) > 45:
                continue
            if len(pln) > 120:
                continue
            cleaned_a = re.sub(r"[\*∗†‡§]+", "", _plain_text(ln)).strip()
            cleaned_a = re.sub(r"(?:(?<=[a-zA-Z\u4e00-\u9fff]),?\s*[0-9a-z]\)|(?<=[a-zA-Z])\d+(?:,\d+)*)\b", "", cleaned_a).strip(" ,;")
            if cleaned_a and len(cleaned_a) >= 2 and cleaned_a.lower() not in title_plain_low:
                if cleaned_a not in collected_auth:
                    collected_auth.append(cleaned_a)
            if len(collected_auth) >= 12:
                break
        if collected_auth:
            authors = ", ".join(collected_auth)[:220]

    return {
        "paper_title": title,
        "authors": authors or "unknown",
        "year": year,
        "version": version,
        "identifier": identifier,
        "source_file": src.name,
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
    if not words or len(words) > 12:
        return False
    if words[0].rstrip(".,;:") in UNIT_TOKENS or re.match(r"^[A-Za-z]{1,3}\.\d+$", words[0]):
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


def _build_sectioned_blocks(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Segment pages into section-tagged paragraphs while filtering out References/Acknowledgments."""
    blocks: list[dict[str, Any]] = []
    cur_sec = "Opening / Abstract"
    in_non_content = False
    total_pages = len(pages)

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
                if para_lines and not in_non_content:
                    blocks.append({"page": pno, "section": cur_sec, "source": p.get("source", ""), "text": " ".join(para_lines)})
                para_lines = []
                idx += 1
                continue

            if PERMISSION_BOILERPLATE_RE.match(ln):
                idx += 1
                continue

            nxt = lines[idx + 1] if idx + 1 < len(lines) else ""
            merged = _merge_prefix_with_next(ln, nxt)
            if merged:
                if para_lines and not in_non_content:
                    blocks.append({"page": pno, "section": cur_sec, "source": p.get("source", ""), "text": " ".join(para_lines)})
                para_lines = []
                cur_sec = merged
                in_non_content = bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                idx += 2
                continue

            inline_zh = INLINE_ZH_ABSTRACT_RE.match(ln)
            if inline_zh:
                if para_lines and not in_non_content:
                    blocks.append({"page": pno, "section": cur_sec, "source": p.get("source", ""), "text": " ".join(para_lines)})
                cur_sec = "摘要"
                in_non_content = False
                para_lines = [inline_zh.group(1).strip()]
                idx += 1
                continue

            m = SECTION_RE.match(ln)
            if m and _looks_like_heading(ln, m, nxt):
                if para_lines and not in_non_content:
                    blocks.append({"page": pno, "section": cur_sec, "source": p.get("source", ""), "text": " ".join(para_lines)})
                para_lines = []
                cur_sec = m.group(1).strip() if m.group(1) else ln
                if APPENDIX_RESUME_RE.match(cur_sec):
                    in_non_content = False
                else:
                    in_non_content = bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                idx += 1
                continue

            prl_m = PRL_RUNIN_RE.match(ln)
            if prl_m and len(prl_m.group(1).split()) <= 9 and not prl_m.group(1).startswith(("Fig", "Table", "Eq")):
                if para_lines and not in_non_content:
                    blocks.append({"page": pno, "section": cur_sec, "source": p.get("source", ""), "text": " ".join(para_lines)})
                cur_sec = prl_m.group(1).strip()
                in_non_content = bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                para_lines = [prl_m.group(2).strip()] if prl_m.group(2).strip() else []
                idx += 1
                continue

            # Implicit Reference section detection in later pages
            if pno >= max(2, int(total_pages * 0.6)) and (AIP_REF_START_RE.match(ln) or PRL_REF_START_RE.match(ln)):
                if para_lines and not in_non_content:
                    blocks.append({"page": pno, "section": cur_sec, "source": p.get("source", ""), "text": " ".join(para_lines)})
                para_lines = []
                cur_sec = "References"
                in_non_content = True
                idx += 1
                continue

            if not in_non_content:
                para_lines.append(ln)
            idx += 1

        if para_lines and not in_non_content:
            blocks.append({"page": pno, "section": cur_sec, "source": p.get("source", ""), "text": " ".join(para_lines)})
    return blocks


def _split_sentences(block_text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", block_text).strip()
    if not flat:
        return []
    placeholder = "\u0007"
    protected = ABBREV_DOT_RE.sub(lambda m: f"{m.group(1)}{placeholder}", flat)
    protected = DECIMAL_DOT_RE.sub(placeholder, protected)
    raw_sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"“\[\u4e00-\u9fff])|(?<=[。！？])\s*", protected)
    out: list[str] = []
    for rs in raw_sents:
        s = rs.replace(placeholder, ".").strip()
        s = re.sub(r"^(?:[•▪●\-–—]\s*|\^\{[^}]+\}\s*)+", "", s).strip()
        is_zh = bool(re.search(r"[\u4e00-\u9fff]", s))
        min_len, max_len = (15, 340) if is_zh else (25, 420)
        if min_len <= len(s) <= max_len:
            out.append(s)
    return out


def _trim_boundary(s: str, max_len: int) -> str:
    s = s.strip(" .,;:。！？，、；：")
    if len(s) <= max_len:
        return s
    cut = s[:max_len]
    if re.search(r"[\u4e00-\u9fff]", cut):
        for sep in ("，", "；", "、"):
            pos = cut.rfind(sep)
            if pos >= max_len // 2:
                return cut[:pos].strip(" .,;:。！？，、；：")
        return cut.strip(" .,;:。！？，、；：")
    pos = cut.rfind(" ")
    if pos >= max_len // 2:
        return cut[:pos].strip(" ,;:。")
    return cut.strip(" .,;:。")


def _derive_paper_topic(pubinfo: dict[str, Any]) -> str:
    title_raw = _plain_text(str(pubinfo.get("paper_title", ""))).strip()
    if not title_raw:
        return "the studied system"
    if ":" in title_raw:
        head = title_raw.split(":", 1)[0].strip()
        if 2 <= len(head) <= 45:
            return head
    acr = re.search(r"\b([A-Z]{2,}[A-Za-z0-9\-]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*)\b", title_raw)
    if acr and acr.group(1).lower() not in {"the", "for", "and", "with", "from", "all", "you", "need", "low", "large"}:
        if len(title_raw) > 50:
            return acr.group(1)
    return _trim_boundary(title_raw, 60)


def _extract_primary_entities(pubinfo: dict[str, Any]) -> set[str]:
    title_plain = _plain_text(str(pubinfo.get("paper_title", "")))
    ents: set[str] = set()
    for m in re.findall(r"\b[A-Z][A-Za-z0-9\-]{2,15}\b", title_plain):
        if m.lower() not in {"the", "for", "and", "with", "from", "all", "you", "need", "learning", "measuring"}:
            ents.add(m.lower())
    if ":" in title_plain:
        ents.add(title_plain.split(":", 1)[0].strip().lower())
    return ents


def _pick_claim_verb(clause: str) -> re.Match[str] | None:
    is_inf_lead = bool(re.match(r"^(?:To|In\s+order\s+to)\s+(?:further\s+)?[a-z]+\b", clause))
    first_inf_end = -1
    if is_inf_lead:
        m_inf = re.match(r"^(?:To|In\s+order\s+to)\s+(?:further\s+)?[a-z]+\b", clause)
        if m_inf:
            first_inf_end = m_inf.end()

    for m in CLAIM_VERB_RE.finditer(clause):
        verb_low = m.group(1).lower()
        if is_inf_lead and m.start() < first_inf_end:
            continue
        left = clause[: m.start()]
        right = clause[m.end() :].lstrip()
        if verb_low == "避免" and left.endswith("不可"):
            continue
        if verb_low in {"催化", "抑制", "激活", "诱导", "促进", "增强", "阻断"} and right and right[0] in "剂物素酶率度":
            continue
        if verb_low in AMBIGUOUS_NOUN_VERBS and NOUN_DET_BEFORE_RE.search(left):
            continue
        if verb_low in {"cause", "causes", "increase", "increases", "decrease", "decreases", "measure", "measures"} and re.match(r"^of\b", right, re.I):
            continue
        return m
    return None


def _load_vocab() -> dict[str, str]:
    vocab, _ = _load_ontology()
    return vocab


def _detect_polarity(subj_neg: bool, clause: str, pred_start: int, pred_end: int) -> str:
    if subj_neg:
        return "negative"
    win_start = max(0, pred_start - 26)
    win_end = min(len(clause), pred_end + 26)
    window = clause[win_start:win_end]
    # Remove non-negating Chinese compound words before polarity scan
    window_clean = re.sub(r"(?:不断|不同|不仅|不可避免|无线|无损|未来|未知|无比|无数|无法避免|不失为)", "", window)
    if NEG_PRED_RE.search(window_clean):
        return "negative"
    return "positive"


def _parse_clause_to_assertion(
    clause: str,
    full_sent: str,
    pubinfo: dict[str, Any],
    vocab: dict[str, str],
    primary_ents: set[str],
) -> dict[str, Any] | None:
    clause_work = clause.strip()
    is_secondary = False
    owner_val = "paper_authors"

    # 1. Explicit secondary reporting frame (must run BEFORE condition/verb parsing)
    rep_en = REPORT_FRAME_EN_RE.match(clause_work)
    rep_zh = REPORT_FRAME_ZH_RE.match(clause_work)
    if rep_en:
        owner_val = rep_en.group(1).strip(" ,;:")
        clause_work = rep_en.group(2).strip()
        is_secondary = True
    elif rep_zh:
        owner_val = rep_zh.group(1).strip(" ,;:")
        clause_work = rep_zh.group(2).strip()
        is_secondary = True

    # 2. Extract leading conditions cleanly
    conds: list[str] = []
    m_cl = COND_LEAD_RE.match(clause_work)
    if m_cl:
        conds.append(m_cl.group(1).rstrip(", ").strip())
        clause_work = m_cl.group(2).strip()
    else:
        m_cz = COND_ZH_LEAD_RE.match(clause_work)
        if m_cz:
            conds.append(m_cz.group(1).rstrip("，, ").strip())
            clause_work = m_cz.group(2).strip()

    clause_work = DISCOURSE_LEAD_RE.sub("", clause_work).strip()
    if len(clause_work) < 12:
        return None

    # 3. Pick finite claim verb
    vm = _pick_claim_verb(clause_work)
    if not vm:
        return None

    raw_subj = clause_work[: vm.start()].strip(" ,;:，")
    pred = vm.group(1).strip().lower()
    raw_obj = clause_work[vm.end() :].strip(" .,;:，、")

    # Strip trailing auxiliary / negation from subject
    subj_neg = False
    for _ in range(3):
        m_t = TRAIL_MODAL_NEG_RE.search(raw_subj)
        if not m_t:
            break
        if m_t.group("neg"):
            subj_neg = True
        raw_subj = raw_subj[: m_t.start()].strip(" ,;:")
    if TRAIL_ZH_NEG_RE.search(raw_subj):
        subj_neg = True
        raw_subj = TRAIL_ZH_NEG_RE.sub("", raw_subj).strip(" ,;:，")

    # 4. Unwrap first-person reporting ("We show that X outperforms Y")
    subj_low = raw_subj.lower()
    is_weak_subj = (
        subj_low in WEAK_SUBJECTS
        or bool(re.match(r"^(?:here,?\s+we|in\s+this\s+(?:paper|study|work),?\s*we|we\s+(?:release|propose|introduce|present)\b.*\bthat)\b", subj_low))
        or bool(re.search(r",\s*we$", subj_low))
    )
    if is_weak_subj and pred in REPORT_VERBS:
        m_that = re.match(r"^(?:analytically\s+|experimentally\s+|empirically\s+)?that\s+(.+)$", raw_obj, re.I)
        if m_that:
            inner = m_that.group(1).strip()
            ivm = _pick_claim_verb(inner)
            if ivm:
                isubj = inner[: ivm.start()].strip(" ,;:")
                ipred = ivm.group(1).strip().lower()
                iobj = inner[ivm.end() :].strip(" .,;:")
                isubj_neg = False
                for _ in range(2):
                    mt2 = TRAIL_MODAL_NEG_RE.search(isubj)
                    if not mt2:
                        break
                    if mt2.group("neg"):
                        isubj_neg = True
                    isubj = isubj[: mt2.start()].strip(" ,;:")
                if isubj and isubj.lower() not in WEAK_SUBJECTS and not PRONOUN_ONLY_RE.match(isubj) and len(iobj) >= 3:
                    raw_subj, pred, raw_obj, subj_neg = isubj, ipred, iobj, (subj_neg or isubj_neg)
                    clause_work = inner
                    vm = ivm
                    subj_low = raw_subj.lower()
                    is_weak_subj = subj_low in WEAK_SUBJECTS

    # 5. Final subject & object validation
    if is_weak_subj or not raw_subj:
        if is_secondary:
            return None
        raw_subj = f"{_derive_paper_topic(pubinfo)} (authors' study)"
    subj = _trim_boundary(raw_subj, 110).strip("、")
    obj = _trim_boundary(raw_obj, 200)
    if len(subj) < 2 or len(obj) < 3 or PRONOUN_ONLY_RE.match(subj) or PRONOUN_ONLY_RE.match(obj):
        return None
    if re.search(r"[\u4e00-\u9fff]", subj) and len(subj) < 3:
        return None
    if subj.lower() in WEAK_SUBJECTS:
        return None

    # 6. Attribution check when not already matched by explicit REPORT_FRAME
    if not is_secondary:
        cite_m = CITE_CUE_RE.search(clause)
        if cite_m:
            cite_in_subj = cite_m.start() <= vm.start()
            subj_is_primary = any(ent and ent in subj.lower() for ent in primary_ents)
            if cite_in_subj and not DIRECT_SELF_CUE_RE.search(subj):
                is_secondary = True
                owner_val = cite_m.group(1).strip()
            elif not (DIRECT_SELF_CUE_RE.search(clause) or COMPARATIVE_CUE_RE.search(clause) or subj_is_primary):
                is_secondary = True
                owner_val = cite_m.group(1).strip()

    # 7. Inline conditions & figure/table anchors
    for cm in COND_INLINE_RE.findall(clause_work):
        c_clean = _trim_boundary(cm, 70)
        if c_clean and c_clean not in conds and c_clean not in subj:
            conds.append(c_clean)
    cond_val = "; ".join(conds[:2]) if conds else "none_explicit"

    fig_refs = list(dict.fromkeys(FIG_TABLE_RE.findall(full_sent)))
    pred_base = pred.split()[0]
    canonical_rel = vocab.get(pred, vocab.get(pred_base, pred))
    if canonical_rel not in vocab.values():
        # Try stripping trailing 's'/'d'/'ed'
        for suf in ("s", "es", "ed", "d"):
            if pred.endswith(suf) and pred[: -len(suf)] in vocab:
                canonical_rel = vocab[pred[: -len(suf)]]
                break

    polarity = _detect_polarity(subj_neg, clause_work, vm.start(), vm.end())
    if is_secondary:
        ev_type = "reported_literature"
        conf_basis = "secondary_citation"
    elif fig_refs:
        ev_type = "table_or_figure_anchored"
        conf_basis = "table_or_figure_quote"
    elif conds:
        ev_type = "direct_empirical"
        conf_basis = "conditional_empirical_quote"
    else:
        ev_type = "direct_empirical"
        conf_basis = "direct_empirical_quote"

    # Keep evidence_quote verbatim in source_pages.json (sentence if <=280 chars, else exact clause)
    quote = full_sent if len(full_sent) <= 280 else clause.strip()
    if len(quote) > 300:
        quote = _trim_boundary(quote, 280)

    return {
        "assertion": {
            "subject": subj,
            "predicate": pred,
            "canonical_relation": canonical_rel,
            "object": obj,
            "conditions": cond_val,
            "scope": "reported_in_source_sentence",
            "polarity": polarity,
        },
        "provenance": {
            "evidence_quote": quote,
            "figure_table_refs": fig_refs,
            "evidence_type": ev_type,
            "confidence_basis": conf_basis,
            "owner": owner_val,
            "reported_by": "paper_authors",
            "transmission": "secondary" if is_secondary else "direct",
        },
    }


def _extract_atomic_candidates(
    blocks: list[dict[str, Any]],
    pubinfo_by_source: dict[str, dict[str, Any]],
    limit: int = 30,
) -> list[dict[str, Any]]:
    vocab = _load_vocab()
    raw_pool: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str, str]] = set()
    seen_quotes: set[tuple[str, str, str]] = set()

    for blk in blocks:
        src_name = blk.get("source", "")
        pubinfo = pubinfo_by_source.get(src_name) or next(iter(pubinfo_by_source.values()))
        primary_ents = _extract_primary_entities(pubinfo)
        pno = int(blk["page"])
        sec = str(blk.get("section", "Opening / Abstract"))

        for sent in _split_sentences(blk["text"]):
            clauses = [c.strip() for c in SPLIT_CLAUSE_RE.split(sent) if c.strip()]
            for clause in clauses[:3]:
                parsed = _parse_clause_to_assertion(clause, sent, pubinfo, vocab, primary_ents)
                if not parsed:
                    continue
                a = parsed["assertion"]
                pr = parsed["provenance"]
                dedup_key = (
                    re.sub(r"\s+", " ", a["subject"].lower()),
                    a["canonical_relation"],
                    re.sub(r"\s+", " ", a["object"][:65].lower()),
                    a["polarity"],
                )
                quote_key = (
                    re.sub(r"\s+", " ", pr["evidence_quote"][:100].lower()),
                    a["canonical_relation"],
                    a["polarity"],
                )
                if dedup_key in seen_keys or quote_key in seen_quotes:
                    continue
                seen_keys.add(dedup_key)
                seen_quotes.add(quote_key)
                pr["page"] = pno
                pr["section"] = sec
                raw_pool.append(
                    {
                        "assertion": a,
                        "provenance": pr,
                        "pubinfo": pubinfo,
                    }
                )

    # Balanced round-robin selection across (source, section, page) buckets so long papers are evenly covered
    if len(raw_pool) > limit:
        buckets: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for item in raw_pool:
            key = (item["pubinfo"].get("source_file", ""), int(item["provenance"]["page"]))
            buckets.setdefault(key, []).append(item)
        # Prioritize items with numbers, conditions, or secondary citations within each page bucket
        for b_list in buckets.values():
            b_list.sort(
                key=lambda x: (
                    1 if x["provenance"]["transmission"] == "secondary" else 0,
                    1 if re.search(r"\d|%", x["assertion"]["object"]) else 0,
                    1 if x["assertion"]["conditions"] != "none_explicit" else 0,
                ),
                reverse=True,
            )
        selected: list[dict[str, Any]] = []
        bucket_keys = list(buckets.keys())
        # Spread across pages evenly via stride if many pages have candidates
        round_idx = 0
        while len(selected) < limit:
            progressed = False
            for bk in bucket_keys:
                lst = buckets[bk]
                if round_idx < len(lst):
                    selected.append(lst[round_idx])
                    progressed = True
                    if len(selected) >= limit:
                        break
            if not progressed:
                break
            round_idx += 1
        # Restore natural document order (source, page)
        src_order = {k: i for i, k in enumerate(pubinfo_by_source.keys())}
        selected.sort(key=lambda x: (src_order.get(x["pubinfo"].get("source_file", ""), 0), int(x["provenance"]["page"])))
    else:
        selected = raw_pool

    units: list[dict[str, Any]] = []
    for idx, item in enumerate(selected, start=1):
        np_id = f"NP_{idx:03d}"
        units.append(
            {
                "@id": f"urn:nanopub:{np_id}",
                "id": np_id,
                "assertion": item["assertion"],
                "provenance": item["provenance"],
                "pubinfo": item["pubinfo"],
            }
        )
    return units


def _safe_trig_id(raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", str(raw_id or "NP_000"))
    return cleaned if cleaned and cleaned[0].isalnum() else f"np_{cleaned}"


def _write_exports(nanopubs: list[dict[str, Any]], output_dir: Path) -> None:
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
            "object": "ex:object",
            "conditions": "ex:conditions",
            "scope": "ex:scope",
            "polarity": "ex:polarity",
            "evidence_quote": "prov:value",
            "page": "ex:page",
            "section": "ex:section",
            "figure_table_refs": "ex:figure_table_refs",
            "evidence_type": "ex:evidence_type",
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
    _, canonical_onto = _load_ontology()
    for u in nanopubs:
        uid = _safe_trig_id(u.get("id", "NP_000"))
        a = u.get("assertion", {})
        p = u.get("provenance", {})
        pub = u.get("pubinfo", {})
        page_num = int(p.get("page", 0) or 0)
        crel = str(a.get("canonical_relation", ""))
        rel_uri = canonical_onto.get(crel, {}).get("uri")
        if not rel_uri and crel.startswith("domain:"):
            rel_uri = f"urn:nanopub:domain:{re.sub(r'[^A-Za-z0-9_-]', '_', crel.split(':', 1)[1])}"
        rel_uri_triple = f"ex:canonical_relation_uri <{rel_uri}> ; " if rel_uri else ""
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
            f"ex:scope {json.dumps(str(a.get('scope', 'reported_in_source_sentence')), ensure_ascii=False)} ; "
            f"ex:polarity {json.dumps(str(a.get('polarity', 'positive')), ensure_ascii=False)} . }}"
        )
        trig_lines.append(
            f"ex:{uid}_prov {{ ex:{uid}_assertion prov:value {json.dumps(str(p.get('evidence_quote', '')), ensure_ascii=False)} ; "
            f"ex:page {page_num} ; "
            f"ex:section {json.dumps(str(p.get('section', 'unknown')), ensure_ascii=False)} ; "
            f"ex:evidence_type {json.dumps(str(p.get('evidence_type', 'direct_empirical')), ensure_ascii=False)} ; "
            f"ex:confidence_basis {json.dumps(str(p.get('confidence_basis', 'direct_empirical_quote')), ensure_ascii=False)} ; "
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
    (output_dir / "nanopubs.trig").write_text("\n".join(trig_lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Nanopublication units, JSON-LD, and TriG exports.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--sync-from-result", type=Path, default=None, help="Re-export nanopubs.jsonld and nanopubs.trig from an edited result.json.")
    args = parser.parse_args()

    if args.sync_from_result is not None:
        if not args.sync_from_result.is_file():
            print(f"Missing result.json: {args.sync_from_result}", file=sys.stderr)
            return 1
        out_dir = args.output_dir if args.output_dir != Path("/app/output") or not args.sync_from_result.parent.exists() else args.sync_from_result.parent
        res = json.loads(args.sync_from_result.read_text(encoding="utf-8"))
        nps = res.get("nanopubs", [])
        for idx, u in enumerate(nps, start=1):
            if not u.get("id"):
                u["id"] = f"NP_{idx:03d}"
            if not u.get("@id"):
                u["@id"] = f"urn:nanopub:{u['id']}"
        _write_exports(nps, out_dir)
        res["jsonld_path"] = "nanopubs.jsonld"
        res["trig_path"] = "nanopubs.trig"
        res.setdefault("change_records", []).append(
            {
                "step": "sync_from_result",
                "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "summary": f"Synchronized {len(nps)} nanopubs to nanopubs.jsonld and nanopubs.trig.",
            }
        )
        args.sync_from_result.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Synced {len(nps)} nanopubs -> {out_dir / 'nanopubs.jsonld'} & {out_dir / 'nanopubs.trig'}")
        return 0

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    sources = _find_sources(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not sources:
        res: dict[str, Any] = {}
        contract = case_data.get("output_contract")
        if isinstance(contract, dict):
            for k, v in contract.items():
                res[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
        res["case_id"] = case_data.get("case_id", "")
        res["status"] = "failed"
        res["sources"] = []
        res["nanopubs"] = []
        res["uncertainty"] = [{"page": None, "issue": "missing_source", "detail": "No source file found."}]
        res["change_records"] = [{"step": "build_nanopub", "summary": "No source found."}]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    all_pages: list[dict[str, Any]] = []
    all_blocks: list[dict[str, Any]] = []
    all_uncertainty: list[dict[str, Any]] = []
    source_records: list[dict[str, Any]] = []
    pubinfo_by_source: dict[str, dict[str, Any]] = {}

    # Disambiguate source identifiers when multiple inputs share a filename (e.g., */paper.pdf)
    name_counts: dict[str, int] = {}
    for src in sources:
        name_counts[src.name] = name_counts.get(src.name, 0) + 1

    for idx_src, src in enumerate(sources):
        src_key = src.name if name_counts[src.name] == 1 else f"{src.parent.name}/{src.name}"
        if src_key in pubinfo_by_source:
            src_key = f"{idx_src + 1}:{src_key}"
        pages, backend, unc, meta_hints = _load_pages(src)
        for p in pages:
            p["source"] = src_key
        for u in unc:
            u_rec = dict(u)
            u_rec["source"] = src_key
            all_uncertainty.append(u_rec)
        pubinfo = _extract_pubinfo(pages, src, meta_hints)
        pubinfo["source_file"] = src_key
        pubinfo_by_source[src_key] = pubinfo
        all_pages.extend(pages)
        all_blocks.extend(_build_sectioned_blocks(pages))
        source_records.append({"path": str(src), "name": src_key, "backend": backend, "pages": len(pages)})

    (args.work_dir / "source_pages.json").write_text(
        json.dumps({"pages": all_pages, "sources": source_records}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    nanopubs = _extract_atomic_candidates(all_blocks, pubinfo_by_source, limit=max(1, args.limit))
    _write_exports(nanopubs, args.output_dir)

    primary_pubinfo = next(iter(pubinfo_by_source.values()))
    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if all_uncertainty or not nanopubs else "completed"
    result["sources"] = source_records
    result["pubinfo"] = primary_pubinfo
    if len(pubinfo_by_source) > 1:
        result["pubinfo_list"] = list(pubinfo_by_source.values())
    result["nanopubs"] = nanopubs
    result["jsonld_path"] = "nanopubs.jsonld"
    result["trig_path"] = "nanopubs.trig"
    result["uncertainty"] = all_uncertainty
    result["change_records"] = [
        {
            "step": "build_nanopub",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Generated {len(nanopubs)} atomic Nanopublication candidate(s) from {len(sources)} source(s); exported JSON-LD and TriG.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(nanopubs)} nanopubs -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
