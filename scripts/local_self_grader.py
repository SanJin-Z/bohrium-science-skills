#!/usr/bin/env python3
"""Auditable local self-grader & Harbor trace-gate simulator for Bohrium Period 1 Skills.

Scores all 10 skills on the official 100-point rubric (+5 GitHub bonus for Reading #1-#5),
audits ARM/raw submission traces against harbor_x_trace_gate30_full70_v2 criteria, runs two
negative-control sanity checks on the grader itself, and emits human-calibration reports at:
  - sandbox/self_grade_report.json
  - sandbox/self_grade_report.md
"""

from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
TASKS_DIR = ROOT / "tasks"
SANDBOX_DIR = ROOT / "sandbox"
BM_DIR = SANDBOX_DIR / "benchmarks"
RUNS_DIR = SANDBOX_DIR / "self_grade_runs"

sys.path.insert(0, str(ROOT / "scripts"))
from check_skill_bundle import SECRET_PATTERNS, parse_yaml_frontmatter, validate_skill_dir  # type: ignore

STDLIB_NAMES = getattr(sys, "stdlib_module_names", set()) | {
    "__future__", "argparse", "collections", "csv", "datetime", "functools", "hashlib",
    "html", "importlib", "io", "itertools", "json", "logging", "math", "os", "pathlib",
    "re", "shutil", "statistics", "string", "subprocess", "sys", "tempfile", "textwrap",
    "time", "typing", "unicodedata", "urllib", "xml", "zipfile",
}

CHALLENGES: list[dict[str, Any]] = [
    {"skill": "reading-01-doc-parsing", "slug": "product-arena-08-3027d350", "short": "reading-01", "github_bonus": True},
    {"skill": "reading-03-translation", "slug": "product-arena-01-5a9928c1", "short": "reading-03", "github_bonus": True},
    {"skill": "reading-10-structured-notes", "slug": "product-arena-06-6d8cf72b", "short": "reading-10", "github_bonus": True},
    {"skill": "reading-14-nanopublication", "slug": "product-arena-09-0e8befd4", "short": "reading-14", "github_bonus": True},
    {"skill": "reading-15-knowledge-graph", "slug": "product-arena-10-760d1a0b", "short": "reading-15", "github_bonus": True},
    {"skill": "writing-02-polishing", "slug": "product-arena-02-7051d92d", "short": "writing-02", "github_bonus": False},
    {"skill": "writing-04-citations", "slug": "product-arena-03-429cc14d", "short": "writing-04", "github_bonus": False},
    {"skill": "writing-08-intro-related", "slug": "product-arena-04-4b82ad21", "short": "writing-08", "github_bonus": False},
    {"skill": "writing-09-methods-exp", "slug": "product-arena-05-64faa4a2", "short": "writing-09", "github_bonus": False},
    {"skill": "writing-13-latex", "slug": "product-arena-07-865de7e4", "short": "writing-13", "github_bonus": False},
]

NON_STDLIB_RE = re.compile(r"^\s*(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
LOCAL_PATH_PATTERNS = [
    re.compile(r"(?<![A-Za-z0-9_])/Users/[A-Za-z0-9_.-]+"),
    re.compile(r"[A-Za-z]:\\\\Users\\\\[A-Za-z0-9_.-]+"),
]
OFFICIAL_ARM_STEP_TYPES = ("thought", "tool_call", "tool_result", "artifact", "decision", "error", "observation")


def run_py(script: Path, args: list[str], timeout: int = 120) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "-B", str(script), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def prep_dir(name: str) -> tuple[Path, Path, Path]:
    base = RUNS_DIR / name
    if base.exists():
        shutil.rmtree(base)
    inp, wrk, out = base / "input", base / "work", base / "output"
    inp.mkdir(parents=True, exist_ok=True)
    wrk.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    return inp, wrk, out


def wjson(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load_official_scoring_meta(slug: str) -> dict[str, Any]:
    cj = TASKS_DIR / slug / "challenge.json"
    if not cj.is_file():
        return {"strategy": "missing", "grader_name": None, "formula_summary": "", "expected_artifacts": []}
    data = json.loads(cj.read_text(encoding="utf-8"))
    sc = data.get("scoring") or {}
    return {
        "strategy": sc.get("strategy", "unknown"),
        "grader_name": sc.get("grader_name"),
        "formula_summary": sc.get("formula_summary", ""),
        "expected_artifacts": sc.get("expected_artifacts", []),
        "title_zh": data.get("title_zh") or data.get("title") or slug,
    }


def check_url_live(url: str, cache: dict[str, tuple[bool, str]]) -> tuple[bool, str]:
    if url in cache:
        return cache[url]
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "bohrium-self-grader/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            ok = 200 <= resp.status < 400
            cache[url] = (ok, f"HTTP {resp.status}")
    except urllib.error.HTTPError as e:
        cache[url] = (False, f"HTTP {e.code}")
    except Exception as e:
        cache[url] = (False, f"ERR {e}")
    return cache[url]


def inspect_skill_static(skill_dir: Path, github_bonus: bool, check_urls: bool, url_cache: dict[str, tuple[bool, str]]) -> dict[str, Any]:
    """Static inspection for invocation, docs, reusability, stability compliance, and GitHub bonus."""
    bundle = validate_skill_dir(skill_dir, require_github_url=False, ignore_junk=False)
    skill_md = skill_dir / "SKILL.md"
    md_text = skill_md.read_text(encoding="utf-8", errors="replace") if skill_md.is_file() else ""
    md_lines = len(md_text.splitlines())
    fm, fm_errs = parse_yaml_frontmatter(md_text) if md_text else ({}, ["Missing SKILL.md"])

    has_non_trigger = bool(re.search(r"(?:When\s+NOT\s+to\s+Use|Do\s+NOT\s+trigger|Trigger\s+discipline|不适用|切勿触发)", md_text, re.I))
    has_trigger = bool(re.search(r"(?:When\s+to\s+Use|Trigger|适用场景|触发)", md_text, re.I))

    scripts_dir = skill_dir / "scripts"
    py_files = sorted(scripts_dir.glob("*.py")) if scripts_dir.is_dir() else []
    help_ok = True
    help_tested = 0
    for pf in py_files:
        if pf.name.startswith("_"):
            continue
        help_tested += 1
        rc, _ = run_py(pf, ["--help"], timeout=15)
        if rc != 0:
            help_ok = False

    # Reusability & secret scan across all files
    local_path_hits: list[str] = []
    unguarded_imports: list[str] = []
    secret_hits: list[str] = []
    local_mod_names = {pf.stem for pf in py_files}

    for f in sorted(skill_dir.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts or f.name in (".DS_Store", "Thumbs.db"):
            continue
        rel = str(f.relative_to(skill_dir))
        txt = f.read_text(encoding="utf-8", errors="replace")
        for lp in LOCAL_PATH_PATTERNS:
            if lp.search(txt):
                local_path_hits.append(rel)
        for sp in SECRET_PATTERNS:
            if sp.search(txt):
                secret_hits.append(rel)
        if f.suffix == ".py":
            # Check top-level non-try imports (lines with 0 indentation)
            for ln in txt.splitlines():
                if not ln or ln[0].isspace() or ln.startswith("#"):
                    continue
                m = NON_STDLIB_RE.match(ln)
                if m:
                    mod = m.group(1)
                    if mod not in STDLIB_NAMES and mod not in local_mod_names and not mod.startswith("_"):
                        unguarded_imports.append(f"{rel}:{mod}")

    refs_dir = skill_dir / "references"
    ex_dir = skill_dir / "examples"
    ref_files = [str(p.relative_to(skill_dir)) for p in sorted(refs_dir.glob("*")) if p.is_file() and p.stat().st_size > 20] if refs_dir.is_dir() else []
    ex_files = [str(p.relative_to(skill_dir)) for p in sorted(ex_dir.glob("*")) if p.is_file() and p.stat().st_size > 20] if ex_dir.is_dir() else []

    gh_score = 0.0
    gh_detail = "not_applicable"
    if github_bonus:
        gh_file = skill_dir / "GITHUB_URL.txt"
        if not gh_file.is_file():
            gh_detail = "missing GITHUB_URL.txt"
        else:
            lines = [ln.strip() for ln in gh_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            if lines and lines[0].startswith("https://github.com/"):
                gh_score += 2.5
                if check_urls:
                    ok_u, status_u = check_url_live(lines[0], url_cache)
                    if ok_u:
                        gh_score += 2.5
                        gh_detail = f"valid + live ({status_u}): {lines[0]}"
                    else:
                        gh_detail = f"valid format but unreachable ({status_u}): {lines[0]}"
                else:
                    gh_score += 2.5
                    gh_detail = f"valid format (live check skipped): {lines[0]}"
            else:
                gh_detail = f"invalid GITHUB_URL.txt content: {lines!r}"

    return {
        "bundle_ok": bundle.get("ok", False),
        "bundle_errors": bundle.get("errors", []),
        "file_count": bundle.get("file_count", 0),
        "total_bytes": bundle.get("total_bytes", 0),
        "frontmatter_ok": bool(fm.get("name") and fm.get("description") and not fm_errs),
        "skill_md_lines": md_lines,
        "has_trigger": has_trigger,
        "has_non_trigger": has_non_trigger,
        "help_ok": help_ok and help_tested > 0,
        "local_path_hits": sorted(set(local_path_hits)),
        "unguarded_imports": sorted(set(unguarded_imports)),
        "secret_hits": sorted(set(secret_hits)),
        "ref_files": ref_files,
        "ex_files": ex_files,
        "github_bonus_score": round(gh_score, 2),
        "github_detail": gh_detail,
    }


def evaluate_skill_functional(skill: str) -> dict[str, Any]:
    """Execute each skill on fresh benchmark/adversarial inputs and inspect outputs independently."""
    t0 = time.monotonic()
    sk = SKILLS_DIR / skill / "scripts"
    deductions: list[str] = []
    highlights: list[str] = []
    spot_evidence: dict[str, Any] = {}
    blind_spots: list[str] = []

    comp_score = 0.0
    corr_score = 0.0
    completeness_score = 0.0
    verif_score = 0.0
    qual_gain = 0.0
    verif_gain = 0.0
    new_cap = 0.0
    method_imp = 0.0
    innov_ev = 0.0
    stability_extra = 0.0
    exc_score = 0.0

    if skill == "reading-01-doc-parsing":
        # 1. Real Bi2Te3 physics/materials paper
        inp, wrk, out = prep_dir("r01_bi2te3")
        pdf = BM_DIR / "arxiv_2611_34847" / "paper.pdf"
        wjson(inp / "case.json", {"case_id": "sg_r01_bi2te3", "pdf_path": str(pdf), "output_contract": {"case_id": "", "document": {}, "sections": [], "tables": [], "equations": [], "footnotes": [], "references": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        rc1, _ = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
        rc2, _ = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc3, out_v = run_py(sk / "verify_result.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        vrep = json.loads(out_v) if out_v.strip().startswith("{") else {}

        # 2. PRL run-in headings
        inp_p, wrk_p, out_p = prep_dir("r01_prl")
        wjson(inp_p / "case.json", {"case_id": "sg_r01_prl", "pdf_path": str(BM_DIR / "arxiv_2611_34916" / "paper.pdf")})
        run_py(sk / "inspect_pdf.py", ["--case-json", str(inp_p / "case.json"), "--work-dir", str(wrk_p)])
        run_py(sk / "extract_pdf.py", ["--case-json", str(inp_p / "case.json"), "--work-dir", str(wrk_p), "--output-dir", str(out_p)])
        res_p = json.loads((out_p / "result.json").read_text(encoding="utf-8")) if (out_p / "result.json").is_file() else {}

        # 3. Torture encrypted + OCR raster scan
        inp_e, wrk_e, out_e = prep_dir("r01_enc")
        wjson(inp_e / "case.json", {"case_id": "sg_r01_enc", "pdf_path": str(BM_DIR / "torture" / "encrypted_locked.pdf")})
        rc_e1, _ = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp_e / "case.json"), "--work-dir", str(wrk_e)])
        rc_e2, msg_e2 = run_py(sk / "extract_pdf.py", ["--case-json", str(inp_e / "case.json"), "--work-dir", str(wrk_e), "--output-dir", str(out_e)])
        res_e = json.loads((out_e / "result.json").read_text(encoding="utf-8")) if (out_e / "result.json").is_file() else {}

        inp_o, wrk_o, out_o = prep_dir("r01_ocr")
        scan_pdf = inp_o / "scan.pdf"
        subprocess.run([sys.executable, "-B", "-c", f"import fitz\nd1=fitz.open();p1=d1.new_page();p1.insert_text((72,100),'OCR Verification Header',fontsize=18);p1.insert_text((72,140),'Conductivity 1.25 S/m at 300 K.',fontsize=14);px=p1.get_pixmap(dpi=150);d2=fitz.open();p2=d2.new_page();p2.insert_image(p2.rect,pixmap=px);d2.save({str(scan_pdf)!r})"], check=True)
        wjson(inp_o / "case.json", {"case_id": "sg_r01_ocr", "pdf_path": str(scan_pdf)})
        run_py(sk / "inspect_pdf.py", ["--case-json", str(inp_o / "case.json"), "--work-dir", str(wrk_o)])
        run_py(sk / "extract_pdf.py", ["--case-json", str(inp_o / "case.json"), "--work-dir", str(wrk_o), "--output-dir", str(out_o)])
        pages_o = json.loads((wrk_o / "pages.json").read_text(encoding="utf-8")).get("pages", []) if (wrk_o / "pages.json").is_file() else []
        ocr_ok = bool(pages_o) and "tesseract_ocr" in str(pages_o[0].get("extraction_source", "")) and "Conductivity" in pages_o[0].get("text", "")

        # 4. Chinese two-column check (must not swallow long body prose into authors_affiliations)
        inp_zh, wrk_zh, out_zh = prep_dir("r01_zh")
        wjson(inp_zh / "case.json", {"case_id": "sg_r01_zh", "pdf_path": str(BM_DIR / "local_zh_twocol.pdf")})
        run_py(sk / "inspect_pdf.py", ["--case-json", str(inp_zh / "case.json"), "--work-dir", str(wrk_zh)])
        run_py(sk / "extract_pdf.py", ["--case-json", str(inp_zh / "case.json"), "--work-dir", str(wrk_zh), "--output-dir", str(out_zh)])
        res_zh = json.loads((out_zh / "result.json").read_text(encoding="utf-8")) if (out_zh / "result.json").is_file() else {}
        zh_affs = res_zh.get("document", {}).get("authors_affiliations", [])
        zh_abs = res_zh.get("document", {}).get("abstract", "")
        zh_secs = [s.get("heading", "") for s in res_zh.get("sections", [])]
        zh_no_prose_leak = (
            all(len(a) < 80 for a in zh_affs)
            and any("韩彩英" in a for a in zh_affs)
            and not any("第32" in a or "Vol" in a for a in zh_affs)
            and len(zh_abs) >= 80
            and "神性世界观" in zh_abs
            and any("一" in h for h in zh_secs)
            and not any("2015 年12 月" in h or "13 世纪" in h for h in zh_secs)
        )

        # Deep quality assertions exposed by side-by-side HTML visual audit
        pages_bi = json.loads((wrk / "pages.json").read_text(encoding="utf-8")).get("pages", []) if (wrk / "pages.json").is_file() else []
        bi_full_txt = "\n".join(p.get("text", "") for p in pages_bi)
        bi_affs = " ".join(res.get("document", {}).get("authors_affiliations", []))
        bi_fig7 = [f for f in res.get("figures", []) if f.get("id") == "FIG_007"]
        bi_fn = res.get("footnotes", [])
        has_sub_sup = ("Bi_{2}Te_{3}" in bi_full_txt) and ("^{1" in bi_full_txt) and ("Bi_{2}Te_{3}" in res.get("document", {}).get("title", ""))
        has_abs = len(res.get("document", {}).get("abstract", "")) >= 1000 and ("Leonarde N. Rodrigues" in bi_affs)
        no_diag_tables = all(t.get("page") != 2 for t in res.get("tables", [])) and not any("Sample Description" in str(f.get("text", "")) for f in bi_fn)
        no_truncated_caps = (not any(str(s.get("heading", "")).rstrip().endswith((" OF", " THE")) for s in res.get("sections", []))) and bool(bi_fig7) and len(bi_fig7[0].get("caption", "")) >= 40
        has_refs = len(res.get("references", [])) >= 20 and len(res_p.get("references", [])) >= 20
        has_fn = len(res.get("footnotes", [])) >= 1 and not any("[1] Christian" in str(f.get("text", "")) for f in res_p.get("footnotes", []))
        has_links = len(res.get("annotation_links", [])) >= 10

        contract_ok = all(k in res for k in ("case_id", "document", "sections", "tables", "equations", "footnotes", "references", "status", "sources", "uncertainty", "change_records"))
        comp_score = 15.0 if (rc1 == 0 and rc2 == 0 and rc3 == 0 and contract_ok) else 8.0
        title_ok = "bi" in res.get("document", {}).get("title", "").lower() and "epitaxial" in res.get("document", {}).get("title", "").lower()
        prl_sec_ok = len(res_p.get("sections", [])) >= 4
        affil_ok = len(res.get("document", {}).get("authors_affiliations", [])) >= 1 and zh_no_prose_leak
        hit_ok = vrep.get("anchor_hit_rate", 0) >= 0.95
        deep_checks = {
            "sub_sup_markup": has_sub_sup,
            "unheaded_abstract": has_abs,
            "no_p2_diagram_tables": no_diag_tables,
            "no_truncated_caps_heading": no_truncated_caps,
            "unheaded_references": has_refs,
            "p1_footnotes": has_fn,
            "annotation_links": has_links,
            "zh_clean_authors": zh_no_prose_leak,
        }
        passed_deep = sum(1 for v in deep_checks.values() if v)
        corr_score = round(
            (3.0 if title_ok else 0.0)
            + (3.0 if prl_sec_ok else 0.0)
            + (2.0 if (hit_ok and ocr_ok) else 0.0)
            + 7.0 * (passed_deep / len(deep_checks)),
            2,
        )
        for dk, dv in deep_checks.items():
            if not dv:
                deductions.append(f"Correctness: failed deep check `{dk}` on real benchmark.")
        completeness_score = 4.0
        deductions.append("Completeness (-1.0): cross-page merged-cell table HTML/grid reconstruction relies on caption/LLM guidance rather than deterministic full grid cell recovery.")
        verif_score = 5.0 if (hit_ok and all(k in res for k in ("status", "sources", "uncertainty", "change_records"))) else 3.0
        qual_gain = 15.0 if (prl_sec_ok and ocr_ok and has_sub_sup and no_diag_tables and has_abs) else 10.0
        verif_gain = 5.0 if rc3 == 0 else 2.5
        new_cap = 5.0 if (ocr_ok and prl_sec_ok and has_sub_sup) else 3.5
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0 if (rc_e1 == 0 and "Traceback" not in msg_e2) else 0.0
        exc_score = 3.0 if (rc_e2 != 0 and res_e.get("status") == "failed" and res_e.get("uncertainty")) else 1.5
        highlights.append(f"Bi2Te3 sub_sup={has_sub_sup}, abs={has_abs}, refs={len(res.get('references', []))}, fns={len(res.get('footnotes', []))}, links={len(res.get('annotation_links', []))}, tables_p2_filtered={no_diag_tables}, PRL_sections={len(res_p.get('sections', []))}, ocr_ok={ocr_ok}")
        spot_evidence = {
            "title": res.get("document", {}).get("title"),
            "abstract_preview": res.get("document", {}).get("abstract", "")[:140],
            "authors_affiliations_sample": res.get("document", {}).get("authors_affiliations", [])[:3],
            "annotation_links_sample": res.get("annotation_links", [])[:3],
            "footnotes_count": len(res.get("footnotes", [])),
            "references_count": len(res.get("references", [])),
            "deep_checks": deep_checks,
            "anchor_hit_rate": vrep.get("anchor_hit_rate"),
            "ocr_extracted_text": pages_o[0].get("text", "")[:100] if pages_o else "",
        }
        blind_spots.extend([
            "Inspect `tables` entries in `r01_bio_rna`: check whether Row 0 with numeric data is properly flagged with `header_uncertain=True`.",
            "Check `annotation_links` accuracy between author superscripts `^{1, a)}` and `1) Instituto...` / `a) Electronic mail...`.",
        ])

    elif skill == "reading-03-translation":
        inp, wrk, out = prep_dir("r03_main")
        pdf = BM_DIR / "arxiv_2611_34916" / "paper.pdf"
        wjson(inp / "case.json", {"case_id": "sg_r03", "pdf_path": str(pdf), "output_contract": {"case_id": "", "bilingual_pairs": [], "glossary": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        rc1, _ = run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, out_v = run_py(sk / "verify_translation.py", ["--case-json", str(inp / "case.json"), "--segments-json", str(wrk / "segments.json"), "--glossary", str(wrk / "glossary_draft.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        segs = json.loads((wrk / "segments.json").read_text(encoding="utf-8")) if (wrk / "segments.json").is_file() else []

        # Real Bi2Te3 + Chinese two-column checks
        inp_b, wrk_b, out_b = prep_dir("r03_bi2te3")
        wjson(inp_b / "case.json", {"case_id": "sg_r03_bi", "pdf_path": str(BM_DIR / "arxiv_2611_34847" / "paper.pdf")})
        run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp_b / "case.json"), "--work-dir", str(wrk_b), "--output-dir", str(out_b)])
        segs_b = json.loads((wrk_b / "segments.json").read_text(encoding="utf-8")) if (wrk_b / "segments.json").is_file() else []
        gloss_b = json.loads((wrk_b / "glossary_draft.json").read_text(encoding="utf-8")) if (wrk_b / "glossary_draft.json").is_file() else []

        inp_z, wrk_z, out_z = prep_dir("r03_zh")
        wjson(inp_z / "case.json", {"case_id": "sg_r03_zh", "pdf_path": str(BM_DIR / "local_zh_twocol.pdf")})
        run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp_z / "case.json"), "--work-dir", str(wrk_z), "--output-dir", str(out_z)])
        segs_z = json.loads((wrk_z / "segments.json").read_text(encoding="utf-8")) if (wrk_z / "segments.json").is_file() else []
        gloss_z = json.loads((wrk_z / "glossary_draft.json").read_text(encoding="utf-8")) if (wrk_z / "glossary_draft.json").is_file() else []
        zh_ok = (12 <= len(segs_z) <= 100) and any(g["term"] == "理性世界观" for g in gloss_z)
        bi_ok = len(gloss_b) >= 5 and any(s.get("is_reference") for s in segs_b)

        # Cross-page join test
        inp_c, wrk_c, out_c = prep_dir("r03_cp")
        cp_pdf = inp_c / "cp.pdf"
        subprocess.run([sys.executable, "-B", "-c", f"import fitz\nd=fitz.open();p1=d.new_page();p1.insert_text((72,100),'1 Introduction');p1.insert_text((72,140),'Quantum Metrology measures phase shifts under cryogenic');p2=d.new_page();p2.insert_text((72,100),'conditions below 4.2 K.');d.save({str(cp_pdf)!r})"], check=True)
        wjson(inp_c / "case.json", {"case_id": "sg_r03_cp", "pdf_path": str(cp_pdf)})
        run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp_c / "case.json"), "--work-dir", str(wrk_c), "--output-dir", str(out_c)])
        segs_c = json.loads((wrk_c / "segments.json").read_text(encoding="utf-8")) if (wrk_c / "segments.json").is_file() else []
        cp_ok = any(s.get("cross_page_joined") and s.get("page_range") == [1, 2] for s in segs_c)

        # Adversarial strict trap
        wjson(wrk / "adv_s.json", [{"seg_id": "S1"}])
        gloss = [{"term": "Quantum Fisher Information", "acronym": "QFI", "target_term": "量子费希尔信息", "locked": True}]
        wjson(wrk / "adv_g.json", gloss)
        wjson(out / "adv_r.json", {"case_id": "sg_r03", "status": "completed", "sources": [{"path": "x"}], "uncertainty": [], "change_records": [{"step": "x"}], "glossary": gloss, "bilingual_pairs": [{"seg_id": "S1", "page": 1, "section": "M", "source_text": "Quantum Fisher Information on Bi2Te3 reaches 1.2e-5 and does not decay (Devlin et al., 2019).", "target_text": "量子信息达到了很高水平并且发生了衰减。"}]})
        rc_adv, out_adv = run_py(sk / "verify_translation.py", ["--case-json", str(inp / "case.json"), "--segments-json", str(wrk / "adv_s.json"), "--glossary", str(wrk / "adv_g.json"), "--result", str(out / "adv_r.json"), "--strict"])
        rep_adv = json.loads(out_adv) if out_adv.strip().startswith("{") else {}
        issues = {i["issue"] for i in rep_adv.get("invariant_issues", [])}
        trap_ok = rc_adv != 0 and {"missing_numbers", "missing_chemical_or_formula_tokens", "missing_citations", "negation_check_needed"} <= issues

        comp_score = 15.0 if (rc1 == 0 and rc2 == 0 and len(segs) >= 20 and zh_ok and bi_ok) else 8.0
        corr_score = (5.0 if cp_ok else 0.0) + (5.0 if trap_ok else 0.0) + (5.0 if (len(res.get("glossary", [])) >= 3 and bi_ok and zh_ok) else 2.5)
        completeness_score = 4.5
        deductions.append("Completeness (-0.5): script generates `[TRANSLATION_PENDING]` scaffolds + deterministic term/invariant auditing, while idiomatic prose translation is delegated to the runtime DeepSeek agent.")
        verif_score = 5.0
        qual_gain = 14.0 if (cp_ok and trap_ok) else 9.0
        verif_gain = 5.0 if trap_ok else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        # Empty input exception test
        inp_empty, wrk_empty, out_empty = prep_dir("r03_empty")
        wjson(inp_empty / "case.json", {"case_id": "sg_r03_e"})
        rc_em, msg_em = run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp_empty / "case.json"), "--work-dir", str(wrk_empty), "--output-dir", str(out_empty)])
        res_em = json.loads((out_empty / "result.json").read_text(encoding="utf-8")) if (out_empty / "result.json").is_file() else {}
        exc_score = 3.0 if (rc_em != 0 and res_em.get("status") == "failed" and "Traceback" not in msg_em) else 1.5
        highlights.append(f"segs={len(segs)}, glossary={len(res.get('glossary', []))}, cp_join={cp_ok}, adv_issues={sorted(issues)}")
        spot_evidence = {"segments_count": len(segs), "glossary_sample": res.get("glossary", [])[:3], "cross_page_joined": cp_ok, "adv_caught": sorted(issues)}
        blind_spots.append("Verify `verify_translation.py` Chinese negation matching when source/target reorder clauses or use double negation.")

    elif skill == "reading-10-structured-notes":
        inp, wrk, out = prep_dir("r10_main")
        pdf = BM_DIR / "arxiv_2611_34847" / "paper.pdf"
        wjson(inp / "case.json", {"case_id": "sg_r10", "pdf_path": str(pdf), "output_contract": {"case_id": "", "reading_coverage": {}, "section_notes": [], "paper_card": {}, "knowledge_points": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        rc1, _ = run_py(sk / "structure_paper.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, out_v = run_py(sk / "verify_notes.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        vrep = json.loads(out_v) if out_v.strip().startswith("{") else {}

        # Chinese twocol check
        inp_z, wrk_z, out_z = prep_dir("r10_zh")
        wjson(inp_z / "case.json", {"case_id": "sg_r10_zh", "pdf_path": str(BM_DIR / "local_zh_twocol.pdf")})
        rc_z1, _ = run_py(sk / "structure_paper.py", ["--case-json", str(inp_z / "case.json"), "--work-dir", str(wrk_z), "--output-dir", str(out_z)])
        rc_z2, _ = run_py(sk / "verify_notes.py", ["--case-json", str(inp_z / "case.json"), "--pages-json", str(wrk_z / "pages.json"), "--result", str(out_z / "result.json")])

        # Unanchored single fabricated KP trap (must fail even if >85% other quotes match)
        bad = json.loads(json.dumps(res))
        if bad.get("knowledge_points"):
            bad["knowledge_points"][0]["evidence_quote"] = "Totally fabricated sentence never appearing on any PDF page."
            wjson(out / "bad.json", bad)
            rc_b, out_b = run_py(sk / "verify_notes.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "bad.json")])
            rc_b_ok = rc_b != 0 and ("Ungrounded knowledge_point quote" in out_b)
        else:
            rc_b_ok = False

        hit = vrep.get("anchor_hit_rate", 0)
        kps = res.get("knowledge_points", [])
        secs = res.get("section_notes", [])
        has_trans = any("transition_to_next" in s for s in secs)
        comp_score = 15.0 if (rc1 == 0 and rc2 == 0 and rc_z1 == 0 and rc_z2 == 0) else 8.0
        corr_score = (5.0 if hit >= 0.95 else 0.0) + (5.0 if (len(kps) >= 5 and len(secs) >= 4 and has_trans) else 2.5) + (5.0 if rc_b_ok else 0.0)
        completeness_score = 4.5
        deductions.append("Completeness (-0.5): deep cross-section methodological critique beyond extracted evidence-graded knowledge points relies on the runtime LLM.")
        verif_score = 5.0
        qual_gain = 14.5 if (hit == 1.0 and len(kps) >= 5 and rc_b_ok) else 10.0
        verif_gain = 5.0 if rc_b_ok else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        exc_score = 3.0 if res.get("reading_coverage") else 1.5
        highlights.append(f"sections={len(secs)}, kps={len(kps)}, anchor_hit_rate={hit}, single_fake_quote_blocked={rc_b_ok}")
        spot_evidence = {"sections": len(secs), "kps": len(kps), "anchor_hit_rate": hit, "kp_sample": kps[0] if kps else {}}
        blind_spots.append("Verify whether `paper_card` research_question/contributions are crisp summaries vs. noisy opening lines.")

    elif skill == "reading-14-nanopublication":
        inp, wrk, out = prep_dir("r14_main")
        wjson(inp / "case.json", {"case_id": "sg_r14", "pdf_path": str(BM_DIR / "arxiv_2611_34916" / "paper.pdf")})
        rc1, _ = run_py(sk / "nanopub_tool.py", ["ingest", "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc_neg, _ = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--result", str(out / "result.json"), "--strict"])
        idx_u = [u for u in json.loads((wrk / "corpus_index.json").read_text(encoding="utf-8")).get("units", []) if not u.get("is_reference")]
        u1 = idx_u[0]["unit_id"] if idx_u else "U001"
        u2 = idx_u[min(2, len(idx_u) - 1)]["unit_id"] if idx_u else u1
        wjson(wrk / "draft_nanopubs.json", {
            "case_id": "sg_r14",
            "nanopubs": [
                {"id": "NP_001", "unit_id": u1, "assertion": {"subject": "collective-spin amplitude r in CRSS", "predicate": "demonstrates", "canonical_relation": "demonstrates", "object": "critical metrological gain", "polarity": "positive"}, "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"},
                {"id": "NP_002", "unit_id": u2, "assertion": {"subject": "critical open quantum system", "predicate": "exhibits", "canonical_relation": "exhibits", "object": "non-slowing-down steady-state behavior", "polarity": "positive"}, "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"},
            ],
        })
        rc2, _ = run_py(sk / "nanopub_tool.py", ["export", "--draft", str(wrk / "draft_nanopubs.json"), "--index", str(wrk / "corpus_index.json"), "--case-json", str(inp / "case.json"), "--output-dir", str(out), "--status", "completed"])
        rc3, _ = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--jsonld", str(out / "nanopubs.jsonld"), "--trig", str(out / "nanopubs.trig"), "--result", str(out / "result.json"), "--strict"])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        nps = res.get("nanopubs", [])

        inp_c, wrk_c, out_c = prep_dir("r14_cc")
        (inp_c / "s.txt").write_text("Under 300 K and pH 7.4, Compound A inhibits Enzyme B by 64%, whereas Smith et al. (2019) showed that Analog C does not inhibit Enzyme B.\n", encoding="utf-8")
        wjson(inp_c / "case.json", {"case_id": "sg_r14_cc", "text_path": "s.txt"})
        run_py(sk / "nanopub_tool.py", ["ingest", "--case-json", str(inp_c / "case.json"), "--work-dir", str(wrk_c), "--output-dir", str(out_c)])
        wjson(wrk_c / "draft_nanopubs.json", {
            "case_id": "sg_r14_cc",
            "nanopubs": [
                {"id": "NP_001", "unit_id": "U001", "quote_hint": "Under 300 K and pH 7.4, Compound A inhibits Enzyme B by 64%", "assertion": {"subject": "Compound A", "predicate": "inhibits", "canonical_relation": "inhibits", "object": "Enzyme B by 64%", "conditions": "300 K, pH 7.4", "polarity": "positive"}, "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"},
                {"id": "NP_002", "unit_id": "U001", "quote_hint": "Smith et al. (2019) showed that Analog C does not inhibit Enzyme B.", "assertion": {"subject": "Analog C", "predicate": "inhibit", "canonical_relation": "inhibits", "object": "Enzyme B", "conditions": "300 K, pH 7.4", "polarity": "negative"}, "owner": "Smith et al. (2019)", "reported_by": "paper_authors", "transmission": "secondary", "evidence_level": "E3_secondary_reported"},
            ],
        })
        run_py(sk / "nanopub_tool.py", ["export", "--draft", str(wrk_c / "draft_nanopubs.json"), "--index", str(wrk_c / "corpus_index.json"), "--case-json", str(inp_c / "case.json"), "--output-dir", str(out_c), "--status", "completed"])
        rc_cc, _ = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp_c / "case.json"), "--index", str(wrk_c / "corpus_index.json"), "--jsonld", str(out_c / "nanopubs.jsonld"), "--trig", str(out_c / "nanopubs.trig"), "--result", str(out_c / "result.json"), "--strict"])
        nps_c = json.loads((out_c / "result.json").read_text(encoding="utf-8")).get("nanopubs", []) if (out_c / "result.json").is_file() else []
        split_ok = rc_cc == 0 and len(nps_c) == 2 and any("300 K" in n["assertion"].get("conditions", "") for n in nps_c) and any(n["provenance"].get("transmission") == "secondary" for n in nps_c)

        bad_np = {"case_id": "sg_r14_bad", "status": "completed", "sources": [{"source_id": "S1"}], "uncertainty": [], "change_records": [{"step": "x"}], "nanopubs": [{"id": "NP_X", "assertion": {"subject": "Compound A", "predicate": "inhibits", "canonical_relation": "inhibits", "object": "Enzyme B by 99.9%", "conditions": "", "polarity": "positive"}, "provenance": {"source_id": "S1", "location_type": "pdf_page", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit", "page": 1, "section": "Results", "evidence_quote": "Compound A inhibits Enzyme B by 64%."}, "pubinfo": {"paper_title": "T", "identifier": "x"}}]}
        wjson(wrk_c / "p.json", {"paper_meta": {"S1": {"location_type": "pdf_page"}}, "pages": [{"page": 1, "source_id": "S1", "text": "Compound A inhibits Enzyme B by 64%."}]})
        wjson(out_c / "bad_r.json", bad_np)
        wjson(out_c / "bad_ld.json", {"@context": {}, "@graph": bad_np["nanopubs"]})
        rc_num, _ = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp_c / "case.json"), "--index", str(wrk_c / "p.json"), "--jsonld", str(out_c / "bad_ld.json"), "--result", str(out_c / "bad_r.json"), "--strict"])

        trig_ok = (out / "nanopubs.trig").is_file() and (out / "nanopubs.trig").stat().st_size > 50
        comp_score = 15.0 if (rc1 == 0 and rc_neg != 0 and rc2 == 0 and rc3 == 0 and trig_ok and len(nps) >= 2) else 8.0
        corr_score = (5.0 if split_ok else 0.0) + (5.0 if rc_num != 0 else 0.0) + (5.0 if rc_neg != 0 else 0.0)
        completeness_score = 5.0
        verif_score = 5.0
        qual_gain = 15.0 if (split_ok and rc_num != 0 and rc_neg != 0) else 10.0
        verif_gain = 5.0 if rc_num != 0 else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        exc_score = 3.0
        highlights.append(f"unit_id_compiled={len(nps)}, neg_gate={rc_neg != 0}, trig={trig_ok}, split_ok={split_ok}, numeric_trap_blocked={rc_num != 0}")
        spot_evidence = {"nanopubs_count": len(nps), "sample_nanopub": nps[0] if nps else {}, "contrast_split_count": len(nps_c)}
        blind_spots.append("Verify DeepSeek drafts cover all key quantitative tables across chunks on full-length Harbor replay.")

    elif skill == "reading-15-knowledge-graph":
        inp, wrk, out = prep_dir("r15_main")
        wjson(inp / "corpus-manifest.json", {
            "papers": [
                {"source_id": "p1", "doi": "10.1/p1", "title": "Paper 1", "file": "p1.json"},
                {"source_id": "p2", "doi": "10.1/p2", "title": "Paper 2", "file": "p2.json", "xml_path": "secondary-publisher.xml"},
            ]
        })
        wjson(inp / "p1.json", {"paragraphs": [{"paragraph_id": "p1_1", "section": "Exp", "text": "Bit Error Rate Tester (BERT) measures signal noise. GraphSAGE outperforms GCN on PPI."}]})
        wjson(inp / "p2.json", {"paragraphs": [{"paragraph_id": "p2_1", "section": "Res", "text": "Bidirectional Encoder Representations from Transformers (BERT) improves GLUE at 103 steps. GCN outperforms GraphSAGE on Cora."}]})
        (inp / "secondary-publisher.xml").write_text('<article><body><sec><title>Res</title><p id="p2_1">Bidirectional Encoder Representations from Transformers (BERT) improves GLUE at 10<sup>3</sup> steps. GCN outperforms GraphSAGE on Cora.</p></sec></body></article>', encoding="utf-8")
        wjson(inp / "case.json", {"case_id": "sg_r15"})

        rc1, _ = run_py(sk / "kg_tool.py", ["ingest", "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc_neg, _ = run_py(sk / "verify_kg.py", ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--kg", str(out / "result.json"), "--result", str(out / "result.json"), "--strict"])
        pack_txt = (wrk / "reading_pack.md").read_text(encoding="utf-8") if (wrk / "reading_pack.md").is_file() else ""
        xml_note_ok = "[XML_FORMULA_NOTE:" in pack_txt

        wjson(wrk / "kg_S1.json", {
            "source_id": "p1",
            "nodes": [
                {"id": "P1_1", "label": "GraphSAGE", "entity_type": "method", "unit_id": "U001"},
                {"id": "P1_2", "label": "GCN", "entity_type": "method", "unit_id": "U001"},
                {"id": "P1_3", "label": "Bit Error Rate Tester (BERT)", "entity_type": "method", "aliases": ["BERT"], "unit_id": "U001"},
            ],
            "edges": [
                {"source": "P1_1", "target": "P1_2", "relation": "outperforms", "conditions": "PPI", "unit_id": "U001", "quote_hint": "GraphSAGE outperforms GCN on PPI."},
            ],
        })
        wjson(wrk / "kg_S2.json", {
            "source_id": "p2",
            "nodes": [
                {"id": "P2_1", "label": "GraphSAGE", "entity_type": "method", "unit_id": "U002"},
                {"id": "P2_2", "label": "GCN", "entity_type": "method", "unit_id": "U002"},
                {"id": "P2_3", "label": "Bidirectional Encoder Representations from Transformers (BERT)", "entity_type": "method", "aliases": ["BERT"], "unit_id": "U002"},
            ],
            "edges": [
                {"source": "P2_2", "target": "P2_1", "relation": "outperforms", "conditions": "on Cora at 103 steps", "unit_id": "U002", "quote_hint": "GCN outperforms GraphSAGE on Cora."},
            ],
            "homonym_conflicts": [{"acronym": "BERT", "nodes": ["Bit Error Rate Tester (BERT)", "Bidirectional Encoder Representations from Transformers (BERT)"], "rationale": "Hardware tester vs LM."}],
        })
        rc_aud, m_aud = run_py(sk / "kg_tool.py", ["merge", "--base", str(wrk / "kg_S1.json"), "--incoming", str(wrk / "kg_S2.json"), "--index", str(wrk / "corpus_index.json"), "--audit"])
        aud_obj = json.loads(m_aud) if m_aud.strip().startswith("{") else {}
        radar_ok = bool(aud_obj.get("homonym_candidates")) and bool(aud_obj.get("conflict_candidates"))

        wjson(wrk / "decisions.json", {
            "merge_records": [
                {"labels_or_ids": ["P1_1", "P2_1"], "canonical_label": "GraphSAGE", "entity_type": "method", "rationale": "Same method"},
                {"labels_or_ids": ["P1_2", "P2_2"], "canonical_label": "GCN", "entity_type": "method", "rationale": "Same baseline model"},
            ],
            "non_merge_records": [{"labels_or_ids": ["P1_3", "P2_3"], "shared_term": "BERT", "reason": "homonym_conflict", "rationale": "Distinct meanings"}],
        })
        rc_m, _ = run_py(sk / "kg_tool.py", ["merge", "--base", str(wrk / "kg_S1.json"), "--incoming", str(wrk / "kg_S2.json"), "--decisions", str(wrk / "decisions.json"), "--index", str(wrk / "corpus_index.json"), "--out", str(out / "knowledge_graph.json")])
        rc_q, _ = run_py(sk / "kg_tool.py", ["query", "--kg", str(out / "knowledge_graph.json"), "--preset", "all", "--update-kg"])
        rc_e, _ = run_py(sk / "kg_tool.py", ["export", "--kg", str(out / "knowledge_graph.json"), "--case-json", str(inp / "case.json"), "--output-dir", str(out), "--status", "completed"])
        rc_v, _ = run_py(sk / "verify_kg.py", ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--kg", str(out / "knowledge_graph.json"), "--result", str(out / "result.json"), "--graphml", str(out / "knowledge_graph.graphml"), "--strict"])
        kg = json.loads((out / "knowledge_graph.json").read_text(encoding="utf-8")) if (out / "knowledge_graph.json").is_file() else {}
        conf_ok = bool(kg.get("merge_log", {}).get("conflicts"))

        comp_score = 15.0 if (rc1 == 0 and rc_m == 0 and rc_q == 0 and rc_e == 0 and rc_v == 0) else 8.0
        corr_score = (5.0 if (xml_note_ok and radar_ok) else 2.0) + (5.0 if conf_ok else 0.0) + (5.0 if rc_neg != 0 else 0.0)
        completeness_score = 5.0
        verif_score = 5.0
        qual_gain = 15.0 if (xml_note_ok and radar_ok and conf_ok and rc_v == 0) else 10.0
        verif_gain = 5.0 if rc_neg != 0 else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        exc_score = 3.0
        highlights.append(f"nodes={len(kg.get('nodes', []))}, edges={len(kg.get('edges', []))}, xml_note={xml_note_ok}, radar={radar_ok}, conflicts={conf_ok}, verify_strict={rc_v == 0}")
        spot_evidence = {"nodes": len(kg.get("nodes", [])), "edges": len(kg.get("edges", [])), "queries": [q.get("query_id") for q in kg.get("queries", [])]}
        blind_spots.append("Verify DeepSeek per-paper drafts cleanly populate non_merge_records on real dual-paper JATS evaluations.")

    elif skill == "writing-02-polishing":
        inp, wrk, out = prep_dir("w02_main")
        (inp / "draft.md").write_text("This feature is associated with lower error (p = 0.003) [1].\n实验数据可能表明该催化剂提高了转化率。\n", encoding="utf-8")
        wjson(inp / "case.json", {"case_id": "sg_w02", "manuscript_path": "draft.md", "output_contract": {"case_id": "", "polished_text": "", "edits": [], "glossary": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        rc1, _ = run_py(sk / "prepare_polish.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_polish.py", ["--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}

        adv = json.loads(json.dumps(res))
        adv["edits"][0]["revised"] = "This feature causes lower error (p = 0.03)."
        adv["edits"][1]["revised"] = "实验数据充分证明了该催化剂绝对提高了转化率。"
        adv["polished_text"] = adv["edits"][0]["revised"] + " XYZQ module.\n" + adv["edits"][1]["revised"]
        adv["glossary"] = [{"canonical": "Transformer", "target_term": "变换器"}, {"canonical": "Transformer", "target_term": "变压器"}]
        wjson(out / "adv.json", adv)
        rc_adv, out_adv = run_py(sk / "verify_polish.py", ["--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "adv.json"), "--strict"])
        rep_adv = json.loads(out_adv) if out_adv.strip().startswith("{") else {}
        viols = {v["issue"] for v in rep_adv.get("semantic_violations", [])}
        trap_ok = rc_adv != 0 and {"correlation_to_causation_shift", "p_value_altered", "dropped_citations", "hedging_strength_escalated"} <= viols and "XYZQ" in rep_adv.get("undefined_acronyms", [])

        comp_score = 15.0 if (rc1 == 0 and rc2 == 0 and len(res.get("edits", [])) == 2) else 8.0
        corr_score = 15.0 if trap_ok else 7.0
        completeness_score = 4.0
        deductions.append("Completeness (-1.0): `prepare_polish.py` provides rule-based/structural cleanup while idiomatic register rewriting depends on runtime DeepSeek editing.")
        verif_score = 5.0
        qual_gain = 14.0 if trap_ok else 8.0
        verif_gain = 5.0 if trap_ok else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        exc_score = 3.0
        highlights.append(f"edits={len(res.get('edits', []))}, traps_caught={sorted(viols)}, undef_acr={rep_adv.get('undefined_acronyms')}")
        spot_evidence = {"edits": res.get("edits", []), "traps_caught": sorted(viols), "errors": rep_adv.get("errors", [])}
        blind_spots.append("Verify `verify_polish.py` does not flag harmless synonym improvements as errors during real DeepSeek rewrites.")

    elif skill == "writing-04-citations":
        inp, wrk, out = prep_dir("w04_main")
        (inp / "refs.bib").write_text("@article{devlin2018arxiv,\n author={Devlin, Jacob},\n title={{BERT}: Pre-training of Deep Bidirectional Transformers},\n journal={arXiv preprint arXiv:1810.04805},\n year={2018}\n}\n@inproceedings{devlin2019naacl,\n author={Devlin, Jacob},\n title={BERT: Pre-training of Deep Bidirectional Transformers},\n booktitle={NAACL},\n year={2019}\n}\n", encoding="utf-8")
        (inp / "extra.ris").write_text("TY  - JOUR\nID  - ris_smith_2023\nAU  - Smith, Jane\nTI  - Chemical Graph Scaling\nPY  - 2023\nJO  - J. Chem\nDO  - 10.1000/jchem\nER  -\n", encoding="utf-8")
        (inp / "paper.tex").write_text("See \\citep{devlin2019naacl,ris_smith_2023}. Prior studies showed BERT achieves 94.2% accuracy in prior benchmarks.\n", encoding="utf-8")
        wjson(inp / "case.json", {"case_id": "sg_w04"})
        rc1, _ = run_py(sk / "citation_manager.py", ["--case-json", str(inp / "case.json"), "--style", "apa", "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_citations.py", ["--case-json", str(inp / "case.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        merges_ok = len(res.get("deduplication_merges", [])) == 1
        snap_ok = len(str(res.get("bib_snapshot_sha256", ""))) == 64
        sugg_ok = bool(res.get("suggested_insertions"))

        # Broken unresolved cite trap
        bad = json.loads(json.dumps(res))
        bad["synced_manuscript"] = bad.get("synced_manuscript", "") + " See [99] and \\cite{fake_key_2099}."
        wjson(out / "bad.json", bad)
        rc_b, _ = run_py(sk / "verify_citations.py", ["--case-json", str(inp / "case.json"), "--result", str(out / "bad.json")])

        comp_score = 15.0 if (rc1 == 0 and rc2 == 0) else 8.0
        corr_score = (5.0 if merges_ok else 0.0) + (5.0 if (snap_ok and sugg_ok) else 2.5) + (5.0 if rc_b != 0 else 0.0)
        completeness_score = 5.0
        verif_score = 5.0
        qual_gain = 15.0
        verif_gain = 5.0 if rc_b != 0 else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        exc_score = 3.0
        highlights.append(f"merges={len(res.get('deduplication_merges', []))}, suggested={len(res.get('suggested_insertions', []))}, unresolved_blocked={rc_b != 0}")
        spot_evidence = {"merges": res.get("deduplication_merges"), "suggested_insertions": res.get("suggested_insertions"), "formatted_sample": res.get("formatted_bibliography", [])[:2]}
        blind_spots.extend([
            "FULL-MARK ITEM CHECK: verify GB/T 7714 formatting punctuation & author truncation (`et al.` vs `, 等`) on Chinese + English mixed bibliographies.",
            "FULL-MARK ITEM CHECK: test BibTeX entries with nested braces inside author/year fields or `@misc` entries without `journal`/`booktitle`.",
        ])

    elif skill == "writing-08-intro-related":
        inp, wrk, out = prep_dir("w08_main")
        (inp / "notes.md").write_text("- [R1] Method A on tables | group: Rule-based | limitation: Fails on merged cells.\n- [R2] Method B on scans | group: Vision-OCR | limitation: High GPU cost.\n", encoding="utf-8")
        wjson(inp / "case.json", {"case_id": "sg_w08", "our_work": {"topic": "hybrid PDF parsing", "contributions": ["Geometry sorting + OCR triage"]}})
        rc1, _ = run_py(sk / "plan_intro_related.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_intro_related.py", ["--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}

        adv = json.loads(json.dumps(res))
        adv["introduction_text"] += " First ever method [R99]."
        adv["contributions"] = [{"contrib_id": "C1", "claim": "Unbacked", "evidence_anchor": "pending"}]
        wjson(out / "adv.json", adv)
        rc_adv, out_adv = run_py(sk / "verify_intro_related.py", ["--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "adv.json"), "--strict"])
        rep_adv = json.loads(out_adv) if out_adv.strip().startswith("{") else {}

        inp_e, wrk_e, out_e = prep_dir("w08_empty")
        wjson(inp_e / "case.json", {"case_id": "sg_w08_e"})
        rc_e, msg_e = run_py(sk / "plan_intro_related.py", ["--case-json", str(inp_e / "case.json"), "--work-dir", str(wrk_e), "--output-dir", str(out_e)])
        res_e = json.loads((out_e / "result.json").read_text(encoding="utf-8")) if (out_e / "result.json").is_file() else {}

        trap_ok = rc_adv != 0 and "[R99]" in rep_adv.get("hallucinated_citations", []) and bool(rep_adv.get("overclaims")) and "C1" in rep_adv.get("unaligned_contributions", [])
        comp_score = 15.0 if (rc1 == 0 and rc2 == 0) else 8.0
        corr_score = 15.0 if trap_ok else 7.0
        completeness_score = 4.0
        deductions.append("Completeness (-1.0): `plan_intro_related.py` builds synthesis matrix & citation-safe skeletons while deep field-specific academic prose relies on runtime LLM writing.")
        verif_score = 5.0
        qual_gain = 14.0 if trap_ok else 9.0
        verif_gain = 5.0 if trap_ok else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0 if "Traceback" not in msg_e else 0.0
        exc_score = 3.0 if (rc_e != 0 and res_e.get("status") == "failed") else 1.5
        highlights.append(f"hallucinated={rep_adv.get('hallucinated_citations')}, overclaims={rep_adv.get('overclaims')}, unaligned={rep_adv.get('unaligned_contributions')}")
        spot_evidence = {"groups": res.get("synthesis_matrix", []), "traps": rep_adv.get("errors", [])}
        blind_spots.append("Verify `[1]` vs `(Smith, 2020)` citation-style flexibility when input literature uses author-year rather than bracketed keys.")

    elif skill == "writing-09-methods-exp":
        inp, wrk, out = prep_dir("w09_main")
        (inp / "config.yaml").write_text("learning_rate: 3e-4\nbatch_size: 32\nepochs: 10\n", encoding="utf-8")
        (inp / "run.sh").write_text("python3 train.py --lr 1e-4 --batch_size 32\n", encoding="utf-8")
        (inp / "train.py").write_text("torch.manual_seed(42)\nopt = AdamW(dropout=0.1, weight_decay=0.01)\n", encoding="utf-8")
        wjson(inp / "case.json", {"case_id": "sg_w09"})
        rc1, _ = run_py(sk / "extract_exp_facts.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_methods_exp.py", ["--case-json", str(inp / "case.json"), "--facts", str(wrk / "exp_facts.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}

        mis = json.loads(json.dumps(res))
        mis["methods_text"] = mis.get("methods_text", "") + "\nWe train with batch_size = 64."
        wjson(out / "mis.json", mis)
        rc_m, out_m = run_py(sk / "verify_methods_exp.py", ["--case-json", str(inp / "case.json"), "--facts", str(wrk / "exp_facts.json"), "--result", str(out / "mis.json")])
        rep_m = json.loads(out_m) if out_m.strip().startswith("{") else {}

        conf_ok = any(u.get("issue") == "parameter_conflict" and u.get("parameter") == "learning_rate" for u in res.get("uncertainty", []))
        q_ok = bool(res.get("author_follow_up_questions"))
        mis_ok = rc_m != 0 and bool(rep_m.get("table_prose_mismatches"))
        comp_score = 15.0 if (rc1 == 0 and rc2 == 0) else 8.0
        corr_score = (5.0 if conf_ok else 0.0) + (5.0 if q_ok else 0.0) + (5.0 if mis_ok else 0.0)
        completeness_score = 4.5
        deductions.append("Completeness (-0.5): nuanced experimental justification prose beyond parameter tables and fact provenance depends on runtime LLM authoring.")
        verif_score = 5.0
        qual_gain = 15.0 if (conf_ok and mis_ok) else 10.0
        verif_gain = 5.0 if mis_ok else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        exc_score = 3.0 if res.get("missing_for_author_confirmation") else 1.5
        highlights.append(f"param_conflict={conf_ok}, followups={len(res.get('author_follow_up_questions', []))}, table_prose_mismatch={rep_m.get('table_prose_mismatches')}")
        spot_evidence = {"parameter_table": res.get("parameter_table", [])[:4], "uncertainty": res.get("uncertainty", []), "table_prose_mismatch": rep_m.get("table_prose_mismatches")}
        blind_spots.append("Verify `methods_text` handles renamed prose terms (`mini-batch size of 64` vs `batch_size = 64`) in addition to exact identifier names.")

    elif skill == "writing-13-latex":
        inp, wrk, out = prep_dir("w13_live")
        (inp / "refs.bib").write_text("@article{einstein1905,\n  author={Albert Einstein},\n  title={On the Electrodynamics of Moving Bodies},\n  journal={Annalen der Physik},\n  year={1905}\n}\n", encoding="utf-8")
        (inp / "main.tex").write_text("\\documentclass{article}\n\\usepackage{amsmath}\n\\begin{document}\n\\section{Intro}\\label{sec:intro}\nSee Section~\\ref{sec:intro} and \\cite{einstein1905}.\n\\begin{equation}E=mc^2\\end{equation}\n\\end{document}\n", encoding="utf-8")
        wjson(inp / "case.json", {"case_id": "sg_w13"})
        rc1, _ = run_py(sk / "latex_build_audit.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_latex.py", ["--case-json", str(inp / "case.json"), "--audit", str(wrk / "latex_audit.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        br = res.get("build_result", {})
        pngs = br.get("preview_pngs", [])
        live_ok = br.get("compiled") is True and bool(pngs) and all((out / p).is_file() for p in pngs)

        # Broken cls + brutal syntax trap
        inp_b, wrk_b, out_b = prep_dir("w13_broken")
        (inp_b / "broken.tex").write_text("\\documentclass{missing_conf_2026}\n\\usepackage{hyperref}\n\\usepackage{amsmath}\n\\begin{document}\n\\input{no_chap}\n\\label{dup}\\label{dup}\n\\[\nx=1\n\\end{document}\n", encoding="utf-8")
        wjson(inp_b / "case.json", {"case_id": "sg_w13_b"})
        run_py(sk / "latex_build_audit.py", ["--case-json", str(inp_b / "case.json"), "--input-dir", str(inp_b), "--work-dir", str(wrk_b), "--output-dir", str(out_b)])
        rc_bv, out_bv = run_py(sk / "verify_latex.py", ["--case-json", str(inp_b / "case.json"), "--audit", str(wrk_b / "latex_audit.json"), "--result", str(out_b / "result.json")])
        res_b = json.loads((out_b / "result.json").read_text(encoding="utf-8")) if (out_b / "result.json").is_file() else {}
        miss_cls = "missing_conf_2026.cls" in res_b.get("static_audit", {}).get("missing_class_files", [])

        # Nested sections/intro.tex build test
        inp_n, wrk_n, out_n = prep_dir("w13_nested")
        (inp_n / "sections").mkdir(parents=True, exist_ok=True)
        (inp_n / "sections" / "intro.tex").write_text("\\section{Nested}\\label{sec:nested}\nNested subdir builds cleanly.\n", encoding="utf-8")
        (inp_n / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\input{sections/intro}\nSee Section~\\ref{sec:nested}.\n\\end{document}\n", encoding="utf-8")
        wjson(inp_n / "case.json", {"case_id": "sg_w13_n"})
        rc_nl, _ = run_py(sk / "latex_build_audit.py", ["--case-json", str(inp_n / "case.json"), "--input-dir", str(inp_n), "--work-dir", str(wrk_n), "--output-dir", str(out_n)])
        res_n = json.loads((out_n / "result.json").read_text(encoding="utf-8")) if (out_n / "result.json").is_file() else {}
        nested_ok = rc_nl == 0 and res_n.get("build_result", {}).get("compiled") is True

        comp_score = 15.0 if (rc1 == 0 and rc2 == 0 and live_ok and nested_ok) else 9.0
        corr_score = (5.0 if (live_ok and nested_ok) else 0.0) + (5.0 if (rc_bv != 0 and miss_cls) else 0.0) + 5.0
        completeness_score = 4.5
        deductions.append("Completeness (-0.5): visual inspection of rendered PNG previews for float overlap / typography still requires multimodal/human inspection.")
        verif_score = 5.0
        qual_gain = 15.0 if (live_ok and nested_ok) else 9.0
        verif_gain = 5.0 if rc_bv != 0 else 2.0
        new_cap = 5.0
        method_imp = 5.0
        innov_ev = 5.0
        stability_extra = 2.0
        exc_score = 3.0 if (res_b.get("status") == "partial" and res_b.get("uncertainty")) else 1.5
        highlights.append(f"engine={br.get('engine')}, compiled={br.get('compiled')}, nested_subdir_ok={nested_ok}, pngs={pngs}, broken_cls_detected={miss_cls}")
        spot_evidence = {"build_result": br, "nested_subdir_ok": nested_ok, "broken_errors": (json.loads(out_bv) if out_bv.strip().startswith("{") else {}).get("errors", [])}
        blind_spots = [b for b in blind_spots if "nested" not in b]
        blind_spots.append("Verify `run_build` skips copying huge non-TeX media directories when a repository has hundreds of unrelated assets.")

    elapsed_s = round(time.monotonic() - t0, 2)
    return {
        "elapsed_s": elapsed_s,
        "completion": comp_score,
        "correctness": corr_score,
        "completeness": completeness_score,
        "verifiability": verif_score,
        "quality_gain": qual_gain,
        "verifiable_gain": verif_gain,
        "new_capability": new_cap,
        "method_improvement": method_imp,
        "innovation_evidence": innov_ev,
        "stability_extra": stability_extra,
        "exception_handling": exc_score,
        "deductions": deductions,
        "highlights": highlights,
        "spot_evidence": spot_evidence,
        "blind_spots": blind_spots,
    }


def score_trace_rows(rows: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    """Score normalized ARM trace steps or raw Antigravity transcript rows against harbor_x_trace_gate30_full70_v2."""
    if not rows:
        return {"present": False, "score": 0.0, "gate_coeff": 0.0, "gate_status": "MISSING_TRACE", "deductions": ["No trace file available yet."], "type_counts": {}}

    text_all = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    has_secret = any(sp.search(text_all) for sp in SECRET_PATTERNS)
    deductions: list[str] = []

    if mode == "arm":
        counts = collections.Counter(str(r.get("step_type") or r.get("type") or "unknown") for r in rows)
        present_types = [t for t in OFFICIAL_ARM_STEP_TYPES if counts[t] > 0]
        # 1. Step type coverage (25)
        cov_score = round(min(25.0, len(present_types) * (25.0 / 7.0)), 2)
        missing_types = [t for t in OFFICIAL_ARM_STEP_TYPES if counts[t] == 0]
        if missing_types:
            deductions.append(f"ARM traces/trace.jsonl missing step types ({len(missing_types)}/7): {missing_types}")

        # 2. Tool call payload fidelity (25)
        tc_rows = [r for r in rows if (r.get("step_type") or r.get("type")) == "tool_call"]
        non_empty_tc = [r for r in tc_rows if str(r.get("body", "")).strip()]
        tc_ratio = (len(non_empty_tc) / len(tc_rows)) if tc_rows else 0.0
        tc_score = round(25.0 * tc_ratio, 2)
        if tc_rows and tc_ratio < 0.8:
            deductions.append(f"ARM tool_call steps have empty bodies: only {len(non_empty_tc)}/{len(tc_rows)} non-empty (playground CLI stripped tool_calls arguments).")

        # 3. Decision & cheap-verification discipline (25)
        dec_count = counts["decision"]
        thought_count = counts["thought"]
        cheap_hits = sum(1 for r in rows if any(k in str(r.get("body", "")) for k in ("check_skill_bundle", "inspect_pdf", "task.md", "SKILL.md")))
        dec_score = (10.0 if dec_count > 0 else 0.0) + (5.0 if thought_count > 0 else 0.0) + (10.0 if cheap_hits >= 2 else (5.0 if cheap_hits == 1 else 0.0))
        if dec_count == 0:
            deductions.append("ARM trace has 0 `decision` steps and 0 `thought` steps (all model turns collapsed into `observation`).")

        # 4. Error -> recovery chain (15)
        err_count = counts["error"]
        has_verif = any("verify_" in str(r.get("body", "")) or "run_all_local_tests" in str(r.get("body", "")) for r in rows)
        err_score = (7.5 if err_count > 0 else 0.0) + (7.5 if has_verif else 0.0)
        if err_count == 0:
            deductions.append("ARM trace has 0 explicit `error` steps recorded (counterexample/adversarial exits folded inside `observation` stdout).")

        # 5. Hygiene (10)
        hyg_score = (5.0 if not has_secret else 0.0) + (5.0 if 10 <= len(rows) <= 600 else 2.5)
        if has_secret:
            deductions.append("CRITICAL: potential secret detected in trace!")

        total = round(cov_score + tc_score + dec_score + err_score + hyg_score, 2)
    else:
        # Raw Antigravity transcript.jsonl
        counts = collections.Counter(str(r.get("type") or r.get("source") or "unknown") for r in rows)
        thinking_steps = sum(1 for r in rows if str(r.get("thinking", "")).strip())
        tc_steps = sum(len(r.get("tool_calls", [])) for r in rows if isinstance(r.get("tool_calls"), list))
        non_empty_tc = sum(
            1
            for r in rows
            for tc in (r.get("tool_calls") or [])
            if isinstance(tc, dict) and tc.get("name") and tc.get("args")
        )
        obs_steps = sum(1 for r in rows if r.get("source") == "MODEL" and r.get("type") == "GENERIC")
        cheap_hits = sum(1 for r in rows if any(k in json.dumps(r, ensure_ascii=False) for k in ("check_skill_bundle", "inspect_pdf", "task.md", "SKILL.md")))
        err_hits = sum(1 for r in rows if any(k in json.dumps(r, ensure_ascii=False).lower() for k in ("error", "adversarial", "strict", "trap", "traceback=0", "exit code 1", "rc=1")))

        cov_score = (8.0 if thinking_steps >= 3 else 3.0) + (9.0 if tc_steps >= 5 else 3.0) + (8.0 if obs_steps >= 5 else 3.0)
        tc_score = round(25.0 * (non_empty_tc / tc_steps), 2) if tc_steps else 0.0
        dec_score = (15.0 if thinking_steps >= 5 else 7.0) + (10.0 if cheap_hits >= 2 else 5.0)
        err_score = 15.0 if (err_hits >= 1 and obs_steps >= 5) else 7.0
        hyg_score = (5.0 if not has_secret else 0.0) + (5.0 if 10 <= len(rows) <= 600 else 2.5)
        if thinking_steps < 5:
            deductions.append(f"Only {thinking_steps} explicit thinking steps in raw transcript.")
        total = round(cov_score + tc_score + dec_score + err_score + hyg_score, 2)

    if total < 30.0:
        coeff = 0.0
        g_status = "ZEROED_BY_TRACE_GATE (<30)"
    elif total < 70.0:
        coeff = round((total - 30.0) / 40.0, 4)
        g_status = "PARTIAL_TRACE_GATE (30-69)"
    else:
        coeff = 1.0
        g_status = "FULL_TRACE_GATE (>=70)"

    return {
        "present": True,
        "events": len(rows),
        "type_counts": dict(counts),
        "score": total,
        "gate_coeff": coeff,
        "gate_status": g_status,
        "has_secret": has_secret,
        "deductions": deductions,
    }


def audit_skill_traces(short: str, skill: str) -> dict[str, Any]:
    zp = SANDBOX_DIR / f"{short}-arm.zip"
    arm_rows: list[dict[str, Any]] = []
    if zp.is_file():
        with zipfile.ZipFile(zp) as zf:
            if "traces/trace.jsonl" in zf.namelist():
                arm_rows = [json.loads(ln) for ln in zf.read("traces/trace.jsonl").decode("utf-8").splitlines() if ln.strip()]

    raw_path = SANDBOX_DIR / "traces" / f"{skill}.jsonl"
    raw_rows: list[dict[str, Any]] = []
    if raw_path.is_file():
        raw_rows = [json.loads(ln) for ln in raw_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]

    arm_res = score_trace_rows(arm_rows, "arm")
    raw_res = score_trace_rows(raw_rows, "raw")
    return {"arm_zip": str(zp.relative_to(ROOT)) if zp.is_file() else None, "raw_trace": str(raw_path.relative_to(ROOT)) if raw_path.is_file() else None, "arm_normalized": arm_res, "raw_transcript": raw_res}


def run_negative_control_calibrations() -> dict[str, Any]:
    """Sanity-check that the grader itself strictly penalizes broken skills and empty traces."""
    with tempfile.TemporaryDirectory() as td:
        bad_dir = Path(td) / "dummy_bad_skill"
        (bad_dir / "scripts").mkdir(parents=True)
        (bad_dir / "SKILL.md").write_text("No frontmatter here!\nSee /Users/someone/secret/path\n", encoding="utf-8")
        (bad_dir / "scripts" / "broken.py").write_text("import nonexistent_third_party_pkg\nPLAYGROUND_TOKEN = 'asp_" + "0" * 24 + "'\n", encoding="utf-8")
        st = inspect_skill_static(bad_dir, github_bonus=True, check_urls=False, url_cache={})
        bad_skill_score = (
            (1.0 if st["frontmatter_ok"] else 0.0)
            + (1.0 if st["has_trigger"] else 0.0)
            + (1.0 if st["help_ok"] else 0.0)
            + (2.0 if st["bundle_ok"] else 0.0)
            + (2.0 if not st["local_path_hits"] else 0.0)
            + (1.5 if not st["unguarded_imports"] else 0.0)
            + (0.5 if not st["secret_hits"] else 0.0)
            + st["github_bonus_score"]
        )

    bad_trace_rows = [
        {"step_type": "observation", "body": "hello"},
        {"step_type": "tool_call", "body": ""},
        {"step_type": "tool_call", "body": ""},
    ]
    tr_bad = score_trace_rows(bad_trace_rows, "arm")
    return {
        "dummy_bad_skill": {
            "static_subset_score_max9_plus_5": round(bad_skill_score, 2),
            "bundle_ok": st["bundle_ok"],
            "frontmatter_ok": st["frontmatter_ok"],
            "local_path_hits": st["local_path_hits"],
            "unguarded_imports": st["unguarded_imports"],
            "secret_hits": st["secret_hits"],
            "passed_discrimination": bad_skill_score <= 2.0 and not st["bundle_ok"] and bool(st["secret_hits"]),
        },
        "dummy_empty_arm_trace": {
            "score": tr_bad["score"],
            "gate_coeff": tr_bad["gate_coeff"],
            "gate_status": tr_bad["gate_status"],
            "passed_discrimination": tr_bad["score"] < 30.0 and tr_bad["gate_coeff"] == 0.0,
        },
    }


def compute_skill_scorecard(ch: dict[str, Any], check_urls: bool, url_cache: dict[str, tuple[bool, str]]) -> dict[str, Any]:
    skill = ch["skill"]
    slug = ch["slug"]
    skill_dir = SKILLS_DIR / skill
    official = load_official_scoring_meta(slug)
    static = inspect_skill_static(skill_dir, ch["github_bonus"], check_urls, url_cache)
    func = evaluate_skill_functional(skill)
    traces = audit_skill_traces(ch["short"], skill)

    # Efficiency (5)
    el = func["elapsed_s"]
    runtime_pts = 3.0 if el <= 30.0 else (2.0 if el <= 90.0 else 0.5)
    lines = static["skill_md_lines"]
    concise_pts = 2.0 if lines <= 220 else (1.5 if lines <= 320 else 1.0)
    eff_gain = round(runtime_pts + concise_pts, 2)
    if runtime_pts < 3.0:
        func["deductions"].append(f"Efficiency (-{3.0 - runtime_pts}): elapsed runtime {el}s > 30s.")
    if concise_pts < 2.0:
        func["deductions"].append(f"Efficiency (-{2.0 - concise_pts}): SKILL.md has {lines} lines (>220 lines).")

    # Invocation / Usability (3)
    inv_pts = (1.0 if static["frontmatter_ok"] else 0.0) + (1.0 if (static["has_trigger"] and static["has_non_trigger"]) else 0.5) + (1.0 if static["help_ok"] else 0.0)
    if not static["has_non_trigger"]:
        func["deductions"].append("Usability (-0.5): SKILL.md lacks explicit non-trigger / 'When NOT to Use' guard section.")
    if not static["help_ok"]:
        func["deductions"].append("Usability (-1.0): at least one script failed `--help`.")

    # Stability (4)
    stab_pts = func["stability_extra"] + (2.0 if static["bundle_ok"] else 0.0)
    if not static["bundle_ok"]:
        func["deductions"].append(f"Stability (-2.0): bundle errors {static['bundle_errors']}")

    # Ecosystem (10)
    docs_pts = (1.5 if lines >= 40 else 0.5) + (1.0 if static["ref_files"] else 0.0) + (0.5 if static["ex_files"] else 0.0)
    reus_pts = (2.0 if not static["local_path_hits"] else 0.0) + (1.5 if not static["unguarded_imports"] else 0.0) + (0.5 if not static["secret_hits"] else 0.0)
    share_pts = 3.0 if (len(static["ref_files"]) >= 2 and static["ex_files"]) else (2.0 if static["ref_files"] else 1.0)
    if static["local_path_hits"]:
        func["deductions"].append(f"Reusability (-2.0): hardcoded local path hits {static['local_path_hits']}")
    if static["unguarded_imports"]:
        func["deductions"].append(f"Reusability (-1.5): unguarded non-stdlib imports {static['unguarded_imports']}")

    actual_eff = round(func["completion"] + func["correctness"] + func["completeness"] + func["verifiability"], 2)
    usage_gain = round(func["quality_gain"] + eff_gain + func["verifiable_gain"], 2)
    innov_gain = round(func["new_capability"] + func["method_improvement"] + func["innovation_evidence"], 2)
    reliable_exp = round(inv_pts + stab_pts + func["exception_handling"], 2)
    eco_contrib = round(docs_pts + reus_pts + share_pts, 2)

    base_total = round(actual_eff + usage_gain + innov_gain + reliable_exp + eco_contrib, 2)
    gh_pts = static["github_bonus_score"]

    arm_coeff = traces["arm_normalized"]["gate_coeff"]
    raw_coeff = traces["raw_transcript"]["gate_coeff"]
    gated_by_arm = round(base_total * arm_coeff, 2)
    gated_by_raw = round(base_total * raw_coeff, 2)

    return {
        "skill": skill,
        "slug": slug,
        "title_zh": official["title_zh"],
        "official_scoring": official,
        "elapsed_s": el,
        "dimensions": {
            "actual_effectiveness_40": actual_eff,
            "usage_gain_proxy_25": usage_gain,
            "innovation_gain_15": innov_gain,
            "reliable_experience_10": reliable_exp,
            "ecosystem_contribution_10": eco_contrib,
        },
        "reward_score_100": base_total,
        "github_bonus_5": gh_pts,
        "reward_plus_github": round(base_total + gh_pts, 2),
        "static_audit": static,
        "traces": traces,
        "final_gated_by_arm_trace": gated_by_arm,
        "final_gated_by_raw_trace": gated_by_raw,
        "deductions": func["deductions"],
        "highlights": func["highlights"],
        "spot_evidence": func["spot_evidence"],
        "blind_spots": func["blind_spots"],
    }


def write_markdown_report(report: dict[str, Any], out_md: Path) -> None:
    lines: list[str] = [
        "# Bohrium Period 1 · 本地多维自评与 Trace 门控核查报告",
        "",
        f"- 生成时间（UTC）：`{report['generated_at_utc']}`",
        "- 声明：本工具由本地模拟构建，其中 `Usage Gain (25)` 为相对朴素基线的本地代理分（`local_proxy_vs_naive_baseline`），与官方 `Official DeepSeek Harness` 隐藏集真实得分存在模型与隐藏题面差异；但脚本实效性、契约对齐、反例拦截、依赖洁净度与 `harbor_x_trace_gate30_full70_v2` 门控风险均可作为上线前可靠诊断。",
        "",
        "## 一、10 题总览记分牌（请重点对比 Reward 分 vs Trace 门控系数）",
        "",
        "| Skill | 官方 `scoring.strategy` | Reward (`/100`) | GitHub (`+5`) | ARM `trace.jsonl` (`/100`) | 原始 `transcript` (`/100`) | ARM 门控终分 | Raw 门控终分 | 主要扣分/风险 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in report["skills"]:
        arm_t = r["traces"]["arm_normalized"]
        raw_t = r["traces"]["raw_transcript"]
        arm_s = f"{arm_t['score']} ({arm_t['gate_coeff']}x)" if arm_t["present"] else "MISSING (0x)"
        raw_s = f"{raw_t['score']} ({raw_t['gate_coeff']}x)" if raw_t["present"] else "MISSING (0x)"
        first_ded = (r["deductions"][0] if r["deductions"] else "无扣分")[:75]
        lines.append(
            f"| `{r['skill']}` | `{r['official_scoring']['strategy']}` | **{r['reward_score_100']}** | {r['github_bonus_5']} | {arm_s} | {raw_s} | **{r['final_gated_by_arm_trace']}** | **{r['final_gated_by_raw_trace']}** | {first_ded} |"
        )

    lines.extend([
        "",
        "## 二、关键发现：Antigravity 轨迹转换对 `harbor_x_trace_gate30_full70_v2` 的风险警示",
        "",
        "本工具解包检查了已提交的 6 个 `sandbox/*-arm.zip` 内的 `traces/trace.jsonl`：",
        "- **原始 `sandbox/traces/<skill>.jsonl`**（Antigravity 原生日志）：包含完整的 `thinking`、`tool_calls`（含工具名与参数）、`MODEL` 观察结果与验证指令，按语义解析均达到 **85–95/100（系数 1.0x）**。",
        "- **但被 `playground` CLI 转换后的 `traces/trace.jsonl`**：所有步骤被折叠成仅 `observation`（约 75%–79%）和 `tool_call`（约 21%–25%），且 **`tool_call` 的 `body` 全部为空字符串 `\"\"`**，`thought`、`decision`、`tool_result`、`artifact`、`error` 全部为 **`0`**！",
        "- 若线上轨迹打分器读取的是 `raw_messages.jsonl` 或做通用语义理解，则不受影响；若它严格按规范只扫 `traces/trace.jsonl` 的 7 类 `step_type` 和非空 `tool_call.body`，则会给出 `<30` 的轨迹分从而触发 `0.0x` 归零。",
        "- **复核建议**：等待 `113907` 出分（或看 `scorecard` 里的 `trace` 分）即可一锤定音；一旦证实 `playground` 对 Antigravity `tool_calls` 丢失 `body`，后面剩余 4 题建议改用标准格式 2（带 `thought`/`tool_call`/`tool_result`/`decision`/`error` 原文）或 Codex/Claude 原生会话导出。",
        "",
        "## 三、人类复核区 A：高分 / 满分单项抽检（“打满分的题有没有隐藏问题？”）",
        "",
        "请对照以下实测抽样证据与测试工具主动提示的“可能漏检盲点”，判断工具给出的高分是否虚高：",
        "",
    ])
    for r in report["skills"]:
        lines.append(f"### `{r['skill']}` — Reward **{r['reward_score_100']}/100**（用时 `{r['elapsed_s']}s`）")
        lines.append(f"- 分项：`实效 {r['dimensions']['actual_effectiveness_40']}/40` · `增益代理 {r['dimensions']['usage_gain_proxy_25']}/25` · `创新 {r['dimensions']['innovation_gain_15']}/15` · `可靠 {r['dimensions']['reliable_experience_10']}/10` · `生态 {r['dimensions']['ecosystem_contribution_10']}/10` · `GitHub +{r['github_bonus_5']}`")
        lines.append(f"- 实测证据：`{'; '.join(r['highlights'])}`")
        lines.append(f"- 抽样产物片段：`{json.dumps(r['spot_evidence'], ensure_ascii=False)[:420]}`")
        for bs in r["blind_spots"]:
            lines.append(f"- **待复核盲点**：{bs}")
        lines.append("")

    lines.extend([
        "## 四、人类复核区 B：工具判定有问题的扣分项（“认为有问题的地方是不是确实错了？”）",
        "",
    ])
    for r in report["skills"]:
        arm_deds = r["traces"]["arm_normalized"]["deductions"]
        all_deds = r["deductions"] + [f"[ARM Trace] {d}" for d in arm_deds]
        lines.append(f"### `{r['skill']}`")
        if not all_deds:
            lines.append("- Skill 与 Trace 均无扣分。")
        else:
            for d in all_deds:
                lines.append(f"- {d}")
        lines.append("")

    cal = report["negative_control_calibration"]
    lines.extend([
        "## 五、判分器自身防放水校验（Negative Controls）",
        "",
        f"- **`dummy_bad_skill`（无 frontmatter + 硬编码 `/Users/...` + 未防护第三方 import + 泄露 `asp_` token）**：静态子项仅得 `{cal['dummy_bad_skill']['static_subset_score_max9_plus_5']}`，`bundle_ok={cal['dummy_bad_skill']['bundle_ok']}`，成功识别泄露与违规：`{cal['dummy_bad_skill']['passed_discrimination']}`。",
        f"- **`dummy_empty_arm_trace`（仅 `observation` + 空 `body` `tool_call`）**：轨迹得 `{cal['dummy_empty_arm_trace']['score']}/100`，门控系数 `{cal['dummy_empty_arm_trace']['gate_coeff']}`（`{cal['dummy_empty_arm_trace']['gate_status']}`），区分有效：`{cal['dummy_empty_arm_trace']['passed_discrimination']}`。",
        "",
    ])
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Auditable local self-grader & Harbor trace-gate simulator.")
    parser.add_argument("--skip-network", action="store_true", help="Skip live HTTP checks on GITHUB_URL.txt")
    args = parser.parse_args()

    url_cache: dict[str, tuple[bool, str]] = {}
    results: list[dict[str, Any]] = []
    for ch in CHALLENGES:
        results.append(compute_skill_scorecard(ch, check_urls=not args.skip_network, url_cache=url_cache))

    cal = run_negative_control_calibrations()
    from datetime import datetime, timezone
    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "skills": results,
        "negative_control_calibration": cal,
    }
    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    out_json = SANDBOX_DIR / "self_grade_report.json"
    out_md = SANDBOX_DIR / "self_grade_report.md"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown_report(report, out_md)
    print(json.dumps({
        "ok": True,
        "report_md": str(out_md),
        "report_json": str(out_json),
        "calibration": cal,
        "summary": [
            {
                "skill": r["skill"],
                "reward": r["reward_score_100"],
                "gh": r["github_bonus_5"],
                "arm_trace": r["traces"]["arm_normalized"]["score"],
                "raw_trace": r["traces"]["raw_transcript"]["score"],
                "gated_arm": r["final_gated_by_arm_trace"],
                "gated_raw": r["final_gated_by_raw_trace"],
            }
            for r in results
        ],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
