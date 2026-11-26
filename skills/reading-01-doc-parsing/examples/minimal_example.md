# Minimal Illustrative Example (Not Formal Test Output)

> Note: The input and output below are synthetic illustrative examples demonstrating the CLI workflow and `result.json` contract.

## 1. Illustrative Input (`/input/case.json`)

```json
{
  "case_id": "example-reading-01-demo",
  "pdf_path": "paper.pdf",
  "question": "Extract document structure, tables, equations, and page-anchored text.",
  "output_contract": {
    "case_id": "",
    "document": {},
    "sections": [],
    "tables": [],
    "equations": [],
    "figures": [],
    "references": [],
    "status": "",
    "sources": [],
    "uncertainty": [],
    "change_records": []
  }
}
```

## 2. Commands Executed by Agent

```bash
python3 /skills/weekly-skill/scripts/inspect_pdf.py \
  --case-json /input/case.json \
  --work-dir /app/work

python3 /skills/weekly-skill/scripts/extract_pdf.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --triage /app/work/triage.json

python3 /skills/weekly-skill/scripts/verify_result.py \
  --case-json /input/case.json \
  --pages-json /app/work/pages.json \
  --result /app/output/result.json
```

## 3. Illustrative Output (`/app/output/result.json`, Abbreviated)

```json
{
  "case_id": "example-reading-01-demo",
  "status": "completed",
  "sources": [
    {
      "path": "/input/paper.pdf",
      "type": "pdf",
      "backend": "pymupdf",
      "pages_total": 8
    }
  ],
  "document": {
    "title": "Sample Scientific Paper Title",
    "page_count": 8,
    "layout_type": "two_column",
    "headers_footers": ["Journal of Example Studies 12 (2025)"]
  },
  "sections": [
    {
      "id": "SEC_001",
      "heading": "1. Introduction",
      "level": 1,
      "page_start": 1,
      "page_end": 2,
      "text_preview": "Recent studies demonstrate..."
    }
  ],
  "tables": [
    {
      "id": "TBL_001",
      "caption": "Table 1. Baseline comparison on benchmark datasets.",
      "page": 5,
      "source_method": "pymupdf_find_tables",
      "headers": ["Method", "Score"],
      "rows": [["Baseline", "72.4"], ["Proposed", "86.1"]]
    }
  ],
  "equations": [
    {
      "id": "EQ_001",
      "label": "(1)",
      "page": 3,
      "text": "L = L_ce + λ L_reg  (1)",
      "has_greek_or_math_symbols": true
    }
  ],
  "figures": [
    {
      "id": "FIG_001",
      "label": "Figure 1",
      "page": 2,
      "caption": "Figure 1. Overview of the two-stage pipeline."
    }
  ],
  "references": [
    {
      "index": 1,
      "page": 8,
      "text": "[1] Smith, A. (2024). Example reference."
    }
  ],
  "uncertainty": [],
  "change_records": [
    {
      "step": "extract_pdf",
      "action": "automated_extraction",
      "summary": "Extracted 8 pages via pymupdf; verified all anchors."
    }
  ]
}
```
