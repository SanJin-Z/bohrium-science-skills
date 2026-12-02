# Edge Cases — Writing 09 Methods & Experiments

1. **Missing Seed / Hardware / Split / Baselines:** Never fabricate `seed=42` or `A100 GPU`; mark `"not_reported_confirm_with_author"` and emit targeted items in `missing_for_author_confirmation` and `author_follow_up_questions`.
2. **Code vs. Config / CLI Conflict:** Normalize aliases (`lr` vs `learning_rate`, `--learning-rate` vs `learning_rate`), record all conflicting `{value, source}` entries in `parameter_conflicts` and `uncertainty`, add an `author_follow_up_questions` prompt, and defer to the runtime log/command only when verified.
3. **Table/Chart vs. Prose Bidirectional Alignment (`verify_methods_exp.py`):** Any discrepancy between prose parameter/metric values and `parameter_table` / `metrics_observed` (e.g., `batch_size=32` in config vs `batch_size=64` in `methods_text`) fails verification (`table_prose_mismatches`). Under `--strict`, any ungrounded numeric literal in prose fails verification.
4. **Python Variable Assignments vs. Literals:** Expressions like `lr=args.learning_rate` are ignored during literal extraction so only concrete numeric values enter `parameter_table`.
