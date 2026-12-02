# Schema Dictionary — Writing 09 Methods & Experiments

- `methods_text`: Ordered reproducible steps (`Input -> Operation -> Output -> Stop condition`), citing extracted parameters and commands with `[file:line]` provenance.
- `experiments_text`: Train/val/test separated protocol, seeds/repetitions, hardware/software environment, equal-budget baselines, observed metrics, and concrete limitations.
- `parameter_table`: List of `{name, value, unit, applies_to, source}` with `file:line` provenance across configs, Python kwargs/argparse defaults, and CLI overrides.
- `parameter_conflicts`: Cross-file discrepancies `[{parameter, values: [{value, source}]}]` normalized across aliases (`lr`/`learning_rate`, `epoch`/`epochs`, `-`/`_`).
- `missing_for_author_confirmation`: Explicit list of unreported seeds, dataset splits, baselines, or hardware/software versions.
- `author_follow_up_questions`: Structured confirmation items `[{category, question, reason, parameter?}]` covering both missing reproducibility elements and detected cross-file parameter conflicts.
