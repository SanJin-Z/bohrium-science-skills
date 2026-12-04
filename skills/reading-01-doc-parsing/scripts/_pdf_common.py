#!/usr/bin/env python3
"""Shared utilities for Reading 01 PDF inspection, extraction, and verification."""

from __future__ import annotations

import importlib
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0002ffff]")
GARBAGE_OP_RE = re.compile(r"\b(?:Tj|Tw|Tc|Tf|Tm|Td|TD)\b")
GREEK_MATH_RE = re.compile(r"[α-ωΑ-Ω∑∏∫∂∇√∞≈≠≤≥±×÷∈∉⊂⊆∪∩∀∃→⇒⇔λσμθφψρΔΩ]")

PYTHON_MODULES = ("fitz", "pdfplumber", "pypdf", "PyPDF2", "pdfminer")
CLI_TOOLS = ("pdfinfo", "pdftotext", "pdftoppm", "tesseract", "ocrmypdf", "qpdf", "mutool")

# Fields supplied by deterministic parsing or the audit trail. Any additional
# output_contract field is treated as case-specific and needs a real answer.
STRUCTURED_RESULT_KEYS = frozenset({
    "document", "sections", "tables", "equations", "figures", "footnotes",
    "annotation_links", "references", "page_index", "evidence_index",
})
AUDIT_RESULT_KEYS = frozenset({
    "case_id", "status", "parse_status", "case_status", "sources", "uncertainty",
    "change_records", "case_questions", "missing_information", "evidence", "verification",
})


def case_questions(case_data: dict[str, Any]) -> list[str]:
    """Collect explicit case questions without inventing questions from field names."""
    questions: list[str] = []
    for key in ("question", "questions", "task", "prompt", "instruction", "instructions"):
        value = case_data.get(key)
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, str) and item.strip():
                questions.append(item.strip())
            elif isinstance(item, dict):
                for subkey in ("question", "prompt", "instruction"):
                    if isinstance(item.get(subkey), str) and item[subkey].strip():
                        questions.append(item[subkey].strip())
                        break
    return list(dict.fromkeys(questions))


def normalize_output_contract(raw_contract: Any) -> dict[str, Any]:
    """Normalize dict, list, or {"fields": [...]} output_contract specifications."""
    if isinstance(raw_contract, dict):
        fields = raw_contract.get("fields")
        if isinstance(fields, list) and len(raw_contract) <= 2:
            out: dict[str, Any] = {}
            for item in fields:
                if isinstance(item, str) and item.strip():
                    out[item.strip()] = ""
                elif isinstance(item, dict):
                    key = item.get("name") or item.get("key") or item.get("field")
                    if isinstance(key, str) and key.strip():
                        out[key.strip()] = ""
            if out:
                return out
        return raw_contract
    if isinstance(raw_contract, list):
        out = {}
        for item in raw_contract:
            if isinstance(item, str) and item.strip():
                out[item.strip()] = ""
            elif isinstance(item, dict):
                key = item.get("name") or item.get("key") or item.get("field")
                if isinstance(key, str) and key.strip():
                    out[key.strip()] = ""
        return out
    return {}


def case_specific_fields(contract: Any) -> list[str]:
    """Return contract fields that deterministic parsing must not auto-answer."""
    norm = normalize_output_contract(contract)
    return [
        key for key in norm
        if key not in STRUCTURED_RESULT_KEYS and key not in AUDIT_RESULT_KEYS
    ]


def empty_value(value: Any) -> bool:
    """Treat null and empty containers/strings as unfilled, preserving 0 and False."""
    return value is None or value == "" or value == [] or value == {}


def is_cjk(ch: str) -> bool:
    return bool(CJK_RE.match(ch))


def probe_environment(resources_yaml: Path | None = None) -> dict[str, Any]:
    """Probe available Python PDF libraries, CLI tools, and optional resources.yaml."""
    py_libs: dict[str, bool] = {}
    for mod in PYTHON_MODULES:
        try:
            importlib.import_module(mod)
            py_libs[mod] = True
        except Exception:
            py_libs[mod] = False

    cli: dict[str, str | None] = {tool: shutil.which(tool) for tool in CLI_TOOLS}

    resources_text = None
    if resources_yaml and resources_yaml.is_file():
        try:
            resources_text = resources_yaml.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            resources_text = None

    return {
        "python_libs": py_libs,
        "cli_tools": cli,
        "resources_yaml_found": bool(resources_text),
        "resources_yaml_preview": resources_text,
    }


def _collect_pdf_candidates(obj: Any, found: list[str]) -> None:
    if isinstance(obj, str):
        if obj.lower().endswith(".pdf"):
            found.append(obj)
    elif isinstance(obj, dict):
        for key in ("pdf_path", "input_pdf", "pdf", "file_path", "document_path", "source_pdf"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                found.append(val.strip())
        for v in obj.values():
            _collect_pdf_candidates(v, found)
    elif isinstance(obj, list):
        for item in obj:
            _collect_pdf_candidates(item, found)


def load_case_and_pdfs(
    case_json: Path | None,
    explicit_pdf: Path | None = None,
) -> tuple[dict[str, Any], list[Path], list[str]]:
    """Load case.json and resolve PDF input file(s) without fabricating missing paths."""
    case_data: dict[str, Any] = {}
    notes: list[str] = []

    if case_json and case_json.is_file():
        try:
            case_data = json.loads(case_json.read_text(encoding="utf-8"))
        except Exception as exc:
            notes.append(f"Failed to parse case.json ({case_json}): {exc}")

    candidates: list[Path] = []
    if explicit_pdf:
        candidates.append(explicit_pdf)

    raw_paths: list[str] = []
    if case_data:
        _collect_pdf_candidates(case_data, raw_paths)

    base_dir = case_json.parent if case_json else Path(".")
    for raw in raw_paths:
        p = Path(raw)
        if not p.is_absolute():
            rel = base_dir / p
            if rel.exists():
                p = rel
            elif Path("/input") / p != rel and (Path("/input") / p).exists():
                p = Path("/input") / p
        candidates.append(p)

    # Fallback: scan case_json directory for PDFs if none specified explicitly
    if not candidates and base_dir.is_dir():
        for p in sorted(base_dir.rglob("*.pdf")):
            candidates.append(p)

    resolved: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        if p.is_file():
            resolved.append(p)
        else:
            notes.append(f"Declared PDF path not found on disk: {p}")

    return case_data, resolved, notes


def classify_page_text(text: str, img_cov: float = 0.0) -> tuple[str, dict[str, Any]]:
    """Classify a PDF page's text layer quality."""
    stripped = text.strip()
    chars = len(stripped)
    cjk_count = sum(1 for c in text if is_cjk(c))
    tokens = text.split()
    any_cjk_tokens = sum(1 for t in tokens if any(is_cjk(c) for c in t))
    short_cjk_tokens = sum(
        1 for t in tokens if t and len(t) <= 2 and all(is_cjk(c) for c in t)
    )
    cjk_spaced = (short_cjk_tokens / any_cjk_tokens) if any_cjk_tokens else 0.0

    alnum = sum(1 for c in text if c.isalnum() or is_cjk(c) or c.isspace())
    alnum_ratio = alnum / max(len(text), 1)
    garble_ops = len(GARBAGE_OP_RE.findall(text))
    repl_chars = text.count("\ufffd")

    issues: list[str] = []
    if chars < 10 and img_cov < 0.05:
        cls = "blank"
    elif chars < 10:
        cls = "image_only"
    elif chars < 40:
        cls = "sparse_text"
    elif garble_ops > 5 or alnum_ratio < 0.55 or repl_chars > 5:
        cls = "garbled_text"
        if garble_ops > 5:
            issues.append(f"pdf_ops={garble_ops}")
        if alnum_ratio < 0.55:
            issues.append(f"alnum_ratio={alnum_ratio:.2f}")
        if repl_chars > 5:
            issues.append(f"replacement_chars={repl_chars}")
    elif cjk_count > 50 and cjk_spaced > 0.45:
        cls = "garbled_text"
        issues.append(f"cjk_spaced={cjk_spaced:.2f}")
    else:
        cls = "native_text"
        if img_cov > 0.60 and chars < 600:
            issues.append("scan_with_thin_text_layer")

    metrics = {
        "chars": chars,
        "cjk_chars": cjk_count,
        "alnum_ratio": round(alnum_ratio, 3),
        "img_coverage": round(img_cov, 3),
        "garble_ops": garble_ops,
        "cjk_spaced_ratio": round(cjk_spaced, 3),
        "issues": issues,
    }
    return cls, metrics


def detect_running_headers_footers(pages_lines: list[list[str]]) -> set[str]:
    """Find normalized header/footer lines repeating across >=3 pages."""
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
            norm = re.sub(r"\d+", "#", ln)
            if norm not in seen_on_page:
                seen_on_page.add(norm)
                norm_counts[norm] += 1
    threshold = max(3, len(pages_lines) // 3)
    return {norm for norm, cnt in norm_counts.items() if cnt >= threshold}


def run_pdfinfo(pdf_path: Path) -> dict[str, Any]:
    """Run pdfinfo if available and parse page count & encryption."""
    if not shutil.which("pdfinfo"):
        return {}
    proc = subprocess.run(
        ["pdfinfo", str(pdf_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    out = proc.stdout + "\n" + proc.stderr
    info: dict[str, Any] = {"returncode": proc.returncode, "raw": out[:1500]}
    m_pages = re.search(r"Pages:\s+(\d+)", out)
    if m_pages:
        info["pages"] = int(m_pages.group(1))
    m_enc = re.search(r"Encrypted:\s+(\S+)", out)
    if m_enc:
        info["encrypted"] = m_enc.group(1).lower().startswith("yes")
    return info


def normalize_for_match(text: str) -> str:
    """Normalize whitespace, sub/superscript markers, and soft hyphens for anchor verification."""
    text = text.replace("-\n", "")
    text = re.sub(r"[\^_]\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()
