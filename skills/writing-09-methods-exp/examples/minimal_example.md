# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 -B /skills/weekly-skill/scripts/extract_exp_facts.py --case-json /input/case.json --input-dir /input --work-dir /app/work --output-dir /app/output
python3 -B /skills/weekly-skill/scripts/verify_methods_exp.py --case-json /input/case.json --facts /app/work/exp_facts.json --result /app/output/result.json --strict
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-methods-09",
  "status": "partial",
  "parameter_table": [
    {"name": "learning_rate", "value": "3e-4", "unit": "see_source", "applies_to": "config_or_log", "source": "config.yaml:1"},
    {"name": "learning_rate", "value": "1e-4", "unit": "see_source", "applies_to": "cli_override", "source": "run.sh:2"}
  ],
  "parameter_conflicts": [
    {
      "parameter": "learning_rate",
      "values": [
        {"value": "3e-4", "source": "config.yaml:1"},
        {"value": "1e-4", "source": "run.sh:2"}
      ]
    }
  ],
  "missing_for_author_confirmation": [
    "seed / random_state not reported in supplied artifacts",
    "hardware & exact software/package versions (verify with author if not in logs)"
  ],
  "author_follow_up_questions": [
    {
      "category": "parameter_conflict",
      "parameter": "learning_rate",
      "question": "Parameter 'learning_rate' has conflicting values across artifacts (3e-4 (config.yaml:1), 1e-4 (run.sh:2)); which effective value was used in the reported run?",
      "reason": "Cross-file parameter conflict detected."
    }
  ]
}
```
