#!/usr/bin/env python3
"""Split manuscript into indexed sentences, detect terminology/style issues, and record invariants."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _polish_common import (  # noqa: E402
    HEADING_ALLCAPS_STOPWORDS,
    REGISTER_PROFILES,
    US_UK_PAIRS,
    analyze_condition,
    analyze_negation,
    assemble_polished_text,
    extract_citations,
    extract_defined_acronyms,
    extract_formulas,
    extract_number_units,
    extract_numbers,
    extract_pvalues,
    extract_refs,
    find_used_before_defined_acronyms,
    has_causation,
    has_correlation,
    has_strong_claim,
    has_universal_quantifier,
    has_weak_hedge,
    has_weak_quantifier,
    read_text_robust,
    term_present,
)

# ---------------------------------------------------------------------------
# Structural & Sentence Splitting Patterns
# ---------------------------------------------------------------------------

MD_HEADING_RE = re.compile(r"^#{1,6}\s+\S")
LATEX_SEC_RE = re.compile(r"^\\(?:part|chapter|section|subsection|subsubsection|paragraph)\*?\{(.+)\}\s*$")
ZH_HEADING_RE = re.compile(
    r"^(?:[一二三四五六七八九十]+[、.．]\s*\S{1,40}|(?:第[一二三四五六七八九十0-9]+[章节]\s*\S{0,40})|(?:摘要|引言|绪论|相关工作|研究方法|方法|实验|实验结果|结果与讨论|讨论|结论|参考文献|致谢))\s*$"
)
LIST_ITEM_RE = re.compile(r"^\s*(?:\d{1,3}[.)]|[-*+•])\s+\S")
TABLE_LINE_RE = re.compile(r"^\s*\|.*\|\s*$")
LATEX_ENV_START_RE = re.compile(r"^\s*\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|table\*?|tabular\*?|figure\*?|verbatim|lstlisting)\}")
LATEX_ENV_END_TEMPLATE = r"^\s*\\end\{{{env}\}}"

ABBREV_END_RE = re.compile(
    r"(?:\b(?:Figs?|Eqs?|Secs?|Tab|Refs?|et\s+al|e\.g|i\.e|vs|cf|ca|approx|pp?|Dr|Prof|No|Vol|Ch|App)|(?<![A-Za-z])[A-Z])\.$",
    re.I,
)
LIST_NUM_ONLY_END_RE = re.compile(r"^\s*\d{1,3}\.$")
BARE_CITE_FRAGMENT_RE = re.compile(r"^\[\d+(?:\s*[-–—,]\s*\d+)*\]\.?$")

# Inline math protection during sentence splitting
INLINE_MATH_MASK_RE = re.compile(r"(?<!\\)\$\$?.+?(?<!\\)\$\$?|\\\(.+?\\\)|\\\[.+?\\\]", re.S)

# Sentence-level style diagnostics
CHINGLISH_WORDY_RE = re.compile(
    r"\b(?:with\s+the\s+rapid\s+development\s+of|in\s+recent\s+years|in\s+our\s+paper|"
    r"make\s+an\s+analysis\s+of|give\s+an\s+improvement\s+to|play\s+an\s+important\s+role\s+in|"
    r"it\s+is\s+well\s+known\s+that|needless\s+to\s+say|as\s+everyone\s+knows|"
    r"more\s+and\s+more|a\s+lot\s+of|lots\s+of)\b|"
    r"随着.{1,12}快速发展|众所周知|不言而喻|毫无疑问",
    re.I,
)
INFORMAL_PROMO_RE = re.compile(
    r"\b(?:revolutionary|groundbreaking|unprecedented|first\s+ever|best\s+ever|"
    r"huge|awesome|amazing|super|very\s+good|really\s+bad|kind\s+of|sort\s+of|pretty\s+much)\b|"
    r"全球首次|史无前例|极其惊人|非常不错|超级",
    re.I,
)
CONNECTOR_SPAM_RE = re.compile(r"^(?:Moreover|Furthermore|In addition|Additionally|Besides|What is more),?\s+", re.I)
SPACING_PUNCT_RE = re.compile(r"\d\s+%|\[\d+\s*,\s*\d+\]|\s+[.,;:!?](?!\d)|,{2,}|\.{4,}")

STOPWORD_TERM_START = {
    "The", "This", "That", "These", "Those", "Our", "Their", "Its", "His", "Her",
    "In", "On", "At", "For", "By", "With", "From", "To", "As", "An", "A",
    "However", "Moreover", "Furthermore", "Therefore", "Thus", "Hence",
    "Table", "Figure", "Fig", "Section", "Equation", "Appendix",
}
MULTIWORD_TERM_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9-]{2,}(?:\s+[A-Za-z0-9-]{2,}){1,2})\b")
HYPHEN_WORD_RE = re.compile(r"\b([A-Za-z]{2,}(?:-[A-Za-z]{2,})+)\b")


# ---------------------------------------------------------------------------
# Input Discovery, Register & Language Detection
# ---------------------------------------------------------------------------

def _load_manuscript(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> tuple[str, list[str], list[dict[str, str]]]:
    anomalies: list[dict[str, str]] = []
    if explicit and explicit.is_file():
        txt, anom = read_text_robust(explicit)
        return txt, [str(explicit)], anom

    for k in ("text", "manuscript", "draft", "content", "abstract"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            return v.replace("\r\n", "\n").replace("\r", "\n"), [f"case.json:{k}"], anomalies

    for k in ("manuscript_path", "input_path", "text_path", "file_path", "source_path", "draft_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            p = Path(v.strip())
            if not p.is_absolute():
                p = base_dir / p
            if p.is_file():
                txt, anom = read_text_robust(p)
                return txt, [str(p)], anom

    files_val = case_data.get("files")
    if isinstance(files_val, list) and files_val:
        chunks: list[str] = []
        srcs: list[str] = []
        for item in files_val:
            p = Path(str(item).strip())
            if not p.is_absolute():
                p = base_dir / p
            if p.is_file():
                txt, anom = read_text_robust(p)
                anomalies.extend(anom)
                if txt.strip():
                    chunks.append(txt.strip())
                    srcs.append(str(p))
        if chunks:
            return "\n\n".join(chunks), srcs, anomalies

    if base_dir.is_dir():
        for ext in ("*.md", "*.txt", "*.tex", "*.docx"):
            for p in sorted(base_dir.glob(ext)):
                if p.name.lower() in {"task.md", "case.json", "result.json"}:
                    continue
                txt, anom = read_text_robust(p)
                return txt, [str(p)], anom

    return "", [], anomalies


def _detect_target_register(case_data: dict[str, Any], base_dir: Path) -> tuple[str, bool]:
    """Detect target academic register from case.json or task.md; return (register, was_specified)."""
    raw_candidates: list[str] = []
    for k in ("target_register", "register", "style", "genre", "venue_type", "document_type"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            raw_candidates.append(v.strip())

    task_md = base_dir / "task.md"
    if not raw_candidates and task_md.is_file():
        task_txt, _ = read_text_robust(task_md)
        raw_candidates.append(task_txt)

    for cand in raw_candidates:
        low = cand.lower()
        if any(tok in low for tok in ("rebuttal", "response to reviewer", "reviewer response", "审稿回复", "修回说明")):
            return "rebuttal", True
        if any(tok in low for tok in ("grant", "proposal", "基金", "项目申请")):
            return "grant_proposal", True
        if any(tok in low for tok in ("thesis", "dissertation", "学位论文", "硕士论文", "博士论文")):
            return "thesis", True
        if any(tok in low for tok in ("abstract", "英文摘要", "中文摘要", "摘要润色")):
            return "abstract", True
        if any(tok in low for tok in ("journal", "manuscript", "paper", "article", "期刊", "论文")):
            return "journal_article", True

    return "journal_article", False


def _detect_language_profile(text: str) -> str:
    zh_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    ja_count = len(re.findall(r"[\u3040-\u309f\u30a0-\u30ff]", text))
    en_words = len(re.findall(r"\b[A-Za-z]{2,}\b", text))
    if ja_count > 0 and (zh_count > 0 or en_words > 0):
        return "mixed_cjk_ja"
    if zh_count >= 5 and en_words >= 5:
        return "mixed_zh_en"
    if zh_count > 0 and en_words < 5:
        return "zh"
    return "en"


# ---------------------------------------------------------------------------
# Structure-Preserving Block & Sentence Segmentation
# ---------------------------------------------------------------------------

def _is_standalone_heading(line: str) -> tuple[bool, str]:
    s = line.strip()
    if not s:
        return False, ""
    if MD_HEADING_RE.match(s):
        return True, s.lstrip("# ").strip()
    lm = LATEX_SEC_RE.match(s)
    if lm:
        return True, lm.group(1).strip()
    clean_upper = re.sub(r"[^A-Z\s]", "", s).strip()
    if s.isupper() and len(s) <= 50 and any(tok in HEADING_ALLCAPS_STOPWORDS for tok in clean_upper.split()):
        return True, s
    if ZH_HEADING_RE.match(s):
        return True, s
    return False, ""


def _split_structural_blocks(text: str) -> list[dict[str, Any]]:
    """Split text into paragraphs, headings, tables, display math, and list blocks."""
    lines = text.splitlines()
    blocks: list[dict[str, Any]] = []
    para_lines: list[str] = []
    current_sec = "Main"
    i = 0
    n = len(lines)

    def flush_prose() -> None:
        nonlocal para_lines
        if para_lines:
            joined = " ".join(ln.strip() for ln in para_lines if ln.strip())
            if joined:
                blocks.append({"kind": "prose", "section": current_sec, "text": joined})
            para_lines = []

    while i < n:
        raw_line = lines[i]
        stripped = raw_line.strip()

        if not stripped:
            flush_prose()
            i += 1
            continue

        # Display math $$...$$ or \[...\]
        if stripped.startswith("$$") or stripped.startswith("\\["):
            flush_prose()
            end_tok = "$$" if stripped.startswith("$$") else "\\]"
            buf = [stripped]
            if not (len(stripped) > len(end_tok) and stripped.endswith(end_tok)):
                i += 1
                while i < n:
                    buf.append(lines[i].strip())
                    if lines[i].strip().endswith(end_tok):
                        break
                    i += 1
            blocks.append({"kind": "protected", "section": current_sec, "text": "\n".join(buf)})
            i += 1
            continue

        # LaTeX environment block
        env_m = LATEX_ENV_START_RE.match(stripped)
        if env_m:
            flush_prose()
            env_name = re.escape(env_m.group(1))
            end_re = re.compile(LATEX_ENV_END_TEMPLATE.format(env=env_name))
            buf = [raw_line.rstrip()]
            if not end_re.search(stripped):
                i += 1
                while i < n:
                    buf.append(lines[i].rstrip())
                    if end_re.search(lines[i]):
                        break
                    i += 1
            blocks.append({"kind": "protected", "section": current_sec, "text": "\n".join(buf)})
            i += 1
            continue

        # Markdown table block
        if TABLE_LINE_RE.match(stripped):
            flush_prose()
            buf = [stripped]
            while i + 1 < n and TABLE_LINE_RE.match(lines[i + 1].strip()):
                i += 1
                buf.append(lines[i].strip())
            blocks.append({"kind": "protected", "section": current_sec, "text": "\n".join(buf)})
            i += 1
            continue

        # Headings
        is_hd, sec_title = _is_standalone_heading(stripped)
        if is_hd:
            flush_prose()
            current_sec = sec_title
            blocks.append({"kind": "heading", "section": current_sec, "text": stripped})
            i += 1
            continue

        # Bullet / numbered list items as individual blocks
        if LIST_ITEM_RE.match(raw_line):
            flush_prose()
            blocks.append({"kind": "prose", "section": current_sec, "text": stripped})
            i += 1
            continue

        para_lines.append(raw_line)
        i += 1

    flush_prose()
    return blocks


SENT_BOUNDARY_RE = re.compile(
    r"([.!?][\"'”’」』）)\]]*)\s+(?=[\"“‘「『（(\[]?[A-Z0-9\u4e00-\u9fff\\])"
    r"|([。！？][”’」』）)]*)\s*"
)


def _split_prose_sentences(para: str) -> list[str]:
    """Split a prose paragraph into sentences, respecting math, abbreviations, and quotes."""
    placeholders: dict[str, str] = {}

    def _mask_math(m: re.Match[str]) -> str:
        tok = f"__MATH_{len(placeholders)}__"
        placeholders[tok] = m.group(0)
        return tok

    masked = INLINE_MATH_MASK_RE.sub(_mask_math, para)
    masked = re.sub(r"\s+", " ", masked).strip()

    raw_parts: list[str] = []
    pos = 0
    for m in SENT_BOUNDARY_RE.finditer(masked):
        end_tok = m.end(1) if m.group(1) is not None else m.end(2)
        chunk = masked[pos:end_tok].strip()
        if chunk:
            raw_parts.append(chunk)
        pos = m.end()
    if pos < len(masked):
        tail = masked[pos:].strip()
        if tail:
            raw_parts.append(tail)

    merged: list[str] = []
    for part in raw_parts:
        part = part.strip()
        if not part:
            continue
        if merged and (ABBREV_END_RE.search(merged[-1]) or LIST_NUM_ONLY_END_RE.match(merged[-1])):
            merged[-1] = merged[-1] + " " + part
        elif merged and BARE_CITE_FRAGMENT_RE.match(part):
            merged[-1] = merged[-1] + " " + part
        else:
            merged.append(part)

    restored: list[str] = []
    for sent in merged:
        for tok, orig_math in placeholders.items():
            sent = sent.replace(tok, orig_math)
        restored.append(sent)
    return restored


def _sentence_diagnostics(sent: str, is_heading: bool, is_protected: bool) -> list[str]:
    if is_heading or is_protected:
        return []
    diags: list[str] = []
    if CHINGLISH_WORDY_RE.search(sent):
        diags.append("chinglish_or_wordy")
    if INFORMAL_PROMO_RE.search(sent):
        diags.append("informal_or_promotional")
    if CONNECTOR_SPAM_RE.match(sent):
        diags.append("connector_spam")
    if SPACING_PUNCT_RE.search(sent):
        diags.append("punctuation_or_spacing")
    word_count = len(re.findall(r"[A-Za-z0-9]+", sent))
    zh_len = len(re.findall(r"[\u4e00-\u9fff]", sent))
    if word_count > 45 or zh_len > 90:
        diags.append("long_sentence")
    return diags


def _split_sentences(text: str) -> list[dict[str, Any]]:
    blocks = _split_structural_blocks(text)
    sentences: list[dict[str, Any]] = []

    for para_idx, blk in enumerate(blocks, start=1):
        kind = blk["kind"]
        section = blk["section"]
        btext = blk["text"]
        if kind in ("heading", "protected"):
            items = [btext]
        else:
            items = _split_prose_sentences(btext)

        for s in items:
            if not s.strip():
                continue
            has_neg, neg_cnt = analyze_negation(s)
            has_strong_cond, has_any_cond = analyze_condition(s)
            is_hd = kind == "heading"
            is_prot = kind == "protected"
            sentences.append(
                {
                    "sent_id": f"S{len(sentences) + 1:03d}",
                    "paragraph": para_idx,
                    "section": section,
                    "is_heading": is_hd,
                    "is_protected_block": is_prot,
                    "original": s,
                    "invariants": {
                        "numbers": sorted(set(extract_numbers(s))),
                        "units": [f"{n} {u}" for n, u in extract_number_units(s)],
                        "citations": extract_citations(s),
                        "refs": extract_refs(s),
                        "formulas": extract_formulas(s),
                        "pvalues": extract_pvalues(s),
                        "has_negation": has_neg,
                        "negation_count": neg_cnt,
                        "has_weak_hedge": has_weak_hedge(s),
                        "has_strong_claim": has_strong_claim(s),
                        "has_correlation": has_correlation(s),
                        "has_causation": has_causation(s),
                        "has_weak_quantifier": has_weak_quantifier(s),
                        "has_universal_quantifier": has_universal_quantifier(s),
                        "has_strong_condition": has_strong_cond,
                        "has_any_condition": has_any_cond,
                    },
                    "diagnostics": _sentence_diagnostics(s, is_hd, is_prot),
                }
            )
    return sentences


# ---------------------------------------------------------------------------
# Terminology, Hyphenation, US/UK Spelling & Case Consistency Scanner
# ---------------------------------------------------------------------------

def _scan_terminology(full_text: str, sentences: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    glossary: list[dict[str, Any]] = []
    extra_uncertainties: list[dict[str, str]] = []

    # 1. Acronym definitions and conflicts
    acr_exps: dict[str, list[str]] = defaultdict(list)
    for acr, full, _ in extract_defined_acronyms(full_text):
        norm_full = re.sub(r"\s+", " ", full.strip())
        if norm_full not in acr_exps[acr]:
            acr_exps[acr].append(norm_full)

    for acr, exps in sorted(acr_exps.items()):
        if len(exps) > 1 and len({e.lower() for e in exps}) > 1:
            glossary.append({
                "canonical": f"{exps[0]} ({acr})",
                "acronym": acr,
                "variants": exps,
                "issue": "acronym_definition_conflict",
            })
            extra_uncertainties.append({
                "issue": "acronym_definition_conflict",
                "detail": f"Acronym {acr} has conflicting expansions: {exps}",
            })
        else:
            glossary.append({
                "canonical": f"{exps[0]} ({acr})",
                "acronym": acr,
                "variants": [exps[0], acr],
                "issue": "acronym_defined",
            })

    for late_acr in find_used_before_defined_acronyms(full_text):
        extra_uncertainties.append({
            "issue": "acronym_used_before_defined",
            "detail": f"Acronym '{late_acr}' is used before its first Full Name ({late_acr}) definition.",
        })

    # 2. Hyphenation / spacing / concatenation variants (e.g., fine-tuning vs fine tuning vs finetuning)
    hyphen_seeds: dict[str, set[str]] = defaultdict(set)
    for m in HYPHEN_WORD_RE.finditer(full_text):
        raw = m.group(1)
        parts = [p.lower() for p in raw.split("-")]
        if len(parts) >= 2 and all(len(p) >= 2 for p in parts):
            key = "".join(parts)
            if len(key) >= 6:
                hyphen_seeds[key].add(raw.lower())

    for key, seed_forms in sorted(hyphen_seeds.items()):
        # Also search spaced and concatenated forms in full_text
        sample = sorted(seed_forms)[0]
        parts = sample.split("-")
        spaced_pat = r"\b" + r"\s+".join(re.escape(p) for p in parts) + r"\b"
        concat_pat = r"\b" + re.escape(key) + r"\b"
        hyphen_pat = r"\b" + r"-".join(re.escape(p) for p in parts) + r"\b"
        found_forms: set[str] = set()
        for pat in (hyphen_pat, spaced_pat, concat_pat):
            for hit in re.findall(pat, full_text, flags=re.I):
                found_forms.add(re.sub(r"\s+", " ", hit.lower()))
        if len(found_forms) > 1:
            sorted_forms = sorted(found_forms)
            glossary.append({
                "canonical": sorted_forms[0],
                "variants": sorted_forms,
                "issue": "hyphenation_or_spacing_variant",
            })

    # 3. US vs UK spelling consistency
    us_hits: list[str] = []
    uk_hits: list[str] = []
    for us_w, uk_w in US_UK_PAIRS:
        if re.search(rf"\b{re.escape(us_w)}\b", full_text, re.I):
            us_hits.append(us_w)
        if re.search(rf"\b{re.escape(uk_w)}\b", full_text, re.I):
            uk_hits.append(uk_w)
    if us_hits and uk_hits:
        glossary.append({
            "canonical": us_hits[0],
            "variants": sorted(set(us_hits + uk_hits)),
            "issue": "us_uk_spelling_variant",
        })
        extra_uncertainties.append({
            "issue": "us_uk_spelling_mix",
            "detail": f"Mixed US ({us_hits[:4]}) and UK ({uk_hits[:4]}) spellings detected; unify to one convention.",
        })

    # 4. Multi-word mid-sentence capitalization drift
    mw_variants: dict[str, set[str]] = defaultdict(set)
    for s in sentences:
        if s.get("is_heading") or s.get("is_protected_block"):
            continue
        txt = s["original"]
        for m in MULTIWORD_TERM_RE.finditer(txt):
            phrase = m.group(1)
            first_word = phrase.split()[0]
            if m.start() == 0 or first_word in STOPWORD_TERM_START:
                continue
            if any(c.isupper() for c in phrase):
                key = re.sub(r"[\s-]+", "", phrase.lower())
                if len(key) >= 8:
                    mw_variants[key].add(phrase)
    for _, forms in sorted(mw_variants.items()):
        if len(forms) > 1:
            sorted_forms = sorted(forms)
            glossary.append({
                "canonical": sorted_forms[0],
                "variants": sorted_forms,
                "issue": "spelling_or_case_variant",
            })

    return glossary[:120], extra_uncertainties


# ---------------------------------------------------------------------------
# Sync Mode & Main Entrypoint
# ---------------------------------------------------------------------------

def _export_polish_deliverables(output_dir: Path, res: dict[str, Any]) -> None:
    """Write standalone editable manuscript and sentence-level edit_log.md alongside result.json."""
    polished = str(res.get("polished_text") or "").strip()
    sources = res.get("sources") if isinstance(res.get("sources"), list) else []
    is_tex = any(str(s.get("path", "")).lower().endswith(".tex") for s in sources if isinstance(s, dict)) or "\\documentclass" in polished
    ms_name = "polished_manuscript.tex" if is_tex else "polished_manuscript.md"
    if polished:
        (output_dir / ms_name).write_text(polished + "\n", encoding="utf-8")
    edits = res.get("edits") if isinstance(res.get("edits"), list) else []
    if edits:
        lines = [
            "# Sentence-by-Sentence Edit Log",
            "",
            "| sent_id | edit_type | original | revised | reason |",
            "|---|---|---|---|---|",
        ]
        for ed in edits:
            if not isinstance(ed, dict):
                continue
            orig = str(ed.get("original", "")).replace("|", "\\|").replace("\n", " ")
            rev = str(ed.get("revised", "")).replace("|", "\\|").replace("\n", " ")
            rsn = str(ed.get("reason", "")).replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {ed.get('sent_id', '')} | {ed.get('edit_type', '')} | {orig} | {rev} | {rsn} |")
        (output_dir / "edit_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_polish_plan_md(work_dir: Path, case_data: dict[str, Any], plan: dict[str, Any], sentences: list[dict[str, Any]]) -> None:
    contract = case_data.get("output_contract")
    ckeys = list(contract.keys()) if isinstance(contract, dict) else (contract if isinstance(contract, list) else [])
    lines = [
        "# Academic Polishing Plan",
        f"- **Register:** `{plan.get('target_register')}` (explicit={plan.get('register_specified')}) | **Language:** `{plan.get('language_profile')}` | **Word Limit:** `{plan.get('word_limit')}`",
        f"- **Sentences:** {len(sentences)} | **Priority Flagged:** {len(plan.get('priority_sentences', []))} | **Terminology Sweep Items:** {len(plan.get('terminology_sweep', []))}",
        f"- **Declared `output_contract` keys:** `{ckeys}`",
    ]
    if plan.get("priority_sentences"):
        lines.append("- **Priority Sentences:**")
        sent_map = {s["sent_id"]: s["original"] for s in sentences}
        for ps in plan["priority_sentences"][:10]:
            sid = ps.get("sent_id")
            lines.append(f"  - `{sid}` ({ps.get('diagnostics')}): {str(sent_map.get(sid, ''))[:100]}")
    (work_dir / "polish_plan.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _run_sync(
    result_path: Path,
    sentences_path: Path,
    case_path: Path | None = None,
    draft_path: Path | None = None,
    status_arg: str = "completed",
) -> int:
    if not result_path.is_file():
        print(json.dumps({"ok": False, "error": f"Missing result.json: {result_path}"}))
        return 1
    res = json.loads(result_path.read_text(encoding="utf-8"))
    sents_meta = json.loads(sentences_path.read_text(encoding="utf-8")) if sentences_path.is_file() else None
    edits = res.get("edits", [])
    if not isinstance(edits, list) or not edits:
        print(json.dumps({"ok": False, "error": "edits list is empty; cannot sync."}))
        return 1
    res["polished_text"] = assemble_polished_text(edits, sents_meta)
    if draft_path and draft_path.is_file():
        draft_obj = json.loads(draft_path.read_text(encoding="utf-8"))
        if isinstance(draft_obj, dict):
            for dk, dv in draft_obj.items():
                if dv not in ("", None):
                    res[dk] = dv
    if case_path and case_path.is_file():
        cd = json.loads(case_path.read_text(encoding="utf-8"))
        contract = cd.get("output_contract")
        if isinstance(contract, dict):
            for alias_k in ("edited_manuscript", "polished_manuscript", "revised_text", "revised_manuscript"):
                if alias_k in contract and not str(res.get(alias_k) or "").strip() and str(res.get("polished_text") or "").strip():
                    res[alias_k] = res["polished_text"]
            for alias_e in ("edit_list", "changes", "modifications"):
                if alias_e in contract and not res.get(alias_e) and res.get("edits"):
                    res[alias_e] = res["edits"]
    res["status"] = status_arg
    records = res.get("change_records")
    if not isinstance(records, list):
        records = []
    records.append({
        "step": "sync_polished_text",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": f"Reassembled polished_text from {len(edits)} edited sentences (status={status_arg}).",
    })
    res["change_records"] = records
    result_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    _export_polish_deliverables(result_path.parent, res)
    print(f"Synced polished_text ({len(edits)} edits, status={status_arg}) -> {result_path}")
    return 0


def _build_polish_plan(
    case_id: str,
    target_register: str,
    register_specified: bool,
    lang_profile: str,
    word_limit: int | None,
    glossary: list[dict[str, Any]],
    sentences: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build dynamic polish plan with injected register rules and sentence-level glossary sweep."""
    terminology_sweep: list[dict[str, Any]] = []
    for g in glossary:
        if not isinstance(g, dict):
            continue
        issue = str(g.get("issue", ""))
        canon = str(g.get("target_term") or g.get("canonical") or g.get("term") or "").strip()
        is_locked = bool(g.get("locked")) or issue == "case_glossary"
        # Use case-sensitive matching only when forms differ solely by letter case
        variants_raw = g.get("variants") if isinstance(g.get("variants"), list) else []
        case_only_variants = (
            issue == "spelling_or_case_variant"
            and len({str(v).strip().lower() for v in variants_raw if str(v).strip()}) <= 1
        )
        candidates: list[str] = []
        for cand in [
            g.get("source_term"),
            g.get("target_term"),
            g.get("canonical"),
            g.get("acronym"),
            *(variants_raw or []),
            *(g.get("forbidden_variants") if isinstance(g.get("forbidden_variants"), list) else []),
        ]:
            c_str = str(cand or "").strip()
            if c_str and c_str not in candidates:
                candidates.append(c_str)

        occurrences: list[dict[str, Any]] = []
        for cand in candidates:
            sids = [
                str(s["sent_id"])
                for s in sentences
                if term_present(str(s.get("original", "")), cand, case_sensitive=case_only_variants)
            ]
            if sids:
                occurrences.append({"variant": cand, "sent_ids": sids})
        if occurrences:
            terminology_sweep.append({
                "canonical": canon,
                "issue": issue,
                "locked": is_locked,
                "occurrences": occurrences,
            })

    priority_sentences = [
        {"sent_id": s["sent_id"], "section": s["section"], "diagnostics": s["diagnostics"]}
        for s in sentences
        if s.get("diagnostics")
    ]
    return {
        "case_id": case_id,
        "target_register": target_register,
        "register_specified": register_specified,
        "language_profile": lang_profile,
        "word_limit": word_limit,
        "register_profile": REGISTER_PROFILES.get(target_register, REGISTER_PROFILES["journal_article"]),
        "terminology_sweep": terminology_sweep,
        "priority_sentences": priority_sentences,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare manuscript sentences and invariants for polishing.")
    parser.add_argument("--mode", choices=("prepare", "sync"), default="prepare")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--result", type=Path, default=None)
    parser.add_argument("--draft", type=Path, default=None, help="Optional JSON populating custom output_contract fields.")
    parser.add_argument("--status", choices=("completed", "partial"), default="completed")
    parser.add_argument("--finalize", action="store_true", help="Mark prepare step completed instead of in_progress.")
    args = parser.parse_args()

    if args.mode == "sync":
        res_path = args.result or (args.output_dir / "result.json")
        return _run_sync(res_path, args.work_dir / "sentences.json", case_path=args.case_json, draft_path=args.draft, status_arg=args.status)

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    base_dir = args.case_json.parent if args.case_json else Path(".")
    text, sources, io_anomalies = _load_manuscript(case_data, base_dir, args.input)
    if not text.strip():
        res: dict[str, Any] = {}
        contract = case_data.get("output_contract")
        if isinstance(contract, dict):
            for k, v in contract.items():
                res[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
        res["case_id"] = case_data.get("case_id", "")
        res["status"] = "failed"
        res["sources"] = []
        res["uncertainty"] = io_anomalies + [{"issue": "missing_manuscript", "detail": "No manuscript text found."}]
        res["change_records"] = [{"step": "prepare_polish", "summary": "No manuscript input found."}]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    target_register, register_specified = _detect_target_register(case_data, base_dir)
    lang_profile = _detect_language_profile(text)
    sentences = _split_sentences(text)
    detected_glossary, term_uncertainties = _scan_terminology(text, sentences)

    case_glossary: list[dict[str, Any]] = []
    raw_gloss = case_data.get("glossary")
    if isinstance(raw_gloss, list):
        for item in raw_gloss:
            if isinstance(item, dict):
                entry = dict(item)
                if "locked" not in entry:
                    entry["locked"] = True
                case_glossary.append(entry)
    elif isinstance(raw_gloss, dict):
        for src_term, tgt_term in raw_gloss.items():
            case_glossary.append({
                "canonical": str(tgt_term),
                "source_term": str(src_term),
                "target_term": str(tgt_term),
                "issue": "case_glossary",
                "locked": True,
            })

    # Detect internal conflict inside provided case_glossary early
    glossary_conflicts: list[dict[str, str]] = []
    seen_src_map: dict[str, str] = {}
    for g in case_glossary:
        src_k = str(g.get("source_term") or g.get("canonical") or g.get("term") or "").strip().lower()
        tgt_v = str(g.get("target_term") or g.get("revised") or g.get("canonical") or "").strip()
        if src_k and tgt_v:
            if src_k in seen_src_map and seen_src_map[src_k] != tgt_v:
                glossary_conflicts.append({
                    "issue": "glossary_internal_conflict",
                    "detail": f"Conflicting target terms for '{src_k}': {seen_src_map[src_k]!r} vs {tgt_v!r}",
                })
            seen_src_map[src_k] = tgt_v

    seen_canon_keys = {
        str(g.get("canonical") or g.get("term") or "").strip().lower()
        for g in case_glossary
        if g.get("canonical") or g.get("term")
    }
    seen_acronyms = {str(g.get("acronym") or "").strip().upper() for g in case_glossary if g.get("acronym")}
    glossary = list(case_glossary)
    for g in detected_glossary:
        c_key = str(g.get("canonical") or "").strip().lower()
        a_key = str(g.get("acronym") or "").strip().upper()
        if (c_key and c_key in seen_canon_keys) or (a_key and a_key in seen_acronyms):
            continue
        glossary.append(g)
        if c_key:
            seen_canon_keys.add(c_key)
        if a_key:
            seen_acronyms.add(a_key)
    glossary = glossary[:120]

    raw_wl = case_data.get("word_limit") if case_data.get("word_limit") is not None else case_data.get("max_words")
    word_limit: int | None = None
    if isinstance(raw_wl, int) and raw_wl > 0:
        word_limit = raw_wl
    elif isinstance(raw_wl, str) and raw_wl.strip().isdigit() and int(raw_wl.strip()) > 0:
        word_limit = int(raw_wl.strip())

    (args.work_dir / "sentences.json").write_text(json.dumps(sentences, ensure_ascii=False, indent=2), encoding="utf-8")
    polish_plan = _build_polish_plan(
        str(case_data.get("case_id", "")),
        target_register,
        register_specified,
        lang_profile,
        word_limit,
        glossary,
        sentences,
    )
    (args.work_dir / "polish_plan.json").write_text(json.dumps(polish_plan, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_polish_plan_md(args.work_dir, case_data, polish_plan, sentences)

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "completed" if args.finalize else "in_progress"
    result["target_register"] = target_register
    result["language_profile"] = lang_profile
    result["sources"] = [{"path": s, "sentences": len(sentences)} for s in sources]
    result["glossary"] = glossary
    result["edits"] = [
        {
            "sent_id": s["sent_id"],
            "paragraph": s["paragraph"],
            "section": s["section"],
            "original": s["original"],
            "revised": s["original"],
            "edit_type": "unchanged_baseline",
            "reason": "Initial sentence fingerprint ready for polishing.",
            "preserved_claim": True,
        }
        for s in sentences
    ]
    result["polished_text"] = assemble_polished_text(result["edits"], sentences)

    uncertainties: list[dict[str, Any]] = []
    uncertainties.extend(io_anomalies)
    if not register_specified:
        uncertainties.append({
            "issue": "unspecified_target_register",
            "detail": "No target_register found in case.json or task.md; defaulted to 'journal_article'.",
        })
    if lang_profile == "mixed_cjk_ja":
        uncertainties.append({
            "issue": "mixed_script_cjk_ja",
            "detail": "Japanese Kana detected alongside Chinese/English text; confirm bilingual boundaries.",
        })
    uncertainties.extend(glossary_conflicts)
    uncertainties.extend(term_uncertainties)
    for g in glossary:
        if g.get("issue") in ("spelling_or_case_variant", "hyphenation_or_spacing_variant"):
            uncertainties.append({
                "issue": "terminology_variant",
                "detail": f"Variant forms detected: {g['variants']}",
            })
    result["uncertainty"] = uncertainties

    result["change_records"] = [
        {
            "step": "prepare_polish",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": (
                f"Indexed {len(sentences)} sentences (register={target_register}, "
                f"language={lang_profile}) and {len(glossary)} glossary entries."
            ),
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _export_polish_deliverables(args.output_dir, result)
    print(f"Prepared {len(sentences)} sentences -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
