# Minimal Illustrative Example (Not Formal Test Output)

```bash
# 1. Parse, deduplicate, and generate initial scaffold (status: "in_progress")
python3 /skills/weekly-skill/scripts/citation_manager.py \
  --case-json /input/case.json \
  --renumber \
  --style gbt7714 \
  --work-dir /app/work \
  --output-dir /app/output

# 2. Apply any citation edits/resolutions and finalize sync (status: "completed"/"partial")
python3 /skills/weekly-skill/scripts/citation_manager.py \
  --mode sync \
  --case-json /input/case.json \
  --renumber \
  --style gbt7714 \
  --work-dir /app/work \
  --output-dir /app/output \
  --result /app/output/result.json

# 3. Verify bi-directional consistency, embedded list sync, and strict metadata integrity
python3 /skills/weekly-skill/scripts/verify_citations.py \
  --case-json /input/case.json \
  --result /app/output/result.json \
  --strict
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-citations-04",
  "status": "completed",
  "deduplication_merges": [{"dropped_key": "2", "kept_key": "1", "basis": "exact_doi:10.1000/a", "matched_fields": ["doi"]}],
  "formatted_bibliography": [
    "[1] SMITH A. Alpha Model[J]. J. Sci, 2022. DOI:10.1000/a."
  ],
  "orphan_citations": [],
  "edit_log": {"renumbered": {"3": "2"}, "disambiguated": {}}
}
```
