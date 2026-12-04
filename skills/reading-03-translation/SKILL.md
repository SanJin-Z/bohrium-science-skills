---
name: reading-03-translation
description: Faithful academic paper translation with domain glossary locking, page/section-anchored semantic segmentation, bilingual paragraph alignment, and automated verification of numbers, units, equations, citations, and negations.
---

# Reading 03: Scientific Literature Translation

Deliver publication-grade, source-aligned bilingual scientific translations with locked domain terminology and zero distortion of numbers, units, equations, citations, or logical scope.

## When to Use

Use this skill whenever translating scientific papers, abstracts, sections, figures/tables, or page-anchored documents with domain terminology locking and invariant checks.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task only asks for raw PDF structural extraction without translation, same-language academic polishing, or BibTeX bibliography renumbering (use `reading-01`, `writing-02`, or `writing-04`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source PDF or text/Markdown files under `/input/` (or pass `--input <path>` explicitly).
- **Dependencies:** Python 3 standard library plus `PyMuPDF` (`fitz`) with `pdftotext` fallback for PDF extraction; optional OCR fallback when a PDF page has no text layer.
- **Working directory:** `/app/work` (`translation_plan.md`, `segments.json`, `glossary_draft.json`, `glossary_locked.json`). Inspect `translation_plan.md` first instead of dumping full JSON.
- **Deliverables:** `/app/output/result.json` preserving `case_id` and all `output_contract` fields (supports `dict`, `list`, or `{"fields": [...]}`), plus co-originated `/app/output/bilingual.md`, `/app/output/translated.md`, and `/app/output/glossary.json`.
- **Budget guard:** Target **6–10 requests** (cap: **64 requests / 900s / 16k output tokens**). Step 1 writes `status: "in_progress"`; translate in batches, export co-originated files with `--mode export`, and finish with `verify_translation.py --strict`.

## 5-Step Workflow

### Step 1: Segment Source & Extract Glossary Candidates + Invariants
```bash
python3 -B /skills/weekly-skill/scripts/segment_and_glossary.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Inspect `/app/work/segments.json` and `/app/work/glossary_draft.json`:
- Every segment carries `seg_id`, `page`, `page_range`, `section`, `source_text`, and extracted `invariants` (numbers, units, percentages, chemical formulas, equation/figure/table labels, citation markers, negation cues).
- High-frequency domain terms and `Full Name (ACR)` pairs are grouped into `glossary_draft.json`.

### Step 2: Lock Domain Glossary (`/app/work/glossary_locked.json`)
Before translating body paragraphs, finalize target translations for every entry in `glossary_draft.json` (saving `/app/work/glossary_locked.json`). For ambiguous or coinable terms, keep the source term in parentheses on first occurrence and record alternatives in `uncertainty`.

### Step 3: Translate Segmented Paragraphs with Context & Alignment
Translate every `SEG_NNN` sequentially in `/app/output/result.json` (`bilingual_pairs`), preserving:
- 1:1 segment alignment (`seg_id`, `page`, `page_range`, `section`, `source_text`, `target_text`, `translation_basis`).
- Exact numerical values, scientific notation, chemical formulas, SI/domain units, equation symbols/numbers, figure/table labels, citation keys (`[1]`, `(Smith, 2020)`), and negation/hedging polarity.
- Translated titles, section headings, table headers/captions, figure captions, and conclusions using the identical locked glossary term.
- If a segment is unreadable or purely graphic/non-textual, set `target_text` to `[UNTRANSLATED: <reason>]` and log the page/segment in `uncertainty` instead of guessing.

### Step 4: Export Co-Originated Deliverables & Run Automated Auditor
```bash
python3 -B /skills/weekly-skill/scripts/segment_and_glossary.py \
  --mode export --case-json /input/case.json --glossary /app/work/glossary_locked.json \
  --work-dir /app/work --output-dir /app/output --result /app/output/result.json
python3 -B /skills/weekly-skill/scripts/verify_translation.py \
  --case-json /input/case.json --segments-json /app/work/segments.json \
  --glossary /app/work/glossary_locked.json --result /app/output/result.json --strict
```

### Step 5: `output_contract` Completion & Finalize
Inspect `task.md` and every declared `output_contract` key; populate custom fields (passing `--draft` if needed before `--mode export`), confirm `[UNTRANSLATED: reason]` uses `status: "partial"`, and re-run `verify_translation.py --strict` after final edits.

## Validation

- Re-run `verify_translation.py --strict` and confirm `"ok": true` (`0` errors, `status` = `completed`/`partial`).
- Verify 100% segment alignment, zero blank `target_text`, preserved numbers/units/formulas/citations/negation polarity, locked glossary compliance, and non-empty custom `output_contract` fields.
- Verify `/app/output/` contains `result.json`, `bilingual.md`, `translated.md`, and `glossary.json`.

## Failure Modes

| Symptom | Action |
|---|---|
| `status: "in_progress"` or empty `output_contract` key | Populate all segments/contract fields and run `--mode export`. |
| Dropped number, formula (`10^{-5}`, `Bi2Te3`), or `[1]` cite | Restore exact token in `target_text` (keep raw numeric/cite markers unchanged). |
| Glossary drift across abstract/body/captions | Lock canonical translation in `glossary_locked.json` and align every hit. |
| Scanned/graphic/unreadable segment | Mark `[UNTRANSLATED: <reason>]`, log page in `uncertainty`, and use `status: "partial"`. |

## Dependencies, Scope & Limitations

- **Runtime:** Python 3.9+ stdlib; optional `PyMuPDF` (`fitz`), `pdftotext`, and `tesseract` OCR fallback. Deterministic scripts handle segmentation, glossary/invariant checks, and export; fluent idiom/register translation relies on Step 3 agent passes.
- See [references/edge_cases.md](references/edge_cases.md) · [references/schema_dict.md](references/schema_dict.md) · [examples/minimal_example.md](examples/minimal_example.md).
