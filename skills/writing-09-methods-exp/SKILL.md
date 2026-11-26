---
name: writing-09-methods-exp
description: Draft and audit Methods and Experiments sections from code, configs, logs, and notes with parameter-source provenance, train/val/test separation, explicit author-confirmation gaps, and anti-fabrication checks.
---

# Writing 09: Methods & Experiments Section Writing

Assemble reproducible Methods and Experiments sections directly from code, configs, logs, and notes, grounding every hyperparameter, dataset split, baseline, and metric in `file:line` provenance and explicitly listing unreported items for author confirmation.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and scattered `.py`/`.yaml`/`.json`/`.toml`/`.log`/`.txt`/`.md` artifacts under `/input/`.
- **Working directory:** `/app/work` (`exp_facts.json`).
- **Deliverable:** `/app/output/result.json` (`methods_text`, `experiments_text`, `parameter_table`, `reproducibility_checklist`, `missing_for_author_confirmation`, `case_id`, `output_contract`, `status`, `sources`, `uncertainty`, `change_records`).
- **Anti-fabrication rule:** Never invent learning rates, batch sizes, hardware specs, seeds, dataset splits, or baseline numbers absent from supplied artifacts.

## 5-Step Workflow

### Step 1: Scan Artifacts & Extract Grounded Experimental Facts
```bash
python3 /skills/weekly-skill/scripts/extract_exp_facts.py \
  --case-json /input/case.json \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
Extracts parameters (with units & `file:line` source), seeds, dataset split cues, baseline names, commands, and builds an initial draft + `missing_for_author_confirmation` checklist.

### Step 2: Draft Ordered Method Steps & Train/Val/Test Setup
Refine `methods_text` (input/operation/output/stop condition per step) and `experiments_text` (explicitly separating train, validation, and test conditions, hardware/software versions, and statistical repetitions).

### Step 3: Align Parameter Table & Reproducibility Checklist
Ensure every value in `parameter_table` matches prose in `methods_text` / `experiments_text` and traces back to a real source in `exp_facts.json`. Leave missing items as `"not_reported_confirm_with_author"`.

### Step 4: Run Anti-Fabrication & Alignment Auditor (`verify_methods_exp.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_methods_exp.py \
  --case-json /input/case.json \
  --facts /app/work/exp_facts.json \
  --result /app/output/result.json
```
Flags ungrounded numeric values in prose/tables, prose-vs-table parameter mismatches, and missing confirmation flags.

### Step 5: Finalize Audit Metadata
Confirm `status`, `sources`, `uncertainty`, and `change_records`.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
