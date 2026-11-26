# Minimal Illustrative Example (Not Formal Test Output)

> Synthetic example showing interface and output structure.

## Command Sequence
```bash
python3 /skills/weekly-skill/scripts/segment_and_glossary.py \
  --case-json /input/case.json --work-dir /app/work --output-dir /app/output

python3 /skills/weekly-skill/scripts/verify_translation.py \
  --case-json /input/case.json --segments-json /app/work/segments.json \
  --glossary /app/work/glossary_locked.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-translation-01",
  "status": "completed",
  "glossary": [
    {"term": "Responsibility Gap", "acronym": "", "target_term": "责任鸿沟", "locked": true}
  ],
  "bilingual_pairs": [
    {
      "seg_id": "SEG_001",
      "page": 1,
      "section": "Introduction",
      "source_text": "Learning automata do not allow traditional ascription of moral responsibility [1].",
      "target_text": "学习自动机使传统的道德责任归属无法直接适用 [1]。",
      "translation_basis": "glossary_locked: 学习自动机; preserved citation [1] and negation"
    }
  ],
  "sources": [{"path": "/input/paper.pdf", "backend": "fitz", "pages": 1}],
  "uncertainty": [],
  "change_records": [{"step": "verify_translation", "summary": "0 missing numbers, 0 citation drops."}]
}
```
