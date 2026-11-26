# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/citation_manager.py --case-json /input/case.json --renumber --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_citations.py --case-json /input/case.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-citations-04",
  "status": "completed",
  "deduplication_merges": [{"dropped_key": "2", "kept_key": "1", "basis": "exact_doi:10.1000/a"}],
  "orphan_citations": [],
  "edit_log": {"renumbered": {"3": "2"}}
}
```
