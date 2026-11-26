---
name: reading-03-translation
description: Faithful academic paper translation with domain glossary locking, page/section-anchored semantic segmentation, bilingual paragraph alignment, and automated verification of numbers, units, equations, citations, and negations.
---

# Reading 03: Scientific Literature Translation

Deliver publication-grade, source-aligned bilingual scientific translations with locked domain terminology and zero distortion of numbers, units, equations, citations, or logical scope.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source PDF or text/Markdown files under `/input/` (or pass `--input <path>` explicitly).
- **Dependencies:** Python 3 standard library plus `PyMuPDF` (`fitz`) with `pdftotext` fallback for PDF extraction; optional OCR fallback when a PDF page has no text layer.
- **Working directory:** `/app/work` (`segments.json`, `glossary_draft.json`, `glossary_locked.json`).
- **Deliverable:** `/app/output/result.json` preserving `case_id` and all `output_contract` fields, plus honest `status`, `sources`, `uncertainty`, and `change_records`.
- **Budget guard:** 64 requests / 900s max. Run `segment_and_glossary.py` first to generate segments, term candidates, and an initial draft `result.json`, then translate segments in batches while enforcing the locked glossary, and always finish with `verify_translation.py --strict`.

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

### Step 4: Run Automated Translation Auditor (`verify_translation.py`)
```bash
python3 -B /skills/weekly-skill/scripts/verify_translation.py \
  --case-json /input/case.json \
  --segments-json /app/work/segments.json \
  --glossary /app/work/glossary_locked.json \
  --result /app/output/result.json \
  --strict
```
Fix any flagged segment omissions, dropped numbers/formulas/citations/units, polarity mismatches, or glossary drift until `--strict` exits `0`.

### Step 5: Finalize Audit Metadata
Confirm `status`, `sources`, `uncertainty` (e.g., OCR-derived pages, figure-embedded equations, untranslated reference strings), and `change_records` are accurate.

## Edge Cases

See [references/edge_cases.md](references/edge_cases.md) and [references/schema_dict.md](references/schema_dict.md). Never fabricate missing text on scanned/corrupted pages; preserve raw citation strings as-is and mark untranslatable graphic text in `uncertainty`.
