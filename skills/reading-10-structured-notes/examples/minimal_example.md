# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/structure_paper.py --case-json /input/case.json --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_notes.py --case-json /input/case.json --pages-json /app/work/pages.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-notes-10",
  "status": "completed",
  "reading_coverage": {"pages_covered": 4, "total_pages": 4},
  "paper_card": {
    "research_question": "Does the proposed Catalyst X improve yield at 300 K?",
    "data_and_materials": "not_reported",
    "method_and_conditions": "Tested under 1 atm N2 for 2 hours [p.2].",
    "main_findings": "[p.3] Yield increased from 42% to 78%.",
    "limitations": "[p.4] Limited to aqueous substrates.",
    "reusability_notes": "All claims anchored to pages 1-4."
  },
  "sources": [{"path": "/input/paper.pdf", "backend": "fitz", "pages": 4}],
  "uncertainty": [],
  "change_records": [{"step": "structure_paper", "summary": "Built 4 section notes."}]
}
```
