# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/plan_intro_related.py --case-json /input/case.json --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_intro_related.py --case-json /input/case.json --matrix /app/work/synthesis_matrix.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-intro-08",
  "status": "completed",
  "research_gaps": [{"gap_id": "GAP_01", "derived_from_ref": "R1", "description": "Fails on multi-column tables."}],
  "contributions": [{"contrib_id": "C1", "claim": "Geometry-aware column ordering.", "evidence_anchor": "supplied_our_work"}]
}
```
