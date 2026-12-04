# Minimal Illustrative Example (Not Formal Test Output)

```bash
# Step 1: Initial inspect (sets status="in_progress")
python3 -B /skills/weekly-skill/scripts/latex_build_audit.py \
  --case-json /input/case.json --input-dir /input \
  --work-dir /app/work --output-dir /app/output --mode inspect

# Step 2: Copy/edit fixed .tex and .bib deliverables into /app/output/

# Step 3: Re-compile & finalize from /app/output/
python3 -B /skills/weekly-skill/scripts/latex_build_audit.py \
  --case-json /input/case.json --input-dir /input --source-dir /app/output \
  --work-dir /app/work --output-dir /app/output --mode finalize

# Step 4: Strict verification gate
python3 -B /skills/weekly-skill/scripts/verify_latex.py \
  --case-json /input/case.json --audit /app/work/latex_audit.json \
  --result /app/output/result.json --strict
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-latex-13",
  "status": "completed",
  "static_audit": {"unresolved_refs": [], "unresolved_cites": [], "env_issues": [], "table_float_issues": []},
  "build_result": {"compiled": true, "converged": true, "engine": "tectonic", "pdf_path": "main.pdf", "preview_pngs": ["preview/page-1.png"]},
  "build_instructions": {"recommended_engine": "tectonic", "bib_backend": "bibtex", "passes_executed": ["tectonic (auto multi-pass)"], "commands": ["tectonic main.tex"]}
}
```
