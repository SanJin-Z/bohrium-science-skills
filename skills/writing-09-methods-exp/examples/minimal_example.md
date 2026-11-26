# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/extract_exp_facts.py --case-json /input/case.json --input-dir /input --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_methods_exp.py --case-json /input/case.json --facts /app/work/exp_facts.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-methods-09",
  "status": "partial",
  "parameter_table": [{"name": "learning_rate", "value": "3e-4", "unit": "see_source", "applies_to": "config_or_log", "source": "config.yaml:4"}],
  "missing_for_author_confirmation": ["hardware & exact software/package versions"]
}
```
