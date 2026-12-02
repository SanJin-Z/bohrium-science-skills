#!/usr/bin/env python3
"""Build section-aligned note scaffold, paper card, and page-anchored knowledge points."""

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

SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+(.+)|"
    r"(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+([A-Z\u4e00-\u9fff][^\n]{1,78})|"
    r"([IVX]{1,4})\.\s+([A-Z][^\n]{1,78})|"
    r"([A-H](?:\.\d{1,2})?)\.\s+([A-Z][^\n]{1,78})|"
    r"([一二三四五六七八九十]+(?:、|\s+))([\u4e00-\u9fff][^\n]{1,50})|"
    r"((?i:Abstract|Introduction|Background|Related\s+Work|Method(?:s|ology)?|"
    r"Experiments?|Evaluation|Results?|Discussion|Conclusion(?:s)?|Limitations?|"
    r"References|Bibliography|Acknowledgments?|Author\s+Declarations|Data\s+Availability|Appendix)|"
    r"[【［]?\s*(?:摘\s*要|引\s*言|绪\s*论|相关工作|研究方法|方\s*法|实\s*验|结\s*果|讨\s*论|结\s*论|局限性|参考文献|致\s*谢)\s*[】］]?))$"
)
INLINE_ZH_ABSTRACT_RE = re.compile(r"^[【［]?\s*摘\s*要\s*[】］]?\s*[:：]\s*(.+)$")
PREFIX_NUM_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})\.?$")
PREFIX_ROMAN_RE = re.compile(r"^([IVX]{1,4})\.$")
PREFIX_ALPHA_RE = re.compile(r"^([A-H](?:\.\d{1,2})?)\.?$")
PREFIX_ZH_RE = re.compile(r"^([一二三四五六七八九十]+)$")
PRL_RUNIN_RE = re.compile(r"^([A-Z][^\n]{3,65})\.\s*[—–-]{1,2}\s*(.*)$")

UNIT_TOKENS = {"THz", "GHz", "MHz", "kHz", "Hz", "nm", "um", "mm", "cm", "mS", "eV", "meV", "K", "mK", "%"}
AXIS_UNIT_RE = re.compile(r"\((?:THz|GHz|MHz|kHz|Hz|ps|ns|ms|mS|nm|um|mm|cm|eV|meV|K|mK|%)\)$")
ZH_UNIT_PREFIX_RE = re.compile(r"^(?:年|月|日|世纪|个|次|条|种|项|章|节|页|倍|%|％)")
STOP_TAIL_WORDS = {
    "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with",
    "that", "which", "from", "is", "are", "was", "were", "usually", "not", "be",
}
URL_OR_BIB_RE = re.compile(r"(?:https?://|doi:|ISSN|ISBN|\bURL\b|\bPreprint\b|\barXiv:)", re.I)
ARXIV_STAMP_RE = re.compile(r"^arXiv:\d{4}\.\d{4,5}(?:v\d+)?\s+\[[^\]]+\].*$")
MASTHEAD_RE = re.compile(
    r"(?:^第\s*\d+\s*卷|\bVol[\.．]\s*\d+|\bNo[\.．]\s*\d+|^\d{4}\s*年\s*\d+\s*月|"
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[\.．,，\s]+\d{4}|"
    r"^Studies\s+in\s+|^Journal\s+of\s+|^科学技术哲学研究$|^China\s+Academic\s+Journal)",
    re.I,
)
REF_SECTION_RE = re.compile(r"^(?:References|Bibliography|参考文献)$", re.I)
AIP_REF_START_RE = re.compile(r"^(?:\^\{)?1(?:\})?\s*[A-Z]\.\s+[A-Z]")
PRL_REF_START_RE = re.compile(r"^\[1\]\s+[A-Z\u4e00-\u9fff]")
NON_CONTENT_SECTION_RE = re.compile(
    r"(?:References|Bibliography|参考文献|Acknowledgments?|Acknowledgements?|致谢|Author\s+Declarations|Data\s+Availability)",
    re.I,
)
TABLE_HEADER_TOKENS = {
    "configuration", "variant", "exact", "sctm", "metric", "dataset", "model",
    "method", "baseline", "score", "accuracy", "auc", "time", "length",
}

FINDING_CUE_RE = re.compile(
    r"\b(?:we\s+(?:find|show|demonstrate|observe|propose|conclude|formulate|measure|obtain|extract|establish|introduce|present)|"
    r"results?\s+(?:show|indicate|suggest|reveal|confirm)|"
    r"outperforms?|achieves?|yields?|exhibits?|improves?|is\s+(?:measured|determined|extracted|demonstrated))\b|"
    r"结果表明|本文提出|实验证明|发现|认为|指出|论证了|表明|说明|可见|归因于|奠定|核心在于",
    re.I,
)
DATA_CUE_RE = re.compile(
    r"\b(?:dataset|corpus|benchmark|GLUE|SQuAD|WMT\d+|MNLI|Wikipedia|BookCorpus|ImageNet|"
    r"OpenKnot\d*|PseudoBase\S*|Eterna\S*|Rfam\S*|substrate|epitaxial|film|specimen|GaAs|Bi2Te3|Bi_\{?2\}?Te_\{?3\}?|"
    r"cavity\s+QED|trapped\s+ions?|superradiant|collective\s+spin|train(?:ing)?\s+(?:set|data)|samples?)\b|"
    r"数据集|语料|样本|样品|实验材料|史料|文献|《圣经》|教父",
    re.I,
)
METHOD_CUE_RE = re.compile(
    r"\b(?:method|model|pipeline|framework|approach|architecture|formulation|theory|sample|measurement|setup|algorithm|experimental|"
    r"transfer\s+matrix|Hamiltonian|master\s+equation|Bloch\s+sphere|Dicke|Ising|superradiance|CRSS|LoRA|attention|transformer|pre-training)\b|"
    r"方法|模型|框架|原理|设计|系统|历史考察|哲学考察|理论|论证|逻辑|辩证",
    re.I,
)
LIMIT_CUE_RE = re.compile(r"\b(?:limitation|however|caveat|future\s+work|fail(?:s|ed)?|restricted\s+to|cannot|breaks?\s+down)\b|局限|不足|然而|未来工作", re.I)
COND_CUE_RE = re.compile(
    r"\b(?:when|if|provided|assuming|unless|at\s+\d|for\s+[a-zA-Z]\s*[<>=≤≥]|in\s+the\s+[a-z\-]+\s+limit|under\s+[^,.;]{3,40}|within\s+[^,.;]{3,35})\b|"
    r"(?:当[^，。]{2,20}时|在[^，。]{2,20}(?:下|内|中)|若[^，。]{2,20})",
    re.I,
)
MACHINE_CHECK_RE = re.compile(r"(?:\d|%|\b(?:Eq|Fig|Table|Sec)\.|[<>=≤≥∼≈])")
HUMAN_REVIEW_RE = re.compile(
    r"\b(?:suggests?|indicates?|may|might|could|argue|limitation|however|likely|appears?\s+to|interpret)\b|"
    r"认为|表明|可能|局限|不足|然而|意味|趋势|启示",
    re.I,
)


SUP_SUB_STRIP_RE = re.compile(r"[\^_]\{([^}]*)\}")


def _plain_text(s: str) -> str:
    return SUP_SUB_STRIP_RE.sub(r"\1", s)


def _find_inputs(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> list[Path]:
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
        skip_names = {"task.md", "case.json", "result.json", "paper_structure.json", "pages.json"}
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
        raw = str(sp.get("text", ""))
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
        if ARXIV_STAMP_RE.match(s) or MASTHEAD_RE.match(s):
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


def _extract_pages(src: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    uncertainty: list[dict[str, Any]] = []
    if src.suffix.lower() != ".pdf":
        txt = src.read_text(encoding="utf-8", errors="replace").strip()
        pages = [{"page": 1, "text": txt}]
        if len(txt) < 20:
            uncertainty.append({"page": 1, "issue": "low_text_or_scanned_page", "detail": "Source text has <20 characters."})
        return pages, "plain_text", uncertainty
    try:
        import fitz

        doc = fitz.open(str(src))
        if doc.is_encrypted and doc.needs_pass:
            return [], "fitz", [{"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF."}]
        raw_pages: list[str] = []
        has_tess = bool(shutil.which("tesseract"))
        for i, p in enumerate(doc):
            raw = _extract_fitz_page_text(p)
            cleaned = re.sub(r"-\s*\n\s*", "", raw).strip()
            if len(cleaned) < 20 and has_tess and i < 12:
                try:
                    img_bytes = p.get_pixmap(dpi=160).tobytes("png")
                    proc = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng"], input=img_bytes, capture_output=True, check=False)
                    if proc.returncode == 0 and proc.stdout.decode("utf-8", errors="replace").strip():
                        cleaned = re.sub(r"-\s*\n\s*", "", proc.stdout.decode("utf-8", errors="replace")).strip()
                        uncertainty.append({"page": i + 1, "issue": "ocr_derived", "detail": f"Page {i + 1} recovered via tesseract OCR."})
                except Exception:
                    pass
            if len(cleaned) < 20:
                uncertainty.append(
                    {
                        "page": i + 1,
                        "issue": "low_text_or_scanned_page",
                        "detail": "Page has <20 extracted characters; may be scanned or figure-only.",
                    }
                )
            elif _looks_garbled_page(cleaned):
                uncertainty.append(
                    {
                        "page": i + 1,
                        "issue": "garbled_or_mojibake_text",
                        "detail": f"Page {i + 1} text layer appears corrupted or mojibake.",
                    }
                )
            raw_pages.append(cleaned)
        rep_norms = _detect_running_headers_footers([t.splitlines() for t in raw_pages])
        pages = [{"page": i + 1, "text": _strip_page_noise(t, rep_norms, i + 1).strip()} for i, t in enumerate(raw_pages)]
        return pages, "fitz", uncertainty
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
                cleaned = re.sub(r"-\s*\n\s*", "", t).strip()
                pages.append({"page": i + 1, "text": cleaned})
                if len(cleaned) < 20:
                    uncertainty.append(
                        {
                            "page": i + 1,
                            "issue": "low_text_or_scanned_page",
                            "detail": "Page has <20 extracted characters; may be scanned or figure-only.",
                        }
                    )
                elif _looks_garbled_page(cleaned):
                    uncertainty.append(
                        {
                            "page": i + 1,
                            "issue": "garbled_or_mojibake_text",
                            "detail": f"Page {i + 1} text layer appears corrupted or mojibake.",
                        }
                    )
            return pages, "pdftotext", uncertainty
    return [], "none", [{"page": None, "issue": "missing_backend", "detail": "No fitz or pdftotext available."}]


STD_SINGLE_WORD_HEADINGS = {
    "introduction", "background", "methods", "method", "methodology", "results",
    "experiments", "experiment", "evaluation", "discussion", "conclusion",
    "conclusions", "limitations", "limitation", "appendix", "conventions",
    "acknowledgments", "acknowledgements", "references", "bibliography", "abstract",
}


def _looks_like_heading(line: str, m: re.Match[str], next_line: str = "") -> bool:
    """Filter out reference years, physical units, table headers, and sentence fragments."""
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
            nxt_clean = re.sub(r"[^a-zA-Z0-9]+", " ", next_line).strip().lower()
            nxt_words = nxt_clean.split()
            if len(next_line) <= 25 and (
                (nxt_words and nxt_words[0] in TABLE_HEADER_TOKENS)
                or (len(nxt_words) <= 2 and not next_line.endswith("."))
            ):
                return False
        return True
    if m.group(8):
        body = (m.group(9) or "").strip()
        return not ZH_UNIT_PREFIX_RE.match(body)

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
        if "." not in num_str and (re.match(r"^[A-H]\s+", body) or (len(body.split()) == 1 and not body.isupper() and body.lower() not in STD_SINGLE_WORD_HEADINGS)):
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
    first_tok = words[0].rstrip(".,;:")
    if first_tok in UNIT_TOKENS or re.match(r"^[A-Za-z]{1,3}\.\d+$", words[0]):
        return False
    if m.group(2) and "." not in num_str and len(words) >= 5:
        lower_cnt = sum(1 for w in words[1:] if w[:1].islower())
        if lower_cnt >= len(words) - 1:
            return False
    if words[-1].lower().strip(".,;:") in STOP_TAIL_WORDS:
        return False
    return True


def _merge_prefix_with_next(ln: str, nxt: str) -> str | None:
    """Merge standalone section numbers/numerals with the next heading line on the same page."""
    if not nxt or len(nxt) < 3 or len(nxt) > 85 or URL_OR_BIB_RE.search(nxt):
        return None
    if nxt.endswith((".", ",", ";", "。", "，", "；", "-")) or not re.match(r"^[A-Z\u4e00-\u9fff]", nxt):
        return None
    if PREFIX_NUM_RE.match(ln):
        parts = [int(x) for x in ln.rstrip(".").split(".")]
        if 1 <= parts[0] <= 15 and all(1 <= p <= 20 for p in parts[1:]):
            if re.search(r"[\u4e00-\u9fff]", nxt) and "." not in ln:
                return None
            return f"{ln} {nxt}"
    elif PREFIX_ROMAN_RE.match(ln) or PREFIX_ALPHA_RE.match(ln) or PREFIX_ZH_RE.match(ln):
        return f"{ln} {nxt}"
    return None


def _is_all_caps_short(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return bool(letters) and len(s) <= 55 and (sum(1 for c in letters if c.isupper()) / len(letters)) >= 0.75 and not s.endswith((".", ",", ";"))


def _reconstruct_page_sentences(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reconstruct complete sentences from wrapped PDF lines while retaining exact page attribution."""
    if not lines:
        return []
    abbrev_re = re.compile(r"\b(?:Fig|Eq|Eqs|Ref|Refs|Sec|Tab|Vol|No|Dr|Prof|St|vs|ca|al|e\.g|i\.e)\.$", re.I)
    chunks: list[dict[str, Any]] = []
    cur_page = lines[0]["page"]
    buf: list[str] = []
    for item in lines:
        t = item["text"].strip()
        if not t:
            continue
        if item["page"] != cur_page:
            if buf:
                chunks.append({"page": cur_page, "text": "".join(buf)})
                buf = []
            cur_page = item["page"]
        if buf:
            prev_ch = buf[-1][-1]
            cur_ch = t[0]
            sep = "" if ("\u4e00" <= prev_ch <= "\u9fff" and "\u4e00" <= cur_ch <= "\u9fff") else " "
            buf.append(sep + t)
        else:
            buf.append(t)
    if buf:
        chunks.append({"page": cur_page, "text": "".join(buf)})

    sentences: list[dict[str, Any]] = []
    for ch in chunks:
        txt = re.sub(r"\s+", " ", ch["text"]).strip()
        if not txt:
            continue
        # Split on terminal punctuation except protected scientific abbreviations & decimals
        parts: list[str] = []
        start = 0
        for m in re.finditer(r"([.!?。！？]+)(?=\s+[A-Z0-9\u4e00-\u9fff“\"'(\[]|\s*$|[”’\"'\）)]?(?:\s|$|[\u4e00-\u9fff]))", txt):
            end = m.end()
            seg = txt[start:end].strip()
            if m.group(1) == "." and (abbrev_re.search(seg) or (end < len(txt) and txt[end : end + 1].isdigit())):
                continue
            if len(seg) >= 12:
                parts.append(seg)
                start = end
        tail = txt[start:].strip()
        if tail:
            if parts and len(tail) < 12:
                parts[-1] = f"{parts[-1]} {tail}".strip()
            else:
                parts.append(tail)
        for p_sent in parts:
            sentences.append({"page": ch["page"], "text": p_sent})
    return sentences


def _extract_condition_scope(sent: str) -> str:
    m = COND_CUE_RE.search(sent)
    if not m:
        return "general_or_unspecified"
    return re.sub(r"\s+", " ", m.group(0)).strip(" ,.;:，。；")[:80]


def _classify_verification_mode(sent: str) -> str:
    if MACHINE_CHECK_RE.search(sent) and not HUMAN_REVIEW_RE.search(sent):
        return "machine_verifiable"
    if HUMAN_REVIEW_RE.search(sent):
        return "requires_human_review"
    return "machine_verifiable"


def _quote_slice(sent: str, max_len: int = 165) -> str:
    s = re.sub(r"\s+", " ", sent).strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len]
    if not re.search(r"[\u4e00-\u9fff]$", cut) and " " in cut[max_len // 2 :]:
        cut = cut.rsplit(" ", 1)[0]
    return cut.strip()


def build_structure(pages: list[dict[str, Any]]) -> dict[str, Any]:
    sections: list[dict[str, Any]] = []
    cur: dict[str, Any] = {
        "sec_id": "SEC_000",
        "heading": "Opening / Metadata",
        "level": 1,
        "page_start": 1,
        "page_end": 1,
        "lines": [],
    }
    in_references = False
    seen_refs_once = False
    explicit_refs_heading = False
    refs_start_page = 0
    total_pages = len(pages)
    current_l1 = "Opening"
    seen_headings: set[str] = set()

    def _start_section(heading: str, level: int, pno: int, initial_lines: list[dict[str, Any]] | None = None, is_refs: bool | None = None) -> None:
        nonlocal cur, in_references, seen_refs_once, explicit_refs_heading, current_l1, refs_start_page
        if cur["lines"] or cur["sec_id"] != "SEC_000":
            sections.append(cur)
        sec_idx = len(sections)
        clean_h = re.sub(r"\s+", " ", heading).strip()
        is_ref_h = bool(REF_SECTION_RE.match(re.sub(r"[【】［］\s]+", "", clean_h)))
        if is_refs is not None:
            in_references = is_refs
            if is_refs:
                seen_refs_once = True
                refs_start_page = pno
        elif is_ref_h:
            in_references = True
            seen_refs_once = True
            explicit_refs_heading = True
            refs_start_page = pno
        elif NON_CONTENT_SECTION_RE.search(clean_h) or re.match(r"^(?:[A-H](?:\.\d+)?\b|Appendix|Related\s+Work)", clean_h, re.I):
            in_references = False
            explicit_refs_heading = False

        if level == 1 and not NON_CONTENT_SECTION_RE.search(clean_h) and not is_ref_h:
            current_l1 = clean_h[:42]

        disp_h = clean_h
        if disp_h.lower() in seen_headings:
            if level >= 2 or re.match(r"^(?:[A-H]\.|\d+\.\d+)", disp_h):
                disp_h = f"{clean_h} ({current_l1})"
            if disp_h.lower() in seen_headings:
                disp_h = f"{disp_h} [p.{pno}]"
            if disp_h.lower() in seen_headings:
                disp_h = f"{disp_h} #{sec_idx}"
        seen_headings.add(disp_h.lower())

        cur = {
            "sec_id": f"SEC_{sec_idx:03d}",
            "heading": disp_h,
            "level": level,
            "page_start": pno,
            "page_end": pno,
            "lines": initial_lines or [],
        }

    for p in pages:
        pno = p["page"]
        raw_lines = [raw_ln.strip() for raw_ln in p["text"].splitlines() if raw_ln.strip()]
        # Split fused AIP ^{1}A. Author reference start from preceding Data Availability prose
        page_lines: list[str] = []
        for rln in raw_lines:
            if total_pages >= 2 and pno >= max(2, int(total_pages * 0.45)) and re.search(r"\.\s+\^\{1\}[A-Z]\.\s+[A-Z]", rln):
                for part in re.split(r"(?<=\.)\s+(?=\^\{1\}[A-Z]\.\s+[A-Z])", rln):
                    if part.strip():
                        page_lines.append(part.strip())
            else:
                page_lines.append(rln)

        idx = 0
        while idx < len(page_lines):
            ln = page_lines[idx]
            nxt = page_lines[idx + 1] if idx + 1 < len(page_lines) else ""
            nxt2 = page_lines[idx + 2] if idx + 2 < len(page_lines) else ""
            plain_ln = _plain_text(ln)

            abs_m = INLINE_ZH_ABSTRACT_RE.match(ln)
            if abs_m:
                _start_section("摘要", 1, pno, [{"page": pno, "text": abs_m.group(1).strip()}], is_refs=False)
                idx += 1
                continue

            if ln == "摘" and nxt:
                abs_m2 = INLINE_ZH_ABSTRACT_RE.match(f"{ln}{nxt}")
                if abs_m2:
                    _start_section("摘要", 1, pno, [{"page": pno, "text": abs_m2.group(1).strip()}], is_refs=False)
                    idx += 2
                    continue

            if re.match(r"^[【［]?参$", ln):
                joined = "".join(page_lines[idx : idx + 4])
                if re.match(r"^[【［]?参考文献[】］]?$", joined):
                    _start_section("参考文献", 1, pno, is_refs=True)
                    idx += 4
                    continue

            # Detect unheaded reference starts on second half of document
            if not in_references and total_pages >= 2 and pno >= max(2, int(total_pages * 0.45)):
                if PRL_REF_START_RE.match(plain_ln) or AIP_REF_START_RE.match(ln) or (
                    seen_refs_once and re.match(r"^\[\d{1,3}\]\s+[A-Z\u4e00-\u9fff]", plain_ln) and re.search(r"\b(?:19|20)\d{2}\b", plain_ln)
                ):
                    _start_section("References", 1, pno, [{"page": pno, "text": ln}], is_refs=True)
                    explicit_refs_heading = False
                    idx += 1
                    continue

            # Check PRL run-in headings even after brief reference blocks on transition pages
            starts_ref_key = bool(re.match(r"^(?:\[\d{1,3}\]|\^\{\d{1,3}\}[A-Z]\.)", ln))
            if not starts_ref_key:
                prl_m = PRL_RUNIN_RE.match(ln)
                if prl_m and len(prl_m.group(1).split()) <= 8 and not re.match(r"^\d+:$", nxt):
                    rem = prl_m.group(2).strip()
                    if len(rem) >= 4 or (not rem and nxt):
                        init = [{"page": pno, "text": rem}] if rem else []
                        _start_section(prl_m.group(1).strip(), 1, pno, init, is_refs=False)
                        explicit_refs_heading = False
                        idx += 1
                        continue

            # Merge standalone prefix + next line (+ optional 3rd ALL-CAPS continuation line)
            merged = _merge_prefix_with_next(ln, nxt)
            if merged and not in_references:
                consumed = 2
                cand = merged
                if nxt2 and (_is_all_caps_short(nxt2) or cand.upper().endswith((" OF", " THE", " TO", " AND", " IN", " FOR"))):
                    if not URL_OR_BIB_RE.search(nxt2) and not re.match(r"^(?:FIG\.|TABLE\s)", nxt2, re.I):
                        cand = f"{cand} {nxt2}"
                        consumed = 3
                mm = SECTION_RE.match(cand)
                look_nxt = page_lines[idx + consumed] if idx + consumed < len(page_lines) else ""
                if mm and _looks_like_heading(cand, mm, look_nxt):
                    num = (mm.group(2) or mm.group(6) or "").strip()
                    lvl = num.count(".") + 1 if num else 1
                    _start_section(cand, lvl, pno, is_refs=False)
                    idx += consumed
                    continue

            # Merge 2-line wrapped ALL-CAPS heading or colon-wrapped Chinese heading
            if not in_references and nxt:
                cand_2 = None
                if _is_all_caps_short(ln) and _is_all_caps_short(nxt) and not re.match(r"^(?:FIG\.|TABLE\s)", nxt, re.I):
                    cand_2 = f"{ln} {nxt}"
                elif re.match(r"^[一二三四五六七八九十]+(?:、|\s+).*[:：]$", ln) and re.search(r"[\u4e00-\u9fff]", nxt) and len(nxt) <= 30 and not nxt.endswith(("。", "！", "？")):
                    cand_2 = f"{ln} {nxt}"
                if cand_2:
                    m2 = SECTION_RE.match(cand_2)
                    if m2 and _looks_like_heading(cand_2, m2, nxt2):
                        num = (m2.group(2) or m2.group(6) or "").strip()
                        lvl = num.count(".") + 1 if num else 1
                        _start_section(cand_2, lvl, pno, is_refs=False)
                        idx += 2
                        continue

            m = SECTION_RE.match(ln)
            if m and _looks_like_heading(ln, m, nxt):
                cand_std = m.group(10) or ""
                if not in_references or cand_std or (m.group(6) and not URL_OR_BIB_RE.search(ln)):
                    heading = (m.group(1) or m.group(3) or m.group(5) or m.group(7) or m.group(9) or m.group(10) or ln).strip()
                    num = (m.group(2) or m.group(6) or "").strip()
                    lvl = num.count(".") + 1 if num else 1
                    full_h = ln if (num or m.group(4) or m.group(8)) else re.sub(r"^[【［]|[】］]$", "", heading).strip()
                    _start_section(full_h, lvl, pno)
                    idx += 1
                    continue

            if in_references and not explicit_refs_heading and not starts_ref_key and pno == refs_start_page:
                if re.match(r"^(?:\d+\s+)?[a-z]", plain_ln) or (
                    re.match(r"^(?:We|In|Here|This|The|For|As|By|Thus|Hence)\b", plain_ln)
                    and not re.search(r"\b(?:19|20)\d{2}\b", plain_ln)
                ):
                    in_references = False

            cur["page_end"] = pno
            cur["lines"].append({"page": pno, "text": ln})
            idx += 1

    if cur["lines"] or not sections:
        sections.append(cur)

    section_notes: list[dict[str, Any]] = []
    knowledge_points: list[dict[str, Any]] = []
    seen_kps: set[str] = set()
    limitations_cues: list[str] = []
    findings_cues: list[str] = []
    data_cues: list[str] = []
    method_cues: list[str] = []
    sec_sentences_map: list[list[dict[str, Any]]] = []

    for sec in sections:
        sents = _reconstruct_page_sentences(sec["lines"])
        sec_sentences_map.append(sents)
        page_start_sents = [s for s in sents if s["page"] == sec["page_start"]]
        page_start_lines = [x for x in sec["lines"] if x["page"] == sec["page_start"]]

        summary_src = page_start_sents[:2] if page_start_sents else sents[:2]
        excerpt = " ".join(s["text"] for s in summary_src)[:280]
        if not excerpt:
            excerpt = " ".join(x["text"] for x in page_start_lines[:3])[:280]

        quote_item = next((s for s in page_start_sents if len(s["text"]) >= 16 and (s["text"][0].isupper() or "\u4e00" <= s["text"][0] <= "\u9fff")), None)
        if not quote_item:
            quote_item = next((x for x in page_start_lines if len(x["text"]) >= 8), None) or (page_start_lines[0] if page_start_lines else None)

        section_notes.append(
            {
                "sec_id": sec["sec_id"],
                "heading": sec["heading"],
                "level": sec["level"],
                "page_start": sec["page_start"],
                "page_end": sec["page_end"],
                "summary": excerpt or "not_reported",
                "evidence_anchor": f"[[p.{sec['page_start']}]] {sec['heading']}",
                "evidence_quote": _quote_slice(quote_item["text"], 150) if quote_item else "",
            }
        )
        if NON_CONTENT_SECTION_RE.search(sec["heading"]) or REF_SECTION_RE.match(sec["heading"]):
            continue

        # Prefer complete sentences for KPs & paper_card slots
        clean_sents = [
            s for s in sents
            if len(s["text"]) >= 25 and (s["text"][0].isupper() or "\u4e00" <= s["text"][0] <= "\u9fff" or s["text"][0] in "“\"(")
        ]
        pool = clean_sents if clean_sents else [s for s in sents if len(s["text"]) >= 25]

        for item in pool:
            t = item["text"]
            q_slice = _quote_slice(t, 160)
            if DATA_CUE_RE.search(t) and len(data_cues) < 4:
                data_cues.append(f"[p.{item['page']}] {q_slice}")
            if METHOD_CUE_RE.search(t) and len(method_cues) < 4 and sec["sec_id"] != "SEC_000":
                method_cues.append(f"[p.{item['page']}] {q_slice}")
            if FINDING_CUE_RE.search(t) and len(knowledge_points) < 25:
                norm_claim = re.sub(r"\s+", " ", t).strip().lower()[:80]
                if norm_claim not in seen_kps:
                    seen_kps.add(norm_claim)
                    knowledge_points.append(
                        {
                            "kp_id": f"KP_{len(knowledge_points) + 1:03d}",
                            "concept_or_claim": t[:220],
                            "conditions": _extract_condition_scope(t),
                            "section": sec["heading"],
                            "page": item["page"],
                            "evidence_quote": q_slice,
                            "evidence_grade": "E1_explicit",
                            "verification_mode": _classify_verification_mode(t),
                        }
                    )
                if len(findings_cues) < 5:
                    findings_cues.append(f"[p.{item['page']}] {q_slice}")
            if LIMIT_CUE_RE.search(t) and len(limitations_cues) < 5:
                limitations_cues.append(f"[p.{item['page']}] {q_slice}")

    for idx, sn in enumerate(section_notes):
        if idx + 1 < len(section_notes):
            nxt_sn = section_notes[idx + 1]
            nxt_sents = sec_sentences_map[idx + 1]
            cue = _quote_slice(nxt_sents[0]["text"], 85) if nxt_sents else nxt_sn["summary"][:85]
            sn["transition_to_next"] = f"Advances to {nxt_sn['sec_id']} ({nxt_sn['heading']}, p.{nxt_sn['page_start']}): {cue}"
        else:
            sn["transition_to_next"] = "end_of_document"

    covered = sum(1 for p in pages if len(p["text"]) >= 20)
    # Extract unheaded p.1 abstract paragraph when no explicit Abstract heading exists
    rq_sec = next(
        (s for s in section_notes if re.search(r"abstract|摘要|introduction|引言|绪论", s["heading"], re.I) and s["summary"] != "not_reported"),
        None,
    )
    if rq_sec:
        rq_val = f"[p.{rq_sec['page_start']}] {rq_sec['summary']}"
    else:
        p1_sents = [s for s in sec_sentences_map[0] if s["page"] == 1 and len(s["text"]) >= 45 and not re.match(r"^\(Dated:", s["text"])] if sec_sentences_map else []
        if p1_sents:
            rq_val = f"[p.1] {' '.join(s['text'] for s in p1_sents[:2])[:280]}"
        else:
            fb = next((s for s in section_notes if s["summary"] != "not_reported"), None)
            rq_val = f"[p.{fb['page_start']}] {fb['summary']}" if fb else "not_reported"

    method_sec = next(
        (
            s for s in section_notes
            if not NON_CONTENT_SECTION_RE.search(s["heading"])
            and not REF_SECTION_RE.match(s["heading"])
            and re.search(
                r"method|model|pipeline|framework|approach|architecture|formulation|theory|realization|sample|measurement|setup|algorithm|experimental|方法|模型|框架|原理|设计|系统|理性主义",
                s["heading"],
                re.I,
            )
            and s["summary"] != "not_reported"
        ),
        None,
    )
    if method_sec:
        method_val = f"[p.{method_sec['page_start']}] {method_sec['summary']}"
    elif method_cues:
        method_val = "; ".join(method_cues[:3])
    else:
        method_val = "not_reported"

    paper_card = {
        "research_question": rq_val,
        "data_and_materials": "; ".join(data_cues) if data_cues else "not_reported",
        "method_and_conditions": method_val,
        "main_findings": "; ".join(findings_cues) if findings_cues else "not_reported",
        "limitations": "; ".join(limitations_cues) if limitations_cues else "not_reported",
        "reusability_notes": "Section-aligned skeleton, conditions, and verbatim page anchors preserved for comparative reuse.",
    }
    return {
        "reading_coverage": {"pages_covered": covered, "total_pages": len(pages)},
        "section_notes": section_notes,
        "paper_card": paper_card,
        "knowledge_points": knowledge_points,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build section-aligned structured paper notes.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    sources = _find_inputs(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not sources:
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "uncertainty": [{"page": None, "issue": "missing_source", "detail": "No PDF or text source found."}],
            "change_records": [{"step": "structure_paper", "summary": "No source files found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    pages, backend, uncertainty = _extract_pages(sources[0])
    (args.work_dir / "pages.json").write_text(json.dumps({"pages": pages}, ensure_ascii=False, indent=2), encoding="utf-8")

    structured = build_structure(pages)
    (args.work_dir / "paper_structure.json").write_text(json.dumps(structured, ensure_ascii=False, indent=2), encoding="utf-8")

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if uncertainty else "completed"
    result["sources"] = [{"path": str(s), "backend": backend, "pages": len(pages)} for s in sources]
    result.update(structured)
    result["uncertainty"] = uncertainty
    result["change_records"] = [
        {
            "step": "structure_paper",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Built {len(structured['section_notes'])} section notes and {len(structured['knowledge_points'])} knowledge points.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote structured notes -> {args.output_dir / 'result.json'} (sections={len(structured['section_notes'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
