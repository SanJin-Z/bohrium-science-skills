#!/usr/bin/env python3
"""Grounded scientific literature knowledge graph builder, query runner, and incremental merger."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# --- Text normalization & PDF extraction helpers ---
SUP_SUB_STRIP_RE = re.compile(r"[\^_]\{([^}]*)\}")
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
    "double", "triple", "pair", "post", "low", "graph",
}
COMPOUND_RIGHT_PREFIXES = (
    "to-", "of-", "in-", "on-", "based", "free", "like", "level", "time",
    "scale", "rate", "width", "length", "fold", "specific", "driven", "guided",
    "conditioned", "trained", "training", "tuned", "tuning", "consistent",
    "consistency", "agnostic", "layer", "dimensional", "order", "state",
    "stage", "step", "way", "body", "particle", "spin", "band", "film",
    "cap", "benchmark", "sequence", "reduce", "rank", "shot", "back", "term",
)

# --- Page noise, section & boilerplate patterns ---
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
AFFIL_BOILERPLATE_RE = re.compile(
    r"(?:@[A-Za-z0-9.\-]+|\b(?:Google\s+Brain|Google\s+Research|Microsoft\s+Corporation|"
    r"University\s+of\s+|Israel\s+Science\s+Foundation|Weizmann\s+Institute)\b|"
    r"^【(?:收稿日期|基金项目|作者简介|通讯作者|修回日期)】)",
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

# --- Entity & Relation Extraction ---
ABBREV_DOT_RE = re.compile(
    r"\b(et\s+al|Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Secs|Tab|Tabs|Vol|No|Dr|Prof|vs|i\.e|e\.g|cf|ca|etc|St|App|Suppl|pp?)\.",
    re.I,
)
DECIMAL_DOT_RE = re.compile(r"(?<=\d)\.(?=\d)")

ACR_EN_RE = re.compile(r"([A-Za-z][A-Za-z0-9\-]+(?:\s+[A-Za-z0-9\-]+){1,6})\s*\(([A-Z][A-Z0-9\-]{1,10})\)")
ACR_ZH_RE = re.compile(r"([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-]{1,17})\s*[（(]([A-Z][A-Z0-9\-]{1,10})[）)]")
ACR_LEAD_STOP = {"the", "a", "an", "we", "apply", "use", "using", "such", "as", "of", "in", "for", "with", "by", "called", "named", "our", "their", "and", "or", "to", "from", "into", "on"}
ACR_CONN_WORDS = {"of", "and", "for", "in", "on", "to", "from", "the", "a", "with", "by", "at", "or"}

CAP_ENTITY_RE = re.compile(
    r"\b(?:[A-Z][A-Za-z\-]+\s+et\s+al\.|"
    r"[A-Z][A-Za-z0-9\-]+(?:\s+[A-Z][A-Za-z0-9\-]+){1,3}|"
    r"[A-Z][A-Z0-9\-]{2,12}|"
    r"[A-Z][a-z]+[A-Z][A-Za-z0-9\-]*|"
    r"(?:[A-Z][a-z]?\d+){2,}[A-Za-z0-9]*|"
    r"[A-Z][a-z]{3,18})(?:\b|(?<=\.))"
)
ZH_QUOTED_ENT_RE = re.compile(r"[《“「]([\u4e00-\u9fffA-Za-z0-9\-·]{2,20})[》”」]")
ZH_VERB_ARG_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-]{2,14})?(?:优于|对比|比较|评测于|训练于|提升|降低|采用|使用|基于|支持|验证|证实|矛盾|反驳|否定|源自|扩展自)([\u4e00-\u9fffA-Za-z0-9\-]{2,14})?"
)

# Passive patterns evaluated BEFORE active verbs for reversible relations
REL_PATTERNS: list[tuple[str, re.Pattern[str], bool]] = [
    ("outperforms", re.compile(r"\b(?:is|are|was|were|been)\s+(?:significantly\s+)?(?:outperformed|surpassed|exceeded|beaten)\s+by\b|被[^，。]{1,20}(?:优于|超过|超越)", re.I), True),
    ("improves", re.compile(r"\b(?:is|are|was|were|been)\s+(?:significantly\s+)?(?:improved|enhanced|boosted|reduced)\s+by\b", re.I), True),
    ("supports", re.compile(r"\b(?:is|are|was|were|been)\s+(?:supported|confirmed|validated)\s+by\b|被[^，。]{1,20}(?:支持|证实|验证)", re.I), True),
    ("contradicts", re.compile(r"\b(?:is|are|was|were|been)\s+(?:contradicted|refuted)\s+by\b|被[^，。]{1,20}(?:反驳|否定)", re.I), True),
    ("uses", re.compile(r"\b(?:is|are|was|were|been)\s+(?:used|employed|adopted|applied)\s+by\b", re.I), True),
    ("outperforms", re.compile(r"\b(outperforms?|surpass(?:es|ed)?|exceeds?|beats?)\b|优于", re.I), False),
    ("compares", re.compile(r"\b(compar(?:es?|ed)\s+(?:with|to)|versus|vs\.?)\b|比较|对比", re.I), False),
    ("evaluated_on", re.compile(r"\b(evaluat(?:es?|ed)\s+on|tested\s+on|trained\s+on|fine-tuned\s+on|benchmark(?:ed)?\s+on)\b|评测于|训练于", re.I), False),
    ("improves", re.compile(r"\b(improves?|achieves?|boosts?|enhances?|reduces?)\b|提升|降低", re.I), False),
    ("uses", re.compile(r"\b(us(?:es?|ed|ing)|employs?|applies?|adopts?|based\s+on)\b|采用|使用|基于", re.I), False),
    ("supports", re.compile(r"\b(supports?|confirms?|consistent\s+with|validates?)\b|支持|验证|证实", re.I), False),
    ("contradicts", re.compile(r"\b(contradicts?|conflicts?\s+with|inconsistent\s+with|refutes?)\b|矛盾|反驳|否定", re.I), False),
    ("derived_from", re.compile(r"\b(derived\s+from|extends?|builds?\s+on|adapted\s+from)\b|源自|扩展自", re.I), False),
]

CITE_RE = re.compile(r"(\[\d+(?:,\s*\d+)*\]|\([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?\))")
REPORT_LEAD_RE = re.compile(
    r"^(?:[A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?\s*\(\d{4}[a-z]?\)|(?:Prior|Previous|Earlier)\s+(?:work|studies|evaluations|literature)|\[\d+\])\s+"
    r"(?:showed|reported|demonstrated|found|argued|observed|noted|claimed)\s+that\b",
    re.I,
)
DIRECT_SELF_CUE_RE = re.compile(
    r"\b(?:we|our|this\s+(?:paper|study|work|method|model|framework)|table\s+\d+|fig(?:ure)?\.?\s*\d+)\b|本文|本研究|我们",
    re.I,
)
COMPARATIVE_CUE_RE = re.compile(r"\b(?:outperforms?|surpasses?|exceeds?|compared\s+(?:to|with)|versus)\b|优于|超过|相比", re.I)
COND_INLINE_RE = re.compile(
    r"\b((?:[Uu]nder|[Aa]t|[Ww]hen|[Dd]uring|[Ww]ithin|[Oo]n\s+(?:[A-Z0-9][A-Za-z0-9\-]+))\s+[^,;]{3,45})|"
    r"(在[^，。]{2,24}(?:下|中|内|条件下))"
)

EN_STOP_ENTITIES = {
    "model", "models", "method", "methods", "approach", "approaches", "states", "state",
    "limit", "limits", "search", "background", "results", "result", "table", "figure",
    "section", "appendix", "end matter", "acknowledgments", "acknowledgement",
    "paper", "study", "work", "authors", "data", "value", "values", "example",
    "task", "tasks", "system", "systems", "performance", "accuracy", "error",
    "rate", "time", "length", "layer", "layers", "type", "complexity",
    "operations", "path", "capped", "uncapped", "left-to-right", "feature-based approach",
    "physical review", "physical review letters", "prx quantum", "nature physics",
    "wall street journal", "corr", "neural information processing systems",
    "oxford studies", "ancient philosophy", "infrared millim", "terahertz waves",
    "google brain", "google research", "microsoft corporation", "israel science foundation",
    "weizmann institute", "university of toronto", "stanford university", "mit",
    "tj tw tc tf", "tm td", "layer type complexity", "layer sequential maximum path",
    "the", "this", "these", "those", "however", "whereas", "while", "moreover",
    "furthermore", "therefore", "thus", "hence", "notably", "remarkably", "importantly",
    "specifically", "particularly", "consequently", "conversely", "alternatively",
    "interestingly", "surprisingly", "accordingly", "meanwhile", "similarly",
    "additionally", "indeed", "instead", "finally", "first", "second", "third",
    "when", "where", "which", "what", "that", "here", "there", "they", "them",
    "some", "many", "most", "more", "much", "such", "both", "each", "other",
    "another", "several", "various", "recent", "previous", "existing", "prior",
    "earlier", "following", "above", "below", "between", "among", "during",
    "under", "over", "into", "through", "across", "against", "without", "within",
    "unlike", "despite", "beyond", "towards", "although", "though", "because",
    "since", "after", "before", "until", "unless", "given", "using", "based",
    "compared", "experiments", "evaluation", "training", "testing", "inference",
    "analysis", "discussion", "conclusion", "introduction", "abstract", "overview",
    "related", "proposed", "baseline", "baselines", "benchmark", "benchmarks",
    "dataset", "datasets", "corpus", "corpora", "metric", "metrics", "score", "scores",
    "equation", "theorem", "lemma", "proof", "corollary", "remark", "proposition",
    "english", "french", "german", "chinese", "spanish", "january", "february",
    "march", "april", "june", "july", "august", "september", "october", "november", "december",
    "considering", "with", "estimation", "realization", "mechanical", "structural",
    "critical", "passive", "good", "fine", "fig", "china", "recurrent", "convolutional",
    "target", "cram", "fabry", "wall street journal", "length operations self-attention",
}
VENUE_FRAG_RE = re.compile(
    r"\b(?:Proceedings|Transactions|Journal|Conference|Workshop|Symposium|University|Institute|Laboratory|Foundation|Press|arXiv)\b",
    re.I,
)
ZH_STOP_ARGS = {
    "本文", "作者", "实验", "研究", "结果", "方法", "模型", "数据", "方面", "问题",
    "通过", "由于", "因此", "然而", "同时", "这种", "这些", "那些", "之间", "之中",
    "之上", "之下", "以内", "以外", "必不可少", "有意", "有意地找出来", "是必不可少",
    "威之间", "这些领域习语", "领域习语", "显著", "明显", "重要", "传统", "它们", "我们",
    "作用", "作为", "思维",
}
ZH_BAD_PREFIX_RE = re.compile(r"^(?:是|这|那|其|在|对|与|和|及|将|被|为|并|也|但|而|由|从|把|向|以|于|可|能|已|正|均|都|更|最|很|太|极|关于)")
ZH_BAD_SUFFIX_RE = re.compile(r"(?:之间|之中|之上|之下|以内|以外|出来|下去|起来|的|了|着|过|地|得)$")

CONTROLLED_RELATIONS = {
    "outperforms", "compares", "evaluated_on", "improves",
    "uses", "supports", "contradicts", "derived_from",
}


def _plain_text(text: str) -> str:
    return SUP_SUB_STRIP_RE.sub(r"\1", text)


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


def _norm_key(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip().lower())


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


def _extract_fitz_page_text(page: Any) -> str:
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


def _make_paper_id(src: Path, explicit_id: str | None = None) -> str:
    if explicit_id and explicit_id.strip():
        return explicit_id.strip()
    generic = {"paper.pdf", "source.pdf", "document.pdf", "main.pdf", "paper.txt", "paper.md"}
    if src.name.lower() in generic and src.parent.name and src.parent.name not in {"input", "work", "output", "."}:
        return f"{src.parent.name}/{src.name}"
    return src.name


def _resolve_path(raw: str, base_dir: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    rel = base_dir / p
    if rel.exists():
        return rel
    inp = Path("/input") / p
    return inp if inp.exists() else rel


def _discover_corpus(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> list[dict[str, Any]]:
    """Discover sources from case.json, corpus-manifest.json, JATS XML/JSON, or directory scan."""
    entries: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()
    seen_ids: set[str] = set()

    def _add_entry(p: Path, meta: dict[str, Any] | None = None) -> None:
        if not p.is_file():
            return
        rp = p.resolve()
        if rp in seen_paths:
            return
        m = meta or {}
        sid = str(m.get("source_id") or m.get("id") or _make_paper_id(p)).strip()
        doi = str(m.get("doi") or "").strip().lower()
        dedup_tag = f"doi:{doi}" if doi else f"sid:{sid}"
        # Skip duplicate format representations of the exact same paper when distinct source_id/doi matches
        if m.get("from_manifest") and dedup_tag in seen_ids:
            return
        seen_paths.add(rp)
        seen_ids.add(dedup_tag)
        entries.append({
            "path": p,
            "source_id": sid,
            "doi": m.get("doi", ""),
            "title": m.get("title", ""),
            "authors": m.get("authors", ""),
        })

    if explicit and explicit.is_file():
        _add_entry(explicit)

    # 1. Check corpus-manifest.json if declared or present alongside case.json
    manifest_cands: list[Path] = []
    if isinstance(case_data.get("manifest_path"), str):
        manifest_cands.append(_resolve_path(case_data["manifest_path"], base_dir))
    if base_dir.is_dir():
        manifest_cands.append(base_dir / "corpus-manifest.json")
    for mp in manifest_cands:
        if mp.is_file():
            try:
                mdata = json.loads(mp.read_text(encoding="utf-8"))
                items = mdata if isinstance(mdata, list) else (
                    mdata.get("papers") or mdata.get("documents") or mdata.get("sources") or mdata.get("materials") or []
                )
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    for dk in ("file", "path", "material_path", "json_path", "xml_path", "pdf_path", "text_path"):
                        dv = it.get(dk)
                        if isinstance(dv, str) and dv.strip():
                            _add_entry(_resolve_path(dv.strip(), mp.parent), {**it, "from_manifest": True})
                            break
            except Exception:
                pass

    # 2. Explicit paths in case.json
    for k in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path", "document_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            _add_entry(_resolve_path(v.strip(), base_dir))
    for lk in ("papers", "documents", "files", "materials", "sources", "inputs", "pdf_paths", "paths"):
        lv = case_data.get(lk)
        if isinstance(lv, list):
            for it in lv:
                if isinstance(it, str) and it.strip():
                    _add_entry(_resolve_path(it.strip(), base_dir))
                elif isinstance(it, dict):
                    for dk in ("path", "file", "pdf_path", "source_path", "file_path", "text_path", "json_path", "xml_path"):
                        dv = it.get(dk)
                        if isinstance(dv, str) and dv.strip():
                            _add_entry(_resolve_path(dv.strip(), base_dir), it)
                            break

    # 3. Fallback directory discovery (prefer primary/secondary material JSONs over combined material.json)
    if not entries and base_dir.is_dir():
        prim = base_dir / "primary-material.json"
        sec = base_dir / "secondary-material.json"
        if prim.is_file() or sec.is_file():
            if prim.is_file():
                _add_entry(prim, {"source_id": "primary-material"})
            if sec.is_file():
                _add_entry(sec, {"source_id": "secondary-material"})
        else:
            skip_names = {
                "task.md", "case.json", "result.json", "knowledge_graph.json",
                "source_pages.json", "corpus-manifest.json",
            }
            for ext in ("*.pdf", "*.xml", "*.json", "*.md", "*.txt"):
                for p in sorted(base_dir.rglob(ext)):
                    if p.name not in skip_names and p.name != "secondary-publisher.xml":
                        _add_entry(p)
    return entries


def _load_json_material(src: Path, meta: dict[str, Any]) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    data = json.loads(src.read_text(encoding="utf-8", errors="replace"))
    units: list[dict[str, Any]] = []

    def _push_para(pid: str | None, sec: str, text: str, idx: int) -> None:
        cleaned = _safe_dehyphenate(_normalize_ligatures(text)).strip()
        if cleaned:
            units.append({
                "page": None,
                "paragraph_id": pid or f"para_{idx}",
                "section": sec or "Body",
                "text": cleaned,
                "garbled": False,
            })

    if isinstance(data, dict):
        if not meta.get("title") and isinstance(data.get("title"), str):
            meta["title"] = data["title"]
        if not meta.get("doi") and isinstance(data.get("doi"), str):
            meta["doi"] = data["doi"]
        paras = data.get("paragraphs") or data.get("blocks") or []
        if isinstance(paras, list) and paras:
            for idx, item in enumerate(paras, start=1):
                if isinstance(item, dict):
                    _push_para(
                        str(item.get("paragraph_id") or item.get("id") or f"para_{idx}"),
                        str(item.get("section") or item.get("sec") or "Body"),
                        str(item.get("text") or item.get("content") or ""),
                        idx,
                    )
                elif isinstance(item, str):
                    _push_para(f"para_{idx}", "Body", item, idx)
        elif isinstance(data.get("sections"), list):
            cnt = 0
            for sec_obj in data["sections"]:
                if not isinstance(sec_obj, dict):
                    continue
                stitle = str(sec_obj.get("title") or sec_obj.get("heading") or "Body")
                for p in sec_obj.get("paragraphs", []):
                    cnt += 1
                    if isinstance(p, dict):
                        _push_para(str(p.get("paragraph_id") or p.get("id") or f"para_{cnt}"), stitle, str(p.get("text") or ""), cnt)
                    elif isinstance(p, str):
                        _push_para(f"para_{cnt}", stitle, p, cnt)
    elif isinstance(data, list):
        for idx, item in enumerate(data, start=1):
            if isinstance(item, dict):
                _push_para(
                    str(item.get("paragraph_id") or item.get("id") or f"para_{idx}"),
                    str(item.get("section") or "Body"),
                    str(item.get("text") or item.get("content") or ""),
                    idx,
                )

    unc: list[dict[str, Any]] = []
    if not units:
        unc.append({"page": None, "issue": "empty_json_material", "detail": f"No paragraphs extracted from {src.name}."})
    return units, "jats_json", unc


def _load_jats_xml(src: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    tree = ET.parse(str(src))
    root = tree.getroot()
    units: list[dict[str, Any]] = []

    def _walk(elem: ET.Element, cur_sec: str) -> None:
        tag = elem.tag.split("}")[-1].lower()
        if tag in ("ref-list", "ack", "fn-group"):
            return
        if tag == "sec":
            t_el = elem.find("title")
            if t_el is not None:
                st = "".join(t_el.itertext()).strip()
                if st:
                    cur_sec = st
        if tag == "p":
            txt = _safe_dehyphenate(_normalize_ligatures(" ".join("".join(elem.itertext()).split()))).strip()
            if txt:
                pid = elem.attrib.get("id") or elem.attrib.get("{http://www.w3.org/XML/1998/namespace}id") or f"p_{len(units) + 1}"
                units.append({
                    "page": None,
                    "paragraph_id": pid,
                    "section": cur_sec,
                    "text": txt,
                    "garbled": False,
                })
            return
        for child in elem:
            _walk(child, cur_sec)

    _walk(root, "Body")
    return units, "jats_xml", []


def _load_source_units(entry: dict[str, Any]) -> tuple[list[dict[str, Any]], str, str, list[dict[str, Any]]]:
    """Load extraction units from PDF, JATS XML/JSON, or Markdown/plain text."""
    src: Path = entry["path"]
    suf = src.suffix.lower()
    if suf == ".json":
        units, backend, unc = _load_json_material(src, entry)
        return units, backend, "paragraph_id", unc
    if suf == ".xml":
        units, backend, unc = _load_jats_xml(src)
        return units, backend, "paragraph_id", unc
    if suf != ".pdf":
        txt = _safe_dehyphenate(_normalize_ligatures(src.read_text(encoding="utf-8", errors="replace").strip()))
        garbled = _looks_garbled_page(txt)
        unc = [{"page": 1, "issue": "garbled_or_mojibake_text", "detail": "Source text appears corrupted."}] if garbled else []
        return [{"page": 1, "paragraph_id": None, "section": "Body", "text": txt, "garbled": garbled}], "plain_text", "pdf_page", unc

    uncertainty: list[dict[str, Any]] = []
    try:
        import fitz

        doc = fitz.open(str(src))
        if doc.is_encrypted and doc.needs_pass:
            return [], "fitz", "pdf_page", [{"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF."}]
        raw_pages: list[str] = []
        garbled_flags: list[bool] = []
        has_tess = bool(shutil.which("tesseract"))
        ocr_used = 0
        for i, p in enumerate(doc, start=1):
            raw = _extract_fitz_page_text(p)
            cleaned = _safe_dehyphenate(_normalize_ligatures(raw)).strip()
            if len(cleaned) < 20 and has_tess and ocr_used < 6:
                try:
                    img_bytes = p.get_pixmap(dpi=150).tobytes("png")
                    proc = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng"], input=img_bytes, capture_output=True, check=False, timeout=20)
                    ocr_used += 1
                    if proc.returncode == 0 and proc.stdout.decode("utf-8", errors="replace").strip():
                        cleaned = _safe_dehyphenate(_normalize_ligatures(proc.stdout.decode("utf-8", errors="replace"))).strip()
                        uncertainty.append({"page": i, "issue": "ocr_derived", "detail": f"Page {i} recovered via tesseract OCR."})
                except Exception:
                    pass
            is_garbled = _looks_garbled_page(cleaned)
            if len(cleaned) < 20:
                uncertainty.append({"page": i, "issue": "low_text_or_scanned_page", "detail": f"Page {i} has minimal text."})
            elif is_garbled:
                uncertainty.append({"page": i, "issue": "garbled_or_mojibake_text", "detail": f"Page {i} text layer appears corrupted or mojibake."})
            raw_pages.append(cleaned)
            garbled_flags.append(is_garbled)

        rep_norms = _detect_running_headers_footers([t.splitlines() for t in raw_pages])
        pages = [
            {"page": i + 1, "paragraph_id": None, "text": _strip_page_noise(t, rep_norms, i + 1).strip(), "garbled": garbled_flags[i]}
            for i, t in enumerate(raw_pages)
        ]
        return pages, "fitz", "pdf_page", uncertainty
    except Exception:
        pass

    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            parts = proc.stdout.split("\f")
            if parts and not parts[-1].strip():
                parts = parts[:-1]
            pages = []
            for i, t in enumerate(parts, start=1):
                cleaned = _safe_dehyphenate(_normalize_ligatures(t)).strip()
                is_garbled = _looks_garbled_page(cleaned)
                if is_garbled:
                    uncertainty.append({"page": i, "issue": "garbled_or_mojibake_text", "detail": f"Page {i} text layer appears corrupted."})
                pages.append({"page": i, "paragraph_id": None, "text": cleaned, "garbled": is_garbled})
            return pages, "pdftotext", "pdf_page", uncertainty
    return [], "none", "pdf_page", [{"page": None, "issue": "missing_backend", "detail": "No fitz or pdftotext available."}]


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


def _looks_like_table_line(ln: str) -> bool:
    if "|" in ln and ln.count("|") >= 2:
        return True
    if ln.count("/") >= 3:
        return True
    toks = ln.split()
    if len(toks) >= 5:
        num_toks = sum(1 for t in toks if re.fullmatch(r"[-+]?\d+(?:\.\d+)?[%xX]?", t))
        if num_toks >= 4 and num_toks / len(toks) >= 0.40:
            return True
    if re.search(r"\bLayer\s+Type\b.*\bComplexity\b|\bDataset\s+N\s+Verifier\b", ln, re.I):
        return True
    return False


def _prepare_content_units(units: list[dict[str, Any]], location_type: str) -> list[dict[str, Any]]:
    """Filter non-content sections (References/Acknowledgments), boilerplate, table rows, and garbled pages."""
    if location_type == "paragraph_id":
        out: list[dict[str, Any]] = []
        for u in units:
            if u.get("garbled"):
                continue
            sec = str(u.get("section", "Body"))
            if NON_CONTENT_SECTION_RE.search(sec):
                continue
            out.append({
                "page": None,
                "paragraph_id": u["paragraph_id"],
                "section": sec,
                "text": _plain_text(re.sub(r"\s+", " ", u["text"])).strip(),
            })
        return out

    clean_units: list[dict[str, Any]] = []
    cur_sec = "Opening / Abstract"
    in_non_content = False
    seen_p1_body = False
    total_pages = len(units)

    def _flush_block(pno: int, sec: str, lines_buf: list[str]) -> None:
        if lines_buf and not in_non_content:
            flat = _plain_text(re.sub(r"\s+", " ", " ".join(lines_buf))).strip()
            if flat:
                clean_units.append({"page": pno, "paragraph_id": None, "section": sec, "text": flat})

    for u in units:
        if u.get("garbled"):
            continue
        pno = int(u["page"])
        lines = [ln.strip() for ln in u["text"].splitlines()]
        is_multi_line_p1 = (pno == 1 and len([x for x in lines if x]) >= 6)
        para_buf: list[str] = []
        idx = 0
        while idx < len(lines):
            ln = lines[idx]
            if not ln:
                if para_buf and re.search(r"[.!?。！？]$", para_buf[-1]):
                    _flush_block(pno, cur_sec, para_buf)
                    para_buf = []
                idx += 1
                continue
            if PERMISSION_BOILERPLATE_RE.match(ln) or _looks_like_table_line(ln):
                _flush_block(pno, cur_sec, para_buf)
                para_buf = []
                idx += 1
                continue
            if pno == 1 and AFFIL_BOILERPLATE_RE.search(ln) and len(ln) < 140:
                _flush_block(pno, cur_sec, para_buf)
                para_buf = []
                idx += 1
                continue
            if is_multi_line_p1 and cur_sec == "Opening / Abstract" and not seen_p1_body:
                # Skip Page 1 title/author header lines before Abstract or first narrative sentence
                if re.match(r"^(?:abstract|introduction|1\.|I\.|[【［]?\s*摘\s*要|摘$|要\s*[:：])", ln, re.I):
                    seen_p1_body = True
                elif len(ln) >= 40 and (
                    (re.search(r"[a-z]{3,}", ln) and ln.endswith((".", ",", "-")))
                    or (re.search(r"[\u4e00-\u9fff]{6,}", ln) and ln.endswith(("。", "，", "；")))
                ):
                    seen_p1_body = True
                else:
                    idx += 1
                    continue

            nxt = lines[idx + 1] if idx + 1 < len(lines) else ""
            merged = _merge_prefix_with_next(ln, nxt)
            if merged:
                _flush_block(pno, cur_sec, para_buf)
                para_buf = []
                cur_sec = merged
                in_non_content = bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                idx += 2
                continue

            inline_zh = INLINE_ZH_ABSTRACT_RE.match(ln)
            if inline_zh:
                _flush_block(pno, cur_sec, para_buf)
                cur_sec = "摘要"
                in_non_content = False
                para_buf = [inline_zh.group(1).strip()]
                idx += 1
                continue

            m = SECTION_RE.match(ln)
            if m and _looks_like_heading(ln, m, nxt):
                _flush_block(pno, cur_sec, para_buf)
                para_buf = []
                cur_sec = m.group(1).strip() if m.group(1) else ln
                in_non_content = False if APPENDIX_RESUME_RE.match(cur_sec) else bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                idx += 1
                continue

            prl_m = PRL_RUNIN_RE.match(ln)
            if prl_m and len(prl_m.group(1).split()) <= 9 and not prl_m.group(1).startswith(("Fig", "Table", "Eq")):
                _flush_block(pno, cur_sec, para_buf)
                cur_sec = prl_m.group(1).strip()
                in_non_content = bool(NON_CONTENT_SECTION_RE.search(cur_sec))
                para_buf = [prl_m.group(2).strip()] if (not in_non_content and prl_m.group(2).strip()) else []
                idx += 1
                continue

            if pno >= max(2, int(total_pages * 0.6)) and (AIP_REF_START_RE.match(ln) or PRL_REF_START_RE.match(ln)):
                _flush_block(pno, cur_sec, para_buf)
                para_buf = []
                cur_sec = "References"
                in_non_content = True
                idx += 1
                continue

            if not in_non_content:
                para_buf.append(ln)
            idx += 1

        _flush_block(pno, cur_sec, para_buf)
    return clean_units


def _split_sentences(text: str) -> list[str]:
    if not text.strip():
        return []
    ph = "\u0007"
    protected = ABBREV_DOT_RE.sub(lambda m: f"{m.group(1)}{ph}", text)
    protected = DECIMAL_DOT_RE.sub(ph, protected)
    raw = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"“\[\u4e00-\u9fff])|(?<=[。！？])\s*", protected)
    return [r.replace(ph, ".").strip() for r in raw if r.replace(ph, ".").strip()]


def _align_acronym_window(full_raw: str, acr: str) -> str | None:
    """Align full-name phrase words to acronym letters, stripping leading stopwords/verbs."""
    acr_letters = [c.lower() for c in acr if c.isalpha()]
    if len(acr_letters) < 2:
        return None
    words = full_raw.strip().split()
    while words and words[0].lower() in ACR_LEAD_STOP:
        words.pop(0)
    if len(words) < 2:
        return None
    if any(re.fullmatch(r"\d+(?:\.\d+)?", w) for w in words):
        return None
    if any(w.lower() in {"debxxl", "robbase", "roblarge", "cider"} for w in words):
        return None
    if re.search(r"(?:[A-Z]\d+|\d)", acr) and len(words) < 2:
        return None

    # Expand hyphenated words for initial matching (e.g. Low-Rank -> l, r; Fine-tuning -> f, t)
    def _initials_of(slice_words: list[str]) -> list[str]:
        inis: list[str] = []
        for w in slice_words:
            for sub in re.split(r"-", w):
                if sub and sub[0].isalpha():
                    inis.append(sub[0].lower())
        return inis

    best_slice: list[str] | None = None
    for start in range(len(words)):
        cand = words[start:]
        if len(cand) < 2 and "-" not in cand[0]:
            continue
        if cand[0].lower() in ACR_LEAD_STOP:
            continue
        inis = _initials_of(cand)
        non_conn = [w for w in cand if w.lower() not in ACR_CONN_WORDS]
        if len(non_conn) < 2 and "-" not in cand[0]:
            continue
        # Subsequence alignment of acr_letters in inis
        ai = 0
        for ch in inis:
            if ai < len(acr_letters) and ch == acr_letters[ai]:
                ai += 1
        if ai >= max(2, int(len(acr_letters) * 0.75 + 0.5)) and inis[0] == acr_letters[0]:
            best_slice = cand
            break
    if not best_slice:
        return None
    return " ".join(best_slice)


def _extract_acronym_pairs(clean_units: list[dict[str, Any]]) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    alias_to_canonical: dict[str, str] = {}
    alias_records: list[dict[str, Any]] = []
    acr_expansions: dict[str, set[str]] = defaultdict(set)
    discovered: list[tuple[str, str, dict[str, Any]]] = []

    for u in clean_units:
        txt = u["text"]
        for m in ACR_EN_RE.finditer(txt):
            acr = m.group(2).strip()
            aligned = _align_acronym_window(m.group(1), acr)
            if aligned:
                acr_expansions[_norm_key(acr)].add(_norm_key(aligned))
                discovered.append((aligned, acr, u))
        for m in ACR_ZH_RE.finditer(txt):
            full_zh = m.group(1).strip()
            acr = m.group(2).strip()
            if full_zh and acr:
                acr_expansions[_norm_key(acr)].add(_norm_key(full_zh))
                discovered.append((full_zh, acr, u))

    homonym_conflicts: list[dict[str, Any]] = []
    seen_hom: set[str] = set()
    for full_clean, acr, u in discovered:
        ak = _norm_key(acr)
        if len(acr_expansions[ak]) > 1:
            if ak not in seen_hom:
                seen_hom.add(ak)
                homonym_conflicts.append({
                    "issue": "homonym_acronym_conflict",
                    "acronym": acr,
                    "expansions": sorted(acr_expansions[ak]),
                    "detail": f"Skipped auto-merge for '{acr}' because multiple expansions were observed.",
                })
            continue
        if ak not in alias_to_canonical:
            alias_to_canonical[ak] = full_clean
            alias_to_canonical[_norm_key(full_clean)] = full_clean
            rec: dict[str, Any] = {
                "canonical": full_clean,
                "aliases": [full_clean, acr],
                "merge_basis": (
                    f"explicit_parenthetical_definition at paragraph {u['paragraph_id']}"
                    if u.get("paragraph_id")
                    else f"explicit_parenthetical_definition on page {u['page']}"
                ),
            }
            if u.get("paragraph_id"):
                rec["paragraph_id"] = u["paragraph_id"]
            else:
                rec["page"] = u["page"]
            alias_records.append(rec)
    return alias_to_canonical, alias_records, homonym_conflicts


def _is_valid_entity(ent: str, alias_to_canonical: dict[str, str]) -> bool:
    s = ent.strip(" .,;:()[]{}")
    if not s or len(s) < 2:
        return False
    low = _norm_key(s)
    if low in alias_to_canonical:
        return True
    if re.search(r"[\u4e00-\u9fff]", s):
        if low in ZH_STOP_ARGS or ZH_BAD_PREFIX_RE.match(s) or ZH_BAD_SUFFIX_RE.search(s):
            return False
        return 2 <= len(s) <= 22
    if low in EN_STOP_ENTITIES or VENUE_FRAG_RE.search(s):
        return False
    if re.fullmatch(r"[\d\W_]+", s):
        return False
    if len(s) < 3:
        return False
    if s.split()[0] in {"The", "This", "These", "Those", "In", "On", "For", "As", "We", "However", "Table", "Figure", "Compared", "Using"}:
        return False
    return True


def _infer_entity_type(name: str) -> str:
    low = name.lower()
    if "et al." in low:
        return "researcher"
    if re.search(r"(?:[A-Z][a-z]?\d+){2,}", name) or any(k in low for k in ("bi2te3", "gaas", "baf2", "pbsnte", "snte", "co2", "sio2")) or any(k in name for k in ("催化", "薄膜", "材料", "合金", "晶体")):
        return "material"
    if any(k in low for k in ("bleu", "f1", "accuracy", "score", "perplexity", "loss", "rouge", "rmse", "auc", "latency", "seebeck", "conductivity", "resistance")) or any(k in name for k in ("产率", "转化率", "准确率")):
        return "metric"
    if any(k in low for k in ("glue", "squad", "wmt", "mnli", "imagenet", "openknot", "eterna", "pseudobase", "wikisql", "cora", "ppi", "reddit", "benchmark", "corpus", "dataset")) or any(k in name for k in ("数据集", "基准")):
        return "dataset_or_benchmark"
    if any(k in low for k in ("transformer", "bert", "lora", "gpt", "roberta", "lstm", "gcn", "graphsage", "knitnet", "adapter", "attention", "network", "encoder", "decoder", "rnn", "cnn", "gnn", "nmt", "viennarna", "desirna", "ribonanzanet", "crss")) or any(k in name for k in ("模型", "算法", "框架")):
        return "method_or_model"
    return "concept_or_term"


def _extract_sentence_entities(sent: str, alias_to_canonical: dict[str, str]) -> list[str]:
    ents: list[str] = []
    for m in CAP_ENTITY_RE.finditer(sent):
        cand = m.group(0).strip()
        is_acr = bool(re.fullmatch(r"[A-Z][A-Z0-9\-]{2,12}", cand))
        is_single_tc = bool(re.fullmatch(r"[A-Z][a-z]{3,18}", cand))
        # Skip sentence-initial single Title-Case words unless recognized acronym/alias
        if is_single_tc and m.start() == 0 and _norm_key(cand) not in alias_to_canonical:
            continue
        # Skip author surnames inside citations like '(Li & Liang, 2021)'
        tail_ctx = sent[m.end() : m.end() + 12]
        if is_single_tc and re.match(r"^(?:,\s*\d{4}|\s+et\s+al\.)", tail_ctx):
            continue
        if len(cand) < 4 and not is_acr and _norm_key(cand) not in alias_to_canonical:
            continue
        canon = alias_to_canonical.get(_norm_key(cand), cand)
        if _is_valid_entity(canon, alias_to_canonical) and canon not in ents:
            ents.append(canon)
    # Also match already-registered lowercase canonicals (e.g. "neural machine translation")
    sent_low = sent.lower()
    for al_key, canon in alias_to_canonical.items():
        if len(al_key) >= 3 and canon not in ents:
            if re.search(r"[\u4e00-\u9fff]", al_key):
                if al_key in sent_low:
                    ents.append(canon)
            elif re.search(r"\b" + re.escape(al_key) + r"\b", sent_low):
                ents.append(canon)
    for qm in ZH_QUOTED_ENT_RE.findall(sent):
        canon = alias_to_canonical.get(_norm_key(qm.strip()), qm.strip())
        if _is_valid_entity(canon, alias_to_canonical) and canon not in ents:
            ents.append(canon)
    for left_arg, right_arg in ZH_VERB_ARG_RE.findall(sent):
        for raw_arg in (left_arg, right_arg):
            tok = re.sub(r"^(?:的|在|与|对|被|将|使|由|其|该)|(?:的|等|中)$", "", (raw_arg or "").strip())
            canon = alias_to_canonical.get(_norm_key(tok), tok)
            if _is_valid_entity(canon, alias_to_canonical) and canon not in ents:
                ents.append(canon)
    return ents


def _find_entity_regex(alias: str) -> re.Pattern[str]:
    if re.search(r"[\u4e00-\u9fff]", alias):
        return re.compile(re.escape(alias))
    return re.compile(r"\b" + re.escape(alias) + r"(?:\b|(?<=\.))", re.I)


def _make_prov_item(paper_id: str, u: dict[str, Any], snippet: str, location_type: str) -> dict[str, Any]:
    prov: dict[str, Any] = {
        "paper_id": paper_id,
        "section": str(u.get("section", "Body")),
        "evidence_snippet": snippet,
    }
    if location_type == "paragraph_id" or u.get("paragraph_id"):
        prov["source_id"] = paper_id
        prov["paragraph_id"] = str(u.get("paragraph_id") or "para_1")
    else:
        prov["page"] = int(u["page"])
    return prov


def build_graph(
    raw_units: list[dict[str, Any]],
    paper_id: str,
    location_type: str = "pdf_page",
) -> dict[str, Any]:
    clean_units = _prepare_content_units(raw_units, location_type)
    alias_to_canonical, alias_records, homonym_conflicts = _extract_acronym_pairs(clean_units)

    entity_mentions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    freq: Counter[str] = Counter()
    rel_participants: set[str] = set()
    norm_to_rep: dict[str, str] = {}

    for u in clean_units:
        for sent in _split_sentences(u["text"]):
            has_rel = any(rpat.search(sent) for _, rpat, _ in REL_PATTERNS)
            sent_ents = _extract_sentence_entities(sent, alias_to_canonical)
            for raw_canon in sent_ents:
                nk = _norm_key(raw_canon)
                canon = norm_to_rep.setdefault(nk, raw_canon)
                freq[canon] += 1
                if has_rel:
                    rel_participants.add(canon)
                if len(entity_mentions[canon]) < 5:
                    entity_mentions[canon].append(_make_prov_item(paper_id, u, sent[:220], location_type))

    # Prioritize acronym-linked canonicals, relation participants, and frequent domain terms
    scored_pool = sorted(
        freq.keys(),
        key=lambda name: (
            1 if _norm_key(name) in alias_to_canonical else 0,
            1 if name in rel_participants else 0,
            1 if _infer_entity_type(name) in {"method_or_model", "material", "dataset_or_benchmark", "metric"} else 0,
            freq[name],
        ),
        reverse=True,
    )
    selected = [
        name for name in scored_pool
        if freq[name] >= 2 or name in rel_participants or _norm_key(name) in alias_to_canonical
    ][:45]
    if not selected:
        selected = scored_pool[:15]

    nodes: list[dict[str, Any]] = []
    name_to_id: dict[str, str] = {}
    for idx, name in enumerate(selected, start=1):
        nid = f"N_{idx:03d}"
        name_to_id[name] = nid
        aliases = next((a["aliases"] for a in alias_records if a["canonical"] == name), [name])
        nodes.append({
            "id": nid,
            "label": name,
            "entity_type": _infer_entity_type(name),
            "aliases": aliases,
            "provenance": entity_mentions[name],
        })

    # Pass 3: Extract directional, evidence-backed edges (with passive voice & prepositional disambiguation)
    edges: list[dict[str, Any]] = []
    uncertain_relations: list[dict[str, Any]] = []
    edge_seen: set[tuple[str, str, str]] = set()
    node_type_by_label = {n["label"]: n["entity_type"] for n in nodes}

    for u in clean_units:
        for sent in _split_sentences(u["text"]):
            if re.match(r"^(?:Using|With)\s+[^,]{3,60}\s+as\s+an\s+example,\s+we\b", sent, re.I):
                continue
            if sent.count("/") >= 4 or len(re.findall(r"\b\d+(?:\.\d+)?%?\b", sent)) >= 8:
                continue
            spans_present: list[tuple[int, int, str]] = []
            seen_labels_in_sent: set[str] = set()
            for n in nodes:
                best_m = None
                for al in n.get("aliases", [n["label"]]):
                    min_len = 2 if re.search(r"[\u4e00-\u9fff]", al) else 3
                    if len(al) < min_len:
                        continue
                    mm = _find_entity_regex(al).search(sent)
                    if mm and (best_m is None or mm.start() < best_m.start()):
                        best_m = mm
                if best_m and n["label"] not in seen_labels_in_sent:
                    seen_labels_in_sent.add(n["label"])
                    spans_present.append((best_m.start(), best_m.end(), n["label"]))
            spans_present.sort(key=lambda x: x[0])
            if len(spans_present) < 2:
                continue

            matched_rel: str | None = None
            matched_vm: re.Match[str] | None = None
            is_passive = False
            for rtype, rpat, pas in REL_PATTERNS:
                vm = rpat.search(sent)
                if vm:
                    matched_rel, matched_vm, is_passive = rtype, vm, pas
                    break

            # Attribution separation
            has_cite = bool(CITE_RE.search(sent))
            if REPORT_LEAD_RE.search(sent):
                attribution = "reported_prior_work"
            elif has_cite and not (DIRECT_SELF_CUE_RE.search(sent) or COMPARATIVE_CUE_RE.search(sent)):
                attribution = "reported_prior_work"
            else:
                attribution = "author_claim"

            cond_m = COND_INLINE_RE.findall(sent)
            cond_list = [next((g for g in tup if g), "").strip() for tup in cond_m if any(tup)]
            cond_val = "; ".join(cond_list[:2]) if cond_list else "none_explicit"

            if matched_rel and matched_vm is not None:
                vpos = matched_vm.start()
                before = [sp for sp in spans_present if sp[1] <= vpos]
                after = [sp for sp in spans_present if sp[0] >= matched_vm.end()]

                # Handle lead-in "Compared to/with <A>, <B> ..."
                if re.match(r"^Compared\s+(?:to|with)\b", sent, re.I) and "," in sent and matched_rel == "compares":
                    comma_pos = sent.find(",")
                    left_ents = [sp[2] for sp in spans_present if sp[1] <= comma_pos]
                    right_ents = [sp[2] for sp in spans_present if sp[0] >= comma_pos]
                    if left_ents and right_ents and right_ents[0] != left_ents[0]:
                        before = [sp for sp in spans_present if sp[0] >= comma_pos][:1]
                        after = [sp for sp in spans_present if sp[1] <= comma_pos][:1]

                # Handle lead-in "On <Benchmark>, <Method> achieves/improves ..."
                on_lead = re.match(r"^On\s+([^,]{3,55}),\s+", sent)
                if on_lead:
                    comma_pos = on_lead.end() - 1
                    lead_ents = [sp for sp in spans_present if sp[1] <= comma_pos]
                    main_ents = [sp for sp in spans_present if sp[0] >= comma_pos]
                    if lead_ents and main_ents and node_type_by_label.get(lead_ents[0][2]) in {"dataset_or_benchmark", "concept_or_term"}:
                        matched_rel = "evaluated_on"
                        before = main_ents[:1]
                        after = lead_ents[:1]
                        is_passive = False

                if before and after:
                    if is_passive:
                        src_ent = after[0][2]
                        dst_cands = [before[-1][2]] if before[-1][2] != src_ent else []
                    else:
                        src_ent = before[-1][2]
                        dst_cands = [sp[2] for sp in after if sp[2] != src_ent]
                        if matched_rel in {"outperforms", "compares", "contradicts", "derived_from"}:
                            dst_cands = dst_cands[:1]
                        else:
                            dst_cands = dst_cands[:2]
                else:
                    src_ent = spans_present[0][2]
                    dst_cands = [sp[2] for sp in spans_present[1:] if sp[2] != src_ent][:1]

                for dst_ent in dst_cands:
                    s_type = node_type_by_label.get(src_ent, "")
                    t_type = node_type_by_label.get(dst_ent, "")
                    if s_type == "researcher" and (t_type == "researcher" or matched_rel == "improves"):
                        continue
                    if s_type == "dataset_or_benchmark" and matched_rel in {"improves", "outperforms", "uses", "derived_from"}:
                        continue
                    if matched_rel == "evaluated_on" and t_type == "researcher":
                        continue
                    key = (name_to_id[src_ent], matched_rel, name_to_id[dst_ent])
                    if key not in edge_seen and len(edges) < 60:
                        edge_seen.add(key)
                        edges.append({
                            "id": f"E_{len(edges) + 1:03d}",
                            "source": name_to_id[src_ent],
                            "target": name_to_id[dst_ent],
                            "relation": matched_rel,
                            "conditions": cond_val,
                            "attribution": attribution,
                            "evidence_strength": "E1_explicit",
                            "provenance": _make_prov_item(paper_id, u, sent[:240], location_type),
                        })
            elif len(uncertain_relations) < 15:
                unc_item: dict[str, Any] = {
                    "source": name_to_id[spans_present[0][2]],
                    "target": name_to_id[spans_present[1][2]],
                    "paper_id": paper_id,
                    "reason": "co-occurrence_without_explicit_typed_relation_verb",
                    "evidence_snippet": sent[:200],
                }
                if location_type == "paragraph_id" or u.get("paragraph_id"):
                    unc_item["paragraph_id"] = str(u.get("paragraph_id") or "para_1")
                else:
                    unc_item["page"] = int(u["page"])
                uncertain_relations.append(unc_item)

    return {
        "nodes": nodes,
        "edges": edges,
        "alias_map": alias_records,
        "uncertain_relations": uncertain_relations,
        "homonym_conflicts": homonym_conflicts,
    }


def run_queries(kg: dict[str, Any]) -> list[dict[str, Any]]:
    """Execute 4 deterministic grounded queries on the constructed graph."""
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])
    deg: Counter[str] = Counter()
    adj: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in edges:
        deg[e["source"]] += 1
        deg[e["target"]] += 1
        adj[e["source"]].append(e)
        adj[e["target"]].append(e)

    queries: list[dict[str, Any]] = []
    # Query 1: Hub entity 1-hop neighborhood
    hub = (nodes[0] if nodes else None) if not deg else next((n for n in nodes if n["id"] == deg.most_common(1)[0][0]), nodes[0] if nodes else None)
    hub_id = hub["id"] if hub else None
    hub_edges = [e for e in edges if e["source"] == hub_id or e["target"] == hub_id][:10]
    queries.append({
        "query_id": "Q1",
        "query": f"1-hop neighborhood of hub entity {hub['label'] if hub else 'none'}",
        "status": "answered" if hub else "empty_graph",
        "matched_node_ids": sorted({hub_id} | {e["source"] for e in hub_edges} | {e["target"] for e in hub_edges}) if hub_id else [],
        "matched_edges": hub_edges,
    })

    # Query 2: Comparative / conflicting relations
    comp_edges = [e for e in edges if e["relation"] in ("outperforms", "compares", "contradicts")][:10]
    queries.append({
        "query_id": "Q2",
        "query": "All evidence-backed comparative or conflicting relations (outperforms/compares/contradicts)",
        "status": "answered" if comp_edges else "no_matching_relations_reported",
        "matched_node_ids": sorted({e["source"] for e in comp_edges} | {e["target"] for e in comp_edges}),
        "matched_edges": comp_edges,
    })

    # Query 3: Secondary / prior-work attributed relations vs uncertain relations
    sec_edges = [e for e in edges if e.get("attribution") == "reported_prior_work"][:10]
    queries.append({
        "query_id": "Q3",
        "query": "Relations attributed to cited prior work and unresolved co-occurrences",
        "status": "answered" if (sec_edges or kg.get("uncertain_relations")) else "no_secondary_relations_detected",
        "matched_node_ids": sorted({e["source"] for e in sec_edges} | {e["target"] for e in sec_edges}),
        "matched_edges": sec_edges,
        "uncertain_relations_count": len(kg.get("uncertain_relations", [])),
    })

    # Query 4: Cross-paper shared entity bridge or 2-hop path trace
    cross_nodes = [
        n["id"] for n in nodes
        if len({p.get("paper_id") for p in n.get("provenance", []) if p.get("paper_id")}) >= 2
    ]
    q4_edges: list[dict[str, Any]] = []
    q4_nodes: set[str] = set(cross_nodes[:10])
    if cross_nodes:
        for cid in cross_nodes[:5]:
            for e in adj.get(cid, [])[:3]:
                if e not in q4_edges:
                    q4_edges.append(e)
                    q4_nodes.update([e["source"], e["target"]])
    elif hub_id and adj.get(hub_id):
        # 2-hop trace from hub
        for e1 in adj[hub_id][:3]:
            q4_edges.append(e1)
            q4_nodes.update([e1["source"], e1["target"]])
            nxt_id = e1["target"] if e1["source"] == hub_id else e1["source"]
            for e2 in adj.get(nxt_id, [])[:2]:
                if e2 not in q4_edges:
                    q4_edges.append(e2)
                    q4_nodes.update([e2["source"], e2["target"]])
    queries.append({
        "query_id": "Q4",
        "query": "Cross-paper shared entity bridge or 2-hop reasoning subgraph",
        "status": "answered" if q4_edges else ("answered_nodes_only" if cross_nodes else "no_multi_hop_paths_reported"),
        "shared_cross_paper_nodes": cross_nodes[:15],
        "matched_node_ids": sorted(q4_nodes),
        "matched_edges": q4_edges[:12],
    })
    return queries


def merge_graphs(existing: dict[str, Any], incoming: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Incrementally merge incoming KG preserving existing node IDs, handling aliases & cross-paper conflicts."""
    nodes = [
        {**n, "aliases": list(n.get("aliases", [])), "provenance": list(n.get("provenance", []))}
        for n in existing.get("nodes", [])
    ]
    edges = [dict(e) for e in existing.get("edges", [])]

    # Identify homonym aliases that must NOT auto-merge across papers
    acr_to_canons: dict[str, set[str]] = defaultdict(set)
    for entry in existing.get("alias_map", []) + incoming.get("alias_map", []):
        ck = _norm_key(entry.get("canonical", ""))
        for al in entry.get("aliases", []):
            ak = _norm_key(al)
            if ak and ak != ck:
                acr_to_canons[al.strip()].add(ck)
    blocked_aliases = {_norm_key(acr) for acr, cs in acr_to_canons.items() if len(cs) > 1}
    for h in existing.get("homonym_conflicts", []) + incoming.get("homonym_conflicts", []):
        blocked_aliases.add(_norm_key(h.get("acronym", "")))

    label_to_id = {_norm_key(n["label"]): n["id"] for n in nodes}
    alias_to_id: dict[str, str] = {}
    for n in nodes:
        for al in n.get("aliases", []):
            ak = _norm_key(al)
            if ak and ak not in blocked_aliases and ak not in alias_to_id:
                alias_to_id[ak] = n["id"]

    node_by_id = {n["id"]: n for n in nodes}
    old_to_new: dict[str, str] = {}
    added_nodes = 0
    merged_nodes = 0
    merged_details: list[dict[str, Any]] = []

    next_n = max([int(n["id"].split("_")[1]) for n in nodes if re.match(r"N_\d+", n["id"])] or [0]) + 1
    for n in incoming.get("nodes", []):
        k = _norm_key(n["label"])
        target_id = label_to_id.get(k)
        merge_basis = "exact_normalized_label" if target_id else ""
        if not target_id and k not in blocked_aliases and k in alias_to_id:
            target_id = alias_to_id[k]
            merge_basis = "unambiguous_alias_match"
        if not target_id:
            for al in n.get("aliases", []):
                ak = _norm_key(al)
                if ak and ak not in blocked_aliases:
                    if ak in label_to_id:
                        target_id = label_to_id[ak]
                        merge_basis = f"incoming_alias_to_existing_label:{al}"
                        break
                    if ak in alias_to_id:
                        target_id = alias_to_id[ak]
                        merge_basis = f"shared_unambiguous_alias:{al}"
                        break

        if target_id:
            old_to_new[n["id"]] = target_id
            ex = node_by_id[target_id]
            ex_alias_keys = {_norm_key(a) for a in ex.get("aliases", [])}
            for al in [n["label"]] + list(n.get("aliases", [])):
                ak = _norm_key(al)
                if ak and ak not in ex_alias_keys and ak not in blocked_aliases:
                    ex.setdefault("aliases", []).append(al)
                    ex_alias_keys.add(ak)
                    alias_to_id.setdefault(ak, target_id)
            ex.setdefault("provenance", []).extend(n.get("provenance", []))
            merged_nodes += 1
            merged_details.append({"target_id": target_id, "existing_label": ex["label"], "incoming_label": n["label"], "basis": merge_basis})
        else:
            new_id = f"N_{next_n:03d}"
            next_n += 1
            old_to_new[n["id"]] = new_id
            label_to_id[k] = new_id
            new_node = {**n, "id": new_id, "aliases": list(n.get("aliases", [])), "provenance": list(n.get("provenance", []))}
            nodes.append(new_node)
            node_by_id[new_id] = new_node
            for al in new_node["aliases"]:
                ak = _norm_key(al)
                if ak and ak not in blocked_aliases:
                    alias_to_id.setdefault(ak, new_id)
            added_nodes += 1

    edge_keys = {(e["source"], e["relation"], e["target"], e.get("provenance", {}).get("paper_id", "")) for e in edges}
    pair_rels: dict[tuple[str, str], set[str]] = defaultdict(set)
    for e in edges:
        pair_rels[(e["source"], e["target"])].add(e["relation"])
    conflicts: list[dict[str, Any]] = []
    next_e = max([int(e["id"].split("_")[1]) for e in edges if re.match(r"E_\d+", e["id"])] or [0]) + 1
    added_edges = 0

    for e in incoming.get("edges", []):
        s_id = old_to_new.get(e["source"], e["source"])
        t_id = old_to_new.get(e["target"], e["target"])
        existing_rels = pair_rels[(s_id, t_id)]
        rev_rels = pair_rels[(t_id, s_id)]
        is_conflict = (
            (e["relation"] == "contradicts" and bool(existing_rels & {"supports", "improves", "outperforms"}))
            or (e["relation"] in {"supports", "improves", "outperforms"} and "contradicts" in existing_rels)
            or (e["relation"] == "outperforms" and "outperforms" in rev_rels)
        )
        if is_conflict:
            conflicts.append({
                "source": s_id,
                "target": t_id,
                "existing": sorted(existing_rels or rev_rels),
                "incoming": e["relation"],
                "incoming_provenance": e.get("provenance", {}),
            })
        ek = (s_id, e["relation"], t_id, e.get("provenance", {}).get("paper_id", ""))
        if ek not in edge_keys:
            edge_keys.add(ek)
            pair_rels[(s_id, t_id)].add(e["relation"])
            ne = dict(e)
            ne["id"] = f"E_{next_e:03d}"
            next_e += 1
            ne["source"] = s_id
            ne["target"] = t_id
            edges.append(ne)
            added_edges += 1

    homonym_conflicts = list(existing.get("homonym_conflicts", [])) + list(incoming.get("homonym_conflicts", []))
    seen_homonyms = {_norm_key(h.get("acronym", "")) for h in homonym_conflicts}
    new_homonyms: list[dict[str, Any]] = []
    for acr, canons in sorted(acr_to_canons.items()):
        if len(canons) > 1 and _norm_key(acr) not in seen_homonyms:
            seen_homonyms.add(_norm_key(acr))
            rec = {
                "issue": "homonym_acronym_conflict",
                "acronym": acr,
                "expansions": sorted(canons),
                "detail": f"Skipped cross-paper merge for '{acr}' because multiple expansions were observed.",
            }
            homonym_conflicts.append(rec)
            new_homonyms.append(rec)

    alias_map: list[dict[str, Any]] = []
    seen_alias_keys: set[tuple[str, tuple[str, ...]]] = set()
    for entry in existing.get("alias_map", []) + incoming.get("alias_map", []):
        akey = (_norm_key(entry.get("canonical", "")), tuple(sorted(_norm_key(a) for a in entry.get("aliases", []))))
        if akey not in seen_alias_keys:
            seen_alias_keys.add(akey)
            alias_map.append(entry)

    remapped_uncertain = []
    for u in incoming.get("uncertain_relations", []):
        nu = dict(u)
        nu["source"] = old_to_new.get(u.get("source", ""), u.get("source", ""))
        nu["target"] = old_to_new.get(u.get("target", ""), u.get("target", ""))
        remapped_uncertain.append(nu)

    merged_sources: list[dict[str, Any]] = []
    seen_src_keys: set[str] = set()
    for src in existing.get("sources", []) + incoming.get("sources", []):
        sk = src.get("paper_id") or src.get("path", "")
        if sk and sk not in seen_src_keys:
            seen_src_keys.add(sk)
            merged_sources.append(src)

    merged = {
        "nodes": nodes,
        "edges": edges,
        "alias_map": alias_map,
        "uncertain_relations": list(existing.get("uncertain_relations", [])) + remapped_uncertain,
        "homonym_conflicts": homonym_conflicts,
        "sources": merged_sources,
    }
    log = {
        "added_nodes": added_nodes,
        "merged_nodes": merged_nodes,
        "added_edges": added_edges,
        "merged_details": merged_details[:20],
        "conflicts": conflicts,
        "homonym_conflicts": new_homonyms,
    }
    return merged, log


def main() -> int:
    parser = argparse.ArgumentParser(description="Build, merge, sync, and query grounded literature KG.")
    parser.add_argument("--mode", choices=("build", "query", "merge", "sync"), default="build")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--existing-kg", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    if args.mode == "query":
        kg_file = args.existing_kg or (args.output_dir / "knowledge_graph.json")
        kg = json.loads(kg_file.read_text(encoding="utf-8"))
        print(json.dumps(run_queries(kg), ensure_ascii=False, indent=2))
        return 0

    if args.mode == "sync":
        kg_file = args.existing_kg or (args.output_dir / "knowledge_graph.json")
        res_file = args.output_dir / "result.json"
        if not kg_file.is_file():
            print(f"Missing KG file: {kg_file}", file=sys.stderr)
            return 1
        kg = json.loads(kg_file.read_text(encoding="utf-8"))
        queries = run_queries(kg)
        kg["queries"] = queries
        kg_file.write_text(json.dumps(kg, ensure_ascii=False, indent=2), encoding="utf-8")
        if res_file.is_file():
            res = json.loads(res_file.read_text(encoding="utf-8"))
            for key in ("nodes", "edges", "alias_map", "uncertain_relations", "merge_log"):
                if key in kg:
                    res[key] = kg[key]
            res["queries"] = queries
            res.setdefault("change_records", []).append({
                "step": "kg_sync",
                "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "summary": f"Synchronized {len(kg.get('nodes', []))} nodes, {len(kg.get('edges', []))} edges, {len(queries)} queries.",
            })
            res_file.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Synced KG -> {kg_file}")
        return 0

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    corpus_entries = _discover_corpus(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not corpus_entries:
        res: dict[str, Any] = {}
        contract = case_data.get("output_contract")
        if isinstance(contract, dict):
            for k, v in contract.items():
                res[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
        res["case_id"] = case_data.get("case_id", "")
        res["status"] = "failed"
        res["sources"] = []
        res["nodes"] = []
        res["edges"] = []
        res["queries"] = []
        res["uncertainty"] = [{"page": None, "issue": "missing_source", "detail": "No source file found."}]
        res["change_records"] = [{"step": "kg_engine", "summary": "No source found."}]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    sp_path = args.work_dir / "source_pages.json"
    papers_store: dict[str, list[dict[str, Any]]] = {}
    paper_meta: dict[str, dict[str, Any]] = {}
    if args.mode == "merge" and sp_path.is_file():
        try:
            old_sp = json.loads(sp_path.read_text(encoding="utf-8"))
            if isinstance(old_sp.get("papers"), dict):
                papers_store.update(old_sp["papers"])
            elif isinstance(old_sp.get("pages"), list):
                old_pid = old_sp.get("paper_id") or "paper_1"
                papers_store[old_pid] = old_sp["pages"]
            if isinstance(old_sp.get("paper_meta"), dict):
                paper_meta.update(old_sp["paper_meta"])
        except Exception:
            pass

    first = corpus_entries[0]
    paper_id = first["source_id"]
    pages, backend, loc_type, uncertainty = _load_source_units(first)
    papers_store[paper_id] = pages
    paper_meta[paper_id] = {
        "location_type": loc_type,
        "doi": first.get("doi", ""),
        "title": first.get("title", ""),
        "authors": first.get("authors", ""),
    }
    kg = build_graph(pages, paper_id=paper_id, location_type=loc_type)
    kg["sources"] = [{
        "path": str(first["path"]),
        "paper_id": paper_id,
        "source_id": paper_id,
        "doi": first.get("doi", ""),
        "backend": backend,
        "location_type": loc_type,
        "units": len(pages),
        "pages": len(pages) if loc_type == "pdf_page" else None,
    }]

    merge_log: dict[str, Any] | None = None
    for extra in corpus_entries[1:]:
        ex_pid = extra["source_id"]
        ex_pages, ex_backend, ex_loc, ex_unc = _load_source_units(extra)
        papers_store[ex_pid] = ex_pages
        paper_meta[ex_pid] = {
            "location_type": ex_loc,
            "doi": extra.get("doi", ""),
            "title": extra.get("title", ""),
            "authors": extra.get("authors", ""),
        }
        uncertainty.extend(ex_unc)
        ex_kg = build_graph(ex_pages, paper_id=ex_pid, location_type=ex_loc)
        ex_kg["sources"] = [{
            "path": str(extra["path"]),
            "paper_id": ex_pid,
            "source_id": ex_pid,
            "doi": extra.get("doi", ""),
            "backend": ex_backend,
            "location_type": ex_loc,
            "units": len(ex_pages),
            "pages": len(ex_pages) if ex_loc == "pdf_page" else None,
        }]
        kg, step_log = merge_graphs(kg, ex_kg)
        if merge_log is None:
            merge_log = step_log
        else:
            merge_log["added_nodes"] += step_log["added_nodes"]
            merge_log["merged_nodes"] += step_log["merged_nodes"]
            merge_log["added_edges"] += step_log["added_edges"]
            merge_log["merged_details"].extend(step_log["merged_details"])
            merge_log["conflicts"].extend(step_log["conflicts"])
            merge_log["homonym_conflicts"].extend(step_log["homonym_conflicts"])

    sp_path.write_text(
        json.dumps({"paper_id": paper_id, "pages": pages, "papers": papers_store, "paper_meta": paper_meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if args.mode == "merge" and args.existing_kg and args.existing_kg.is_file():
        existing = json.loads(args.existing_kg.read_text(encoding="utf-8"))
        kg, m_log = merge_graphs(existing, kg)
        if merge_log is None:
            merge_log = m_log
        else:
            merge_log["added_nodes"] += m_log["added_nodes"]
            merge_log["merged_nodes"] += m_log["merged_nodes"]
            merge_log["added_edges"] += m_log["added_edges"]
            merge_log["merged_details"].extend(m_log["merged_details"])
            merge_log["conflicts"].extend(m_log["conflicts"])
            merge_log["homonym_conflicts"].extend(m_log["homonym_conflicts"])

    queries = run_queries(kg)
    kg_out = {**kg, "queries": queries}
    if merge_log is not None:
        kg_out["merge_log"] = merge_log

    (args.output_dir / "knowledge_graph.json").write_text(json.dumps(kg_out, ensure_ascii=False, indent=2), encoding="utf-8")

    conflict_items = []
    if merge_log is not None:
        for c in merge_log.get("conflicts", []):
            conflict_items.append({
                "issue": "cross_paper_relation_conflict",
                "source": c["source"],
                "target": c["target"],
                "existing": c["existing"],
                "incoming": c["incoming"],
                "detail": f"Conflicting relation polarity between {c['source']} and {c['target']}: existing {c['existing']} vs incoming {c['incoming']}.",
            })

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if uncertainty else "completed"
    result["sources"] = kg.get("sources") or [{"path": str(e["path"]), "paper_id": e["source_id"], "backend": backend} for e in corpus_entries]
    result["nodes"] = kg["nodes"]
    result["edges"] = kg["edges"]
    result["alias_map"] = kg["alias_map"]
    result["uncertain_relations"] = kg["uncertain_relations"]
    result["queries"] = queries
    result["knowledge_graph_path"] = "knowledge_graph.json"
    if merge_log is not None:
        result["merge_log"] = merge_log
    result["uncertainty"] = uncertainty + kg.get("homonym_conflicts", []) + conflict_items
    result["change_records"] = [{
        "step": "kg_engine",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": f"Built KG with {len(kg['nodes'])} nodes, {len(kg['edges'])} edges, {len(queries)} executed queries.",
    }]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote KG ({len(kg['nodes'])} nodes, {len(kg['edges'])} edges) -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
