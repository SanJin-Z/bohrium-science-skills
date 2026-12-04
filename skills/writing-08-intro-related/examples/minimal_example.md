# Minimal Illustrative Example (Not Formal Test Output)

```bash
# Step 1: Ingest literature & manuscript context -> /app/work/synthesis_matrix.json + writing_plan.md
python3 /skills/weekly-skill/scripts/plan_intro_related.py ingest \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output

# Step 2-3: After drafting /app/work/draft_intro_related.json, compile & sync export
python3 /skills/weekly-skill/scripts/plan_intro_related.py export \
  --draft /app/work/draft_intro_related.json \
  --matrix /app/work/synthesis_matrix.json \
  --case-json /input/case.json \
  --output-dir /app/output \
  --status completed

# Step 4: Run strict grounding & alignment verifier
python3 /skills/weekly-skill/scripts/verify_intro_related.py \
  --case-json /input/case.json \
  --matrix /app/work/synthesis_matrix.json \
  --result /app/output/result.json \
  --strict
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-intro-08",
  "status": "completed",
  "research_gaps": [
    {"gap_id": "GAP_01", "derived_from_ref": "R1", "derived_from_refs": ["R1"], "description": "Fails on multi-column tables."}
  ],
  "contributions": [
    {"contrib_id": "C1", "claim": "Geometry-aware column ordering.", "evidence_anchor": "Table 2"}
  ],
  "uncertainty": []
}
```
