# Minimal Illustrative Example (Not Formal Test Output)

> The input and output below are synthetic and abbreviated. They demonstrate the workflow and `result.json` contract; they are not formal-case results.

## 1. Illustrative Input (`/input/case.json`)

```json
{
  "case_id": "example-reading-01-demo",
  "pdf_path": "paper.pdf",
  "question": "What baseline score is reported in Table 1?",
  "output_contract": {
    "case_id": "",
    "answer": "",
    "document": {},
    "sections": [],
    "tables": [],
    "status": "",
    "sources": [],
    "uncertainty": [],
    "change_records": []
  }
}
```

## 2. Commands

```bash
python3 -B /skills/weekly-skill/scripts/inspect_pdf.py \
  --case-json /input/case.json --work-dir /app/work

python3 -B /skills/weekly-skill/scripts/extract_pdf.py \
  --case-json /input/case.json --work-dir /app/work --output-dir /app/output

python3 -B /skills/weekly-skill/scripts/query_evidence.py \
  --case-json /input/case.json --pages-json /app/work/pages.json \
  --output /app/work/evidence_retrieval.json

python3 -B /skills/weekly-skill/scripts/verify_result.py \
  --case-json /input/case.json --pages-json /app/work/pages.json \
  --result /app/output/result.json
```

The extractor initially leaves `answer` empty and sets `case_status` to `incomplete`. After inspecting the retrieved table and rendered page, the agent fills the answer and exact evidence, then runs the verifier.

## 3. Illustrative Verified Output (`/app/output/result.json`, Abbreviated)

```json
{
  "case_id": "example-reading-01-demo",
  "answer": "The reported baseline score is 72.4.",
  "status": "completed",
  "parse_status": "completed",
  "case_status": "complete",
  "case_questions": ["What baseline score is reported in Table 1?"],
  "sources": [
    {"path": "/input/paper.pdf", "type": "pdf", "backend": "pymupdf", "pages_total": 8}
  ],
  "document": {
    "title": "Sample Scientific Paper Title",
    "page_count": 8,
    "layout_type": "two_column"
  },
  "tables": [
    {
      "id": "TBL_001",
      "caption": "Table 1. Baseline comparison on benchmark datasets.",
      "page": 5,
      "headers": ["Method", "Score"],
      "rows": [["Baseline", "72.4"], ["Proposed", "86.1"]]
    }
  ],
  "evidence": [
    {
      "field": "answer",
      "page": 5,
      "block_id": "p5b003",
      "bbox": [60.0, 300.0, 500.0, 380.0],
      "quote": "Method Score\nBaseline 72.4\nProposed 86.1"
    }
  ],
  "missing_information": [],
  "uncertainty": [],
  "verification": {
    "ok": true,
    "case_status": "complete",
    "evidence_checked": 1,
    "errors": []
  },
  "change_records": [
    {"step": "extract_pdf", "action": "automated_pdf_extraction"},
    {"step": "verify_result", "action": "independent_contract_and_evidence_verification"}
  ]
}
```

For an unreported value, the illustrative alternative is `answer: ""`, no fabricated evidence, and a `missing_information` record with `reason: "not_reported_in_source"` plus the searched pages. Verification then yields `case_status: "blocked"` and `status: "partial"`.
