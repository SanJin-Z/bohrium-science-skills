---
name: reading-14-nanopublication
description: Decompose scientific papers into atomic, verifiable Nanopublication units (assertion, minimal sufficient evidence provenance, and publication info) exported as JSON-LD and audited for attribution and atomicity.
---

# Reading 14: Scientific Nanopublication Construction

Convert research papers into atomic, machine-readable Nanopublication units (`assertion` + `provenance` + `pubinfo`) where every claim is bound to a minimal sufficient verbatim evidence snippet and distinct attribution (`owner` vs. `reported_by`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source PDF/text under `/input/`.
- **Working directory:** `/app/work` (`source_pages.json`).
- **Deliverables:** `/app/output/result.json` (preserving `case_id` and `output_contract`), `/app/output/nanopubs.jsonld`, and `/app/output/nanopubs.trig`.
- **Attribution rule:** Never confuse a cited author's claim reported by the paper (`reported_by: "paper_authors"`, `owner: "cited_author"`) with the paper's own first-person finding (`owner: "paper_authors"`).

## 5-Step Workflow

### Step 1: Extract Source Pages, Pubinfo & Candidate Claims
```bash
python3 /skills/weekly-skill/scripts/build_nanopub.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Inspect `/app/output/result.json` and `/app/output/nanopubs.jsonld`: candidate claims, DOI/arXiv/year metadata, and page-anchored text are prepared automatically.

### Step 2: Decompose Compound Sentences into Atomic Assertions
Refine `nanopubs` so each `assertion` represents **one** verifiable scientific proposition (`subject`, `predicate`, `object`, `conditions`, `scope`, `polarity`), splitting coordinate or multi-clause findings into separate Nanopublication units.

### Step 3: Bind Minimal Sufficient Evidence & Attribution
For every Nanopublication:
- Attach exact verbatim `evidence_quote`, `page`, and `section`.
- Distinguish `evidence_type` (`direct_empirical` / `reported_literature` / `inferred`) and `owner` vs. `reported_by` (`transmission`: `direct` vs. `secondary`).
- Populate `pubinfo` (`paper_title`, `authors`, `year`, `identifier`); mark absent fields as `"unknown"`.

### Step 4: Run Quality & Atomicity Verifier (`verify_nanopub.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_nanopub.py \
  --case-json /input/case.json \
  --pages-json /app/work/source_pages.json \
  --jsonld /app/output/nanopubs.jsonld \
  --result /app/output/result.json
```
Fix any flagged overly broad assertions, missing provenance, invalid JSON-LD, or ungrounded evidence quotes.

### Step 5: Finalize Audit Metadata
Confirm `status`, `sources`, `uncertainty`, and `change_records` honestly reflect any skipped pages or unresolved metadata.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/relation_vocabulary.json](references/relation_vocabulary.json)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
