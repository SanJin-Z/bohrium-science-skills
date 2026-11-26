# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/latex_build_audit.py --case-json /input/case.json --input-dir /input --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_latex.py --case-json /input/case.json --audit /app/work/latex_audit.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-latex-13",
  "status": "completed",
  "static_audit": {"unresolved_refs": [], "unresolved_cites": [], "env_issues": []},
  "build_result": {"compiled": true, "engine": "pdflatex", "pdf_path": "main.pdf", "preview_pngs": ["preview/page-1.png"]}
}
```
