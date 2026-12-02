# Minimal Illustrative Example (Not Formal Test Output)

```bash
# 1. Index sentences, detect terminology/style issues, and fingerprint invariants
python3 /skills/weekly-skill/scripts/prepare_polish.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output

# 2. (After updating edits[].revised in /app/output/result.json) Sync polished_text
python3 /skills/weekly-skill/scripts/prepare_polish.py \
  --mode sync \
  --work-dir /app/work \
  --output-dir /app/output \
  --result /app/output/result.json

# 3. Verify semantic preservation, terminology sweep, register, and persist dual-channel audit diff
python3 /skills/weekly-skill/scripts/verify_polish.py \
  --case-json /input/case.json \
  --sentences-json /app/work/sentences.json \
  --result /app/output/result.json \
  --report-out /app/work/audit_report.json \
  --diff-md /app/work/audit_diff.md \
  --strict
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-polish-02",
  "status": "completed",
  "target_register": "journal_article",
  "language_profile": "en",
  "polished_text": "Our results suggest that Catalyst A improves yield by 12% (p < 0.05) [1, 2].",
  "edits": [
    {
      "sent_id": "S001",
      "paragraph": 1,
      "section": "Main",
      "original": "In our paper, the results suggest Catalyst A can improve yield 12 % (p < .05) [1,2].",
      "revised": "Our results suggest that Catalyst A improves yield by 12% (p < 0.05) [1, 2].",
      "edit_type": "conciseness_and_typography",
      "reason": "Removed padded opener, added 'by', and standardized percentage/p-value/citation spacing while preserving 'suggest', 12%, p < 0.05, and [1, 2].",
      "preserved_claim": true
    }
  ]
}
```
