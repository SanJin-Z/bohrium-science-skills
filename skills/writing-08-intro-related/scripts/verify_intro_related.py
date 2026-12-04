#!/usr/bin/env python3
"""Verify Intro & Related Work grounding, provenance, alignment, and 3-tier strict discipline."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _intro_common import (  # noqa: E402
    CONTRACT_ALIASES,
    PLACEHOLDER_VALUES,
    UNALIGNED_ANCHORS,
    audit_reference_metadata,
    build_author_year_variants,
    compute_bib_snapshot_sha256,
    extract_first_surname,
    is_number_grounded,
    normalize_anchor_token,
    strip_tex_comments,
    suggest_closest,
)

BRACKET_SPAN_RE = re.compile(r"\[([^\[\]\n]{1,100})\](?!\()")
PAREN_MULTI_RE = re.compile(r"[(（]([^()（）\n]{4,180})[)）]")
_EN_NAME_PART = r"(?:(?:[Vv]an|[Vv]on|der|den|[Dd]e|[Ll]a|[Ll]e|del|della|di|da|[Ss]t\.?)\s+)*[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'\-]+(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'\-]+)?"
NARRATIVE_EXPLICIT_EN_RE = re.compile(
    rf"\b({_EN_NAME_PART}(?:\s+et\s+al\.|\s+(?:&|and)\s+{_EN_NAME_PART}|\s*等))\s*[（(]((?:19|20)\d{{2}}[a-z]?)[）)]"
)
NARRATIVE_SINGLE_EN_RE = re.compile(rf"\b({_EN_NAME_PART})\s*[（(]((?:19|20)\d{{2}}[a-z]?)[）)]")
NARRATIVE_EXPLICIT_ZH_RE = re.compile(
    r"([\u4e00-\u9fff]{2,4}(?:等|和[\u4e00-\u9fff]{2,4}|、[\u4e00-\u9fff]{2,4}))\s*[（(]((?:19|20)\d{2}[a-z]?)[）)]"
)
NARRATIVE_SINGLE_ZH_RE = re.compile(r"([\u4e00-\u9fff]{2,4})\s*[（(]((?:19|20)\d{2}[a-z]?)[）)]")

LATEX_CITE_RE = re.compile(
    r"\\(?:cite|citep|citet|citealp|citealt|citenum|parencite|parencites|textcite|autocite|autocites|citeauthor|citeyear)\*?(?:\[[^\]]*\])*\{([^}]+)\}"
)
LATEX_CITES_RE = re.compile(r"\\cites((?:\{[^}]+\})+)")
SUPERSCRIPT_RE = re.compile(
    r"(?:([A-Za-z]{1,24}|[\u4e00-\u9fff.,;)])\^\{([0-9,\s\-–]+)\}|"
    r"([A-Za-z]{1,24}|[\u4e00-\u9fff.,;)])<sup>([0-9,\s\-–]+)</sup>)"
)
SUPERSCRIPT_UNIT_TOKENS = {"cm", "mm", "km", "kg", "mg", "ml", "ms", "hz", "db"}

HARD_OVERCLAIM_RE = re.compile(
    r"(?:(?<![A-Za-z])(?:first\s+ever|first-ever|outperforms\s+all\s+(?:prior|existing)|"
    r"solves\s+completely|completely\s+solves|universally\s+(?:best|optimal|superior)|"
    r"proves\s+conclusively|definitively\s+solves|without\s+any\s+limitation)(?![A-Za-z])|"
    r"首次彻底解决|全面超越所有|绝对最优|史无前例|彻底解决所有|填补国内外空白|国际领先水平|完美解决|彻底克服所有)",
    re.I,
)
SOFT_HYPE_RE = re.compile(r"(?:(?<![A-Za-z])(?:unprecedented|groundbreaking|revolutionary)(?![A-Za-z])|突破性)", re.I)

CLICHE_OPEN_RE = re.compile(
    r"(?:近年来.{0,24}(?:受到了?广泛关注|引起了?广泛关注|成为研究热点|蓬勃发展)|"
    r"随着.{0,24}快速发展.{0,24}广泛关注|"
    r"(?<![A-Za-z])in\s+recent\s+years,?.{0,40}(?:widely|increasing|growing)\s+(?:attention|interest)(?![A-Za-z])|"
    r"(?<![A-Za-z])has\s+become\s+a\s+hot\s+topic(?![A-Za-z]))",
    re.I,
)

SCAFFOLD_MARKERS = (
    "limitations pending literature extraction",
    "待补充文献局限证据",
    "pending verified method/experiment inputs.",
    "待补充可核验的方法与实验锚点。",
)

NON_CITE_BRACKET_WORDS = {
    "cls", "sep", "mask", "pad", "unk", "bos", "eos", "tbd", "todo",
    "author judgment", "作者判断", "x", "k", "a", "m", "s", "g", "kg", "hz", "ms",
}
MONTH_NAMES = {
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    "spring", "summer", "autumn", "fall", "winter",
}
NON_AUTHOR_VENUE_OR_NOUNS = {
    "acl", "emnlp", "naacl", "neurips", "nips", "icml", "iclr", "cvpr", "iccv", "eccv",
    "aaai", "ijcai", "kdd", "www", "sigir", "arxiv", "biorxiv", "medrxiv", "nature",
    "science", "ieee", "acm", "imagenet", "wmt", "glue", "superglue", "mmlu", "gsm8k",
    "squad", "coco", "benchmark", "dataset", "corpus", "version", "release", "training",
    "evaluation", "analysis", "method", "results", "data", "model", "system", "task",
    "study", "work", "paper", "approach", "framework", "architecture", "algorithm",
    "数据集", "语料库", "基准", "方法", "模型", "任务",
}

PROSE_KEY_CANDIDATES = (
    "introduction_text",
    "related_work_text",
    "introduction",
    "intro_text",
    "intro",
    "related_work",
    "literature_review",
    "related_works",
    "draft_text",
    "manuscript_text",
    "revised_manuscript",
)


def _strip_code_and_math(text: str) -> str:
    s = re.sub(r"```[\s\S]*?```", " ", text)
    s = re.sub(r"`[^`\n]+`", " ", s)
    s = re.sub(r"\$\$[\s\S]*?\$\$", " ", s)
    s = re.sub(r"\$[^$\n]+\$", " ", s)
    s = re.sub(r"\\\[[\s\S]*?\\\]", " ", s)
    s = re.sub(r"\\\([^\n]*?\\\)", " ", s)
    return s


def _strip_quoted_titles(text: str) -> str:
    s = re.sub(r'"[^"\n]{3,160}"', '""', text)
    s = re.sub(r"``[^'\n]{3,160}''", "``''", s)
    s = re.sub(r"“[^”\n]{3,160}”", "“”", s)
    s = re.sub(r"《[^》\n]{2,120}》", "《》", s)
    return s


def _is_non_citation_bracket(inner: str, valid_labels: set[str], has_numeric_keys: bool) -> bool:
    cand = f"[{inner}]"
    if cand in valid_labels:
        return False
    low = inner.lower().strip()
    if low in NON_CITE_BRACKET_WORDS or low.startswith("evidence:"):
        return True
    if re.match(r"^(?:fig(?:ure)?|table|tab|sec(?:tion)?|eq|alg|app)\b\.?\s*[a-z]?\d", low):
        return True
    if re.fullmatch(r"[A-Z](?:\s*,\s*[A-Z])+", inner.strip()):
        return True
    if re.fullmatch(r"0\s*[-–]\s*\d+", inner.strip()):  # e.g. [0-1]
        return True
    if re.fullmatch(r"-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)+", inner.strip()):
        parts = [p.strip() for p in inner.split(",")]
        if any("." in p or "-" in p or p == "0" for p in parts):
            return True
        if not has_numeric_keys and not any(f"[{p}]" in valid_labels for p in parts):
            return True
    if re.fullmatch(r"[A-Za-z]{1,2}\d*", inner.strip()) and not re.fullmatch(r"[Rr]\d+", inner.strip()):
        return True
    if "(" in inner or ")" in inner:
        return True
    return False


def _is_non_author_cue(auth: str, yr: str, valid_labels: set[str]) -> bool:
    if f"({auth}, {yr})" in valid_labels or f"[{auth}, {yr}]" in valid_labels:
        return False
    low = auth.lower().strip()
    if low in MONTH_NAMES:
        return True
    if re.fullmatch(r"[A-Z]{2,7}", auth.strip()):
        return True
    cleaned = re.sub(r"\bet\s+al\.?", "", auth, flags=re.I)
    words = [w.strip(".,;: ") for w in re.split(r"\s+(?:&|and)\s+|\s+", cleaned) if w.strip(".,;: ")]
    if words and all(w.lower() in NON_AUTHOR_VENUE_OR_NOUNS for w in words):
        return True
    return False


def _looks_like_ref_key(inner: str, valid_labels: set[str], has_numeric_keys: bool = True) -> bool:
    if f"[{inner}]" in valid_labels:
        return True
    if re.fullmatch(r"\d+", inner):
        return has_numeric_keys
    if re.fullmatch(r"(?:[Rr]\d+|REF_[A-Za-z0-9_]+)", inner):
        return True
    if " " not in inner and re.search(r"(?:19|20)\d{2}[a-z]?$", inner):
        return True
    return False


def _parse_ay_segment(seg: str, valid_labels: set[str]) -> str | None:
    sm_en = re.fullmatch(
        rf"({_EN_NAME_PART}(?:\s+et\s+al\.|\s+(?:&|and)\s+{_EN_NAME_PART}|\s*等)?)[,，]\s*((?:19|20)\d{{2}}[a-z]?)",
        seg,
    )
    if sm_en:
        auth_raw = re.sub(r"\s+", " ", sm_en.group(1)).strip()
        yr = sm_en.group(2)
        if _is_non_author_cue(auth_raw, yr, valid_labels):
            return None
        if auth_raw.endswith(" 等"):
            auth_raw = auth_raw[:-2] + "等"
        paren_lbl = f"({auth_raw}, {yr})"
        br_lbl = f"[{auth_raw}, {yr}]"
        return br_lbl if (br_lbl in valid_labels and paren_lbl not in valid_labels) else paren_lbl
    sm_zh = re.fullmatch(
        r"([\u4e00-\u9fff]{2,4}(?:\s*等|和[\u4e00-\u9fff]{2,4}|、[\u4e00-\u9fff]{2,4})?)[,，]\s*((?:19|20)\d{2}[a-z]?)",
        seg,
    )
    if sm_zh:
        auth_zh = re.sub(r"\s+", "", sm_zh.group(1))
        if _is_non_author_cue(auth_zh, sm_zh.group(2), valid_labels):
            return None
        return f"({auth_zh}, {sm_zh.group(2)})"
    return None


def _extract_citations(
    text: str,
    valid_labels: set[str],
    valid_ref_ids: set[str],
    known_surnames: set[str],
    allow_superscript: bool = False,
) -> tuple[list[str], list[tuple[str, str]]]:
    """Return (extracted_cite_tokens, [(explicit_key, linked_year), ...])."""
    cleaned = _strip_code_and_math(strip_tex_comments(text))
    found: list[str] = []
    linked_years: list[tuple[str, str]] = []
    numeric_keys = [int(k) for k in valid_ref_ids if re.fullmatch(r"\d+", str(k))]
    has_numeric_keys = bool(numeric_keys)
    range_cap = max(numeric_keys) if numeric_keys else 50

    # Explicit narrative citations (et al. / & / and / 等 / 和 / 、)
    for m in NARRATIVE_EXPLICIT_EN_RE.finditer(cleaned):
        auth, yr = re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2).strip()
        if _is_non_author_cue(auth, yr, valid_labels):
            continue
        found.append(f"({auth}, {yr})")

    for m in NARRATIVE_EXPLICIT_ZH_RE.finditer(cleaned):
        auth, yr = m.group(1).strip(), m.group(2).strip()
        if _is_non_author_cue(auth, yr, valid_labels):
            continue
        found.append(f"({auth}, {yr})")

    # Single-author narrative citations ONLY when surname is known or exact label matches
    for m in NARRATIVE_SINGLE_EN_RE.finditer(cleaned):
        auth, yr = m.group(1).strip(), m.group(2).strip()
        if _is_non_author_cue(auth, yr, valid_labels) or "et al." in auth or " and " in auth or "&" in auth:
            continue
        lbl = f"({auth}, {yr})"
        if lbl in valid_labels or auth.lower() in known_surnames:
            found.append(lbl)

    for m in NARRATIVE_SINGLE_ZH_RE.finditer(cleaned):
        auth, yr = m.group(1).strip(), m.group(2).strip()
        if auth.endswith("等"):
            continue
        lbl = f"({auth}, {yr})"
        if lbl in valid_labels or auth in known_surnames:
            found.append(lbl)

    # Explicit "Author (Year) [KEY]" or "Author (Year) \cite{KEY}" pairings for year mismatch
    for m in re.finditer(
        rf"({_EN_NAME_PART}(?:\s+et\s+al\.|\s+(?:&|and)\s+{_EN_NAME_PART})?)\s*\(((?:19|20)\d{{2}}[a-z]?)\)\s*(?:\[([^\]]+)\]|\\cite[a-z]*\*?(?:\[[^\]]*\])*\{{([^}}]+)\}})",
        cleaned,
    ):
        yr = m.group(2).strip()
        keys_raw = m.group(3) or m.group(4) or ""
        for k in re.split(r"[,;\s]+", keys_raw):
            k = k.strip()
            if k:
                linked_years.append((k, yr))

    # Bracket citations
    for m in BRACKET_SPAN_RE.finditer(cleaned):
        inner = m.group(1).strip()
        if not inner or _is_non_citation_bracket(inner, valid_labels, has_numeric_keys):
            continue
        candidate = f"[{inner}]"
        if candidate in valid_labels:
            found.append(candidate)
            continue
        rm = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", inner)
        if rm:
            a, b = int(rm.group(1)), int(rm.group(2))
            if 1 <= a < b <= range_cap and (b - a) <= 30:
                for num in range(a, b + 1):
                    found.append(f"[{num}]")
            continue
        if ";" in inner and re.search(r"(?:19|20)\d{2}[a-z]?", inner):
            ay_hits = [_parse_ay_segment(seg.strip(), valid_labels) for seg in re.split(r"[;；]", inner) if seg.strip()]
            if ay_hits and all(h is not None for h in ay_hits):
                found.extend(h for h in ay_hits if h is not None)
                continue
        if "," in inner or ";" in inner:
            tokens = [t.strip() for t in re.split(r"[,;]", inner) if t.strip()]
            if tokens and all(_looks_like_ref_key(tok, valid_labels, has_numeric_keys) or re.fullmatch(r"\d+\s*[-–]\s*\d+", tok) for tok in tokens):
                for tok in tokens:
                    sub_rm = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", tok)
                    if sub_rm:
                        a, b = int(sub_rm.group(1)), int(sub_rm.group(2))
                        if 1 <= a < b <= range_cap and (b - a) <= 30:
                            for num in range(a, b + 1):
                                found.append(f"[{num}]")
                        continue
                    found.append(f"[{tok}]")
                continue
        if _looks_like_ref_key(inner, valid_labels, has_numeric_keys):
            found.append(candidate)

    # Parenthetical author-year (single, multi-cite, EN/ZH/mixed)
    for m in PAREN_MULTI_RE.finditer(cleaned):
        chunk = m.group(1).strip()
        if not re.search(r"(?:19|20)\d{2}[a-z]?", chunk):
            continue
        for seg in re.split(r"[;；]", chunk):
            seg = seg.strip()
            parsed_seg = _parse_ay_segment(seg, valid_labels)
            if parsed_seg:
                found.append(parsed_seg)

    # LaTeX \cite{...} / \cites{...}{...}
    for m in LATEX_CITE_RE.finditer(cleaned):
        for tok in m.group(1).split(","):
            t = tok.strip()
            if t:
                found.append(f"[{t}]")
    for m in LATEX_CITES_RE.finditer(cleaned):
        for sub in re.findall(r"\{([^}]+)\}", m.group(1)):
            for tok in sub.split(","):
                t = tok.strip()
                if t:
                    found.append(f"[{t}]")

    # Superscript citations
    if allow_superscript or "<sup>" in cleaned:
        for m in SUPERSCRIPT_RE.finditer(cleaned):
            prefix = (m.group(1) or m.group(3) or "").strip()
            if len(prefix) == 1 and prefix.isascii() and prefix.isalpha():
                continue
            if prefix.lower() in SUPERSCRIPT_UNIT_TOKENS:
                continue
            span = (m.group(2) or m.group(4) or "").strip()
            for tok in re.split(r"[,;\s]+", span):
                tok = tok.strip()
                if not tok:
                    continue
                rm = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", tok)
                if rm:
                    a, b = int(rm.group(1)), int(rm.group(2))
                    if 1 <= a < b <= range_cap and (b - a) <= 30:
                        for num in range(a, b + 1):
                            found.append(f"[{num}]")
                elif re.fullmatch(r"\d+", tok):
                    found.append(f"[{tok}]")

    return found, linked_years


def _is_ref_cited(cid: str, entry: dict[str, Any], used_set: set[str]) -> bool:
    if f"[{cid}]" in used_set:
        return True
    lbl = str(entry.get("citation_label") or "").strip()
    if lbl and lbl in used_set:
        return True
    for v in build_author_year_variants(entry):
        if v in used_set:
            return True
    return False


def _anchor_contradicts(anchor: str, discovered_anchors: list[str]) -> bool:
    """Return True ONLY when anchor names a numbered Table/Figure/Section/Appendix absent from discovered_anchors."""
    if not discovered_anchors:
        return False
    m = re.match(r"^(table|tab\.?|figure|fig\.?|section|sec\.?|appendix|app\.?|表|图|附录)\s*([A-Za-z]?\d+(?:\.\d+)*)$", anchor.strip(), re.I)
    if not m:
        return False
    norm_a = normalize_anchor_token(anchor)
    norm_disc = {normalize_anchor_token(x) for x in discovered_anchors}
    cat = norm_a.split()[0] if " " in norm_a else norm_a[0]
    same_cat = [d for d in norm_disc if d.startswith(cat)]
    if not same_cat:
        return False
    return norm_a not in norm_disc


def _resolve_field(res: dict[str, Any], canonical: str, default: Any = None) -> Any:
    if res.get(canonical) not in (None, "", [], {}):
        return res[canonical]
    for al in CONTRACT_ALIASES.get(canonical, []):
        if res.get(al) not in (None, "", [], {}):
            return res[al]
    return res.get(canonical, default)


def _check_prose_warnings(
    intro: str,
    rw: str,
    all_prose: str,
    groups: dict[str, Any],
    cmap: dict[str, Any],
    sorted_corpus_nums: list[float],
    valid_labels: set[str],
    valid_ref_ids: set[str],
    known_surnames: set[str],
    allow_superscript: bool,
) -> list[str]:
    warnings: list[str] = []
    intro_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|(?<=[。！？])\s*|\n+", intro) if s.strip() and not s.strip().startswith("#")]
    if intro_sents and any(CLICHE_OPEN_RE.search(s) for s in intro_sents[:2]):
        warnings.append("cliche_opening: Introduction opening uses generic filler phrasing; ground early sentences in concrete constraints.")

    soft_hits = SOFT_HYPE_RE.findall(_strip_quoted_titles(all_prose))
    if soft_hits:
        warnings.append(f"soft_hype_phrasing: Consider moderating promotional terms: {sorted(set(soft_hits))}")

    num_groups = len(groups) if isinstance(groups, dict) else 0
    if len(cmap) >= 4 and num_groups <= 1:
        warnings.append("weak_thematic_grouping: >=4 references grouped into <=1 family; organize Related Work into multiple comparative dimensions.")
    rw_lines = [ln.strip() for ln in rw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    single_paper_openers = sum(
        1
        for ln in rw_lines
        if re.match(r"^(?:In\s+(?:19|20)\d{2}|\[[^\]]+\]\s+(?:proposed|introduced|presented)|\([A-Z][^)]+\)\s+(?:proposed|introduced))", ln)
    )
    has_compare = bool(re.search(r"\b(?:whereas|in contrast|however|unlike|compared with|trade-?off)\b|相比|然而|与之不同|权衡", rw, re.I))
    if single_paper_openers >= 4 and not has_compare:
        warnings.append("chronological_concatenation_risk: Related Work reads like sequential single-paper summaries without comparative connectives.")

    for para in re.split(r"\n\s*\n", all_prose):
        if para.strip().startswith("#"):
            continue
        sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", para.strip()) if s.strip()]
        prev_cited = False
        for s in sents:
            cites_here, _ = _extract_citations(s, valid_labels, valid_ref_ids, known_surnames, allow_superscript)
            if cites_here:
                prev_cited = True
                continue
            is_self = bool(re.search(r"\b(?:we|our|this work|this paper)\b|本文|我们", s, re.I))
            is_anaphora = prev_cited and bool(re.match(r"^(?:Their|This|These|Such|It|该|其|上述)", s))
            looks_prior = bool(re.search(r"\b(?:prior work|previous studies|existing methods|literature)\b|现有方法|已有研究|前人", s, re.I))
            if looks_prior and not is_self and not is_anaphora:
                warnings.append(f"uncited_prior_work_claim: Prior-work sentence lacks explicit citation: '{s[:90]}...'")
            prev_cited = False

    if sorted_corpus_nums:
        clean_prose = _strip_code_and_math(all_prose)
        ungrounded_nums: list[str] = []
        for m in re.finditer(r"(?<![A-Za-z0-9_.])(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)(%?)(?!\d)", clean_prose):
            raw_num = m.group(1) + m.group(2)
            ctx_before = clean_prose[max(0, m.start() - 18) : m.start()].lower()
            ctx_after = clean_prose[m.end() : min(len(clean_prose), m.end() + 8)].lower()
            if re.search(r"(?:section|sec\.?|table|tab\.?|figure|fig\.?|algorithm|alg\.?|appendix|eq\.?|第|表|图|附录|gap_|c)\s*$", ctx_before):
                continue
            if ctx_after.startswith(("d ", "d)", "-d", "阶", "类", "步", "种", "个", "篇", "组", "维")):
                continue
            try:
                val = float(m.group(1).replace(",", ""))
            except ValueError:
                continue
            if not m.group(2) and val.is_integer() and ((1 <= val <= 10) or (1900 <= val <= 2028)):
                continue
            if not is_number_grounded(val, m.group(2) == "%", sorted_corpus_nums):
                ungrounded_nums.append(raw_num)
        if ungrounded_nums:
            warnings.append(f"ungrounded_prose_numbers: Numbers not found in /input/ corpus: {sorted(set(ungrounded_nums))[:8]}")

    return warnings


def verify_intro_related(
    case_path: Path,
    matrix_path: Path,
    result_path: Path,
    strict: bool = False,
    write_verification: bool = False,
) -> dict[str, Any]:
    """Run 3-tier verification over Intro & Related Work result.json."""
    errors: list[str] = []
    warnings: list[str] = []
    check_errs: dict[str, list[str]] = {
        "contract_completeness": [],
        "citation_grounding": [],
        "metadata_provenance": [],
        "gap_derivation": [],
        "contribution_alignment": [],
        "overclaim_discipline": [],
        "prose_structure_and_coverage": [],
        "missing_info_and_status": [],
    }

    def _add_err(chk: str, msg: str) -> None:
        errors.append(msg)
        check_errs[chk].append(msg)

    def _add_strict_or_warn(chk: str, msg: str) -> None:
        if strict:
            _add_err(chk, f"Strict mode: {msg}")
        else:
            warnings.append(msg)

    if not result_path.is_file():
        return {
            "ok": False,
            "status": "failed",
            "parse_status": "failed",
            "case_status": "failed",
            "citations_used": 0,
            "valid_references": 0,
            "method_families": 0,
            "hallucinated_citations": [],
            "ungrounded_gaps": [],
            "overclaims": [],
            "unaligned_contributions": [],
            "checks": {k: "fail" for k in check_errs},
            "suggestions": {},
            "error_count": 1,
            "warning_count": 0,
            "errors": [f"Missing result.json: {result_path}"],
            "warnings": [],
        }

    res = json.loads(result_path.read_text(encoding="utf-8"))
    case_data: dict[str, Any] = {}
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8-sig"))
        if case_data.get("case_id") and res.get("case_id") != case_data["case_id"]:
            _add_err("contract_completeness", "case_id mismatch.")

    contract = case_data.get("output_contract")
    skip_precheck = {"uncertainty", "missing_information", "change_records", "sources", "verification", "parse_status", "case_status", "document_structure"}
    if isinstance(contract, dict):
        miss = [k for k in contract if k not in res and k not in {"verification", "parse_status", "case_status", "document_structure", "missing_information"}]
        if miss:
            _add_err("contract_completeness", f"Missing output_contract keys: {miss}")
        for ck in contract:
            if ck in skip_precheck:
                continue
            val = res.get(ck)
            if isinstance(val, str):
                sval = val.strip()
                if not sval:
                    _add_strict_or_warn("contract_completeness", f"Declared output_contract field '{ck}' is empty.")
                elif sval.lower() in PLACEHOLDER_VALUES:
                    _add_strict_or_warn("contract_completeness", f"Declared output_contract field '{ck}' contains placeholder '{sval}'.")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            _add_err("contract_completeness", f"Missing audit key: {k}")

    declared_prose = [k for k in PROSE_KEY_CANDIDATES if isinstance(contract, dict) and k in contract]
    intro = str(_resolve_field(res, "introduction_text", "") or "")
    rw = str(_resolve_field(res, "related_work_text", "") or "")
    if declared_prose:
        for pk in declared_prose:
            if not str(res.get(pk) or "").strip():
                _add_err("contract_completeness", f"Required prose key '{pk}' must be non-empty.")
        all_prose = "\n".join(str(res.get(pk) or "") for pk in declared_prose if str(res.get(pk) or "").strip())
        # Keep intro/rw views consistent with declared single/combined prose keys
        if "introduction_text" not in declared_prose and not any(k in declared_prose for k in ("introduction", "intro_text", "intro")):
            intro = all_prose
        if "related_work_text" not in declared_prose and not any(k in declared_prose for k in ("related_work", "literature_review", "related_works")):
            rw = all_prose
    else:
        if not intro.strip() or not rw.strip():
            _add_err("contract_completeness", "Both introduction_text and related_work_text must be non-empty.")
        all_prose = "\n".join(
            p for p in [intro, rw] + [str(res.get(k) or "") for k in ("draft_text", "manuscript_text", "revised_manuscript")] if p.strip()
        )

    matrix_has_file = matrix_path.is_file()
    matrix_data: dict[str, Any] = json.loads(matrix_path.read_text(encoding="utf-8")) if matrix_has_file else {}

    # Ground-truth citation_map provenance check (authoritative even when matrix_cmap is empty!)
    matrix_cmap = matrix_data.get("citation_map") if isinstance(matrix_data.get("citation_map"), dict) else {}
    res_cmap = _resolve_field(res, "citation_map", {})
    if not isinstance(res_cmap, dict):
        res_cmap = {}
    if matrix_has_file and res_cmap:
        injected = sorted(k for k in res_cmap if k not in matrix_cmap)
        if injected:
            _add_err("metadata_provenance", f"Fabricated ref_id(s) in result.json citation_map not grounded in /input/ synthesis_matrix: {injected}")
    cmap = matrix_cmap if matrix_has_file else res_cmap

    smat = _resolve_field(res, "synthesis_matrix", None)
    if not smat and matrix_data:
        smat = matrix_data.get("groups", {})
    method_families = len(smat) if isinstance(smat, dict) else 0
    if len(cmap) > 0 and method_families == 0:
        warnings.append("synthesis_matrix is empty despite supplied references.")

    # Untouched ingest scaffold check (anti-early-stop loophole)
    scaffold_sha = str(matrix_data.get("scaffold_prose_sha256") or "")
    cur_sha = hashlib.sha256((intro.strip() + "\n" + rw.strip()).encode("utf-8")).hexdigest()
    low_prose = all_prose.lower()
    if (scaffold_sha and cur_sha == scaffold_sha) or any(m in low_prose for m in SCAFFOLD_MARKERS):
        _add_strict_or_warn("prose_structure_and_coverage", "Untouched ingest scaffold markers/prose detected; complete prose authoring before strict verification.")

    valid_labels: set[str] = set()
    known_surnames: set[str] = set()
    for k, v in cmap.items():
        valid_labels.add(f"[{k}]")
        if isinstance(v, dict):
            if v.get("citation_label"):
                valid_labels.add(str(v["citation_label"]).strip())
            valid_labels |= build_author_year_variants(v)
            if v.get("authors"):
                sur = extract_first_surname(str(v["authors"]))
                if sur:
                    known_surnames.add(sur if re.search(r"[\u4e00-\u9fff]", sur) else sur.lower())
    valid_ref_ids = set(cmap.keys()) | valid_labels
    allow_super = (
        matrix_data.get("detected_citation_style") == "superscript"
        or any(str(v.get("citation_label", "")).startswith(("^", "<sup>")) for v in cmap.values() if isinstance(v, dict))
    )

    used_cites, linked_years = _extract_citations(all_prose, valid_labels, valid_ref_ids, known_surnames, allow_superscript=allow_super)
    used_set = set(used_cites)
    hallucinated = [c for c in sorted(used_set) if (not valid_labels) or (c not in valid_labels)]
    suggestions: dict[str, list[str]] = {}
    if hallucinated:
        cand_list = sorted(str(v.get("citation_label") or f"[{k}]") for k, v in cmap.items() if isinstance(v, dict))
        for hc in hallucinated:
            suggestions[hc] = suggest_closest(hc, cand_list)
        _add_err("citation_grounding", f"Unverified/hallucinated citations in text: {hallucinated}")

    if len(cmap) > 0 and len(used_set - set(hallucinated)) == 0:
        _add_err("citation_grounding", "Zero valid references cited in prose despite available references.")

    year_mismatches: list[dict[str, str]] = []
    for k, prose_yr in linked_years:
        if k in cmap and isinstance(cmap[k], dict):
            meta_yr = str(cmap[k].get("year") or "").strip()
            if meta_yr and re.match(r"^(19|20)\d{2}", meta_yr) and not prose_yr.startswith(meta_yr[:4]):
                year_mismatches.append({"ref_id": k, "prose_year": prose_yr, "metadata_year": meta_yr})
    if year_mismatches:
        _add_strict_or_warn("metadata_provenance", f"Prose citation year mismatches metadata: {year_mismatches}")

    gaps_list = _resolve_field(res, "research_gaps", [])
    if not isinstance(gaps_list, list):
        gaps_list = []
    if not gaps_list:
        warnings.append("research_gaps list is empty.")
    ungrounded_gaps: list[dict[str, Any]] = []
    orphan_gap_refs: list[str] = []
    for idx, g in enumerate(gaps_list, start=1):
        if not isinstance(g, dict):
            ungrounded_gaps.append({"gap_id": f"GAP_{idx:02d}", "derived_from_ref": g})
            continue
        gid = str(g.get("gap_id") or f"GAP_{idx:02d}")
        ref_items: list[Any] = []
        if isinstance(g.get("derived_from_refs"), list) and g["derived_from_refs"]:
            ref_items = g["derived_from_refs"]
        elif g.get("derived_from_ref") is not None:
            ref_val = g["derived_from_ref"]
            ref_items = ref_val if isinstance(ref_val, list) else [ref_val]
        ref_strs = [str(x).strip() for x in ref_items if str(x).strip()]
        if not ref_strs or any((r not in valid_ref_ids and f"[{r}]" not in valid_ref_ids) for r in ref_strs):
            ungrounded_gaps.append({"gap_id": gid, "derived_from_ref": g.get("derived_from_ref")})
        else:
            for r in ref_strs:
                if r in cmap and not _is_ref_cited(r, cmap[r], used_set):
                    orphan_gap_refs.append(r)
    if ungrounded_gaps:
        _add_err("gap_derivation", f"Research gaps with missing or unverified derived_from_ref: {ungrounded_gaps}")
    if orphan_gap_refs:
        _add_strict_or_warn("gap_derivation", f"Research gap source reference(s) never cited in prose: {sorted(set(orphan_gap_refs))}")

    overclaims = HARD_OVERCLAIM_RE.findall(_strip_quoted_titles(all_prose))
    if overclaims:
        _add_strict_or_warn("overclaim_discipline", f"Unsupported superlative/overclaim phrasing detected: {overclaims}")

    contribs_list = _resolve_field(res, "contributions", [])
    if not isinstance(contribs_list, list):
        contribs_list = []
    if not contribs_list:
        warnings.append("contributions list is empty.")
    discovered_anchors = matrix_data.get("discovered_anchors") if isinstance(matrix_data.get("discovered_anchors"), list) else []
    unaligned_contribs: list[str] = []
    contradictory_anchors: list[dict[str, str]] = []
    for idx, c in enumerate(contribs_list, start=1):
        if not isinstance(c, dict):
            unaligned_contribs.append(f"C{idx}")
            continue
        cid_c = str(c.get("contrib_id") or f"C{idx}")
        raw_anchor = str(c.get("evidence_anchor") or "").strip()
        if raw_anchor.lower() in UNALIGNED_ANCHORS:
            unaligned_contribs.append(cid_c)
        elif _anchor_contradicts(raw_anchor, discovered_anchors):
            unaligned_contribs.append(cid_c)
            contradictory_anchors.append({"contrib_id": cid_c, "evidence_anchor": raw_anchor})
            suggestions[raw_anchor] = suggest_closest(raw_anchor, discovered_anchors)
        elif raw_anchor == "supplied_our_work" and discovered_anchors:
            warnings.append(f"Contribution '{cid_c}' still uses generic 'supplied_our_work' despite discovered manuscript anchors {discovered_anchors[:5]}.")
    if unaligned_contribs:
        detail = f"Contributions missing concrete or valid evidence_anchor: {unaligned_contribs}"
        if contradictory_anchors:
            detail += f" (contradicts discovered anchors {discovered_anchors[:5]}: {contradictory_anchors})"
        _add_strict_or_warn("contribution_alignment", detail)

    status = str(res.get("status") or "").strip().lower()
    parse_status = str(res.get("parse_status") or matrix_data.get("parse_status") or ("failed" if status == "failed" else "ok")).strip().lower()
    if status == "in_progress":
        _add_strict_or_warn("missing_info_and_status", "status='in_progress' (early-stop skeleton); run Step 2-3 refinement & export --status completed|partial.")
    if parse_status == "partial" and not (res.get("uncertainty") or res.get("missing_information")):
        _add_strict_or_warn("missing_info_and_status", "parse_status='partial' requires non-empty uncertainty documentation.")

    cited_ids = [cid for cid, ent in cmap.items() if isinstance(ent, dict) and _is_ref_cited(cid, ent, used_set)]
    uncited_ids = [cid for cid in cmap if cid not in cited_ids]
    cov_ratio = round(len(cited_ids) / len(cmap), 4) if cmap else 1.0
    if uncited_ids:
        warnings.append(f"uncited_references ({len(uncited_ids)}/{len(cmap)}): {uncited_ids[:10]}")

    sorted_corpus_nums = sorted(float(x) for x in (matrix_data.get("corpus_numbers") or []) if isinstance(x, (int, float)))
    warnings.extend(
        _check_prose_warnings(
            intro,
            rw,
            all_prose,
            smat if isinstance(smat, dict) else {},
            cmap,
            sorted_corpus_nums,
            valid_labels,
            valid_ref_ids,
            known_surnames,
            allow_super,
        )
    )
    meta_audit = audit_reference_metadata(list(cmap.values()))
    if meta_audit["issue_count"] > 0:
        warnings.append(f"metadata_completeness_hints: {meta_audit['issues'][:6]}")
    if matrix_cmap and res.get("bib_snapshot_sha256") and res["bib_snapshot_sha256"] != compute_bib_snapshot_sha256(matrix_cmap):
        warnings.append("bib_snapshot_sha256 differs from /app/work/synthesis_matrix.json snapshot.")

    if status == "failed" or parse_status == "failed":
        case_status = "failed"
    elif errors or status in ("in_progress", "partial"):
        case_status = "incomplete"
    else:
        case_status = "complete"

    checks = {
        "contract_completeness": "fail" if check_errs["contract_completeness"] else "pass",
        "citation_grounding": "fail" if check_errs["citation_grounding"] else "pass",
        "metadata_provenance": "fail" if check_errs["metadata_provenance"] else "pass",
        "gap_derivation": "fail" if check_errs["gap_derivation"] else "pass",
        "contribution_alignment": "fail" if check_errs["contribution_alignment"] else "pass",
        "overclaim_discipline": "fail" if check_errs["overclaim_discipline"] else "pass",
        "prose_structure_and_coverage": "fail" if check_errs["prose_structure_and_coverage"] else "pass",
        "missing_info_and_status": "fail" if check_errs["missing_info_and_status"] else "pass",
    }

    report: dict[str, Any] = {
        "ok": len(errors) == 0,
        "status": status,
        "parse_status": parse_status,
        "case_status": case_status,
        "citations_used": len(used_set - set(hallucinated)),
        "valid_references": len(cmap),
        "method_families": method_families,
        "citation_coverage": {
            "cited_count": len(cited_ids),
            "total_references": len(cmap),
            "coverage_ratio": cov_ratio,
            "uncited_refs": uncited_ids,
        },
        "hallucinated_citations": hallucinated,
        "ungrounded_gaps": ungrounded_gaps,
        "overclaims": overclaims,
        "unaligned_contributions": unaligned_contribs,
        "checks": checks,
        "suggestions": suggestions,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }

    contract_dict = contract if isinstance(contract, dict) else {}
    should_stamp = write_verification or ("verification" in contract_dict)
    if should_stamp:
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if "parse_status" in contract_dict:
            res["parse_status"] = parse_status
        if "case_status" in contract_dict:
            res["case_status"] = case_status
        if "document_structure" in contract_dict and not res.get("document_structure") and matrix_data.get("document_structure"):
            res["document_structure"] = matrix_data["document_structure"]
        if "missing_information" in contract_dict and not isinstance(res.get("missing_information"), list):
            res["missing_information"] = list(res.get("uncertainty") or []) if isinstance(res.get("uncertainty"), list) else []
        res["verification"] = {
            "verified_at_utc": now_utc,
            "ok": report["ok"],
            "strict": strict,
            "status": status,
            "citations_used": report["citations_used"],
            "valid_references": report["valid_references"],
            "citation_coverage_ratio": cov_ratio,
            "checks": checks,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors,
            "warnings": warnings,
        }
        cr = res.get("change_records")
        if not isinstance(cr, list):
            cr = []
        cr = [x for x in cr if not (isinstance(x, dict) and x.get("step") == "verify")]
        cr.append(
            {
                "step": "verify",
                "timestamp_utc": now_utc,
                "summary": f"Verification ok={report['ok']}, status={status!r}, cited={len(cited_ids)}/{len(cmap)}.",
            }
        )
        res["change_records"] = cr
        result_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Intro & Related Work draft.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--matrix", type=Path, default=Path("/app/work/synthesis_matrix.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Fail on overclaims, unaligned contributions, early-stop status, or year mismatches.")
    parser.add_argument("--write-verification", action="store_true", help="Opt-in: stamp verification block into result.json.")
    args = parser.parse_args()

    rep = verify_intro_related(
        args.case_json,
        args.matrix,
        args.result,
        strict=args.strict,
        write_verification=args.write_verification,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
