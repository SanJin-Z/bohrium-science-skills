# Edge Cases — Writing 13 LaTeX Writing & Compilation

1. **Compiler Unavailable Locally:** Report `compiled: false` and `status: "partial"` honestly with `uncertainty` explaining the missing compiler; static auditing (`env_issues`, `syntax_issues`, `math_issues`, `table_float_issues`, `\ref`/`\label`, `\cite`/`.bib`/`.bbl`, `hyperref` ordering) still runs and `--strict` permits honest `partial`.
2. **Root-Cause vs. Cascade Errors:** Fix the earliest root error (`file:line` in `diagnostics`) first; undefined references and `?` citations typically converge once `.bib`/`.bbl` and 2–3 TeX passes succeed.
3. **CJK / Unicode Manuscripts:** Sources using `xeCJK`, `ctexart`/`ctex`, `fontspec`, `unicode-math`, or CJK characters require `xelatex` or `lualatex` (or `tectonic`) rather than `pdflatex`; verify declared fonts against `fc-list`.
4. **`biblatex` + `biber` vs. `bibtex` vs. `.bbl`:** `\addbibresource` / `\usepackage{biblatex}` requires `biber` rather than `bibtex`; arXiv bundles with only `.bbl` and no `.bib` are resolved via `\bibitem` scanning.
5. **Float `\label` After `\caption`:** Always place `\label{tab:...}` / `\label{fig:...}` *after* `\caption{...}` inside `table`/`figure` (outside `subfigure` children) so `\ref` binds the float number rather than the enclosing section.
6. **Wide Tables & Overflow:** Prefer `booktabs` (`\toprule`/`\midrule`/`\bottomrule`, never mixed with `\hline`) + `tabularx` / `longtable` / `threeparttable` over `\resizebox` distortion; avoid rigid `[h]` float specifiers (`[htbp]`).
7. **Package Order & Option Clashes:** Load `hyperref` after general packages and before `cleveref`/`glossaries`/`bookmark`; avoid duplicate `\usepackage` with conflicting `[options]` (use `\PassOptionsToPackage`).
8. **Template Quirks & Stale Intermediates:** In `revtex4-2`, `\begin{abstract}` must precede `\maketitle`; always clear stale `.aux`/`.bbl`/`.bcf` files in the build directory before re-compiling after structural fixes.
9. **Subfiles / Standalone Entry Selection:** When auxiliary `standalone` or `subfiles` `.tex` files exist, select the main root documentclass (or pass `--main-tex`).
