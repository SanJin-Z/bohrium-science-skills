---
name: reading-14-nanopublication
description: Decompose scientific papers into atomic, verifiable Nanopublication units (assertion, minimal sufficient evidence provenance, and publication info) exported as JSON-LD and TriG, and audited for attribution, polarity, and verbatim grounding.
---

# Reading 14: Scientific Nanopublication Construction

Convert one or more scientific papers (PDF, Markdown, or plain text) into atomic, machine-readable Nanopublication units (`assertion` + `provenance` + `pubinfo`) where every claim is bound to a minimal sufficient verbatim evidence snippet, section/page/figure anchor, controlled relation canonicalization, and distinct attribution (`owner` vs. `reported_by`).

## When to Use

Use this skill whenever decomposing scientific papers or claims into atomic, provenance-bound Nanopublication triples (`assertion` + `provenance` + `pubinfo`) exported in JSON, JSON-LD, and TriG formats, or when auditing existing Nanopublications for atomicity, attribution, polarity, and verbatim evidence alignment.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task asks for prose translation (`reading-03`), full section-by-section narrative notes (`reading-10`), or multi-paper interactive graph queries without RDF/Nanopub JSON-LD & TriG (`reading-15`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source PDF/text file(s) under `/input/` (supports single or multi-document lists via `pdf_path` or `papers`/`documents`/`files`).
- **Working directory:** `/app/work` (`source_pages.json`).
- **Deliverables:** `/app/output/result.json` (preserving `case_id` and every declared `output_contract` field), `/app/output/nanopubs.jsonld`, and `/app/output/nanopubs.trig`.
- **Attribution rule:** Never confuse a cited author's claim reported by the paper (`reported_by: "paper_authors"`, `owner: "<cited author/work>"`, `transmission: "secondary"`) with the paper's own finding or baseline comparison (`owner: "paper_authors"`, `transmission: "direct"`).

## 5-Step Workflow

### Step 1: Extract Source Pages, Pubinfo, Sections & Candidate Claims
```bash
python3 /skills/weekly-skill/scripts/build_nanopub.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
This script:
- Extracts conserved-band multi-column text with contiguous `^{}`/`_{}` spans, ligature normalization, compound-preserving dehyphenation, and running header/footer stripping while protecting Page 1 metadata and vertical arXiv stamps.
- Populates `pubinfo` (`paper_title`, `authors`, `year`, `version`, `identifier`, `source_file`) and section-anchored candidates across all non-reference pages, exporting `result.json`, `nanopubs.jsonld`, and `nanopubs.trig`.

### Step 2: Decompose Compound Sentences & Refine Atomic Assertions
Inspect `/app/output/result.json` and refine `nanopubs` so each `assertion` represents **one** verifiable scientific proposition (`subject`, `predicate`, `canonical_relation`, `object`, `conditions`, `scope`, `polarity`):
- Split remaining multi-result clauses, n-ary relationships, or implicit cross-sentence claims into separate Nanopublication units sharing the same `evidence_quote` and `page`.
- Step 1 regex scaffolding uses `references/relation_vocabulary.json` (`verb_to_canonical`) for initial candidates; during Step 2 refinement, map every assertion semantically against the 29 orthogonal relations in `canonical_ontology` (with standard RO/Biolink/CiTO URIs and opposite conflict pairs), or use `domain:<snake_case_relation>` (e.g., `domain:anneals`, `domain:phosphorylates`) only for irreducible domain-specific predicates.
- Ensure no generic pronoun (`We`/`It`/`Our`/`This`) or vague placeholder remains in `subject` or `object`.

### Step 3: Bind Minimal Sufficient Evidence, Location & Attribution
For every Nanopublication:
- Verify verbatim `evidence_quote`, exact `page`, `section`, and `figure_table_refs` (e.g., `["Table 2", "Fig. 3a"]` for cross-table/figure evidence).
- Distinguish `evidence_type` (`direct_empirical` / `table_or_figure_anchored` / `reported_literature` / `inferred`) and `owner` vs. `reported_by` (`transmission`: `direct` vs. `secondary`).
- Populate `pubinfo` (`paper_title`, `authors`, `year`, `version`, `identifier`, `source_file`); mark genuinely absent fields as `"unknown"` rather than inventing metadata.

### Step 4: Synchronize Exports & Run Strict Verifier (`verify_nanopub.py`)
After editing `/app/output/result.json`, synchronize `nanopubs.jsonld` and `nanopubs.trig`, then run strict auditing:
```bash
python3 /skills/weekly-skill/scripts/build_nanopub.py \
  --sync-from-result /app/output/result.json \
  --output-dir /app/output

python3 /skills/weekly-skill/scripts/verify_nanopub.py \
  --case-json /input/case.json \
  --pages-json /app/work/source_pages.json \
  --jsonld /app/output/nanopubs.jsonld \
  --trig /app/output/nanopubs.trig \
  --result /app/output/result.json \
  --strict
```
Resolve any flagged dual-end quote mismatches, bidirectional polarity conflicts, attribution inconsistencies, duplicate assertions, or TriG desynchronization.

### Step 5: Complete `output_contract` & Audit Metadata
Inspect `task.md` and every key declared in `/input/case.json`'s `output_contract`, populate all case-specific answers with grounded `NP_###` IDs and `(page, section)` citations, re-run `--sync-from-result` and `verify_nanopub.py --strict`, and confirm `status` (`completed` / `partial` / `failed`), `sources`, `uncertainty`, and `change_records` are honest.

## Exception Handling & Limitations

- **Scanned / low-text PDFs:** Automatically invokes `tesseract` OCR fallback (capped for budget safety) and logs `ocr_derived` or `low_text_or_scanned_page` in `uncertainty`, setting `status: "partial"`.
- **Encrypted or garbled/mojibake PDFs:** Encrypted PDFs exit cleanly with `encrypted_pdf` in `uncertainty` and `status: "partial"`. Garbled text layers (`garbled_or_mojibake_text`) are excluded from claim/title extraction and reported honestly in `uncertainty`.
- **Missing sources:** Writes structured `result.json` with `status: "failed"` and `missing_source` in `uncertainty` (`rc=1`).
- **Limits:** Initial heuristic extraction prioritizes explicit finite claim-verb clauses; implicit multi-sentence or table-cell-only numerical claims should be completed in Steps 2–3 and re-synced via `--sync-from-result`.

## References & Examples
- [references/schema_dict.md](references/schema_dict.md)
- [references/relation_vocabulary.json](references/relation_vocabulary.json)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
