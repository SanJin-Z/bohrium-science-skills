#!/usr/bin/env python3
"""Static LaTeX/.bib auditor, multi-pass compiler runner, log classifier, and PNG previewer."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import difflib
except ImportError:
    difflib = None  # type: ignore[assignment]

ENV_TOKEN_RE = re.compile(r"\\(begin|end)\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
REF_RE = re.compile(
    r"\\(?:eq|page|auto|name|c|C|cpage|v|V|sub|f|F)?ref\*?\{([^}]+)\}"
    r"|\\hyperref\[([^\]]+)\]"
)
RANGE_REF_RE = re.compile(r"\\(?:c|C|cpage)refrange\{([^}]+)\}\{([^}]+)\}")
CITE_RE = re.compile(
    r"\\(?:cite(?:[pt]|alp|alt|author|year|yearpar|num)?|autocite|parencite|textcite|supercite|footcite|fullcite|smartcite|nocite)"
    r"\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}"
)
BIB_ENTRY_RE = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,")
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}")
USEPKG_RE = re.compile(r"\\usepackage(?:\[([^\]]*)\])?\{([^}]+)\}")
REQPKG_RE = re.compile(r"\\RequirePackage(?:\[([^\]]*)\])?\{([^}]+)\}")
DOCCLASS_NAME_RE = re.compile(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}")
INPUT_RE = re.compile(r"\\(?:input|include|subfile)\{([^}]+)\}")
IMPORT_RE = re.compile(r"\\import\{([^}]+)\}\{([^}]+)\}")
BIB_CMD_RE = re.compile(r"\\bibliography\{([^}]+)\}")
BIBRES_RE = re.compile(r"\\addbibresource(?:\[[^\]]*\])?\{([^}]+)\}")
GRAPHICSPATH_RE = re.compile(r"\\graphicspath\{((?:\{[^}]+\}\s*)+)\}")
INCLUDEGRAPHICS_RE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}")
FONT_CMD_RE = re.compile(r"\\set(?:main|sans|mono|CJKmain|CJKsans|CJKmono)font(?:\[[^\]]*\])?\{([^}]+)\}")

STANDARD_CLS = {
    "article", "report", "book", "letter", "beamer", "revtex4-2", "revtex4-1",
    "IEEEtran", "acmart", "llncs", "elsarticle", "standalone", "ctexart", "ctexbook", "ctexrep", "memoir", "scrartcl",
}
VERBATIM_ENVS = ("verbatim*", "verbatim", "lstlisting", "minted", "comment", "filecontents*", "filecontents")
TEX_ESSENTIAL_EXTS = {
    ".tex", ".bib", ".bbl", ".cls", ".sty", ".bst", ".cbx", ".bbx", ".def",
    ".cfg", ".clo", ".fd", ".lco", ".csl", ".tikz", ".pgf", ".ttf", ".otf",
    ".tfm", ".map", ".enc",
}
MEDIA_DATA_EXTS = {".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg", ".csv", ".tsv", ".dat", ".txt"}
GRAPHICS_EXTS = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".pytest_cache"}
SKIP_BUILD_FILES = {"result.json", "latex_audit.json", "audit_summary.md"}
SKIP_BUILD_SUFFIXES = {".aux", ".log", ".out", ".toc", ".fls", ".fdb_latexmk", ".gz", ".blg", ".bcf", ".xml"}


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _strip_line_comments_and_inline_verb(line: str) -> str:
    """Strip inline \\verb<d>...<d> content and % comments on a single line."""
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "\\" and i + 1 < n and line[i + 1] in ("%", "\\"):
            out.append(line[i : i + 2])
            i += 2
            continue
        if line[i] == "%":
            break
        if line.startswith("\\verb", i):
            prev_ok = i == 0 or line[i - 1] != "\\"
            j = i + 5
            if prev_ok and j < n and line[j] == "*":
                j += 1
            if prev_ok and j < n and not line[j].isalpha():
                delim = line[j]
                end = line.find(delim, j + 1)
                if end != -1:
                    out.append(line[i : j + 1])
                    out.append(" " * (end - j - 1))
                    out.append(delim)
                    i = end + 1
                    continue
        out.append(line[i])
        i += 1
    return "".join(out)


def _strip_comments_and_verbatim(text: str) -> str:
    """Remove comments and verbatim-like env interiors while preserving line numbers."""
    lines = text.splitlines()
    cleaned_lines = [_strip_line_comments_and_inline_verb(ln) for ln in lines]
    cleaned = "\n".join(cleaned_lines)

    for env in VERBATIM_ENVS:
        esc = re.escape(env)
        pat = re.compile(rf"(\\begin\{{{esc}\}})(.*?)(\\end\{{{esc}\}})", re.DOTALL)

        def _repl(m: re.Match[str]) -> str:
            inner = re.sub(r"[^\n]", " ", m.group(2))
            return f"{m.group(1)}{inner}{m.group(3)}"

        cleaned = pat.sub(_repl, cleaned)
    return cleaned


def _line_of_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _is_macro_token(key: str) -> bool:
    k = key.strip()
    return (not k) or ("#" in k) or k.startswith("\\")


def _select_main_tex(tex_files: list[Path], scan_dir: Path, explicit_main: Path | None = None) -> Path | None:
    if explicit_main and explicit_main.is_file():
        return explicit_main
    candidates: list[tuple[int, str, Path]] = []
    scan_resolved = scan_dir.resolve()
    for tf in tex_files:
        clean = _strip_comments_and_verbatim(tf.read_text(encoding="utf-8", errors="replace"))
        cm = DOCCLASS_NAME_RE.search(clean)
        if not cm:
            continue
        cls_name = cm.group(1).strip()
        score = 0
        if cls_name in {"standalone", "subfiles"}:
            score -= 100
        if "\\begin{document}" in clean:
            score += 50
        try:
            rel_parts = tf.resolve().relative_to(scan_resolved).parts
            score -= 5 * max(0, len(rel_parts) - 1)
        except ValueError:
            pass
        lname = tf.name.lower()
        if lname == "main.tex":
            score += 20
        elif lname in {"paper.tex", "ms.tex", "manuscript.tex"}:
            score += 15
        score += 2 * len(INPUT_RE.findall(clean))
        candidates.append((score, str(tf), tf))
    if candidates:
        candidates.sort(key=lambda x: (-x[0], x[1]))
        return candidates[0][2]
    return tex_files[0] if tex_files else None


def _resolve_input_tree(main_tex: Path) -> tuple[list[Path], list[str]]:
    """Recursively resolve \\input, \\include, \\subfile, and \\import graph starting from main_tex."""
    visited: list[Path] = []
    missing_inputs: list[str] = []
    seen: set[Path] = set()

    def _try_resolve(base_dir: Path, target: str) -> Path | None:
        t = target.strip()
        cand = base_dir / (t if t.endswith(".tex") else f"{t}.tex")
        if cand.is_file():
            return cand
        return None

    def _walk(p: Path) -> None:
        rp = p.resolve()
        if rp in seen or not p.is_file():
            return
        seen.add(rp)
        visited.append(p)
        clean_txt = _strip_comments_and_verbatim(p.read_text(encoding="utf-8", errors="replace"))
        for m in INPUT_RE.finditer(clean_txt):
            inc = m.group(1).strip()
            if _is_macro_token(inc):
                continue
            cand = _try_resolve(main_tex.parent, inc) or _try_resolve(p.parent, inc)
            if cand:
                _walk(cand)
            else:
                ln = _line_of_offset(clean_txt, m.start())
                _append_unique(missing_inputs, f"{p.name}:{ln}: missing input target '{inc}'")
        for m in IMPORT_RE.finditer(clean_txt):
            imp_dir, imp_file = m.group(1).strip(), m.group(2).strip()
            if _is_macro_token(imp_dir) or _is_macro_token(imp_file):
                continue
            cand = _try_resolve(main_tex.parent / imp_dir, imp_file) or _try_resolve(p.parent / imp_dir, imp_file)
            if cand:
                _walk(cand)
            else:
                ln = _line_of_offset(clean_txt, m.start())
                _append_unique(missing_inputs, f"{p.name}:{ln}: missing import target '{imp_dir}{imp_file}'")

    _walk(main_tex)
    return visited, missing_inputs


def _get_tool_version(tool_name: str, tool_path: str | None) -> str | None:
    if not tool_path:
        return None
    flag = "-version" if tool_name in ("pdftotext", "pdftoppm", "pdfinfo") else "--version"
    try:
        proc = subprocess.run([tool_path, flag], capture_output=True, text=True, check=False, timeout=5)
        out = (proc.stdout or proc.stderr or "").strip()
        for ln in out.splitlines():
            s = ln.strip()
            if s:
                return s[:120]
    except Exception:
        return None
    return None


def probe_tex_tools() -> dict[str, str | None]:
    tools = (
        "latexmk", "pdflatex", "xelatex", "lualatex", "tectonic",
        "bibtex", "biber", "chktex", "pdftoppm", "pdfinfo", "fc-list",
    )
    return {t: shutil.which(t) for t in tools}


def _check_brace_balance(clean: str, filename: str) -> str | None:
    """Check balanced { and } ignoring escaped braces \\{ and \\}."""
    depth = 0
    open_stack: list[int] = []
    i = 0
    n = len(clean)
    while i < n:
        ch = clean[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
            open_stack.append(i)
        elif ch == "}":
            if depth == 0:
                ln = _line_of_offset(clean, i)
                return f"{filename}:{ln}: unmatched closing brace '}}'"
            depth -= 1
            open_stack.pop()
        i += 1
    if open_stack:
        ln = _line_of_offset(clean, open_stack[0])
        return f"{filename}:{ln}: unclosed '{{' ({len(open_stack)} unclosed brace(s))"
    return None


def _check_float_label_order(clean: str, filename: str) -> list[str]:
    """Detect \\label appearing before \\caption at top-level of figure/table floats."""
    issues: list[str] = []
    float_re = re.compile(r"\\begin\{(figure\*?|table\*?)\}(.*?)\\end\{\1\}", re.DOTALL)
    sub_re = re.compile(r"\\begin\{(subfigure|subtable)\}.*?\\end\{\1\}", re.DOTALL)
    for fm in float_re.finditer(clean):
        env_name = fm.group(1)
        body = sub_re.sub(lambda sm: re.sub(r"[^\n]", " ", sm.group(0)), fm.group(2))
        cap_m = re.search(r"\\caption(?:\[[^\]]*\])?\{", body)
        lbl_m = LABEL_RE.search(body)
        if lbl_m and (not cap_m or lbl_m.start() < cap_m.start()):
            ln = _line_of_offset(clean, fm.start(2) + lbl_m.start())
            issues.append(
                f"{filename}:{ln}: \\label{{{lbl_m.group(1)}}} appears before \\caption in {env_name} (binds section number instead of float number)"
            )
    return issues


def _audit_bib_files(bib_files: list[Path]) -> tuple[set[str], list[str]]:
    bib_keys: set[str] = set()
    bib_issues: list[str] = []
    seen_key_loc: dict[str, str] = {}
    for bf in bib_files:
        txt = bf.read_text(encoding="utf-8", errors="replace")
        clean_bib = "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in txt.splitlines())
        brace_err = _check_brace_balance(clean_bib, bf.name)
        if brace_err:
            bib_issues.append(brace_err)
        for m in BIB_ENTRY_RE.finditer(clean_bib):
            etype = m.group(1).lower()
            if etype in {"comment", "preamble", "string"}:
                continue
            key = m.group(2).strip()
            ln = _line_of_offset(clean_bib, m.start())
            if key in seen_key_loc:
                bib_issues.append(f"{bf.name}:{ln}: duplicate BibTeX key '{key}' (previously in {seen_key_loc[key]})")
            else:
                seen_key_loc[key] = f"{bf.name}:{ln}"
            bib_keys.add(key)
    return bib_keys, bib_issues


def static_audit(
    tex_files: list[Path],
    bib_files: list[Path],
    bbl_files: list[Path] | None = None,
    scan_dir: Path | None = None,
    explicit_main: Path | None = None,
) -> dict[str, Any]:
    labels: set[str] = set()
    duplicate_labels: list[str] = []
    refs: set[str] = set()
    cites: set[str] = set()
    bibitem_found = False
    env_issues: list[str] = []
    syntax_issues: list[str] = []
    pkg_issues: list[str] = []
    option_clashes: list[str] = []
    all_pkgs: set[str] = set()
    pkg_options_seen: dict[str, tuple[str, str]] = {}
    math_issues: list[str] = []
    math_warnings: list[str] = []
    table_float_issues: list[str] = []
    table_float_warnings: list[str] = []
    missing_class_files: list[str] = []
    missing_graphics: list[str] = []
    declared_bibs: list[str] = []
    declared_fonts: list[str] = []
    graphics_paths: list[str] = []

    root_dir = scan_dir or (tex_files[0].parent if tex_files else Path("."))
    main_tex = _select_main_tex(tex_files, root_dir, explicit_main=explicit_main)
    documentclass = ""
    if main_tex:
        clean_main = _strip_comments_and_verbatim(main_tex.read_text(encoding="utf-8", errors="replace"))
        cm = DOCCLASS_NAME_RE.search(clean_main)
        if cm:
            documentclass = cm.group(1).strip()
            if documentclass not in STANDARD_CLS and not (main_tex.parent / f"{documentclass}.cls").is_file() and not (root_dir / f"{documentclass}.cls").is_file():
                missing_class_files.append(f"{documentclass}.cls")
        ordered_tex, missing_inputs = _resolve_input_tree(main_tex)
    else:
        ordered_tex, missing_inputs = list(tex_files), []

    for tf in tex_files:
        if tf not in ordered_tex:
            ordered_tex.append(tf)

    # Scan local .cls/.sty files for packages they already load
    local_style_files: list[Path] = []
    if root_dir.is_dir():
        local_style_files = sorted(list(root_dir.rglob("*.cls")) + list(root_dir.rglob("*.sty")) + list(root_dir.rglob("*.bst")))
    for sf in local_style_files:
        if sf.suffix in (".cls", ".sty"):
            sclean = _strip_comments_and_verbatim(sf.read_text(encoding="utf-8", errors="replace"))
            for _, grp in REQPKG_RE.findall(sclean) + USEPKG_RE.findall(sclean):
                for p in grp.split(","):
                    if p.strip():
                        all_pkgs.add(p.strip())

    bib_keys, bib_issues = _audit_bib_files(bib_files)
    for bbl in bbl_files or []:
        bclean = _strip_comments_and_verbatim(bbl.read_text(encoding="utf-8", errors="replace"))
        for bitem in BIBITEM_RE.findall(bclean):
            bkey = bitem.strip()
            if bkey and not _is_macro_token(bkey):
                bib_keys.add(bkey)
                bibitem_found = True

    cjk_char_found = False
    has_begin_doc = False
    has_end_doc = False
    has_title = False
    has_author = False
    has_maketitle = False
    has_abstract = False
    revtex_maketitle_order_ok = True
    has_bib_cmd = False
    bib_backend = "none"
    referenced_graphics_raw: list[tuple[Path, int, str]] = []

    for tf in ordered_tex:
        txt = tf.read_text(encoding="utf-8", errors="replace")
        clean = _strip_comments_and_verbatim(txt)

        if re.search(r"[\u4e00-\u9fff]", clean):
            cjk_char_found = True
        if "\\begin{document}" in clean:
            has_begin_doc = True
        if "\\end{document}" in clean:
            has_end_doc = True
        if "\\title" in clean:
            has_title = True
        if "\\author" in clean:
            has_author = True
        if "\\maketitle" in clean:
            has_maketitle = True
            if documentclass.startswith("revtex") and "\\begin{abstract}" in clean:
                if clean.find("\\maketitle") < clean.find("\\begin{abstract}"):
                    revtex_maketitle_order_ok = False
        if "\\begin{abstract}" in clean or "\\abstract{" in clean:
            has_abstract = True

        for fnt in FONT_CMD_RE.findall(clean):
            _append_unique(declared_fonts, fnt.strip())

        for gp_m in GRAPHICSPATH_RE.finditer(clean):
            for sub in re.findall(r"\{([^}]+)\}", gp_m.group(1)):
                _append_unique(graphics_paths, sub.strip())

        for ig_m in INCLUDEGRAPHICS_RE.finditer(clean):
            target = ig_m.group(1).strip()
            if not _is_macro_token(target):
                ln = _line_of_offset(clean, ig_m.start())
                referenced_graphics_raw.append((tf, ln, target))

        for bm in BIB_CMD_RE.finditer(clean):
            has_bib_cmd = True
            if bib_backend == "none":
                bib_backend = "bibtex"
            for item in bm.group(1).split(","):
                bname = item.strip()
                if bname and not _is_macro_token(bname):
                    _append_unique(declared_bibs, bname if bname.endswith(".bib") else f"{bname}.bib")
        for brm in BIBRES_RE.finditer(clean):
            has_bib_cmd = True
            bib_backend = "biber"
            bname = brm.group(1).strip()
            if bname and not _is_macro_token(bname):
                _append_unique(declared_bibs, bname if bname.endswith(".bib") else f"{bname}.bib")

        if "\\resizebox" in clean:
            _append_unique(pkg_issues, f"{tf.name}: uses \\resizebox (consider booktabs/tabularx instead of brute scaling)")
            _append_unique(table_float_warnings, f"{tf.name}: uses \\resizebox (prefer tabularx/booktabs over font distortion)")
        if "\\scalebox" in clean and "\\begin{tabular" in clean:
            _append_unique(table_float_warnings, f"{tf.name}: uses \\scalebox with tabular")

        for tab_m in re.finditer(r"\\begin\{tabular\*?\}.*?\\end\{tabular\*?\}", clean, re.DOTALL):
            tbody = tab_m.group(0)
            if "\\hline" in tbody and any(cmd in tbody for cmd in ("\\toprule", "\\midrule", "\\bottomrule")):
                ln = _line_of_offset(clean, tab_m.start())
                _append_unique(table_float_warnings, f"{tf.name}:{ln}: mixes \\hline and booktabs rules inside tabular")

        for fl_m in re.finditer(r"\\begin\{(table|figure)\}\[h\]", clean):
            ln = _line_of_offset(clean, fl_m.start())
            _append_unique(table_float_warnings, f"{tf.name}:{ln}: rigid [h] placement on {fl_m.group(1)} (consider [htbp])")

        table_float_issues.extend(_check_float_label_order(clean, tf.name))

        brace_err = _check_brace_balance(clean, tf.name)
        if brace_err:
            syntax_issues.append(brace_err)

        # Math delimiter checks
        open_dm = len(re.findall(r"(?<!\\)\\\[", clean))
        close_dm = len(re.findall(r"(?<!\\)\\\]", clean))
        if open_dm != close_dm:
            math_issues.append(f"{tf.name}: unbalanced display math delimiters (\\[={open_dm}, \\]={close_dm})")
        open_im = len(re.findall(r"(?<!\\)\\\(", clean))
        close_im = len(re.findall(r"(?<!\\)\\\)", clean))
        if open_im != close_im:
            math_issues.append(f"{tf.name}: unbalanced inline math delimiters (\\(={open_im}, \\)={close_im})")
        dd_count = len(re.findall(r"(?<!\\)\$\$", clean))
        if dd_count % 2 != 0:
            math_issues.append(f"{tf.name}: odd number of $$ delimiters ({dd_count})")
        elif dd_count > 0:
            _append_unique(math_warnings, f"{tf.name}: uses legacy $$...$$ display math (prefer \\[...\\] or equation/align)")
        if "\\begin{eqnarray" in clean:
            _append_unique(math_warnings, f"{tf.name}: uses deprecated eqnarray (prefer align)")

        left_cnt = len(re.findall(r"\\left(?![a-zA-Z])", clean))
        right_cnt = len(re.findall(r"\\right(?![a-zA-Z])", clean))
        if left_cnt != right_cnt:
            math_issues.append(f"{tf.name}: unbalanced \\left/\\right delimiters (\\left={left_cnt}, \\right={right_cnt})")

        for lbl in LABEL_RE.findall(clean):
            lk = lbl.strip()
            if _is_macro_token(lk):
                continue
            if lk in labels and lk not in duplicate_labels:
                duplicate_labels.append(lk)
            labels.add(lk)
        for m in REF_RE.finditer(clean):
            rgrp = m.group(1) or m.group(2) or ""
            for x in rgrp.split(","):
                xk = x.strip()
                if not _is_macro_token(xk):
                    refs.add(xk)
        for a, b in RANGE_REF_RE.findall(clean):
            for xk in (a.strip(), b.strip()):
                if not _is_macro_token(xk):
                    refs.add(xk)
        for cgrp in CITE_RE.findall(clean):
            for x in cgrp.split(","):
                xk = x.strip()
                if xk and xk != "*" and not _is_macro_token(xk):
                    cites.add(xk)
        for bitem in BIBITEM_RE.findall(clean):
            bkey = bitem.strip()
            if bkey and not _is_macro_token(bkey):
                bib_keys.add(bkey)
                bibitem_found = True

        # Check balanced environments per file with file:line
        stack: list[tuple[str, int]] = []
        for m in ENV_TOKEN_RE.finditer(clean):
            kind, name = m.group(1), m.group(2)
            ln = _line_of_offset(clean, m.start())
            if kind == "begin":
                stack.append((name, ln))
            else:
                if not stack or stack[-1][0] != name:
                    top_desc = f"{stack[-1][0]}@{stack[-1][1]}" if stack else "empty"
                    env_issues.append(f"{tf.name}:{ln}: unmatched \\end{{{name}}} (stack top={top_desc})")
                else:
                    stack.pop()
        if stack:
            desc = ", ".join(f"{nm}@L{ln}" for nm, ln in stack[:5])
            env_issues.append(f"{tf.name}: unclosed environments [{desc}]")

        # Package load order & option clash check
        pkgs: list[str] = []
        for opts_raw, grp in USEPKG_RE.findall(clean):
            opts = re.sub(r"\s+", "", opts_raw or "")
            for p in grp.split(","):
                pn = p.strip()
                if not pn:
                    continue
                pkgs.append(pn)
                all_pkgs.add(pn)
                if opts:
                    if pn in pkg_options_seen and pkg_options_seen[pn][0] != opts:
                        msg = f"{tf.name}: option clash for package '{pn}' ([{pkg_options_seen[pn][0]}] in {pkg_options_seen[pn][1]} vs [{opts}])"
                        _append_unique(option_clashes, msg)
                        _append_unique(pkg_issues, msg)
                    else:
                        pkg_options_seen[pn] = (opts, tf.name)
        if "hyperref" in pkgs:
            hi = pkgs.index("hyperref")
            late_pkgs: list[str] = []
            for p in pkgs[hi + 1 :]:
                if p not in ("cleveref", "glossaries", "bookmark", "hyperref") and p not in late_pkgs:
                    late_pkgs.append(p)
            if late_pkgs:
                _append_unique(pkg_issues, f"{tf.name}: packages loaded after hyperref: {late_pkgs}")

    if "biblatex" in all_pkgs:
        bib_backend = "biber"
    elif bibitem_found and bib_backend == "none":
        bib_backend = "inline_thebibliography"
    elif bib_files and bib_backend == "none":
        bib_backend = "bibtex"

    # Verify declared .bib files exist (unless matching .bbl exists)
    existing_bib_names = {bf.name for bf in bib_files}
    existing_bbl_stems = {bf.stem for bf in (bbl_files or [])}
    missing_bib_files: list[str] = []
    for db in declared_bibs:
        stem = Path(db).stem
        if db not in existing_bib_names and not ((main_tex and (main_tex.parent / db).is_file()) or (root_dir / db).is_file()):
            if stem not in existing_bbl_stems:
                _append_unique(missing_bib_files, db)
                _append_unique(missing_inputs, f"missing declared bib resource '{db}'")

    # Verify referenced graphics exist
    base_search_dirs = [main_tex.parent if main_tex else root_dir, root_dir]
    for gp in graphics_paths:
        base_search_dirs.append((main_tex.parent if main_tex else root_dir) / gp)
        base_search_dirs.append(root_dir / gp)
    for tf, ln, target in referenced_graphics_raw:
        found = False
        for bd in base_search_dirs:
            for ext in GRAPHICS_EXTS:
                cand = bd / f"{target}{ext}"
                if cand.is_file():
                    found = True
                    break
            if found:
                break
        if not found:
            _append_unique(missing_graphics, f"{tf.name}:{ln}: missing graphic '{target}'")

    full_clean = "\n".join(
        _strip_comments_and_verbatim(tf.read_text(encoding="utf-8", errors="replace"))
        for tf in ordered_tex
    )
    if "\\multirow" in full_clean and "multirow" not in all_pkgs:
        _append_unique(pkg_issues, "Uses \\multirow without \\usepackage{multirow}")
    if "\\toprule" in full_clean and "booktabs" not in all_pkgs:
        _append_unique(pkg_issues, "Uses \\toprule without \\usepackage{booktabs}")

    if main_tex and not has_begin_doc:
        _append_unique(env_issues, f"{main_tex.name}: missing \\begin{{document}}")
    if main_tex and has_begin_doc and not has_end_doc:
        _append_unique(env_issues, f"{main_tex.name}: missing \\end{{document}}")

    missing_bib_cmd = bool(cites and not has_bib_cmd and not bibitem_found)
    if missing_bib_cmd:
        _append_unique(pkg_issues, "Uses \\cite without \\bibliography, \\addbibresource, or thebibliography")

    needs_unicode_engine = bool(
        cjk_char_found
        or documentclass in {"ctexart", "ctexbook", "ctexrep"}
        or any(p in all_pkgs for p in ("xeCJK", "ctex", "fontspec", "unicode-math", "polyglossia"))
    )

    unresolved_refs = sorted(refs - labels)
    has_bib_sources = bool(bib_files or bibitem_found or bbl_files)
    unresolved_cites = sorted(cites - bib_keys) if has_bib_sources else []

    return {
        "main_tex": str(main_tex) if main_tex else (str(tex_files[0]) if tex_files else None),
        "documentclass": documentclass,
        "tex_files": [str(t) for t in tex_files],
        "bib_files": [str(b) for b in bib_files],
        "bbl_files": [str(b) for b in (bbl_files or [])],
        "local_style_files": [p.name for p in local_style_files],
        "packages_used": sorted(all_pkgs),
        "bib_backend": bib_backend,
        "needs_unicode_engine": needs_unicode_engine,
        "declared_fonts": declared_fonts,
        "labels_count": len(labels),
        "known_labels": sorted(labels)[:500],
        "known_bib_keys": sorted(bib_keys)[:500],
        "duplicate_labels": duplicate_labels,
        "missing_inputs": missing_inputs,
        "missing_bib_files": missing_bib_files,
        "missing_class_files": missing_class_files,
        "missing_graphics": missing_graphics[:30],
        "refs_count": len(refs),
        "cites_count": len(cites),
        "bib_keys_count": len(bib_keys),
        "unresolved_refs": unresolved_refs,
        "unresolved_cites": unresolved_cites,
        "env_issues": env_issues,
        "syntax_issues": syntax_issues,
        "math_issues": math_issues,
        "math_warnings": math_warnings[:25],
        "table_float_issues": table_float_issues,
        "table_float_warnings": table_float_warnings[:25],
        "bib_issues": bib_issues,
        "option_clashes": option_clashes,
        "pkg_issues": pkg_issues[:30],
        "template_checks": {
            "has_begin_document": has_begin_doc,
            "has_end_document": has_end_doc,
            "has_title": has_title,
            "has_author": has_author,
            "has_maketitle": has_maketitle,
            "has_abstract": has_abstract,
            "revtex_maketitle_order_ok": revtex_maketitle_order_ok,
            "missing_bibliography_command": missing_bib_cmd,
        },
    }


def _classify_diag(msg: str) -> tuple[str, str]:
    low = msg.lower()
    if "font " in low and ("not loadable" in low or "cannot be found" in low or "not found" in low):
        return "missing_font", "Install font or switch to an available system/TeX font (use xelatex/lualatex with fc-list)."
    if "not found" in low and "file" in low:
        return "missing_file", "Check package/class/input file name and copy missing .cls/.sty/.tex into project."
    if "undefined control sequence" in low:
        return "undefined_control_sequence", "Fix macro typo or add the required \\usepackage{...}."
    if "emergency stop" in low or "ended by \\end" in low or "does not match" in low or "begin{" in low:
        return "environment_mismatch", "Balance \\begin{...}/\\end{...} or missing braces around the reported line."
    if "missing $" in low or "extra }" in low or "too many }" in low or "missing {" in low:
        return "math_or_brace", "Check $ / \\[ \\] math delimiters and { } brace balance."
    if "option clash" in low:
        return "package_clash", "Pass package options once via \\PassOptionsToPackage before loading."
    if "undefined" in low and ("reference" in low or "citation" in low):
        return "undefined_ref_or_cite", "Check \\label/\\cite spelling or run bibtex/biber + extra TeX pass."
    if "overfull \\hbox" in low:
        return "overfull_hbox", "Wrap wide table/math/URL using tabularx, align, or \\sloppy/\\allowbreak."
    return "tex_error", "Inspect the reported file and line number in the TeX source."


def parse_tex_log(log_text: str, blg_text: str = "") -> dict[str, Any]:
    root_errors: list[str] = []
    missing_files: list[str] = []
    missing_fonts: list[str] = []
    undefined_refs: list[str] = []
    overfull_hboxes: list[str] = []
    cascade_warnings: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    bib_errors: list[str] = []
    max_overfull_pt = 0.0
    rerun_needed = False

    noise_prefixes = (
        "error: something bad happened inside",
        "error: the xetex engine had an unrecoverable error",
        "caused by: halted on potentially-recoverable error",
    )
    file_line_err_re = re.compile(r"^(?:error:\s*)?([^\s:]+\.(?:tex|sty|cls|bib|bbl)):(\d+):\s*(.+)$")
    tec_seen_keys: set[tuple[str, int]] = set()
    lines = log_text.splitlines()
    for idx, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        slow = s.lower()
        if any(slow.startswith(np) for np in noise_prefixes):
            continue
        if "rerun to get cross-references right" in slow or "label(s) may have changed" in slow or "rerun latex" in slow:
            rerun_needed = True

        fl_m = file_line_err_re.match(s)
        if fl_m and ("error:" in slow or "undefined" in slow or "not found" in slow or "missing" in slow or "clash" in slow or "extra" in slow):
            f_name, l_num, body = fl_m.group(1), int(fl_m.group(2)), fl_m.group(3).strip()
            tec_seen_keys.add((Path(f_name).name, l_num))
            msg = f"{f_name}:{l_num}: {body}"
            _append_unique(root_errors, msg)
            if "LaTeX Error: File " in body and "not found" in body:
                _append_unique(missing_files, body.lstrip("! ").strip())
            if "Font " in body and ("not loadable" in body or "cannot be found" in body):
                _append_unique(missing_fonts, body.lstrip("! ").strip())
            cat, hint = _classify_diag(body)
            diagnostics.append({"file": f_name, "line": l_num, "category": cat, "severity": "error", "message": body, "fix_hint": hint})
            continue

        clean_s = s.lstrip("! ").strip()
        already_seen_body = any(clean_s == d.get("message", "").lstrip("! ").strip() for d in diagnostics)
        if "LaTeX Error: File " in s and "not found" in s:
            if not already_seen_body:
                _append_unique(missing_files, clean_s)
                _append_unique(root_errors, clean_s)
                cat, hint = _classify_diag(clean_s)
                diagnostics.append({"file": None, "line": None, "category": cat, "severity": "error", "message": clean_s, "fix_hint": hint})
        elif "Font " in s and ("not loadable" in s or "cannot be found" in s):
            if not already_seen_body:
                _append_unique(missing_fonts, clean_s)
                _append_unique(root_errors, clean_s)
                cat, hint = _classify_diag(clean_s)
                diagnostics.append({"file": None, "line": None, "category": cat, "severity": "error", "message": clean_s, "fix_hint": hint})
        elif s.startswith("!"):
            msg = s
            line_num: int | None = None
            for offset in range(1, 5):
                if idx + offset < len(lines):
                    nxt = lines[idx + offset].strip()
                    lm = re.match(r"^l\.(\d+)\b", nxt)
                    if lm:
                        line_num = int(lm.group(1))
                        msg = f"{s} ({nxt})"
                        break
            if line_num is not None and any(ln_seen == line_num for _, ln_seen in tec_seen_keys):
                continue
            _append_unique(root_errors, msg)
            cat, hint = _classify_diag(msg)
            diagnostics.append({"file": None, "line": line_num, "category": cat, "severity": "error", "message": msg, "fix_hint": hint})
        elif s.startswith("error:"):
            _append_unique(root_errors, s)
            cat, hint = _classify_diag(s)
            diagnostics.append({"file": None, "line": None, "category": cat, "severity": "error", "message": s, "fix_hint": hint})
        elif ("Reference `" in s or "Reference '" in s or "Citation `" in s or "Citation '" in s) and "undefined" in s:
            _append_unique(undefined_refs, s)
            _append_unique(cascade_warnings, s)
        elif "Overfull \\hbox" in s:
            _append_unique(overfull_hboxes, s)
            _append_unique(cascade_warnings, s)
            pt_m = re.search(r"([0-9]+(?:\.[0-9]+)?)pt too wide", s)
            if pt_m:
                max_overfull_pt = max(max_overfull_pt, float(pt_m.group(1)))

    if blg_text:
        for bln in blg_text.splitlines():
            bs = bln.strip()
            if not bs:
                continue
            if bs.startswith("ERROR -") or "I found no " in bs or "Repeated entry" in bs or "I couldn't open database file" in bs:
                _append_unique(bib_errors, bs)
            elif bs.startswith("Warning--I didn't find a database entry for"):
                _append_unique(bib_errors, bs)
                _append_unique(cascade_warnings, bs)

    return {
        "root_cause_errors": root_errors[:25],
        "missing_files": missing_files[:15],
        "missing_fonts": missing_fonts[:15],
        "undefined_refs_or_cites": undefined_refs[:25],
        "overfull_hboxes": overfull_hboxes[:25],
        "bib_errors": bib_errors[:20],
        "diagnostics": diagnostics[:25],
        "warnings": cascade_warnings[:25],
    }


def extract_log_metrics(log_text: str, parsed_log: dict[str, Any]) -> dict[str, Any]:
    """Compute scalar build log metrics separately so parse_tex_log stays list-valued."""
    low = log_text.lower()
    rerun_needed = (
        "rerun to get cross-references right" in low
        or "label(s) may have changed" in low
        or "rerun latex" in low
    )
    max_overfull_pt = 0.0
    for item in parsed_log.get("overfull_hboxes", []):
        pt_m = re.search(r"([0-9]+(?:\.[0-9]+)?)pt too wide", str(item))
        if pt_m:
            max_overfull_pt = max(max_overfull_pt, float(pt_m.group(1)))
    return {
        "max_overfull_pt": round(max_overfull_pt, 2),
        "rerun_needed": rerun_needed,
    }


def _copy_project_tree(
    src_root: Path,
    build_dir: Path,
    work_dir: Path,
    output_dir: Path,
    referenced_media_names: set[str] | None = None,
    main_pdf_name: str | None = None,
    max_unreferenced_files: int = 100,
    max_single_file_bytes: int = 25 * 1024 * 1024,
    max_total_media_bytes: int = 60 * 1024 * 1024,
) -> dict[str, Any]:
    src_resolved = src_root.resolve()
    build_resolved = build_dir.resolve()
    work_resolved = work_dir.resolve()
    output_resolved = output_dir.resolve()
    preview_resolved = (output_resolved / "preview").resolve()

    skip_work = work_resolved != src_resolved and src_resolved not in work_resolved.parents
    skip_output = output_resolved != src_resolved and src_resolved not in output_resolved.parents
    # Also skip work/output if they are strictly inside src_resolved
    if src_resolved in work_resolved.parents:
        skip_work = True
    if src_resolved in output_resolved.parents:
        skip_output = True

    ref_names = referenced_media_names or set()
    essential_items: list[Path] = []
    ref_media_items: list[Path] = []
    unref_media_items: list[Path] = []

    for item in sorted(src_resolved.rglob("*")):
        if not item.is_file():
            continue
        ri = item.resolve()
        if any(part in SKIP_DIRS for part in ri.relative_to(src_resolved).parts):
            continue
        if build_resolved == ri or build_resolved in ri.parents:
            continue
        if preview_resolved == ri or preview_resolved in ri.parents:
            continue
        if skip_work and (work_resolved == ri or work_resolved in ri.parents):
            continue
        if skip_output and (output_resolved == ri or output_resolved in ri.parents):
            continue
        if ri.name in SKIP_BUILD_FILES or ri.suffix.lower() in SKIP_BUILD_SUFFIXES:
            continue
        if src_resolved == output_resolved and main_pdf_name and ri.name == main_pdf_name:
            continue

        ext = ri.suffix.lower()
        if ext in TEX_ESSENTIAL_EXTS:
            essential_items.append(ri)
        elif ext in MEDIA_DATA_EXTS:
            if ri.stem in ref_names or ri.name in ref_names:
                ref_media_items.append(ri)
            else:
                unref_media_items.append(ri)

    copied = 0
    for ri in essential_items:
        dst = build_dir / ri.relative_to(src_resolved)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ri, dst)
        copied += 1

    total_media_bytes = 0
    skipped_media: list[str] = []
    for ri in ref_media_items:
        sz = ri.stat().st_size
        if sz > max_single_file_bytes:
            skipped_media.append(f"{ri.relative_to(src_resolved)} ({sz} bytes > limit)")
            continue
        dst = build_dir / ri.relative_to(src_resolved)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ri, dst)
        copied += 1
        total_media_bytes += sz

    unref_count = 0
    for ri in unref_media_items:
        sz = ri.stat().st_size
        if unref_count >= max_unreferenced_files or sz > max_single_file_bytes or (total_media_bytes + sz) > max_total_media_bytes:
            skipped_media.append(str(ri.relative_to(src_resolved)))
            continue
        dst = build_dir / ri.relative_to(src_resolved)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ri, dst)
        copied += 1
        unref_count += 1
        total_media_bytes += sz

    return {
        "copied_files": copied,
        "skipped_media_count": len(skipped_media),
        "skipped_large_or_excess_media": skipped_media[:20],
    }


def _check_missing_declared_fonts(declared_fonts: list[str], tools: dict[str, str | None]) -> list[str]:
    if not declared_fonts or not tools.get("fc-list"):
        return []
    try:
        proc = subprocess.run([tools["fc-list"] or "fc-list", ":", "family"], capture_output=True, text=True, check=False, timeout=5)
        avail = {part.strip().lower() for ln in proc.stdout.splitlines() for part in ln.split(",") if part.strip()}
        return [f"Declared font '{f}' not found in fc-list" for f in declared_fonts if f.lower() not in avail]
    except Exception:
        return []


def run_build(
    main_tex: Path,
    scan_root: Path,
    work_dir: Path,
    output_dir: Path,
    tools: dict[str, str | None],
    static: dict[str, Any],
    preferred_engine: str = "auto",
    preview_max_pages: int = 3,
) -> dict[str, Any]:
    needs_unicode = bool(static.get("needs_unicode_engine"))
    bib_backend = static.get("bib_backend", "none")
    uses_bib = bool(static.get("bib_files")) or bib_backend in {"bibtex", "biber"}

    engine: str | None = None
    if preferred_engine != "auto":
        engine = preferred_engine if tools.get(preferred_engine) else None
    else:
        order = ("xelatex", "lualatex", "tectonic", "pdflatex") if needs_unicode else ("pdflatex", "xelatex", "lualatex", "tectonic")
        for cand in order:
            if tools.get(cand):
                engine = cand
                break

    if not engine:
        return {
            "compiled": False,
            "engine": None,
            "engine_version": None,
            "passes_executed": [],
            "converged": False,
            "pdf_path": None,
            "page_count": 0,
            "preview_pngs": [],
            "root_cause_errors": [],
            "missing_files": [],
            "missing_fonts": _check_missing_declared_fonts(static.get("declared_fonts", []), tools),
            "undefined_refs_or_cites": [],
            "overfull_hboxes": [],
            "max_overfull_pt": 0.0,
            "bib_errors": [],
            "diagnostics": [],
            "warnings": [],
            "copy_stats": {},
            "reason": "No LaTeX compiler (pdflatex/xelatex/lualatex/tectonic) found in environment.",
        }

    build_dir = work_dir / "build"
    if build_dir.exists():
        shutil.rmtree(build_dir, ignore_errors=True)
    build_dir.mkdir(parents=True, exist_ok=True)

    # Collect referenced graphic stems to prioritize copying them
    ref_stems: set[str] = set()
    for tf_str in static.get("tex_files", []):
        tf = Path(tf_str)
        if tf.is_file():
            for gm in INCLUDEGRAPHICS_RE.findall(_strip_comments_and_verbatim(tf.read_text(encoding="utf-8", errors="replace"))):
                ref_stems.add(Path(gm.strip()).name)
                ref_stems.add(Path(gm.strip()).stem)

    copy_stats = _copy_project_tree(
        scan_root,
        build_dir,
        work_dir,
        output_dir,
        referenced_media_names=ref_stems,
        main_pdf_name=f"{main_tex.stem}.pdf",
    )

    try:
        rel_main = main_tex.resolve().relative_to(scan_root.resolve())
        build_cwd = (build_dir / rel_main).parent
        target_name = main_tex.name
    except ValueError:
        build_cwd = build_dir
        target_name = main_tex.name

    rc = 1
    passes_executed: list[str] = []
    blg_txt = ""
    log_txt = ""
    try:
        if engine == "tectonic":
            passes_executed.append("tectonic (auto multi-pass)")
            proc = subprocess.run(
                [tools["tectonic"] or "tectonic", "--color=never", "--keep-logs", target_name],
                cwd=str(build_cwd),
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            rc = proc.returncode
            log_parts = [proc.stdout, proc.stderr]
            log_file = build_cwd / f"{main_tex.stem}.log"
            if log_file.is_file():
                log_parts.append(log_file.read_text(encoding="utf-8", errors="replace"))
            log_txt = "\n".join(log_parts)
            blg_file = build_cwd / f"{main_tex.stem}.blg"
            if blg_file.is_file():
                blg_txt = blg_file.read_text(encoding="utf-8", errors="replace")
        else:
            eng_bin = tools[engine] or engine
            cmd = [eng_bin, "-file-line-error", "-interaction=nonstopmode", target_name]
            passes_executed.append(f"{engine} (pass 1)")
            p1 = subprocess.run(cmd, cwd=str(build_cwd), capture_output=True, text=True, check=False, timeout=60)
            rc = p1.returncode
            log_file = build_cwd / f"{main_tex.stem}.log"
            p1_log = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else p1.stdout
            fatal_p1 = (rc != 0 and not (build_cwd / f"{main_tex.stem}.pdf").is_file()) or ("! Emergency stop" in p1_log)
            if fatal_p1:
                log_txt = p1_log
            else:
                if bib_backend == "biber" and tools.get("biber") and (build_cwd / f"{main_tex.stem}.bcf").is_file():
                    passes_executed.append("biber")
                    subprocess.run([tools["biber"] or "biber", main_tex.stem], cwd=str(build_cwd), capture_output=True, text=True, check=False, timeout=45)
                elif uses_bib and tools.get("bibtex") and (build_cwd / f"{main_tex.stem}.aux").is_file():
                    passes_executed.append("bibtex")
                    subprocess.run([tools["bibtex"] or "bibtex", main_tex.stem], cwd=str(build_cwd), capture_output=True, text=True, check=False, timeout=30)

                passes_executed.append(f"{engine} (pass 2)")
                subprocess.run(cmd, cwd=str(build_cwd), capture_output=True, text=True, check=False, timeout=60)
                passes_executed.append(f"{engine} (pass 3)")
                p3 = subprocess.run(cmd, cwd=str(build_cwd), capture_output=True, text=True, check=False, timeout=60)
                rc = p3.returncode
                log_txt = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else (p1.stdout + "\n" + p3.stdout)
                if "Rerun to get" in log_txt or "Label(s) may have changed" in log_txt:
                    passes_executed.append(f"{engine} (pass 4)")
                    p4 = subprocess.run(cmd, cwd=str(build_cwd), capture_output=True, text=True, check=False, timeout=60)
                    rc = p4.returncode
                    log_txt = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else (log_txt + "\n" + p4.stdout)

                blg_file = build_cwd / f"{main_tex.stem}.blg"
                if blg_file.is_file():
                    blg_txt = blg_file.read_text(encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired as exc:
        log_txt = f"! Compilation timed out using {engine} after timeout ({exc})."

    parsed_log = parse_tex_log(log_txt, blg_text=blg_txt)
    if needs_unicode and engine == "pdflatex":
        _append_unique(parsed_log["warnings"], "Unicode/CJK source compiled with pdflatex; prefer xelatex or lualatex.")
    if rc != 0 and not parsed_log["root_cause_errors"]:
        _append_unique(parsed_log["root_cause_errors"], f"error: {engine} exited with code {rc}")
    for mf in _check_missing_declared_fonts(static.get("declared_fonts", []), tools):
        _append_unique(parsed_log["missing_fonts"], mf)

    built_pdf = build_cwd / f"{main_tex.stem}.pdf"
    previews: list[str] = []
    out_pdf = None
    page_count = 0
    if built_pdf.is_file() and built_pdf.stat().st_size > 0:
        out_pdf = output_dir / built_pdf.name
        shutil.copy2(built_pdf, out_pdf)
        if tools.get("pdfinfo"):
            try:
                pi = subprocess.run([tools["pdfinfo"] or "pdfinfo", str(out_pdf)], capture_output=True, text=True, check=False, timeout=5)
                pm = re.search(r"^Pages:\s*(\d+)", pi.stdout, re.MULTILINE)
                if pm:
                    page_count = int(pm.group(1))
            except Exception:
                pass
        if tools.get("pdftoppm"):
            prev_dir = output_dir / "preview"
            if prev_dir.exists():
                for old_png in prev_dir.glob("*.png"):
                    old_png.unlink()
            prev_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [tools["pdftoppm"] or "pdftoppm", "-png", "-r", "120", "-f", "1", "-l", str(max(1, preview_max_pages)), str(out_pdf), str(prev_dir / "page")],
                capture_output=True,
                check=False,
                timeout=30,
            )
            previews = [str(p.relative_to(output_dir)) for p in sorted(prev_dir.glob("*.png"))]

    log_metrics = extract_log_metrics(log_txt, parsed_log)
    compiled_ok = bool(rc == 0 and out_pdf and not parsed_log["root_cause_errors"])
    converged = bool(compiled_ok and not log_metrics["rerun_needed"] and not parsed_log["undefined_refs_or_cites"] and not parsed_log["bib_errors"])
    return {
        "compiled": compiled_ok,
        "engine": engine,
        "engine_version": _get_tool_version(engine, tools.get(engine)),
        "passes_executed": passes_executed,
        "converged": converged,
        "pdf_path": str(out_pdf.relative_to(output_dir)) if out_pdf else None,
        "page_count": page_count,
        "preview_pngs": previews,
        "copy_stats": copy_stats,
        **log_metrics,
        **parsed_log,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _probe_non_tex_materials(scan_dir: Path, orig_dir: Path, case_data: dict[str, Any]) -> list[str]:
    found: list[str] = []
    skip_names = {"case.json", "result.json", "latex_audit.json", "audit_summary.md"}
    for root in dict.fromkeys([orig_dir, scan_dir]):
        if not root or not root.is_dir():
            continue
        for item in sorted(root.rglob("*")):
            if not item.is_file() or any(part in SKIP_DIRS for part in item.parts):
                continue
            if item.name.lower() in skip_names:
                continue
            if item.suffix.lower() in {".md", ".txt", ".pdf", ".docx", ".json", ".yaml", ".yml", ".csv"}:
                s = str(item)
                if s not in found:
                    found.append(s)
    if not found:
        prompt_keys = ("task", "prompt", "instruction", "instructions", "topic", "manuscript", "content", "source_text", "materials")
        if any(case_data.get(k) for k in prompt_keys):
            found.append("case.json")
    return found[:30]


def _check_clean_rebuild_and_text(
    main_tex: Path,
    source_dir: Path,
    work_dir: Path,
    out_pdf: Path,
    tools: dict[str, str | None],
    static: dict[str, Any],
    preferred_engine: str,
) -> dict[str, Any]:
    """Recompile from clean /app/output sources without cached intermediates and verify PDF hash & text."""
    pdf_sha = _sha256_file(out_pdf)
    pdftotext_bin = shutil.which("pdftotext")
    readable_chars: int | None = None
    if pdftotext_bin:
        try:
            txt_proc = subprocess.run([pdftotext_bin, str(out_pdf), "-"], capture_output=True, text=True, check=False, timeout=15)
            if txt_proc.returncode == 0:
                readable_chars = len(txt_proc.stdout.strip())
        except Exception:
            readable_chars = None

    clean_work = work_dir / "clean_rebuild_work"
    clean_out = work_dir / "clean_rebuild_out"
    for d in (clean_work, clean_out):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
    clean_res = run_build(main_tex, source_dir, clean_work, clean_out, tools, static, preferred_engine=preferred_engine)
    clean_pdf_rel = clean_res.get("pdf_path")
    clean_pdf = (clean_out / clean_pdf_rel) if clean_pdf_rel else None
    clean_sha = _sha256_file(clean_pdf) if (clean_pdf and clean_pdf.is_file() and clean_pdf.stat().st_size > 0) else None
    return {
        "clean_rebuild_ok": bool(clean_res.get("compiled")),
        "pdf_sha256": pdf_sha,
        "clean_rebuild_sha256": clean_sha,
        "byte_identical": bool(clean_sha and clean_sha == pdf_sha),
        "pdftotext_chars": readable_chars,
    }


def _sync_editable_sources(source_dir: Path, output_dir: Path) -> list[str]:
    src_res = source_dir.resolve()
    out_res = output_dir.resolve()
    if src_res == out_res:
        return [str(p.relative_to(out_res)) for p in sorted(out_res.rglob("*.tex")) + sorted(out_res.rglob("*.bib"))]
    synced: list[str] = []
    for item in sorted(src_res.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(src_res)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if item.name in SKIP_BUILD_FILES or item.suffix.lower() in SKIP_BUILD_SUFFIXES:
            continue
        if item.suffix.lower() in {".tex", ".bib", ".cls", ".sty", ".bst"}:
            dst = out_res / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dst)
            synced.append(str(rel))
    return synced


def _compute_file_diffs(orig_dir: Path, edited_dir: Path) -> list[dict[str, Any]]:
    orig_res = orig_dir.resolve()
    edit_res = edited_dir.resolve()
    if orig_res == edit_res or not orig_res.is_dir() or not edit_res.is_dir():
        return []
    diffs: list[dict[str, Any]] = []
    for item in sorted(edit_res.rglob("*")):
        if not item.is_file() or item.suffix.lower() not in {".tex", ".bib"}:
            continue
        rel = item.relative_to(edit_res)
        orig_item = orig_res / rel
        new_lines = item.read_text(encoding="utf-8", errors="replace").splitlines()
        if not orig_item.is_file():
            diffs.append({"file": str(rel), "change": "added", "added_lines": len(new_lines), "removed_lines": 0})
            continue
        old_lines = orig_item.read_text(encoding="utf-8", errors="replace").splitlines()
        if old_lines == new_lines:
            continue
        added = 0
        removed = 0
        if difflib is not None:
            for dl in difflib.unified_diff(old_lines, new_lines, lineterm="", n=0):
                if dl.startswith("+") and not dl.startswith("+++"):
                    added += 1
                elif dl.startswith("-") and not dl.startswith("---"):
                    removed += 1
        else:
            added = max(0, len(new_lines) - len(old_lines))
            removed = max(0, len(old_lines) - len(new_lines))
        diffs.append({"file": str(rel), "change": "modified", "added_lines": added, "removed_lines": removed})
    return diffs[:30]


def _write_audit_summary(work_dir: Path, static: dict[str, Any], build_res: dict[str, Any]) -> None:
    lines = [
        "# LaTeX Audit Summary",
        f"- **Main TeX:** `{static.get('main_tex')}` (`documentclass={static.get('documentclass') or 'unknown'}`)",
        f"- **Engine:** `{build_res.get('engine')}` ({build_res.get('engine_version') or 'version unknown'}) | **Bib backend:** `{static.get('bib_backend')}`",
        f"- **Compiled:** `{build_res.get('compiled')}` | **Converged:** `{build_res.get('converged')}` | **Pages:** `{build_res.get('page_count', 0)}` | **Max overfull:** `{build_res.get('max_overfull_pt', 0.0)}pt`",
        f"- **Counts:** labels={static.get('labels_count', 0)}, refs={static.get('refs_count', 0)}, cites={static.get('cites_count', 0)}, bib_keys={static.get('bib_keys_count', 0)}",
    ]
    for label, key in (
        ("Root-cause build errors", build_res.get("root_cause_errors", [])),
        ("Environment issues", static.get("env_issues", [])),
        ("Syntax/brace issues", static.get("syntax_issues", [])),
        ("Math issues", static.get("math_issues", [])),
        ("Table/float issues", static.get("table_float_issues", [])),
        ("Missing inputs/bib", static.get("missing_inputs", [])),
        ("Unresolved \\ref", static.get("unresolved_refs", [])),
        ("Unresolved \\cite", static.get("unresolved_cites", [])),
        ("BibTeX issues", static.get("bib_issues", [])),
        ("Undefined refs/cites in log", build_res.get("undefined_refs_or_cites", [])),
    ):
        if key:
            lines.append(f"- **{label} ({len(key)}):** " + "; ".join(str(x) for x in key[:5]))
    if build_res.get("diagnostics"):
        lines.append("- **Top fix hints:**")
        for d in build_res["diagnostics"][:5]:
            loc = f"{d.get('file')}:{d.get('line')}" if d.get("line") else (d.get("file") or "log")
            lines.append(f"  - [{loc}] `{d.get('category')}`: {d.get('fix_hint')}")
    (work_dir / "audit_summary.md").write_text("\n".join(lines[:75]) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and compile LaTeX project.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--source-dir", type=Path, default=None, help="Directory of .tex/.bib sources to audit & build (defaults to --input-dir).")
    parser.add_argument("--main-tex", type=Path, default=None, help="Explicit entry .tex file.")
    parser.add_argument("--engine", choices=("auto", "pdflatex", "xelatex", "lualatex", "tectonic"), default="auto")
    parser.add_argument("--mode", choices=("auto", "inspect", "finalize"), default="auto")
    parser.add_argument("--sync-sources-to-output", action="store_true")
    parser.add_argument("--draft", type=Path, default=None, help="Optional JSON of custom output_contract fields to merge.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--skip-compile", action="store_true", help="Run static pre-flight audit only without invoking compiler.")
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    orig_dir = args.input_dir or (args.case_json.parent if args.case_json else Path("."))
    scan_dir = args.source_dir or orig_dir
    tex_files = sorted(scan_dir.rglob("*.tex")) if scan_dir.is_dir() else []
    bib_files = sorted(scan_dir.rglob("*.bib")) if scan_dir.is_dir() else []
    bbl_files = sorted(scan_dir.rglob("*.bbl")) if scan_dir.is_dir() else []

    tools = probe_tex_tools()
    tool_versions = {k: _get_tool_version(k, v) for k, v in tools.items() if v and k in ("pdflatex", "xelatex", "lualatex", "tectonic", "bibtex", "biber", "pdftoppm", "pdfinfo")}

    if not tex_files:
        materials = _probe_non_tex_materials(scan_dir, orig_dir, case_data)
        res: dict[str, Any] = {}
        contract = case_data.get("output_contract")
        if isinstance(contract, dict):
            for k, v in contract.items():
                res[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
        res["case_id"] = case_data.get("case_id", "")
        if materials and args.mode != "finalize":
            rec_eng = "tectonic" if tools.get("tectonic") else ("xelatex" if tools.get("xelatex") else "pdflatex")
            res["status"] = "in_progress"
            res["sources"] = [{"path": m} for m in materials]
            res["static_audit"] = {}
            res["build_result"] = {
                "compiled": False,
                "engine": rec_eng if tools.get(rec_eng) else None,
                "reason": "Greenfield LaTeX authoring: no pre-existing .tex files found; author .tex/.bib under /app/output then run --source-dir /app/output --mode finalize.",
            }
            res["build_instructions"] = {
                "recommended_engine": rec_eng,
                "engine_version": tool_versions.get(rec_eng),
                "commands": [f"{rec_eng} main.tex"] if rec_eng == "tectonic" else [f"{rec_eng} main.tex", "bibtex main", f"{rec_eng} main.tex", f"{rec_eng} main.tex"],
            }
            res["uncertainty"] = [{"issue": "greenfield_authoring_required", "detail": "No .tex inputs supplied; construct editable .tex/.bib from supplied task materials in /app/output/."}]
            res["change_records"] = [{"step": f"latex_build_audit:{args.mode}", "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "summary": f"Detected greenfield LaTeX task ({len(materials)} non-tex material(s)); awaiting .tex/.bib authoring."}]
            (args.work_dir / "audit_summary.md").write_text(
                "\n".join([
                    "# LaTeX Audit Summary (Greenfield Authoring)",
                    f"- **Task Mode:** `greenfield_authoring` (0 existing `.tex` files; {len(materials)} material source(s))",
                    f"- **Available Compilers:** `{[k for k, v in tools.items() if v]}` (recommended: `{rec_eng}`)",
                    f"- **Materials:** `{materials[:8]}`",
                    "- **Next Action:** Author editable `.tex`/`.bib` in `/app/output/`, then run `--source-dir /app/output --mode finalize`.",
                ]) + "\n",
                encoding="utf-8",
            )
            (args.work_dir / "latex_audit.json").write_text(json.dumps({"tools": tools, "tool_versions": tool_versions, "static_audit": {}, "build_result": res["build_result"]}, ensure_ascii=False, indent=2), encoding="utf-8")
            (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"LaTeX inspect complete (greenfield authoring mode, {len(materials)} materials) -> {args.output_dir / 'result.json'}")
            return 0
        res["status"] = "failed"
        res["sources"] = []
        res["uncertainty"] = [{"issue": "missing_tex", "detail": "No .tex files or authoring materials found."}]
        res["change_records"] = [{"step": "latex_build_audit", "summary": "No .tex or authoring inputs found."}]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    hint_main = args.main_tex
    if not hint_main and (case_data.get("main_tex") or case_data.get("entry_tex")):
        cand = scan_dir / str(case_data.get("main_tex") or case_data.get("entry_tex"))
        if cand.is_file():
            hint_main = cand

    static = static_audit(tex_files, bib_files, bbl_files=bbl_files, scan_dir=scan_dir, explicit_main=hint_main)
    main_tex = Path(static["main_tex"])

    if args.skip_compile:
        build_res: dict[str, Any] = {
            "compiled": False,
            "engine": None,
            "engine_version": None,
            "passes_executed": [],
            "converged": False,
            "pdf_path": None,
            "page_count": 0,
            "preview_pngs": [],
            "root_cause_errors": [],
            "missing_files": [],
            "missing_fonts": [],
            "undefined_refs_or_cites": [],
            "overfull_hboxes": [],
            "max_overfull_pt": 0.0,
            "bib_errors": [],
            "diagnostics": [],
            "warnings": [],
            "copy_stats": {},
            "reason": "Skipped live compilation (--skip-compile).",
        }
    else:
        build_res = run_build(main_tex, scan_dir, args.work_dir, args.output_dir, tools, static, preferred_engine=args.engine)

    synced_files: list[str] = []
    if args.mode == "finalize" or args.sync_sources_to_output:
        synced_files = _sync_editable_sources(scan_dir, args.output_dir)

    if args.mode == "finalize" and build_res.get("compiled") and build_res.get("pdf_path"):
        out_pdf_path = args.output_dir / str(build_res["pdf_path"])
        if out_pdf_path.is_file():
            rebuild_src = args.output_dir if synced_files or scan_dir.resolve() == args.output_dir.resolve() else scan_dir
            rebuild_tex = rebuild_src / main_tex.name if (rebuild_src / main_tex.name).is_file() else main_tex
            build_res["reproducible_build"] = _check_clean_rebuild_and_text(
                rebuild_tex, rebuild_src, args.work_dir, out_pdf_path, tools, static, preferred_engine=args.engine
            )

    audit = {
        "tools": tools,
        "tool_versions": tool_versions,
        "static_audit": static,
        "build_result": build_res,
    }
    (args.work_dir / "latex_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_audit_summary(args.work_dir, static, build_res)

    uncertainty: list[dict[str, Any]] = []
    if not build_res["compiled"]:
        uncertainty.append({"issue": "compilation_not_completed", "detail": build_res.get("reason") or f"Root errors: {build_res.get('root_cause_errors')}"})
    elif not build_res.get("converged"):
        uncertainty.append({"issue": "build_not_converged", "detail": f"Undefined refs/cites or bib errors remain: {build_res.get('undefined_refs_or_cites') or build_res.get('bib_errors')}"})
    for issue_name, key in (
        ("missing_class_files", "missing_class_files"),
        ("missing_inputs", "missing_inputs"),
        ("env_issues", "env_issues"),
        ("syntax_issues", "syntax_issues"),
        ("duplicate_labels", "duplicate_labels"),
        ("math_issues", "math_issues"),
        ("table_float_issues", "table_float_issues"),
        ("bib_issues", "bib_issues"),
        ("unresolved_refs", "unresolved_refs"),
        ("unresolved_cites", "unresolved_cites"),
        ("missing_graphics", "missing_graphics"),
    ):
        if static.get(key):
            uncertainty.append({"issue": issue_name, "details": static[key]})
    if build_res.get("missing_fonts"):
        uncertainty.append({"issue": "missing_fonts", "details": build_res["missing_fonts"]})

    # Non-destructive preservation of existing result.json or --draft
    result_path = args.output_dir / "result.json"
    result: dict[str, Any] = {}
    existing: dict[str, Any] = {}
    if result_path.is_file():
        try:
            loaded = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and (not case_data.get("case_id") or loaded.get("case_id") == case_data.get("case_id")):
                existing = loaded
        except Exception:
            existing = {}

    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            if k in existing and existing[k] not in ("", None, [], {}):
                result[k] = existing[k]
            else:
                result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    if args.draft and args.draft.is_file():
        draft_obj = json.loads(args.draft.read_text(encoding="utf-8"))
        if isinstance(draft_obj, dict):
            for k, v in draft_obj.items():
                if v not in ("", None):
                    result[k] = v

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    has_static_err = bool(
        static["env_issues"]
        or static["syntax_issues"]
        or static["missing_inputs"]
        or static["duplicate_labels"]
        or static["math_issues"]
        or static["table_float_issues"]
        or static["bib_issues"]
        or static["unresolved_refs"]
        or static["unresolved_cites"]
    )
    if args.mode == "inspect":
        result["status"] = "in_progress"
    else:
        result["status"] = "completed" if (build_res["compiled"] and build_res.get("converged", True) and not has_static_err) else "partial"

    result["sources"] = [{"path": str(p)} for p in tex_files + bib_files + bbl_files]
    result["static_audit"] = static
    result["build_result"] = build_res

    rec_engine = build_res.get("engine") or ("xelatex" if static.get("needs_unicode_engine") else "pdflatex")
    if rec_engine == "tectonic":
        commands = [f"tectonic {main_tex.name}"]
    else:
        bib_step = (
            f"biber {main_tex.stem}" if static.get("bib_backend") == "biber"
            else (f"bibtex {main_tex.stem}" if (bib_files or static.get("bib_backend") == "bibtex") else "# no bibtex pass needed")
        )
        commands = [f"{rec_engine} {main_tex.name}", bib_step, f"{rec_engine} {main_tex.name}", f"{rec_engine} {main_tex.name}"]
    result["build_instructions"] = {
        "recommended_engine": rec_engine,
        "engine_version": build_res.get("engine_version") or tool_versions.get(rec_engine),
        "bib_backend": static.get("bib_backend"),
        "documentclass": static.get("documentclass"),
        "packages_used": static.get("packages_used", []),
        "local_style_files": static.get("local_style_files", []),
        "passes_executed": build_res.get("passes_executed", []),
        "commands": commands,
    }
    result["uncertainty"] = uncertainty

    prior_changes = existing.get("change_records", []) if isinstance(existing.get("change_records"), list) else []
    file_diffs = _compute_file_diffs(orig_dir, args.output_dir if synced_files else scan_dir)
    new_record: dict[str, Any] = {
        "step": f"latex_build_audit:{args.mode}",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": f"Audited {len(tex_files)} .tex, {len(bib_files)} .bib, {len(bbl_files)} .bbl; compiled={build_res['compiled']}; status={result['status']}.",
    }
    if file_diffs:
        new_record["file_diffs"] = file_diffs
    if synced_files:
        new_record["output_tex_bib_files"] = synced_files[:30]
    result["change_records"] = prior_changes[-5:] + [new_record]

    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"LaTeX audit complete (mode={args.mode}, compiled={build_res['compiled']}, status={result['status']}) -> {result_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
