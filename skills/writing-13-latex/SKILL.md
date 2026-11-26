---
name: writing-13-latex
description: LaTeX authoring, static structural/citation/math auditing, multi-pass compilation with root-cause vs. cascade log parsing, PNG page preview rendering, and reproducible build verification.
---

# Writing 13: LaTeX Authoring & Compilation

Produce clean, template-compliant, compilable `.tex` + `.bib` projects with balanced environments, converged `\cite`/`\ref` cross-references, cascade-free error diagnosis, and rendered PDF/PNG verification when a TeX engine is available.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and `.tex`/`.bib`/`.cls`/`.sty` files under `/input/`.
- **Working directory:** `/app/work` (`latex_audit.json`, `build/`, `preview/`).
- **Deliverables:** `/app/output/result.json` (preserving `case_id` and `output_contract`), updated `.tex`/`.bib` sources under `/app/output/`, and compiled `.pdf` + rendered `.png` previews when TeX compiler is present.
- **Honesty rule:** Never report `"compiled": true` if no TeX compiler ran or compilation exited non-zero without a valid PDF.

## 5-Step Workflow

### Step 1: Probe TeX Toolchain & Run Static + Build Audit
```bash
python3 /skills/weekly-skill/scripts/latex_build_audit.py \
  --case-json /input/case.json \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
Probes `latexmk`, `pdflatex`, `xelatex`, `lualatex`, `bibtex`, `biber`, `chktex`, `pdftoppm`, and `pdfinfo`. Performs static checks (balanced `\begin`/`\end`, `hyperref` load order, `\ref` vs `\label`, `\cite` vs `.bib`, wide tables/floats) and runs multi-pass compilation + PNG preview rendering when available.

### Step 2: Fix Root-Cause Errors (Not Cascade Symptoms)
Review `root_cause_errors` in `/app/work/latex_audit.json`:
- Fix missing braces, undefined control sequences, package ordering (`hyperref` last except `cleveref`), missing `\label`s, or malformed `.bib` keys first; re-run build to confirm cascade warnings disappear.

### Step 3: Check Math, Tables & Float Placement
Verify multi-line equation alignment (`align`), consistent subscript/superscript & `\text{}` units, booktabs (`\toprule`/`\midrule`/`\bottomrule`) without brute-force `\resizebox` distortion, and non-overflowing columns.

### Step 4: Run Final LaTeX & Deliverable Verifier (`verify_latex.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_latex.py \
  --case-json /input/case.json \
  --audit /app/work/latex_audit.json \
  --result /app/output/result.json
```
Confirms balanced environments, 0 unresolved `\cite`/`\ref` keys, consistent compile status, and reproducible build recipe.

### Step 5: Finalize Build Instructions & Audit Metadata
Ensure `build_instructions` specifies exact engine (`pdflatex`/`xelatex`), pass sequence (`pdflatex -> bibtex -> pdflatex -> pdflatex`), and required packages.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
