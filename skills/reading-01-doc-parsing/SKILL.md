---
name: reading-01-doc-parsing
description: Structured scientific PDF parsing with page-level triage, multi-column reading-order reconstruction, header/footer stripping, table/equation/caption extraction, OCR fallback, and verbatim page-anchor verification for Harbor reading tasks.
---

# Reading 01: Scientific PDF Document Parsing

Parse real scientific PDFs into structured, source-traceable deliverables without fabricating missing or unreadable content.

## When to Use

Use for extracting, structuring, or auditing scientific PDFs—especially multi-column layouts, complex tables, equations/symbols, section hierarchies, notes/references, and scans—with `[[p.N]]` anchors and explicit uncertainty.

## When NOT to Use

Do not use for translation/polishing without structural parsing, bibliography-only inputs, scientific interpretation of images, or bypassing encryption.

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

Review `/app/work/triage.json` for available PDF/OCR backends, encryption/corruption, page classes (`native_text`, `sparse_text`, `image_only`, `blank`, `garbled_text`), multi-column layout, and repeated headers/footers.

### Step 2: Run Deterministic Extraction & Write Early Partial `result.json`
Run:
```bash
python3 -B /skills/weekly-skill/scripts/extract_pdf.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --triage /app/work/triage.json
```
The script reconstructs multi-column reading order, strips repeated headers/footers while retaining metadata, and emits `/app/work/full_anchored.md` plus `pages.json`. It extracts metadata, sections, tables, equations/symbols, captions, footnotes, and references; merges compatible, explicitly labelled adjacent-page table continuations; runs capped OCR fallback where available; and writes an early contract-compliant `/app/output/result.json` with unresolved pages recorded in `uncertainty`.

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
The verifier checks JSON/contract completeness, audit keys, page bounds, and normalized source-page grounding for sections, table/figure captions, and equations. Treat any mismatch as a correction target, not as content to invent.

### Step 5: `output_contract` & Case Question Completion, Then Finalize Audit Metadata
Before finishing, inspect `task.md` and every key declared in `/input/case.json`'s `output_contract`:
- Do not leave any `output_contract` key as an empty placeholder or script stub if the PDF contains the answer; populate every declared field from `/app/work/pages.json`, `/app/work/full_anchored.md`, or rendered page PNGs with explicit `[[p.N]]` citations.
- Never mark `status: "completed"` while any declared `output_contract` field is empty, `null`, or left as a script placeholder; if a required item is absent or unreadable in the PDF, record the exact reason and `[[p.N]]` scope in `uncertainty` and set `status: "partial"` (or `"failed"` if unreadable).
- Also review `/app/output/parsed_document.md` alongside `/app/output/result.json`, ensure honest `status` (`completed` / `partial` / `failed`), complete `sources`, explicit `uncertainty` entries for any skipped/OCR/garbled pages, and `change_records` summarizing script runs and manual refinements.
- If you modify `/app/output/result.json` after Step 4, re-run `verify_result.py` so every edit passes verification.

## Handling Edge Cases (Quick Reference)

See [references/edge_cases.md](references/edge_cases.md) and [references/schema_dict.md](references/schema_dict.md). Never guess encryption passwords, unreadable text, or missing inputs. Mark OCR-derived, garbled, multi-column fallback, and missing-source cases with exact pages/paths in `uncertainty`; render critical pages when geometry or encoding is unreliable.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library only (zero mandatory third-party packages).
- **Auto-detected optional backends:** PyMuPDF (`fitz`, preferred for block-geometry column sorting and `find_tables`), `pdfplumber` (table extraction), `pypdf` / `PyPDF2`, Poppler (`pdfinfo`, `pdftotext`, `pdftoppm`), and `tesseract` (OCR fallback with `chi_sim+eng` / `eng`).
- **Scope & limits:** Handles single/two-column born-digital PDFs, running header/footer removal, scanned pages via capped OCR (`--max-ocr-pages`, default `12`), and encrypted/corrupted inputs. Does not crack passwords, guarantee exact cell reconstruction for borderless/multi-page merged tables without PNG visual verification, or recover text from severe ToUnicode corruption when OCR tools are absent.
- **Minimal example:** See [examples/minimal_example.md](examples/minimal_example.md) for a synthetic input/command/output walkthrough.
