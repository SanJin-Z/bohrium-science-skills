---
name: writing-08-intro-related
description: Draft, revise, and audit Introduction and Related Work sections with multi-format literature fusion, grouped comparative synthesis matrices, literature-derived research gaps, verifiable contribution-to-anchor mapping, and zero hallucinated citations.
---

# Writing 08: Introduction & Related Work Writing

Draft or revise grounded Introduction and Related Work sections from supplied literature (`.json`, `.bib`, `.ris`, CSL-JSON, bibliographic `.csv`/`.tsv`, `.md` notes) and project manuscripts/facts (`.md`, `.tex`, `.docx`, optional `.pdf`), preserving provenance, grouping routes comparatively, and aligning every contribution to verified evidence.

## When to Use

Use this skill whenever planning, drafting, or revising Introduction and/or Related Work sections from supplied literature and actual method/experiment facts.

## When NOT to Use

Do **NOT** trigger this skill when:
- No literature, project context (`our_work`), manuscript/PDF, or task instructions are supplied (`ingest` writes `status: "failed"`, records `uncertainty`, and exits `1`).
- The task only needs Methods/Experiments drafting (`writing-09`), pure prose polishing (`writing-02`), bibliography formatting (`writing-04`), or LaTeX build debugging (`writing-13`).

## Runtime Contract & Budget Discipline

- **Inputs & Deliverables:** Read `/input/case.json`, `task.md`, and supplied files under `/input/`. Work in `/app/work` (`synthesis_matrix.json`, `writing_plan.md`); deliver `/app/output/result.json` preserving `case_id`, all `output_contract` keys at root (auto-mirrored aliases supported without adding unrequested wrapper keys), `status`, `sources`, `uncertainty`, and `change_records`.
- **Budget & Anti-Early-Stop:** Target 6–12 requests (hard cap: 64 requests / 900s / 16k output tokens). `ingest` sets `status: "in_progress"` so early stops fail `--strict`; save `--status partial` early on large corpora. If Office/LaTeX output is requested, also render real PDF/PNG previews.

## 5-Step Workflow

### Step 1: Read Contract & Ingest Sources
Inspect `/input/case.json` (`output_contract`, target language, citation style) and `task.md` first, then run:
```bash
python3 /skills/weekly-skill/scripts/plan_intro_related.py ingest \
  --case-json /input/case.json --work-dir /app/work --output-dir /app/output
```
(Pass `--input <path>` for an explicit literature file or `--draft <path>` for an existing draft.) Inspect `/app/work/writing_plan.md` first (and `/app/work/synthesis_matrix.json` when detailed fields are needed) for `discovered_anchors`, `unclassified_needs_grouping` refs, and any `unparsed_pdfs` in `uncertainty`.

### Step 2: Draft Introduction (4-Move) & Grouped Comparative Related Work
Write `/app/work/draft_intro_related.json` (or edit `/app/output/result.json` directly) following [references/writing_rubric.md](references/writing_rubric.md):
- **Introduction (4-Move):** (1) concrete domain problem & constraints (no empty `"in recent years..."` fillers); (2) grouped limitations of prior routes; (3) explicit `research_gaps` derived from cited limitations (`derived_from_ref`/`derived_from_refs`); (4) verifiable `contributions` paired with real `evidence_anchor`s without overclaiming.
- **Related Work:** Group by `method_family`/thematic axes (`problem_setting`, `data_and_eval`, `applicability`, `limitation`), compare trade-offs across groups, mark author syntheses explicitly as `[Author Judgment]` / `作者判断`, and align with the derived gaps.

### Step 3: Compile & Sync Export
```bash
python3 /skills/weekly-skill/scripts/plan_intro_related.py export \
  --draft /app/work/draft_intro_related.json --matrix /app/work/synthesis_matrix.json \
  --case-json /input/case.json --output-dir /app/output --status completed
```
(Use `--status partial` when inputs/PDFs are incomplete; pass `--result /app/output/result.json` if editing `result.json` directly. Recomputes `comparison_table_md`, `gap_to_contribution_map`, `citation_coverage`, and contract aliases non-destructively.)

### Step 4: Audit Grounding & Strict Gate (`verify_intro_related.py --strict`)
```bash
python3 /skills/weekly-skill/scripts/verify_intro_related.py \
  --case-json /input/case.json --matrix /app/work/synthesis_matrix.json \
  --result /app/output/result.json --strict
```
Verifies zero hallucinated citations across bracket/range/EN-ZH author-year/LaTeX/superscript forms, rejects fabricated `citation_map` entries and linked year mismatches, blocks orphan gap refs, untouched scaffolds, hard overclaims, and unaligned/contradictory anchors (`Table 99`), and prints top-3 `suggestions` on errors.

### Step 5: Finalize `output_contract` & Audit Metadata
Confirm every key in `task.md` and `/input/case.json`'s `output_contract` is populated without placeholders, review non-blocking `warnings` (clichés, weak grouping, ungrounded numbers), keep unresolved gaps in `uncertainty`, and re-run `verify_intro_related.py --strict` after any final edit.

## Validation

- Re-run `verify_intro_related.py --strict` after final edits and confirm `"ok": true` (`0` errors).
- Verify `status` (`completed`/`partial`/`failed`), `case_id`, all declared `output_contract` keys at root, 1:1 `derived_from_refs` gap provenance, and `evidence_anchor` alignment.
- Check that no ungrounded citations, year mismatches, `Table 99` anchors, or hard overclaims remain in Introduction or Related Work prose.

## Failure Modes

| Symptom | Action |
|---|---|
| `status: "in_progress"` or empty `output_contract` key | Populate answers/prose and run `export --status completed` (or `partial`), then re-verify. |
| Hallucinated cite or author-year mismatch | Replace with an existing key from `synthesis_matrix.json` / `suggestions`. |
| Unreadable PDF or missing source files | Keep limits in `uncertainty`; use `--status partial` (`--status failed` if inputs empty). |
| Budget nearly exhausted (64 req / 900s) | Save verified `--status partial` deliverable early with unresolved refs/gaps noted. |

## Dependencies, Scope & Limitations

- **Runtime:** Python 3.9+ stdlib (`.docx` via `zipfile`/`xml.etree`; `.pdf` optional `pdftotext`/`fitz`/`pypdf`); scripts handle fusion/verification while Step 2 refines prose & unclassified refs.
- [references/writing_rubric.md](references/writing_rubric.md) · [references/schema_dict.md](references/schema_dict.md) · [references/edge_cases.md](references/edge_cases.md) · [examples/minimal_example.md](examples/minimal_example.md)
