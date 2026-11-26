---
name: writing-04-citations
description: Reference and citation management including BibTeX/RIS/GB-T 7714/APA parsing, orphan citation & uncited reference detection, explainable deduplication, deterministic renumbering, and bi-directional consistency verification.
---

# Writing 04: Reference & Citation Management

Synchronize in-text citations and bibliography lists with zero broken cross-references, explainable deduplication, accurate style formatting, and explicit flagging of missing metadata without fabricating DOIs or venues.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, manuscript text/LaTeX, and bibliography files (`.bib`, `.ris`, or inline reference list).
- **Working directory:** `/app/work` (`citation_audit.json`).
- **Deliverable:** `/app/output/result.json` (`synced_manuscript`, `synced_bibliography`, `deduplication_merges`, `edit_log`, `case_id`, `output_contract`, `status`, `sources`, `uncertainty`, `change_records`).

## 5-Step Workflow

### Step 1: Parse In-Text Citations, Bibliography Entries & Duplicates
```bash
python3 /skills/weekly-skill/scripts/citation_manager.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Pass `--renumber` to deterministically renumber numeric citations `[1]`, `[2]` in order of first appearance and sync the bibliography list, or `--style bibtex|gbt7714|apa` to format output entries.

### Step 2: Review Deduplication & Missing Metadata
Inspect `deduplication_merges` and `uncertainty`:
- Merges occur only on exact DOI match or normalized title + year match (never collapsing two distinct papers by the same author).
- Missing `doi`, `year`, `venue`, or `pages` are flagged in `uncertainty` rather than fabricated.

### Step 3: Resolve Orphan Citations or Uncited Bibliography Items
Map any unmatched in-text citations to genuine input records or explicitly report `unresolved_citation` in `uncertainty`.

### Step 4: Run Bi-Directional Citation Verifier (`verify_citations.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_citations.py \
  --case-json /input/case.json \
  --result /app/output/result.json
```
Confirms 0 orphan in-text citations, 0 uncited bibliography entries (when strict sync requested), contiguous numeric ordering, and valid audit metadata.

### Step 5: Finalize Audit Metadata
Confirm `status`, `sources`, `uncertainty`, and `change_records`.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
