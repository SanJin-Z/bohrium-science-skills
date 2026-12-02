---
name: writing-09-methods-exp
description: Draft and audit Methods and Experiments sections from code, configs, logs, and notes with parameter-source provenance, train/val/test separation, cross-file conflict alerts, explicit author-confirmation gaps, and anti-fabrication checks.
---

# Writing 09: Methods & Experiments Section Writing

Assemble reproducible Methods and Experiments sections directly from code, configs, logs, and notes, grounding every hyperparameter, dataset split, baseline, and metric in `file:line` provenance and explicitly surfacing cross-file conflicts and unreported items for author confirmation.

## When to Use

Use this skill whenever synthesizing reproducible Methods and Experiments sections and parameter tables directly from source code, configs, logs, or experimental notes.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task only asks for Introduction/Related Work drafting (`writing-08`), BibTeX citation cleanup (`writing-04`), or LaTeX build debugging (`writing-13`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and scattered `.py`/`.yaml`/`.yml`/`.json`/`.toml`/`.ini`/`.cfg`/`.log`/`.txt`/`.md`/`.sh`/`.csv` artifacts under `/input/`.
- **Working directory:** `/app/work` (`exp_facts.json`).
- **Deliverable:** `/app/output/result.json` (`methods_text`, `experiments_text`, `parameter_table`, `parameter_conflicts`, `reproducibility_checklist`, `missing_for_author_confirmation`, `author_follow_up_questions`, `case_id`, `output_contract`, `status`, `sources`, `uncertainty`, `change_records`).
- **Anti-fabrication & Honest Partial Rule:** Never invent learning rates, batch sizes, hardware specs, seeds, dataset splits, or baseline numbers absent from supplied artifacts; if no input files or `case.json` exist, exit `1` with `status: "failed"`.

## 5-Step Workflow

### Step 1: Scan Artifacts & Extract Grounded Experimental Facts
```bash
python3 -B /skills/weekly-skill/scripts/extract_exp_facts.py \
  --case-json /input/case.json \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
Extracts parameters (with `file:line` provenance across YAML/JSON/INI/Py/CLI overrides, including multi-line shell commands), seeds, dataset split cues, metrics, commands, cross-file `parameter_conflicts`, `missing_for_author_confirmation`, and structured `author_follow_up_questions`.

### Step 2: Draft Ordered Method Steps & Train/Val/Test Setup
Refine `methods_text` (ordered executable steps: `Input -> Operation -> Output -> Stop condition`) and `experiments_text` (explicitly separating train, validation, and test conditions, hardware/software versions, equal-budget baselines, repetitions, and failure-scenario limitations).

### Step 3: Align Parameter Table & Reproducibility Checklist
Ensure every value in `parameter_table` matches prose in `methods_text` / `experiments_text` and traces back to a real source in `exp_facts.json`. Disclose any cross-file conflicts in `parameter_conflicts` / `uncertainty`, and keep missing items as `"not_reported_confirm_with_author"`.

### Step 4: Run Anti-Fabrication & Bidirectional Alignment Auditor (`verify_methods_exp.py`)
```bash
python3 -B /skills/weekly-skill/scripts/verify_methods_exp.py \
  --case-json /input/case.json \
  --facts /app/work/exp_facts.json \
  --result /app/output/result.json \
  --strict
```
Flags ungrounded numeric values (`--strict`), missing `file:line` provenance, undisclosed parameter conflicts, and bidirectional parameter/metric mismatches between prose and `parameter_table` / `exp_facts.json`.

### Step 5: `output_contract` & Case Question Completion, Then Finalize Audit Metadata
Inspect `task.md` and every key in `/input/case.json`'s `output_contract`; populate all declared fields with verified provenance (`file:line`), confirm `status`, `sources`, `uncertainty`, `author_follow_up_questions`, and `change_records`, and re-run `verify_methods_exp.py --strict` after final edits.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library; optional `PyYAML` if installed (falls back safely to built-in config parsers).
- **Limits:** Never guesses unreported hyperparameters or dataset splits; flags all cross-file parameter conflicts explicitly.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
