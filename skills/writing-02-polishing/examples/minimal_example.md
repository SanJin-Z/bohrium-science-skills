# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/prepare_polish.py --case-json /input/case.json --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_polish.py --case-json /input/case.json --sentences-json /app/work/sentences.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-polish-02",
  "status": "completed",
  "polished_text": "Our results suggest that Catalyst A improves yield by 12% [1].",
  "edits": [
    {
      "sent_id": "S001",
      "original": "In our paper, the results suggest Catalyst A can improve yield 12% [1].",
      "revised": "Our results suggest that Catalyst A improves yield by 12% [1].",
      "edit_type": "conciseness_and_preposition",
      "reason": "Removed redundant opener and added missing preposition 'by' while preserving hedging 'suggest', 12%, and [1].",
      "preserved_claim": true
    }
  ]
}
```
