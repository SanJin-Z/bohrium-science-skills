---
name: reading-10-structured-notes
description: Section-aligned scientific paper summarization and structured note-taking with reading coverage tracking, unified paper cards, evidence-graded knowledge points, and verbatim page/section anchor verification.
---

# Reading 10: Structured Paper Notes & Section Summarization

Transform real research papers into reusable, section-aligned structured notes where every claim, condition, and limitation links back to exact `[[p.N]]` and section anchors.

## When to Use

Use this skill whenever summarizing a paper section-by-section, building structured comparative paper cards, or extracting evidence-graded knowledge points with verbatim page anchors.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task only needs raw PDF table/equation/reference parsing without summarization (`reading-01`), full-text translation (`reading-03`), or cross-paper entity/relation graph construction (`reading-15`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source PDF/text under `/input/`.
- **Working directory:** `/app/work` (`paper_structure.json`, `pages.json`).
- **Deliverable:** `/app/output/result.json` preserving `case_id` and `output_contract`, plus `status`, `sources`, `uncertainty`, and `change_records`.
- **Anti-hallucination rule:** Never compress a paper into a generic template if sections are missing; record unreported dimensions as `"not_reported"` rather than guessing.

## 5-Step Workflow

### Step 1: Parse Section Tree & Compute Reading Coverage
```bash
python3 /skills/weekly-skill/scripts/structure_paper.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
This builds `/app/work/paper_structure.json` with original section boundaries, page-anchored paragraphs, reading coverage (`pages_covered / total_pages`), a unified `paper_card` scaffold, and candidate `knowledge_points` (`E1_explicit` / `E2_inferred` / `unknown`).

### Step 2: Populate Section-Aligned Summaries
Preserve the paper's actual section progression (`sec_id`, `heading`, `level`, `page_start`, `page_end`, `summary`, `transition_to_next`, `evidence_anchor`, `evidence_quote`).

### Step 3: Populate Unified Paper Card & Knowledge Points
Fill the 6 comparative paper-card slots (`research_question`, `data_and_materials`, `method_and_conditions`, `main_findings`, `limitations`, `reusability_notes`) with explicit page anchors. Split key concepts, variables, and findings into deduplicated `knowledge_points` with `evidence_grade` and `verification_mode` (`machine_verifiable` vs. `requires_human_review`).

### Step 4: Run Automated Notes Verifier (`verify_notes.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_notes.py \
  --case-json /input/case.json \
  --pages-json /app/work/pages.json \
  --result /app/output/result.json
```
Verify section alignment, 6-slot completeness, duplicate knowledge-point warnings, and verbatim anchor hit rate >= 0.85.

### Step 5: `output_contract` & Case Question Completion, Then Finalize Audit Metadata
Inspect `task.md` and every key declared in `/input/case.json`'s `output_contract`:
- Replace all scaffold/excerpt slots with genuine concise answers grounded in `/app/work/pages.json`, populate every `output_contract` key completely, and re-run `verify_notes.py` after final edits (note: every single `knowledge_points[].evidence_quote` must match its cited `[[p.N]]` page).
- Update `status`, `uncertainty` (e.g., unreadable pages, unreported experimental conditions), and `change_records`.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library; optional `PyMuPDF` (`fitz`, preferred for span-level `^{}`/`_{}` and conserved-band multi-column order), `pdftotext`, and `tesseract` OCR fallback.
- **Limits:** Deterministic extraction segments genuine section boundaries and candidate `E1_explicit` points, while deep cross-section synthesis and human-judgment flags rely on Step 2–3 agent refinement.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
