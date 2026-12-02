---
name: writing-13-latex
description: LaTeX authoring, static structural/citation/math auditing, multi-pass compilation with root-cause vs. cascade log parsing, PNG page preview rendering, and reproducible build verification.
---

# Writing 13: LaTeX Authoring & Compilation

Produce clean, template-compliant, compilable `.tex` + `.bib` projects with balanced environments, converged `\cite`/`\ref` cross-references, cascade-free error diagnosis, and rendered PDF/PNG verification when a TeX engine is available.

## When to Use

Use this skill whenever authoring, auditing, debugging, or compiling modular LaTeX (`.tex`/`.bib`/`.cls`/`.sty`) manuscripts and rendering preview PNGs.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task only asks for plain-text language polishing (`writing-02`), reference deduplication without TeX build verification (`writing-04`), or PDF-to-JSON parsing (`reading-01`).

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
Probes `latexmk`, `pdflatex`, `xelatex`, `lualatex`, `tectonic`, `bibtex`, `biber`, `chktex`, `pdftoppm`, and `pdfinfo`. Performs static checks (balanced `\begin`/`\end`, `hyperref` load order, `\ref` vs `\label`, `\cite` vs `.bib`/`\bibitem`, wide tables/floats) and runs multi-pass compilation + PNG preview rendering when available.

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

### Step 5: `output_contract` & Case Question Completion, Then Build Instructions & Audit Metadata
Inspect `task.md` and every key in `/input/case.json`'s `output_contract`; ensure every declared key, `.tex`/`.bib` artifact, and `build_instructions` field (exact engine, pass sequence, required packages) is complete and verified via `verify_latex.py` after final edits.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library; uses `tectonic` / `pdflatex` / `xelatex` / `lualatex`, `bibtex`, `chktex`, `pdftoppm`, and `pdfinfo` when present in the container.
- **Limits:** If no TeX compiler is installed, reports static audit findings honestly with `compiled: false` without fabricating compilation success.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
