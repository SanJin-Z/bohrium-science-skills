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
- The user asks a pure content/comprehension question without requesting language editing or polishing (never rewrite unprompted); if asked only for writing critique/suggestions, give itemized feedback without whole-text rewriting.
- The task asks for bilingual translation (`reading-03`), bibliography merging/formatting (`writing-04`), drafting new Introduction/Methods sections (`writing-08`, `writing-09`), or compiling `.tex` projects (`writing-13`).

## Runtime Contract & Budget Discipline

- **Inputs:** Read `/input/case.json` (`output_contract`, `target_register`, `glossary`), `task.md`, and manuscript file(s) under `/input/`.
- **Work & Deliverables:** Inspect `/app/work/polish_plan.md` first (priority sentences + terminology sweep + contract keys) rather than reading raw JSON; deliverables under `/app/output/`: `result.json` (preserving `case_id` and all `output_contract` keys), `polished_manuscript.md` (or `.tex`), and `edit_log.md`.
- **Budget & Anti-Early-Stop:** Target **4–8 requests** (cap: **64 requests / 900s / 16k output tokens**). Step 1 emits `status: "in_progress"` so early stops fail `--strict`; never fabricate numbers/claims or tamper with `edits[].original`.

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
Inspect `task.md` and every key in `/input/case.json`'s `output_contract`; confirm all fields are populated (using `--draft` or direct edit before `--mode sync`), and re-run `verify_polish.py --strict` after any final edit.

## Validation

- Re-run `verify_polish.py --strict` and confirm `"ok": true` (`status` = `completed`/`partial`, not `in_progress`).
- Verify zero semantic violations (numbers, SI units, p-values, citations, formulas, negation polarity, hedging/quantifier escalation, correlation-vs-causation), zero locked glossary drift, and non-empty `output_contract` fields.
- Verify `/app/output/` contains `result.json`, `polished_manuscript.md` (or `.tex`), and `edit_log.md`.

## Failure Modes

| Symptom | Action |
|---|---|
| `status: "in_progress"` or empty `output_contract` key | Complete `edits[]`, fill custom keys, and run `prepare_polish.py --mode sync`. |
| Semantic/hedging/p-value/unit violation | Restore exact source value or hedging strength in `edits[].revised` and re-sync. |
| Glossary conflict or undefined acronym | Lock canonical form in `glossary`, unify across `edits[]`, or expand `Full (ACR)` on first use. |
| `polished_text` out of sync with `edits[]` | Re-run `prepare_polish.py --mode sync` instead of manually editing `polished_text`. |

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ stdlib only (`.docx` via `zipfile` + `xml.etree.ElementTree`); scripts handle indexing, glossary/invariant scanning, reassembly, and semantic verification while Step 3 agent editing performs fluent syntactic polishing.
- [references/style_guides.md](references/style_guides.md) · [references/schema_dict.md](references/schema_dict.md) · [references/edge_cases.md](references/edge_cases.md) · [examples/minimal_example.md](examples/minimal_example.md)
