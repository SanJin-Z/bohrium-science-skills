---
name: writing-04-citations
description: Reference and citation management across BibTeX/RIS/EndNote/CNKI/CSL-JSON, GB/T 7714-2015/APA 7th/IEEE formatting, superscript/bracket/LaTeX/author-year syncing, explainable deduplication, and bi-directional verification.
---

# Writing 04: Reference & Citation Management

Synchronize in-text citations (brackets `[1-3]`, superscripts `^{1,2}` / `<sup>1,2</sup>`, LaTeX `\cite*`, and EN/ZH author-year with `2020a`/`2020b` disambiguation) with bibliography lists across BibTeX (`@string` macros), RIS, EndNote (`.enw`), CNKI, CSL-JSON, and numbered lists.

## When to Use
Use for citation insertion, `.bib`/`.ris`/`.enw`/CNKI/CSL-JSON deduplication, cascading numeric/superscript renumbering, style conversion (`gbt7714`, `apa`, `ieee`, `bibtex`, `ris`, `csljson`), or alignment auditing.

## When NOT to Use
Do **NOT** use for PDF parsing (`reading-01`), prose-only polishing (`writing-02`), or LaTeX compilation debugging (`writing-13`).

## Runtime Contract & Budget Discipline

- **Inputs:** Read `/input/case.json` (`output_contract`, target citation style), `task.md`, manuscript (`.md`/`.txt`/`.tex`/`.docx`), and bibliography files (`--bib` repeatable).
- **Work & Deliverables:** `/app/work/citation_plan.md` + `citation_audit.json` (inspect `citation_plan.md` first instead of dumping full JSON); deliverables under `/app/output/`: `result.json` (preserving `case_id` and all `output_contract` fields), `revised_manuscript.md` (or `.tex`), `references.bib`, `references.ris`, and `formatted_references.md`.
- **Budget & Anti-Early-Stop:** Target 4–8 requests (cap: **64 requests / 900s / 16k output tokens**). Step 1 emits `status: "in_progress"` so early stops fail `--strict`.

## 5-Step Workflow

### Step 1: Parse, Deduplicate & Draft Scaffold (`status: "in_progress"`)
```bash
python3 -B /skills/weekly-skill/scripts/citation_manager.py \
  --case-json /input/case.json --work-dir /app/work --output-dir /app/output
```
Add `--renumber` to renumber numeric/superscript citations across body + `## Appendix` (compressing 3+ ranges and updating any embedded `## References` block), or `--style gbt7714|apa|ieee|bibtex|ris|csljson|preserve`.

### Step 2: Inspect `/app/work/citation_plan.md` & Resolve Findings
- Review `/app/work/citation_plan.md` (and `citation_audit.json` when detailed fields are needed): `deduplication_merges`, `suspected_duplicates`, `suggested_insertions`, `alignment_mismatches`, and `uncertainty`.
- Never invent missing DOIs, years, or venues; record genuine source anomalies in `uncertainty`.

### Step 3: Apply Edits, Populate `output_contract`, & Finalize Sync
Edit `/app/output/revised_manuscript.md` (or `.tex`) / `result.json`, populate every custom `output_contract` field (or pass `--draft /app/work/contract_answers.json`), and finalize sync:
```bash
python3 -B /skills/weekly-skill/scripts/citation_manager.py \
  --mode sync --case-json /input/case.json --manuscript /app/output/revised_manuscript.md \
  --work-dir /app/work --output-dir /app/output --result /app/output/result.json
```
(`--mode sync` promotes `status` to `completed`/`partial` and refreshes `result.json`, `references.bib`, `references.ris`, and `formatted_references.md`.)

### Step 4: Verify Bi-Directional Sync & Strict Integrity
```bash
python3 -B /skills/weekly-skill/scripts/verify_citations.py \
  --case-json /input/case.json --result /app/output/result.json --strict
```

### Step 5: Finalize Deliverables
Re-run `verify_citations.py --strict` after any final edit before returning `/app/output/`.

## Validation

- Re-run `verify_citations.py --strict` and confirm `"ok": true` (`0` errors).
- Check zero orphan citations (body + appendix), zero residual DOI/title+year duplicates, contiguous numbering when numeric, and exact embedded-vs-formatted reference sync.
- Verify every `output_contract` key at root is non-empty, `bib_snapshot_sha256` is intact, and standalone editable deliverables exist in `/app/output/`.

## Failure Modes

| Symptom | Action |
|---|---|
| `status: "in_progress"` or empty `output_contract` key | Populate answers/edits and run `citation_manager.py --mode sync`. |
| Unresolved or mismatched author-year/numeric cite | Match against `citation_audit.json` / `references.bib` and fix or log in `uncertainty`. |
| Missing metadata (DOI/year/venue) in source `.bib`/`.ris` | Never fabricate; record `incomplete_bib_metadata` in `uncertainty`. |
| Embedded `## References` out of sync with bibliography | Re-run `--mode sync` after manual manuscript edits. |

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library only (`.docx` via `zipfile` + `xml.etree.ElementTree`). Offline container cannot verify DOI existence against external registries; topical mismatches and incomplete source fields stay in `uncertainty`.
- [references/format_mapping.md](references/format_mapping.md) · [references/schema_dict.md](references/schema_dict.md) · [references/edge_cases.md](references/edge_cases.md) · [examples/minimal_example.md](examples/minimal_example.md)
