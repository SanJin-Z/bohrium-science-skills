---
name: reading-01-doc-parsing
description: Structured scientific PDF parsing with page-level triage, multi-column reading-order reconstruction, header/footer stripping, table/equation/caption extraction, OCR fallback, and verbatim page-anchor verification for Harbor reading tasks.
---

# Reading 01: Scientific PDF Document Parsing

Parse real scientific PDFs into structured, source-traceable deliverables without fabricating missing or unreadable content.

## When to Use

Use this skill whenever a task requires extracting, structuring, or auditing scientific PDFs (especially two-column papers, complex tables, numbered equations/Greek symbols, sub/superscript chemical formulas and citation links, section hierarchies, footnotes, references, or scanned/defective PDFs) with verifiable `[[p.N]]` page anchors and honest uncertainty reporting.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task only asks for academic language polishing, translation without PDF structural parsing, or bibliography formatting from `.bib`/`.ris` inputs without PDF extraction (use the corresponding reading/writing skill instead).
- The task asks to interpret scientific results visually from raw plots/micrographs beyond structural caption/table extraction, or to crack/bypass encrypted PDFs without a user-supplied password.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and `environment/resources.yaml` (if present). PDF parsing receives the actual PDF without any pre-extracted answer layer.
- **Working directory:** `/app/work` (store triage reports, page JSONs, rendered images, OCR intermediates here).
- **Deliverable directory:** `/app/output/result.json` (must preserve `case_id` and every field declared in `output_contract`, plus honest `status`, `sources`, `uncertainty`, and `change_records`).
- **Budget guard:** 64 model requests / 900 seconds max. Execute the deterministic Python scripts below first to finish triage + extraction in 1–2 tool turns, write an honest draft `/app/output/result.json` immediately, then spend remaining turns refining high-value tables/formulas or inspecting rendered PNGs of problematic pages.

## 5-Step Execution Workflow

### Step 1: Inspect Input Contract & Probe Available PDF/OCR Tools
Read `/input/case.json` and `task.md` directly. Locate the target PDF path(s) and check `output_contract`. Then run:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_pdf.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --resources-yaml environment/resources.yaml
```
(If testing outside Harbor, replace `/skills/weekly-skill` with the local skill root and pass `--pdf` / `--case-json`.)

Review `/app/work/triage.json` to check:
- Available runtime backends (`fitz`, `pdfplumber`, `pypdf`, `pdftotext`, `pdftoppm`, `tesseract`, `ocrmypdf`, `qpdf`).
- Encryption or corruption status.
- Page-by-page classification: `native_text`, `sparse_text`, `image_only`, `blank`, or `garbled_text`.
- Multi-column indicators and repeated running headers/footers.

### Step 2: Run Deterministic Extraction & Write Early Partial `result.json`
Run:
```bash
python3 -B /skills/weekly-skill/scripts/extract_pdf.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --triage /app/work/triage.json
```
This script:
1. Reconstructs reading order column-by-column (handling full-width title/abstract/tables separately from two-column body blocks when geometry is available).
2. Strips repeated running headers/footers from body prose while preserving them in `headers_footers` metadata.
3. Emits page-anchored full text (`/app/work/full_anchored.md` with `[[p.N]]` tags and `/app/work/pages.json`).
4. Extracts document metadata, section hierarchy, tables, numbered equations/special symbols, figure/table captions, footnotes, and references.
5. Automatically runs OCR fallback (`pdftoppm` + `tesseract`, if available) on `image_only` pages, or records exact page ranges in `uncertainty` if OCR tools are unavailable.
6. Writes a contract-compliant `/app/output/result.json` early so partial deliverables are safely persisted.

### Step 3: Targeted Refinement for Complex Tables, Equations & Scanned Pages
Inspect `/app/work/triage.json` and `/app/output/result.json`:
- If `tables` show merged cells, multi-page continuations, or heuristic text-grid fallback on critical tables, render only those specific pages (e.g., `pdftoppm -png -r 150 -f <N> -l <N> <pdf> /app/work/img/p`) and verify/refine cell alignment against the rendered image.
- If `equations` contain broken Unicode / missing sub- or superscripts, check the rendered page image and record both the clean LaTeX/Unicode representation and any unresolvable characters in `uncertainty`.
- If `sparse_text` / `garbled_text` / `image_only` pages could not be OCR'd cleanly, mark those exact `[[p.N]]` ranges as unverified in `uncertainty` rather than guessing content.

### Step 4: Independent Verification (`verify_result.py`)
Always run the independent verifier after your final edit to `/app/output/result.json`:
```bash
python3 -B /skills/weekly-skill/scripts/verify_result.py \
  --case-json /input/case.json \
  --pages-json /app/work/pages.json \
  --result /app/output/result.json
```
The verifier checks:
- Valid JSON, exact `case_id` match, and 100% presence of `output_contract` keys.
- Presence of `status`, `sources`, `uncertainty`, and `change_records`.
- Verbatim/normalized text hit rate for every extracted section excerpt, table caption/snippet, equation snippet, and figure caption against its claimed `[[p.N]]` source page.
- Zero fabricated scores or ungrounded `page` references (`1 <= page <= total_pages`).

### Step 5: `output_contract` & Case Question Completion, Then Finalize Audit Metadata
Before finishing, inspect `task.md` and every key declared in `/input/case.json`'s `output_contract`:
- Do not leave any `output_contract` key as an empty placeholder or script stub if the PDF contains the answer; populate every declared field from `/app/work/pages.json`, `/app/work/full_anchored.md`, or rendered page PNGs with explicit `[[p.N]]` citations.
- Never mark `status: "completed"` while any declared `output_contract` field is empty, `null`, or left as a script placeholder; if a required item is absent or unreadable in the PDF, record the exact reason and `[[p.N]]` scope in `uncertainty` and set `status: "partial"` (or `"failed"` if unreadable).
- Also review `/app/output/parsed_document.md` alongside `/app/output/result.json`, ensure honest `status` (`completed` / `partial` / `failed`), complete `sources`, explicit `uncertainty` entries for any skipped/OCR/garbled pages, and `change_records` summarizing script runs and manual refinements.
- If you modify `/app/output/result.json` after Step 4, re-run `verify_result.py` so every edit passes verification.

## Handling Edge Cases (Quick Reference)

See [references/edge_cases.md](references/edge_cases.md) and [references/schema_dict.md](references/schema_dict.md) for full details:
- **Encrypted PDF:** Do not guess passwords; record `status: "partial"` or `"failed"` with `encryption: true` in `uncertainty`.
- **Image-only / Scanned PDF:** Run `tesseract` fallback if present; mark OCR-derived pages clearly in `sources` and `uncertainty`.
- **Garbled CID / Font Encoding (`ratio < 0.55` or control chars):** Flag affected pages in `uncertainty`, render page PNGs if critical, never hallucinate words.
- **Multi-column Interleaving:** Prefer `fitz` block-geometry column sorting; if unavailable and `pdftotext` interleaves columns, flag affected pages in `uncertainty`.
- **Missing Input PDF / Missing Contract Fields:** Report exact missing path/field in `status` and `uncertainty`; never invent source text from filenames or labels.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library only (zero mandatory third-party packages).
- **Auto-detected optional backends:** PyMuPDF (`fitz`, preferred for block-geometry column sorting and `find_tables`), `pdfplumber` (table extraction), `pypdf` / `PyPDF2`, Poppler (`pdfinfo`, `pdftotext`, `pdftoppm`), and `tesseract` (OCR fallback with `chi_sim+eng` / `eng`).
- **Scope & limits:** Handles single/two-column born-digital PDFs, running header/footer removal, scanned pages via capped OCR (`--max-ocr-pages`, default `12`), and encrypted/corrupted inputs. Does not crack passwords, guarantee exact cell reconstruction for borderless/multi-page merged tables without PNG visual verification, or recover text from severe ToUnicode corruption when OCR tools are absent.
- **Minimal example:** See [examples/minimal_example.md](examples/minimal_example.md) for a synthetic input/command/output walkthrough.
