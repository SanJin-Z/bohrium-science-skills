---
name: writing-02-polishing
description: Academic language polishing with minimal-edit semantic preservation, full-text terminology consistency, sentence-by-sentence edit explanations, and automated verification of numbers, units, formulas, citations, negations, and hedging strength.
---

# Writing 02: Academic Language Polishing

Polish academic manuscripts (English, Chinese, or bilingual) while strictly preserving author claims, hedging strength, numerical values, units, LaTeX formulas, citations, figure/table references, negations, and domain terminology, delivering both the polished manuscript and a verifiable sentence-by-sentence edit log.

## When to Use

Use this skill whenever polishing academic prose (plain text, Markdown, LaTeX, or `.docx`) for a target register (`journal_article`, `thesis`, `grant_proposal`, `rebuttal`, `abstract`) while preserving numerical values, units, p-values, formulas, citations, terminology, negation scope, and hedging strength.

## When NOT to Use

Do **NOT** trigger this skill when:
- The user is asking a pure content/comprehension question about a manuscript without requesting language editing or polishing.
- The task asks for bilingual translation from one language to another (`reading-03`), bibliography merging/formatting (`writing-04`), drafting new Introduction/Methods sections from notes/logs (`writing-08`, `writing-09`), or compiling `.tex` projects (`writing-13`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and manuscript file(s) (`.md`, `.txt`, `.tex`, `.docx`, or inline `case.json` fields) under `/input/`.
- **Working directory:** `/app/work` (`sentences.json` with paragraph/section structure, invariants, and style diagnostics; `polish_plan.json` with dynamically injected register rules and sentence-level glossary sweep).
- **Deliverable:** `/app/output/result.json` (preserving `case_id` and all `output_contract` keys, plus `target_register`, `language_profile`, `polished_text`, `edits`, `glossary`, `status`, `sources`, `uncertainty`, `change_records`).
- **Trigger & Anti-Hallucination Discipline:** Never invent numbers, citations, or experimental claims; never tamper with `edits[].original`; never modify protected display-math/table blocks without explicit instruction.

## 5-Step Workflow

### Step 1: Sentence Indexing, Terminology Sweep, Register Injection & Invariant Fingerprinting
```bash
python3 /skills/weekly-skill/scripts/prepare_polish.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
`prepare_polish.py` reads `.md`/`.txt`/`.tex`/`.docx` safely (recording any encoding anomalies or mixed CJK/Japanese scripts in `uncertainty`), detects `target_register` and `language_profile`, isolates headings/tables/display-math blocks, splits prose sentences while respecting abbreviations/math/quotes, builds `/app/work/polish_plan.json` (dynamically injecting register rules, `word_limit`, priority sentences, and sentence-level `terminology_sweep` locating every term variant by `sent_id`), and records per-sentence invariants (including quantifiers and conditional clauses) & style diagnostics in `/app/work/sentences.json`.

### Step 2: Lock Register & Terminology Plan
Inspect `/app/work/polish_plan.json`, `target_register` (`journal_article`, `thesis`, `grant_proposal`, `rebuttal`, `abstract`), and `glossary` in `/app/output/result.json`. If `uncertainty` flags `unspecified_target_register`, `glossary_internal_conflict`, `acronym_definition_conflict`, or `us_uk_spelling_mix`, resolve or flag them explicitly before editing.

### Step 3: Perform Minimal-Edit Sentence Polishing & Sync
Edit `edits[]` (`sent_id`, `paragraph`, `section`, `original`, `revised`, `edit_type`, `reason`, `preserved_claim`), then reassemble `polished_text` deterministically without breaking paragraph boundaries or CJK/English spacing:
```bash
python3 /skills/weekly-skill/scripts/prepare_polish.py \
  --mode sync \
  --work-dir /app/work \
  --output-dir /app/output \
  --result /app/output/result.json
```
Apply minimal-edit discipline per `polish_plan.json` and `references/style_guides.md`:
- Keep numbers, units, p-values, LaTeX formulas, citations, figure/table/equation refs, negation scope, quantifiers (`some`/`most` != `all`/`every`), conditional clauses (`if`/`unless`/`under ...`), correlation vs. causation (`associated with` != `causes`), and hedging strength (`may`/`suggests` != `proves`/`demonstrates`) strictly intact.
- Remove Chinglish/literal-translation fillers, heavy nominalizations, informal contractions, promotional hype, and mechanical connectors.
- Keep `original` verbatim, avoid equal-length full-sentence rewrites, and preserve protected blocks (`is_protected_block: true`) unless fixing obvious syntax errors.

### Step 4: Run Dual-Channel Semantic, Terminology, Register & Diff Auditor (`verify_polish.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_polish.py \
  --case-json /input/case.json \
  --sentences-json /app/work/sentences.json \
  --result /app/output/result.json \
  --report-out /app/work/audit_report.json \
  --diff-md /app/work/audit_diff.md \
  --strict
```
Detects tampered `original` text, dropped/altered/hallucinated numbers, altered scientific units (`mg/mL` vs `g/L`, `K` vs `°C`), dropped/corrupted LaTeX formulas, dropped/hallucinated citations, altered figure/table/equation refs, altered p-values, EN/ZH negation polarity flips, hedging escalation (`may` -> `proves`/`demonstrates`), correlation-to-causation shifts, quantifier escalation (`most` -> `all`), dropped conditional clauses, glossary internal conflicts, sentence-level locked glossary violations (`sent_ids`), register violations (contractions/hype/exclamation marks/abstract `word_limit`), low-similarity full-sentence rewrites (`difflib` metrics & `inline_diff`), and (`--strict`) undefined non-universal acronyms, while safely permitting valid academic edits (`doesn't` -> `does not`, `1000` -> `1,000`, `20 %` -> `20%`, `p < .05` -> `p < 0.05`, `[1,2]` -> `[1, 2]`, `Fig. 1` -> `Figure 1`, `3` <-> `three`).

### Step 5: `output_contract` Completion & Final Audit
Inspect `task.md` and every key in `/input/case.json`'s `output_contract`; ensure all declared fields are populated with grounded outputs (no stub placeholders), confirm `status`, `sources`, `uncertainty`, and `change_records`, and re-run `verify_polish.py --strict` after any final edit.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library only (zero mandatory external packages; `.docx` parsed via stdlib `zipfile` + `xml.etree.ElementTree`).
- **Limits:** `prepare_polish.py` and `verify_polish.py` handle structural segmentation, terminology/invariant scanning, paragraph reassembly, and semantic verification; nuanced syntactic/register prose rewriting relies on Step 3 agent editing.

## References
- [references/style_guides.md](references/style_guides.md)
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
