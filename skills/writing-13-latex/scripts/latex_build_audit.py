#!/usr/bin/env python3
"""Static LaTeX/.bib auditor, multi-pass compiler runner, log classifier, and PNG previewer."""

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

ENV_BEGIN_RE = re.compile(r"\\begin\{([^}]+)\}")
ENV_END_RE = re.compile(r"\\end\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
REF_RE = re.compile(r"\\(?:eq|page|auto|c|C)?ref\{([^}]+)\}")
CITE_RE = re.compile(r"\\(?:cite(?:[pt]|alp|alt|author|year|num)?|autocite|parencite|textcite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
BIB_KEY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,")
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}")
USEPKG_RE = re.compile(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}")
DOCCLASS_RE = re.compile(r"\\documentclass")
INPUT_RE = re.compile(r"\\(?:input|include)\{([^}]+)\}")
BIBRES_RE = re.compile(r"\\addbibresource\{([^}]+)\}")


def _resolve_input_tree(main_tex: Path) -> tuple[list[Path], list[str]]:
    """Recursively resolve \\input and \\include graph starting from main_tex."""
    visited: list[Path] = []
    missing_inputs: list[str] = []
    seen: set[Path] = set()

    def _walk(p: Path) -> None:
        rp = p.resolve()
        if rp in seen or not p.is_file():
            return
        seen.add(rp)
        visited.append(p)
        txt = p.read_text(encoding="utf-8", errors="replace")
        clean_txt = "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in txt.splitlines())
        for inc in INPUT_RE.findall(clean_txt):
            cand = main_tex.parent / (inc if inc.endswith(".tex") else f"{inc}.tex")
            if not cand.is_file():
                cand = p.parent / (inc if inc.endswith(".tex") else f"{inc}.tex")
            if cand.is_file():
                _walk(cand)
            else:
                missing_inputs.append(f"{p.name}: missing input target '{inc}'")

    _walk(main_tex)
    return visited, missing_inputs


def probe_tex_tools() -> dict[str, str | None]:
    tools = ("latexmk", "pdflatex", "xelatex", "lualatex", "tectonic", "bibtex", "biber", "chktex", "pdftoppm", "pdfinfo")
    return {t: shutil.which(t) for t in tools}


DOCCLASS_NAME_RE = re.compile(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}")
STANDARD_CLS = {
    "article", "report", "book", "letter", "beamer", "revtex4-2", "revtex4-1",
    "IEEEtran", "acmart", "llncs", "elsarticle", "standalone", "ctexart", "ctexbook", "memoir", "scrartcl",
}


def _strip_comments(text: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in text.splitlines())


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def static_audit(tex_files: list[Path], bib_files: list[Path]) -> dict[str, Any]:
    labels: set[str] = set()
    duplicate_labels: list[str] = []
    refs: set[str] = set()
    cites: set[str] = set()
    bib_keys: set[str] = set()
    bibitem_found = False
    env_issues: list[str] = []
    pkg_issues: list[str] = []
    all_pkgs: set[str] = set()
    math_issues: list[str] = []
    missing_class_files: list[str] = []
    main_tex: Path | None = None
    for tf in tex_files:
        clean0 = _strip_comments(tf.read_text(encoding="utf-8", errors="replace"))
        if DOCCLASS_RE.search(clean0):
            main_tex = tf
            cm = DOCCLASS_NAME_RE.search(clean0)
            if cm:
                cls_name = cm.group(1).strip()
                if cls_name not in STANDARD_CLS and not (tf.parent / f"{cls_name}.cls").is_file():
                    missing_class_files.append(f"{cls_name}.cls")
            break
    if main_tex:
        ordered_tex, missing_inputs = _resolve_input_tree(main_tex)
    else:
        ordered_tex, missing_inputs = tex_files, []
    for tf in tex_files:
        if tf not in ordered_tex:
            ordered_tex.append(tf)

    for bf in bib_files:
        bib_keys.update(BIB_KEY_RE.findall(bf.read_text(encoding="utf-8", errors="replace")))

    for tf in ordered_tex:
        txt = tf.read_text(encoding="utf-8", errors="replace")
        clean = _strip_comments(txt)
        if "\\resizebox" in clean:
            pkg_issues.append(f"{tf.name}: uses \\resizebox (consider booktabs/tabularx instead of brute scaling)")

        open_dm = len(re.findall(r"(?<!\\)\\\[", clean))
        close_dm = len(re.findall(r"(?<!\\)\\\]", clean))
        if open_dm != close_dm:
            math_issues.append(f"{tf.name}: unbalanced display math delimiters (\\[={open_dm}, \\]={close_dm})")

        for lbl in LABEL_RE.findall(clean):
            if lbl in labels and lbl not in duplicate_labels:
                duplicate_labels.append(lbl)
            labels.add(lbl)
        for rgrp in REF_RE.findall(clean):
            refs.update(x.strip() for x in rgrp.split(",") if x.strip())
        for cgrp in CITE_RE.findall(clean):
            cites.update(x.strip() for x in cgrp.split(",") if x.strip())
        for bitem in BIBITEM_RE.findall(clean):
            bkey = bitem.strip()
            if bkey:
                bib_keys.add(bkey)
                bibitem_found = True

        # Check balanced environments per file
        stack: list[str] = []
        tokens = list(re.finditer(r"\\(begin|end)\{([^}]+)\}", clean))
        for m in tokens:
            kind, name = m.group(1), m.group(2)
            if kind == "begin":
                stack.append(name)
            else:
                if not stack or stack[-1] != name:
                    env_issues.append(f"{tf.name}: unmatched \\end{{{name}}} (stack top={stack[-1] if stack else 'empty'})")
                else:
                    stack.pop()
        if stack:
            env_issues.append(f"{tf.name}: unclosed environments {stack}")

        # Package load order check: hyperref should appear after most packages (except cleveref/glossaries)
        pkgs: list[str] = []
        for grp in USEPKG_RE.findall(clean):
            for p in grp.split(","):
                pn = p.strip()
                if pn:
                    pkgs.append(pn)
                    all_pkgs.add(pn)
        if "hyperref" in pkgs:
            hi = pkgs.index("hyperref")
            late_pkgs = [p for p in pkgs[hi + 1 :] if p not in ("cleveref", "glossaries", "bookmark")]
            if late_pkgs:
                pkg_issues.append(f"{tf.name}: packages loaded after hyperref: {late_pkgs}")

    full_clean = "\n".join(
        _strip_comments(tf.read_text(encoding="utf-8", errors="replace"))
        for tf in ordered_tex
    )
    if "\\multirow" in full_clean and "multirow" not in all_pkgs:
        pkg_issues.append("Uses \\multirow without \\usepackage{multirow}")
    if "\\toprule" in full_clean and "booktabs" not in all_pkgs:
        pkg_issues.append("Uses \\toprule without \\usepackage{booktabs}")

    unresolved_refs = sorted(refs - labels)
    has_bib_sources = bool(bib_files or bibitem_found)
    unresolved_cites = sorted(cites - bib_keys) if has_bib_sources else []

    return {
        "main_tex": str(main_tex) if main_tex else (str(tex_files[0]) if tex_files else None),
        "tex_files": [str(t) for t in tex_files],
        "bib_files": [str(b) for b in bib_files],
        "labels_count": len(labels),
        "duplicate_labels": duplicate_labels,
        "missing_inputs": missing_inputs,
        "missing_class_files": missing_class_files,
        "refs_count": len(refs),
        "cites_count": len(cites),
        "bib_keys_count": len(bib_keys),
        "unresolved_refs": unresolved_refs,
        "unresolved_cites": unresolved_cites,
        "env_issues": env_issues,
        "math_issues": math_issues,
        "pkg_issues": pkg_issues,
    }


def parse_tex_log(log_text: str) -> dict[str, Any]:
    root_errors: list[str] = []
    missing_files: list[str] = []
    missing_fonts: list[str] = []
    undefined_refs: list[str] = []
    overfull_hboxes: list[str] = []
    cascade_warnings: list[str] = []
    lines = log_text.splitlines()
    for idx, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        if "LaTeX Error: File " in s and "not found" in s:
            _append_unique(missing_files, s)
            _append_unique(root_errors, s)
        elif "Font " in s and ("not loadable" in s or "cannot be found" in s):
            _append_unique(missing_fonts, s)
            _append_unique(root_errors, s)
        elif s.startswith("!"):
            msg = s
            for offset in range(1, 4):
                if idx + offset < len(lines):
                    nxt = lines[idx + offset].strip()
                    if re.match(r"^l\.\d+\b", nxt):
                        msg = f"{s} ({nxt})"
                        break
            _append_unique(root_errors, msg)
        elif s.startswith("error:"):
            _append_unique(root_errors, s)
        elif ("Reference `" in s or "Reference '" in s or "Citation `" in s or "Citation '" in s) and "undefined" in s:
            _append_unique(undefined_refs, s)
            _append_unique(cascade_warnings, s)
        elif "Overfull \\hbox" in s:
            _append_unique(overfull_hboxes, s)
            _append_unique(cascade_warnings, s)
    return {
        "root_cause_errors": root_errors[:25],
        "missing_files": missing_files[:15],
        "missing_fonts": missing_fonts[:15],
        "undefined_refs_or_cites": undefined_refs[:25],
        "overfull_hboxes": overfull_hboxes[:25],
        "warnings": cascade_warnings[:25],
    }


def _copy_project_tree(src_root: Path, build_dir: Path, work_dir: Path, output_dir: Path) -> None:
    allowed_exts = {".tex", ".bib", ".cls", ".sty", ".bst", ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg"}
    src_resolved = src_root.resolve()
    build_resolved = build_dir.resolve()
    work_resolved = work_dir.resolve()
    output_resolved = output_dir.resolve()
    for item in src_resolved.rglob("*"):
        if not item.is_file() or item.suffix.lower() not in allowed_exts:
            continue
        ri = item.resolve()
        if any(p == ri or p in ri.parents for p in (build_resolved, work_resolved, output_resolved)):
            continue
        rel = ri.relative_to(src_resolved)
        dst = build_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, dst)


def run_build(main_tex: Path, work_dir: Path, output_dir: Path, tools: dict[str, str | None], uses_bib: bool) -> dict[str, Any]:
    engine = "xelatex" if ("\\usepackage{xeCJK}" in main_tex.read_text(encoding="utf-8", errors="replace") and tools.get("xelatex")) else None
    if engine is None:
        for cand in ("pdflatex", "xelatex", "lualatex", "tectonic"):
            if tools.get(cand):
                engine = cand
                break

    if not engine:
        return {
            "compiled": False,
            "engine": None,
            "pdf_path": None,
            "preview_pngs": [],
            "root_cause_errors": [],
            "warnings": [],
            "reason": "No LaTeX compiler (pdflatex/xelatex/lualatex/tectonic) found in environment.",
        }

    build_dir = work_dir / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    _copy_project_tree(main_tex.parent, build_dir, work_dir, output_dir)

    target_name = main_tex.name
    rc = 1
    try:
        if engine == "tectonic":
            proc = subprocess.run(
                ["tectonic", "--color=never", "--keep-logs", target_name],
                cwd=str(build_dir),
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            rc = proc.returncode
            log_parts = [proc.stdout, proc.stderr]
            log_file = build_dir / f"{main_tex.stem}.log"
            if log_file.is_file():
                log_parts.append(log_file.read_text(encoding="utf-8", errors="replace"))
            log_txt = "\n".join(log_parts)
        else:
            cmd = [engine, "-interaction=nonstopmode", "-halt-on-error", target_name]
            p1 = subprocess.run(cmd, cwd=str(build_dir), capture_output=True, text=True, check=False, timeout=60)
            if uses_bib and tools.get("bibtex"):
                subprocess.run(["bibtex", main_tex.stem], cwd=str(build_dir), capture_output=True, text=True, check=False, timeout=30)
            subprocess.run(cmd, cwd=str(build_dir), capture_output=True, text=True, check=False, timeout=60)
            p3 = subprocess.run(cmd, cwd=str(build_dir), capture_output=True, text=True, check=False, timeout=60)
            rc = p3.returncode
            log_file = build_dir / f"{main_tex.stem}.log"
            log_txt = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else (p1.stdout + "\n" + p3.stdout)
    except subprocess.TimeoutExpired as exc:
        log_txt = f"! Compilation timed out using {engine} after timeout ({exc})."

    parsed_log = parse_tex_log(log_txt)
    if rc != 0 and not parsed_log["root_cause_errors"]:
        _append_unique(parsed_log["root_cause_errors"], f"error: {engine} exited with code {rc}")

    built_pdf = build_dir / f"{main_tex.stem}.pdf"
    previews: list[str] = []
    out_pdf = None
    if built_pdf.is_file() and built_pdf.stat().st_size > 0:
        out_pdf = output_dir / built_pdf.name
        shutil.copy2(built_pdf, out_pdf)
        if tools.get("pdftoppm"):
            prev_dir = output_dir / "preview"
            prev_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(["pdftoppm", "-png", "-r", "120", "-f", "1", "-l", "3", str(out_pdf), str(prev_dir / "page")], capture_output=True, check=False)
            previews = [str(p.relative_to(output_dir)) for p in sorted(prev_dir.glob("*.png"))]

    return {
        "compiled": bool(rc == 0 and out_pdf and not parsed_log["root_cause_errors"]),
        "engine": engine,
        "pdf_path": str(out_pdf.relative_to(output_dir)) if out_pdf else None,
        "preview_pngs": previews,
        **parsed_log,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and compile LaTeX project.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--skip-compile", action="store_true", help="Run static pre-flight audit only without invoking compiler.")
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    scan_dir = args.input_dir or (args.case_json.parent if args.case_json else Path("."))
    tex_files = sorted(scan_dir.rglob("*.tex")) if scan_dir.is_dir() else []
    bib_files = sorted(scan_dir.rglob("*.bib")) if scan_dir.is_dir() else []

    if not tex_files:
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "uncertainty": [{"issue": "missing_tex", "detail": "No .tex files found."}],
            "change_records": [{"step": "latex_build_audit", "summary": "No .tex inputs found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    tools = probe_tex_tools()
    static = static_audit(tex_files, bib_files)
    main_tex = Path(static["main_tex"])
    if args.skip_compile:
        build_res = {"compiled": False, "engine": None, "pdf_path": None, "preview_pngs": [], "root_cause_errors": [], "warnings": [], "reason": "Skipped live compilation (--skip-compile)."}
    else:
        build_res = run_build(main_tex, args.work_dir, args.output_dir, tools, uses_bib=bool(bib_files))

    audit = {"tools": tools, "static_audit": static, "build_result": build_res}
    (args.work_dir / "latex_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

    uncertainty: list[dict[str, Any]] = []
    if not build_res["compiled"]:
        uncertainty.append(
            {
                "issue": "compilation_not_completed",
                "detail": build_res.get("reason") or f"Root errors: {build_res.get('root_cause_errors')}",
            }
        )
    if static["missing_class_files"]:
        uncertainty.append({"issue": "missing_class_files", "files": static["missing_class_files"]})
    if static["missing_inputs"]:
        uncertainty.append({"issue": "missing_inputs", "details": static["missing_inputs"]})
    if static["env_issues"]:
        uncertainty.append({"issue": "env_issues", "details": static["env_issues"]})
    if static["duplicate_labels"]:
        uncertainty.append({"issue": "duplicate_labels", "keys": static["duplicate_labels"]})
    if static["math_issues"]:
        uncertainty.append({"issue": "math_issues", "details": static["math_issues"]})
    if static["unresolved_refs"]:
        uncertainty.append({"issue": "unresolved_refs", "keys": static["unresolved_refs"]})
    if static["unresolved_cites"]:
        uncertainty.append({"issue": "unresolved_cites", "keys": static["unresolved_cites"]})

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    has_static_err = bool(
        static["env_issues"]
        or static["missing_inputs"]
        or static["duplicate_labels"]
        or static["math_issues"]
        or static["unresolved_refs"]
        or static["unresolved_cites"]
    )
    result["status"] = "completed" if (build_res["compiled"] and not has_static_err) else "partial"
    result["sources"] = [{"path": str(p)} for p in tex_files + bib_files]
    result["static_audit"] = static
    result["build_result"] = build_res
    rec_engine = build_res.get("engine") or "pdflatex"
    if rec_engine == "tectonic":
        commands = [f"tectonic {main_tex.name}"]
    else:
        commands = [
            f"{rec_engine} {main_tex.name}",
            f"bibtex {main_tex.stem}" if bib_files else "# no bibtex pass needed",
            f"{rec_engine} {main_tex.name}",
            f"{rec_engine} {main_tex.name}",
        ]
    result["build_instructions"] = {
        "recommended_engine": rec_engine,
        "commands": commands,
    }
    result["uncertainty"] = uncertainty
    result["change_records"] = [
        {
            "step": "latex_build_audit",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Audited {len(tex_files)} .tex and {len(bib_files)} .bib files; compiled={build_res['compiled']}.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"LaTeX audit complete (compiled={build_res['compiled']}) -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
