#!/usr/bin/env python3
"""Inspect PDF inputs, probe container tools, and produce page-level triage JSON."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _pdf_common import (
    GREEK_MATH_RE,
    classify_page_text,
    detect_running_headers_footers,
    load_case_and_pdfs,
    probe_environment,
    run_pdfinfo,
)


def _detect_columns_fitz(page: Any) -> str:
    """Estimate single vs two-column layout from PyMuPDF text block geometry."""
    width = float(page.rect.width or 1.0)
    blocks = page.get_text("blocks") or []
    left_blocks = 0
    right_blocks = 0
    wide_blocks = 0
    for b in blocks:
        if len(b) < 7 or b[6] != 0:
            continue
        x0, _, x1, _, text = b[0], b[1], b[2], b[3], b[4]
        if len(text.strip()) < 20:
            continue
        if x0 < width * 0.35 and x1 > width * 0.65:
            wide_blocks += 1
        elif x1 <= width * 0.53:
            left_blocks += 1
        elif x0 >= width * 0.47:
            right_blocks += 1
    if left_blocks >= 2 and right_blocks >= 2:
        return "two_column"
    if wide_blocks >= 1 and (left_blocks + right_blocks) == 0:
        return "single_column"
    if left_blocks >= 1 and right_blocks >= 1:
        return "mixed"
    return "single_column"


def inspect_single_pdf(pdf_path: Path, env_info: dict[str, Any]) -> dict[str, Any]:
    """Triage one PDF file across pages."""
    py_libs = env_info["python_libs"]
    cli = env_info["cli_tools"]
    pdfinfo_data = run_pdfinfo(pdf_path)

    result: dict[str, Any] = {
        "pdf_path": str(pdf_path),
        "file_bytes": pdf_path.stat().st_size,
        "encrypted": bool(pdfinfo_data.get("encrypted", False)),
        "corrupted": False,
        "error": None,
        "backend": None,
        "page_count": pdfinfo_data.get("pages", 0),
        "layout_summary": "unknown",
        "class_counts": {},
        "repeated_headers_footers": [],
        "pages": [],
    }

    pages_raw_text: list[str] = []
    pages_extra: list[dict[str, Any]] = []

    if py_libs.get("fitz"):
        import fitz

        try:
            doc = fitz.open(str(pdf_path))
            if doc.is_encrypted and doc.needs_pass:
                result["encrypted"] = True
                result["error"] = "PDF requires a password (needs_pass=True)."
                return result
            result["backend"] = "fitz"
            result["page_count"] = len(doc)
            for idx, page in enumerate(doc, start=1):
                txt = page.get_text("text") or ""
                try:
                    imgs = page.get_image_info()
                    area = sum(
                        max(0.0, im["bbox"][2] - im["bbox"][0])
                        * max(0.0, im["bbox"][3] - im["bbox"][1])
                        for im in imgs
                    )
                    img_cov = min(area / max(page.rect.width * page.rect.height, 1.0), 1.0)
                except Exception:
                    img_cov = 0.0
                col_mode = _detect_columns_fitz(page)
                pages_raw_text.append(txt)
                pages_extra.append({"page": idx, "img_cov": img_cov, "layout": col_mode})
        except Exception as exc:
            result["corrupted"] = True
            result["error"] = f"PyMuPDF failed to open PDF: {exc}"
            return result
    elif cli.get("pdftotext"):
        proc = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 and not proc.stdout:
            result["corrupted"] = True
            result["error"] = f"pdftotext failed (rc={proc.returncode}): {proc.stderr.strip()}"
            return result
        result["backend"] = "pdftotext"
        split_pages = proc.stdout.split("\f")
        if split_pages and split_pages[-1].strip() == "":
            split_pages = split_pages[:-1]
        result["page_count"] = len(split_pages)
        for idx, txt in enumerate(split_pages, start=1):
            pages_raw_text.append(txt)
            pages_extra.append({"page": idx, "img_cov": 0.0, "layout": "unknown"})
    elif py_libs.get("pypdf") or py_libs.get("PyPDF2"):
        mod_name = "pypdf" if py_libs.get("pypdf") else "PyPDF2"
        mod = __import__(mod_name)
        try:
            reader = mod.PdfReader(str(pdf_path))
            if getattr(reader, "is_encrypted", False):
                result["encrypted"] = True
                result["error"] = "PDF is encrypted."
                return result
            result["backend"] = mod_name
            result["page_count"] = len(reader.pages)
            for idx, page in enumerate(reader.pages, start=1):
                txt = page.extract_text() or ""
                pages_raw_text.append(txt)
                pages_extra.append({"page": idx, "img_cov": 0.0, "layout": "unknown"})
        except Exception as exc:
            result["corrupted"] = True
            result["error"] = f"{mod_name} failed: {exc}"
            return result
    else:
        result["error"] = "No PDF text extraction backend available."
        return result

    pages_lines = [t.splitlines() for t in pages_raw_text]
    repeated_norms = detect_running_headers_footers(pages_lines)
    result["repeated_headers_footers"] = sorted(repeated_norms)

    cls_counter: Counter[str] = Counter()
    layout_counter: Counter[str] = Counter()
    for txt, extra in zip(pages_raw_text, pages_extra):
        cls, metrics = classify_page_text(txt, extra["img_cov"])
        cls_counter[cls] += 1
        layout_counter[extra["layout"]] += 1
        has_table_cue = bool(re.search(r"\bTable\s+\d+|表\s*\d+", txt))
        has_fig_cue = bool(re.search(r"\b(?:Figure|Fig\.)\s+\d+|图\s*\d+", txt))
        has_math = bool(GREEK_MATH_RE.search(txt))
        result["pages"].append(
            {
                "page": extra["page"],
                "class": cls,
                "layout": extra["layout"],
                "has_table_cue": has_table_cue,
                "has_figure_cue": has_fig_cue,
                "has_math_symbols": has_math,
                **metrics,
            }
        )

    result["class_counts"] = dict(cls_counter)
    if layout_counter:
        most_common_layout, _ = layout_counter.most_common(1)[0]
        if len(layout_counter) > 1 and "two_column" in layout_counter:
            result["layout_summary"] = "two_column_mixed"
        else:
            result["layout_summary"] = most_common_layout
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect PDF inputs and container environment.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pdf", type=Path, default=None, help="Optional explicit PDF path")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--resources-yaml", type=Path, default=Path("environment/resources.yaml"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    env_info = probe_environment(args.resources_yaml)
    case_data, pdfs, load_notes = load_case_and_pdfs(args.case_json, args.pdf)

    report: dict[str, Any] = {
        "case_id": case_data.get("case_id", ""),
        "case_json_found": args.case_json.is_file(),
        "output_contract_keys": list(case_data.get("output_contract", {}).keys())
        if isinstance(case_data.get("output_contract"), dict)
        else [],
        "environment": env_info,
        "load_notes": load_notes,
        "pdfs": [inspect_single_pdf(p, env_info) for p in pdfs],
    }

    out_path = args.work_dir / "triage.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote triage report to {out_path} (pdfs={len(pdfs)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
