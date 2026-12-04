---
name: writing-13-latex
description: LaTeX authoring, static structural/math/float/bib auditing, multi-pass compilation with root-cause log parsing, PNG preview rendering, and reproducible build verification.
---

# Writing 13: LaTeX Authoring & Compilation

Deliver clean, template-compliant, editable `.tex`/`.bib` sources under `/app/output/` with balanced environments/braces, converged `\cite`/`\ref` cross-references, root-cause error diagnosis, and rendered PDF/PNG previews when a TeX compiler is available.

## When to Use

Use this skill whenever authoring, migrating, debugging, or compiling LaTeX (`.tex`/`.bib`/`.cls`/`.sty`) manuscripts and verifying cross-references, math, tables, and reproducible builds.

## When NOT to Use

Do **NOT** trigger this skill when:
- Neither `.tex` inputs nor authoring materials/prompts exist (`latex_build_audit.py` writes `status: "failed"` and exits `1`).
- The task only needs plain-text polishing (`writing-02`), reference deduplication without TeX compilation (`writing-04`), or PDF parsing (`reading-01`).

## Runtime Contract & Budget Discipline

- **Inputs & Deliverables:** Read `/input/case.json`, `task.md`, and project files under `/input/`. Work in `/app/work` (`latex_audit.json`, `audit_summary.md`, `build/`); deliver `/app/output/result.json` (preserving `case_id` and all `output_contract` fields), updated `.tex`/`.bib` sources under `/app/output/`, and compiled `.pdf` + `preview/page-*.png` previews.
- **Budget & Anti-Early-Stop:** Target 6–12 requests (cap: 64 requests / 900s / 16k output tokens). `--mode inspect` sets `status: "in_progress"` so early stops fail `--strict`. Never report `"compiled": true` without a valid non-empty PDF and exit code 0.

## 5-Step Workflow

### Step 1: Probe Toolchain & Run Initial Inspect Audit
```bash
python3 -B /skills/weekly-skill/scripts/latex_build_audit.py \
  --case-json /input/case.json --input-dir /input \
  --work-dir /app/work --output-dir /app/output --mode inspect
```
Read `/app/work/audit_summary.md` (and `latex_audit.json` if needed) for `root_cause_errors`, `diagnostics` (`file:line` + `fix_hint`), `env_issues`, `syntax_issues`, `math_issues`, `table_float_issues`, `bib_issues`, and `unresolved_refs`/`unresolved_cites`.

### Step 2: Author / Repair `.tex` & `.bib` Deliverables in `/app/output/`
Distinguish **greenfield authoring** (convert Markdown/PDF/material facts into clean `.tex`/`.bib` in `/app/output/`) vs. **project repair / template migration** (copy sources into `/app/output/` and fix root causes first, not cascade symptoms):
- Balance `\begin`/`\end` and `{`/`}`, fix missing `\input`/`.cls` or package option clashes, load `hyperref` after other packages (before `cleveref`), and select `xelatex`/`lualatex` for CJK/Unicode (`xeCJK`/`ctex`/`fontspec`).
- Align multi-line math (`align`, `\left`/`\right`), place `\label` *after* `\caption` inside `figure`/`table` floats, use `booktabs` + `tabularx`/`longtable` over `\resizebox` distortion, and fix `.bib` keys/braces.

### Step 3: Re-Compile, Clean-Rebuild Verify & Finalize
```bash
python3 -B /skills/weekly-skill/scripts/latex_build_audit.py \
  --case-json /input/case.json --input-dir /input --source-dir /app/output \
  --work-dir /app/work --output-dir /app/output --mode finalize
```
Cleans stale `.aux`/`.bbl` intermediates, runs multi-pass compilation (`bibtex`/`biber` + reruns), runs a clean-directory rebuild + SHA-256 & `pdftotext` check (`reproducible_build`), renders PNG previews (`preview/page-*.png`), preserves custom `output_contract` fields, and records `file_diffs` and `build_instructions`.

### Step 4: Run Strict Deliverable Gate (`verify_latex.py --strict`)
```bash
python3 -B /skills/weekly-skill/scripts/verify_latex.py \
  --case-json /input/case.json --audit /app/work/latex_audit.json \
  --result /app/output/result.json --strict
```

### Step 5: Inspect Previews & Confirm `output_contract`
Inspect `preview/page-*.png`, `pdftotext_chars`, and `max_overfull_pt` (>10pt) for float collisions/overflow, verify every `task.md` & `output_contract` field in `/app/output/result.json`, and re-run `verify_latex.py --strict` after any final edit.

## Validation

- Re-run `verify_latex.py --strict` and confirm `"ok": true` (`0` errors, `status` != `in_progress`).
- Verify `compiled: true` matches an actual non-empty PDF, converged `\ref`/`\cite`, and `reproducible_build.clean_rebuild_ok == true`.
- Verify `/app/output/` contains the edited `.tex`/`.bib` deliverables, rendered `preview/page-*.png`, and all `output_contract` fields without placeholders.

## Failure Modes

| Symptom | Action |
|---|---|
| No pre-existing `.tex` in `/input` | Step 1 enters `greenfield_authoring` (`in_progress`); author `.tex`/`.bib` in `/app/output/` then `--mode finalize`. |
| Unresolved `\ref` / `\cite` or stale audit | Use printed `suggestions` to fix key, re-run `--source-dir /app/output --mode finalize`. |
| Float `\label`-before-`\caption` or Overfull | Move `\label` after `\caption`; replace `\resizebox` with `tabularx`/`booktabs` and recheck PNGs. |
| No TeX compiler in container | Keep `compiled: false`, `status: "partial"`, and record static audit + environment limit in `uncertainty`. |

## Dependencies, Scope & Limitations

- **Runtime:** Python 3.9+ stdlib; invokes `pdflatex`/`xelatex`/`lualatex`/`tectonic`, `bibtex`/`biber`, `pdftoppm`, `pdfinfo`, `pdftotext`, and `fc-list` when present; degrades to static audit + `partial` if compiler absent.
- [references/schema_dict.md](references/schema_dict.md) · [references/edge_cases.md](references/edge_cases.md) · [examples/minimal_example.md](examples/minimal_example.md)
