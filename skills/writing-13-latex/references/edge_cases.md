# Edge Cases — Writing 13 LaTeX Writing & Compilation

1. **Compiler Unavailable Locally:** Report `compiled: false` and `status: "partial"` honestly while still running full static checks (`env_issues`, `\ref`/`\label`, `\cite`/`.bib`, `hyperref` ordering).
2. **Root-Cause vs. Cascade Errors:** Fix the earliest `! ...` error first; undefined reference warnings resolve after the 2nd/3rd pass + `bibtex`.
3. **Wide Tables:** Prefer `booktabs` + `tabularx` / `threeparttable` over aggressive `\resizebox` scaling.
