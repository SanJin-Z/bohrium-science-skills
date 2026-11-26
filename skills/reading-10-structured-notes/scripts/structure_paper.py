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
    r"^(?:#{1,4}\s+(.+)|(\d+(?:\.\d+){0,2})\.?\s+([A-Z\u4e00-\u9fff][^\n]{1,75})|"
    r"([一二三四五六七八九十]+、\s*[^\n]{1,50})|"
    r"(Abstract|Introduction|Background|Related\s+Work|Method(?:s|ology)?|"
    r"Experiments?|Results?|Discussion|Conclusion(?:s)?|Limitations?|References|"
    r"［?摘\s*要］?|引\s*言|方法|实验|结果|讨论|结论|局限性|参考文献))$"
)
FINDING_CUE_RE = re.compile(
    r"\b(?:we\s+(?:find|show|demonstrate|observe|propose|conclude|formulate|measure|obtain|extract|establish)|"
    r"results?\s+(?:show|indicate|suggest|reveal|confirm)|"
    r"outperforms?|achieves?|yields?|exhibits?|is\s+(?:measured|determined|extracted|demonstrated))\b|"
    r"结果表明|本文提出|实验证明|发现|认为|指出|论证了|表明",
    re.I,
)
DATA_CUE_RE = re.compile(
    r"\b(?:dataset|corpus|benchmark|GLUE|SQuAD|WMT\d+|MNLI|Wikipedia|BookCorpus|ImageNet|train(?:ing)?\s+(?:set|data)|samples?)\b|数据集|语料|样本|文献",
    re.I,
)
LIMIT_CUE_RE = re.compile(r"\b(?:limitation|however|caveat|future\s+work|fail(?:s|ed)?|restricted\s+to|cannot)\b|局限|不足|然而|未来工作", re.I)


def _find_inputs(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> list[Path]:
    found: list[Path] = []
    if explicit and explicit.is_file():
        found.append(explicit)
    for k in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            p = Path(v.strip())
            if not p.is_absolute():
                p = base_dir / p
            if p.is_file() and p not in found:
                found.append(p)
    if not found and base_dir.is_dir():
        for ext in ("*.pdf", "*.md", "*.txt"):
            for p in sorted(base_dir.glob(ext)):
                if p.name != "task.md" and p not in found:
                    found.append(p)
    return found


def _extract_pages(src: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    uncertainty: list[dict[str, Any]] = []
    if src.suffix.lower() != ".pdf":
        txt = src.read_text(encoding="utf-8", errors="replace")
        return [{"page": 1, "text": txt.strip()}], "plain_text", uncertainty
    try:
        import fitz

        doc = fitz.open(str(src))
        if doc.is_encrypted and doc.needs_pass:
            return [], "fitz", [{"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF."}]
        pages = []
        for i, p in enumerate(doc):
            w = float(p.rect.width or 1.0)
            blocks = [b for b in (p.get_text("blocks") or []) if len(b) >= 7 and b[6] == 0 and b[4].strip()]
            left = sorted([b for b in blocks if b[2] <= w * 0.54], key=lambda b: (b[1], b[0]))
            right = sorted([b for b in blocks if b[2] > w * 0.54], key=lambda b: (b[1], b[0]))
            ordered = left + right if (len(left) >= 2 and len(right) >= 2) else sorted(blocks, key=lambda b: (b[1], b[0]))
            raw = "\n".join(b[4].rstrip() for b in ordered) if ordered else (p.get_text("text") or "")
            pages.append({"page": i + 1, "text": re.sub(r"-\s*\n\s*", "", raw).strip()})
        return pages, "fitz", uncertainty
    except Exception:
        pass
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            parts = proc.stdout.split("\f")
            if parts and not parts[-1].strip():
                parts = parts[:-1]
            return [{"page": i + 1, "text": t.strip()} for i, t in enumerate(parts)], "pdftotext", uncertainty
    return [], "none", [{"page": None, "issue": "missing_backend", "detail": "No fitz or pdftotext available."}]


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
    PRL_RUNIN_RE = re.compile(r"^([A-Z][^\n]{3,75})\.\s*[—–-]{1,2}\s+(.+)$")
    for p in pages:
        pno = p["page"]
        for raw_ln in p["text"].splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            prl_m = PRL_RUNIN_RE.match(ln)
            if prl_m and len(prl_m.group(1).split()) <= 10:
                if cur["lines"] or cur["sec_id"] != "SEC_000":
                    sections.append(cur)
                cur = {
                    "sec_id": f"SEC_{len(sections) + 1:03d}",
                    "heading": prl_m.group(1).strip(),
                    "level": 1,
                    "page_start": pno,
                    "page_end": pno,
                    "lines": [{"page": pno, "text": prl_m.group(2).strip()}],
                }
                continue
            m = SECTION_RE.match(ln)
            if m and len(ln) <= 90:
                if cur["lines"] or cur["sec_id"] != "SEC_000":
                    sections.append(cur)
                heading = (m.group(1) or m.group(3) or m.group(4) or m.group(5) or ln).strip()
                num = m.group(2) or ""
                lvl = num.count(".") + 1 if num else 1
                cur = {
                    "sec_id": f"SEC_{len(sections) + 1:03d}",
                    "heading": ln if num else heading,
                    "level": lvl,
                    "page_start": pno,
                    "page_end": pno,
                    "lines": [],
                }
            else:
                cur["page_end"] = pno
                cur["lines"].append({"page": pno, "text": ln})
    if cur["lines"] or not sections:
        sections.append(cur)

    section_notes: list[dict[str, Any]] = []
    knowledge_points: list[dict[str, Any]] = []
    limitations_cues: list[str] = []
    findings_cues: list[str] = []
    data_cues: list[str] = []

    for sec in sections:
        sample_quotes = [x for x in sec["lines"][:3]]
        excerpt = " ".join(x["text"] for x in sample_quotes)[:280]
        section_notes.append(
            {
                "sec_id": sec["sec_id"],
                "heading": sec["heading"],
                "level": sec["level"],
                "page_start": sec["page_start"],
                "page_end": sec["page_end"],
                "summary": excerpt or "not_reported",
                "evidence_anchor": f"[[p.{sec['page_start']}]] {sec['heading']}",
                "evidence_quote": sample_quotes[0]["text"][:140] if sample_quotes else "",
            }
        )
        for item in sec["lines"]:
            t = item["text"]
            if DATA_CUE_RE.search(t) and len(data_cues) < 4 and len(t) >= 20:
                data_cues.append(f"[p.{item['page']}] {t[:160]}")
            if FINDING_CUE_RE.search(t) and len(knowledge_points) < 25 and len(t) >= 25:
                knowledge_points.append(
                    {
                        "kp_id": f"KP_{len(knowledge_points) + 1:03d}",
                        "concept_or_claim": t[:220],
                        "section": sec["heading"],
                        "page": item["page"],
                        "evidence_quote": t[:160],
                        "evidence_grade": "E1_explicit",
                        "verification_mode": "machine_verifiable",
                    }
                )
                if len(findings_cues) < 5:
                    findings_cues.append(f"[p.{item['page']}] {t[:180]}")
            if LIMIT_CUE_RE.search(t) and len(limitations_cues) < 5 and len(t) >= 20:
                limitations_cues.append(f"[p.{item['page']}] {t[:180]}")

    for idx, sn in enumerate(section_notes):
        sn["transition_to_next"] = (
            f"Leads into {section_notes[idx + 1]['sec_id']} ({section_notes[idx + 1]['heading']})"
            if idx + 1 < len(section_notes)
            else "end_of_document"
        )

    covered = sum(1 for p in pages if len(p["text"]) >= 20)
    paper_card = {
        "research_question": section_notes[0]["summary"] if section_notes else "not_reported",
        "data_and_materials": "; ".join(data_cues) if data_cues else "not_reported",
        "method_and_conditions": next((s["summary"] for s in section_notes if re.search(r"method|model|方法|approach", s["heading"], re.I)), "not_reported"),
        "main_findings": "; ".join(findings_cues) if findings_cues else "not_reported",
        "limitations": "; ".join(limitations_cues) if limitations_cues else "not_reported",
        "reusability_notes": "Structured section anchors and evidence_grade tags preserved.",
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
