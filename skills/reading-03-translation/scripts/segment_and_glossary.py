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
    "Rev Lett", "Phys Rev", "Appl Phys", "Nat Phys", "Infrared Millim",
    "Status Solidi", "Proc Natl", "Terahertz Waves", "Universidade Federal",
}
PROSE_UNIT_AFTER_NUM_RE = re.compile(
    r"^(?:THz|GHz|MHz|kHz|Hz|nm|um|µm|mm|cm|m|km|ps|ns|ms|s|min|h|K|eV|meV|MeV|GeV|V|mV|A|mA|W|mW|kW|Pa|kPa|MPa|GPa|mol|mM|uM|mg|g|kg|%|Ω|Ω)(?:[^A-Za-z]|$)"
)

ACRONYM_RE = re.compile(r"([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){1,6})\s*\(([A-Z][A-Za-z0-9-]{1,10})\)")
CAP_TERM_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b")
NUM_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:%|％|ms|s|min|h|Hz|kHz|MHz|GHz|THz|nm|um|µm|mm|cm|m|km|mg|g|kg|mol|mM|uM|K|°C|eV|meV|GeV|MeV|V|mV|A|mA|W|mW|kW|Pa|kPa|MPa|GPa|ps|ns|Ω|Ω|bits|bytes|KB|MB|GB|TB|fps|tokens))?"
)
CITE_RE = re.compile(
    r"(\[\d+(?:\s*[-\u2013\u2014\u2212,]\s*\d+)*\]|"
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
    r"^(?:Abstract|Introduction|Background|Related\s+Work|Methods?|Methodology|Theory|Experiments?|Experimental(?:\s+Setup)?|Results?(?:\s+and\s+Discussion)?|Discussion|Conclusions?|Acknowledgments?|Acknowledgements?|References|Bibliography|Appendix(?:\s+[A-Z0-9]+)?|End\s+Matter|摘要|引言|方法|实验|结果|讨论|结论|致谢|参考文献)$",
    re.I,
)
ARABIC_HEADING_RE = re.compile(r"^(\d+(?:\.\d+){0,2})\s+([A-Z\u4e00-\u9fff][^\n]{1,75})$")
ROMAN_HEADING_RE = re.compile(r"^[IVX]{1,4}\.\s+[A-Z][^\n]{1,65}$")
LETTER_HEADING_RE = re.compile(r"^[A-H]\.\s+[A-Z][^\n]{1,65}$")
MARKDOWN_HEADING_RE = re.compile(r"^#{1,4}\s+.+$")
ARXIV_STAMP_RE = re.compile(r"^arXiv:\d{4}\.\d{4,5}(?:v\d+)?\s+\[[^\]]+\].*$")
LONE_MARKER_MERGE_RE = re.compile(r"(?m)^((?:[IVX]{1,4}|[A-H]|\d+(?:\.\d+){0,2})\.)\s*\n+\s*([A-Z\u4e00-\u9fff][^\n]{1,75})$")
REF_SECTION_RE = re.compile(r"^(?:References|Bibliography|参考文献)\b", re.I)


def extract_chemical_formulas(text: str) -> list[str]:
    """Extract tokens that decompose completely into >= 2 valid IUPAC element symbols with at least one digit."""
    formulas: list[str] = []
    seen: set[str] = set()
    for m in CHEM_CANDIDATE_RE.finditer(text):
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
    s = line.strip()
    if not s or len(s) > 90:
        return False
    if CAPTION_START_RE.match(s):
        return False
    if MARKDOWN_HEADING_RE.match(s) or STANDALONE_HEADING_RE.match(s):
        return True
    if ROMAN_HEADING_RE.match(s) or LETTER_HEADING_RE.match(s):
        if re.match(r"^[A-Z]\.\s+[A-Z]\.", s) or s.endswith((".", ",", ";")):
            return False
        if len(s.split()) <= 10 and "(Fig." not in s and "(Table" not in s and re.search(r"\b[A-Za-z]{3,}\b", s):
            return True
        return False
    m = ARABIC_HEADING_RE.match(s)
    if m:
        rest = m.group(2).strip()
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
    if explicit_input and explicit_input.is_file():
        found.append(explicit_input)
    for key in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path", "document_path"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            p = Path(val.strip())
            if not p.is_absolute():
                p = case_dir / p
            if p.is_file() and p not in found:
                found.append(p)
    if not found and case_dir.is_dir():
        for ext in ("*.pdf", "*.md", "*.txt"):
            for p in sorted(case_dir.glob(ext)):
                if p.name != "task.md" and p not in found:
                    found.append(p)
    return found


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
        pages = [{"page": i + 1, "text": (p.get_text("text") or "").strip()} for i, p in enumerate(doc)]
        for p in pages:
            if len(p["text"]) < 15:
                uncertainty.append({"page": p["page"], "issue": "sparse_or_image_page", "detail": f"Page {p['page']} has minimal text layer."})
        return pages, "fitz", uncertainty
    except Exception:
        pass

    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src_path), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            raw_pages = proc.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            return [{"page": i + 1, "text": txt.strip()} for i, txt in enumerate(raw_pages)], "pdftotext", uncertainty

    uncertainty.append({"page": None, "issue": "pdf_backend_missing", "detail": "No fitz or pdftotext available."})
    return [], "none", uncertainty


def extract_invariants(text: str) -> dict[str, Any]:
    nums = [m.group(0).strip() for m in NUM_UNIT_RE.finditer(text) if any(ch.isdigit() for ch in m.group(0))]
    cites = CITE_RE.findall(text)
    labels = REF_LABEL_RE.findall(text)
    negs = NEG_RE.findall(text)
    chems = extract_chemical_formulas(text)
    return {
        "numbers_units": nums[:30],
        "chemical_formulas": chems[:20],
        "citations": cites[:20],
        "labels": labels[:20],
        "negation_count": len(negs),
        "negation_cues": negs[:10],
    }


def _clean_page_text(raw_text: str, page_no: int) -> str:
    lines = raw_text.splitlines()
    while lines and lines[0].strip() == str(page_no):
        lines.pop(0)
    while lines and lines[-1].strip() == str(page_no):
        lines.pop()
    cleaned_lines = [ln for ln in lines if not ARXIV_STAMP_RE.match(ln.strip())]
    joined = "\n".join(cleaned_lines)
    joined = re.sub(r"-\s*\n\s*", "", joined)
    joined = LONE_MARKER_MERGE_RE.sub(r"\1 \2", joined)
    return joined


def build_segments(pages: list[dict[str, Any]], max_chars: int = 1200) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    current_section = "Opening"
    for p in pages:
        pno = p["page"]
        clean_p = _clean_page_text(p["text"], pno)
        raw_paras = [blk.strip() for blk in re.split(r"\n\s*\n", clean_p) if blk.strip()]
        paras: list[str] = []
        for blk in raw_paras:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            has_inline_split = len(lines) > 1 and any(_is_heading_line(ln) or CAPTION_START_RE.match(ln) for ln in lines)
            if has_inline_split or len(blk) > max_chars:
                buf: list[str] = []
                cur_len = 0
                for ln in lines:
                    if _is_heading_line(ln):
                        if buf:
                            paras.append(" ".join(buf))
                            buf, cur_len = [], 0
                        paras.append(ln)
                        continue
                    if CAPTION_START_RE.match(ln):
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

        for para in paras:
            first_line = para.splitlines()[0].strip()
            clean_para = re.sub(r"\s+", " ", para).strip()
            if not clean_para:
                continue
            is_heading = _is_heading_line(clean_para) or (len(clean_para) < 90 and _is_heading_line(first_line))
            is_caption = bool(CAPTION_START_RE.match(clean_para))
            if is_heading:
                current_section = clean_para[:100]

            # Cross-page continuation join: previous segment ended mid-sentence & current starts lowercase/continuation
            if (
                segments
                and not is_heading
                and not is_caption
                and not segments[-1]["is_heading"]
                and not segments[-1]["is_caption"]
                and segments[-1]["page"] == pno - 1
                and not segments[-1]["source_text"].endswith((".", "!", "?", "。", "！", "？", ":"))
                and (clean_para[0].islower() or clean_para[0] in (",", ";", ")"))
            ):
                joined = segments[-1]["source_text"] + " " + clean_para
                segments[-1]["source_text"] = joined
                segments[-1]["page_range"] = [segments[-1]["page"], pno]
                segments[-1]["cross_page_joined"] = True
                segments[-1]["invariants"] = extract_invariants(joined)
                continue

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


def extract_glossary_candidates(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    acronyms: dict[str, dict[str, Any]] = {}
    phrase_counts: Counter[str] = Counter()
    phrase_first_page: dict[str, int] = {}

    for seg in segments:
        txt = seg["source_text"]
        for raw_full, acr in ACRONYM_RE.findall(txt):
            cleaned = _clean_acronym_phrase(raw_full, acr)
            if not cleaned:
                continue
            acronyms.setdefault(
                acr,
                {"term": cleaned, "acronym": acr, "target_term": "", "first_page": seg["page"], "count": 0, "locked": False},
            )
            acronyms[acr]["count"] += 1

        if REF_SECTION_RE.match(seg.get("section", "")) or re.match(r"^(?:\[\d+\]|\d+\s+[A-Z]\.)", txt):
            continue
        for m in CAP_TERM_RE.findall(txt):
            if len(m) >= 5 and m not in CAP_TERM_NOISE:
                phrase_counts[m] += 1
                phrase_first_page.setdefault(m, seg["page"])

    entries = list(acronyms.values())
    seen_lower = {e["term"].lower() for e in entries}
    for term, cnt in phrase_counts.most_common(40):
        if cnt >= 2 and term.lower() not in seen_lower:
            entries.append(
                {
                    "term": term,
                    "acronym": "",
                    "target_term": "",
                    "first_page": phrase_first_page.get(term),
                    "count": cnt,
                    "locked": False,
                }
            )
            seen_lower.add(term.lower())
    return entries[:60]


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment paper and extract translation glossary/invariants.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None, help="Optional explicit PDF/text source")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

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

    # Preserve all output_contract keys
    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if uncertainty or not segments else "scaffold_ready"
    result["sources"] = [{"path": str(s), "backend": backend, "pages": len(pages)} for s in sources]
    result["glossary"] = glossary
    result["bilingual_pairs"] = [
        {
            "seg_id": s["seg_id"],
            "page": s["page"],
            "page_range": s["page_range"],
            "section": s["section"],
            "source_text": s["source_text"],
            "target_text": "",
            "translation_basis": "pending_agent_translation",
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
