---
name: writing-02-polishing
description: Academic language polishing with minimal-edit semantic preservation, full-text terminology consistency, sentence-by-sentence edit explanations, and automated verification of numbers, citations, negations, and hedging strength.
---

# Writing 02: Academic Language Polishing

Polish academic manuscripts (English or Chinese) while strictly preserving author claims, hedging strength, numerical values, units, citations, and domain terminology, delivering both the polished manuscript and a sentence-by-sentence edit log.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and manuscript file(s) under `/input/`.
- **Working directory:** `/app/work` (`sentences.json`).
- **Deliverable:** `/app/output/result.json` (containing `polished_text`, `edits`, `glossary`, `case_id`, `output_contract`, `status`, `sources`, `uncertainty`, `change_records`).
- **Trigger discipline:** Only edit language/register when polishing is requested; never fabricate missing data or alter experimental claims.

## 5-Step Workflow

### Step 1: Sentence Indexing, Terminology Scan & Invariant Fingerprinting
```bash
python3 /skills/weekly-skill/scripts/prepare_polish.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Inspect `/app/work/sentences.json` and `glossary`: identifies variant term spellings/capitalizations, acronym first-use issues, and per-sentence invariants (numbers, units, p-values, citations, figure/table refs, hedging/negation cues).

### Step 2: Lock Register & Terminology Plan
Determine target register (`journal_article`, `thesis`, `grant_proposal`, `rebuttal`, `abstract`) from `task.md`/`case.json`. Lock canonical terminology before editing.

### Step 3: Perform Minimal-Edit Sentence Polishing
Update `edits` (`sent_id`, `original`, `revised`, `edit_type`, `reason`, `preserved_claim: true`) and assemble `polished_text`. Apply minimal-edit discipline (never rewrite whole paragraphs or swap domain terms gratuitously), remove Chinglish/literal-translation patterns per `references/style_guides.md`, and keep numbers, units, p-values, citations, negation scope, correlation vs. causation (`associated with` != `causes`), and hedging strength (`may`/`suggests` vs. `proves`) intact.

### Step 4: Run Semantic-Preservation & Edit Auditor (`verify_polish.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_polish.py \
  --case-json /input/case.json \
  --sentences-json /app/work/sentences.json \
  --result /app/output/result.json \
  --strict
```
Catches dropped numbers/units/citations, altered p-values, correlation-to-causation shifts, lost negations, unauthorized hedging escalation (`may` -> `proves`), glossary internal conflicts, missing edit rationales, and (with `--strict`) undefined standalone acronyms.

### Step 5: Finalize Audit Metadata
Confirm `status`, `sources`, `uncertainty` (e.g., ambiguous technical phrasing needing author sign-off), and `change_records`.

## References
- [references/style_guides.md](references/style_guides.md)
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
