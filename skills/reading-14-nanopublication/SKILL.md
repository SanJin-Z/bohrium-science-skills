---
name: reading-14-nanopublication
description: Decompose scientific papers into atomic, verifiable Nanopublication units (`assertion`, minimal sufficient `provenance`, isolated `pubinfo`) exported as JSON, JSON-LD, and TriG using clean coordinate-indexed substrates (`unit_id` compilation), 5-dimension quality auditing, and semantic deduplication.
---

# Reading 14: Scientific Nanopublication Construction & Verification

Convert scientific papers (PDF, JATS JSON/XML, `corpus-manifest.json`, Markdown, or text) into atomic, verifiable Nanopublications (`assertion` + `provenance` + `pubinfo`)—or audit candidate claims (`nanopub_tool.py audit`)—exported as JSON, W3C JSON-LD, and 4-named-graph TriG.

## When to Use

Use this skill when decomposing papers into atomic Nanopublication claims, auditing/deduplicating candidate assertions, separating direct vs. secondary attributions, or answering evidence-bound questions traced to exact page/`paragraph_id` coordinates.

## When NOT to Use

Do **NOT** use for full-text translation (`reading-03`), narrative reading notes without RDF/Nanopub triples (`reading-10`), or multi-paper interactive entity-relation graph queries without Nanopub serialization (`reading-15`).

## Runtime Contract & Budget Discipline

- **Budget:** Target 6–12 requests (hard cap: 64 requests / 900s / 16k output tokens). Save an early `--status partial` checkpoint mid-run on long corpora.
- **I/O:** Read `/input/case.json`, `task.md`, and source files under `/input/`. Write `/app/output/result.json` (preserving `case_id` and every `output_contract` key at root), `nanopubs.jsonld`, `nanopubs.trig`, and `nanopubs_report.md`.
- **Anti-Early-Stop Rule:** `ingest` writes `status: "in_progress"` (or `"partial"` if encrypted/empty). Never stop after `ingest`.
- **`unit_id` Compilation:** Draft compact `/app/work/draft_nanopubs.json` referencing `unit_id` (`U001`, ...); `export` auto-trims minimal 1–2 sentence evidence spans, deduplicates/merges multi-evidence claims, and hydrates coordinates, URIs, and `pubinfo`.

## 5-Step Workflow

### Step 1: Ingest Clean Substrate & Read `output_contract`
```bash
python3 /skills/weekly-skill/scripts/nanopub_tool.py ingest \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Inspect `task.md`, `/input/case.json` (`output_contract`, `questions`, `candidate_claims`), and `/app/work/reading_pack.md` (plus `/app/work/chunks/*.md` if split).

### Step 2: Decompose (Mode A) or Run 5-Dimension Quality Audit (Mode B)
- **Mode B (`candidate_claims` / claim audit):** Run deterministic 5-dimension diagnostics (`overbroad_or_compound`, `insufficient_or_ungrounded_evidence`, `relation_or_direction_error`, `subject_or_attribution_confusion`, `missing_provenance_or_metadata`) first:
  ```bash
  python3 /skills/weekly-skill/scripts/nanopub_tool.py audit \
    --case-json /input/case.json --index /app/work/corpus_index.json --out /app/work/audit_report.json
  ```
- **Draft `/app/work/draft_nanopubs.json`:** Extract 8–25 high-signal atomic units across Methods/Results/Tables/Limitations (`nanopubs: [...]` + `output_contract_answers: {...}`). Split contrasts (`whereas`/`然而`) and multi-results into single propositions with concrete subjects (no `We`/`It`/`本文`), choose `canonical_relation` from the 29 relations in [references/relation_vocabulary.json](references/relation_vocabulary.json) or `domain:<snake_case>`, separate attribution (`owner`/`reported_by`/`transmission`) from `evidence_level` (`E1`–`E4`), and supply `unit_id` (plus `quote_hint` or batch `locate` if targeting a short clause).

### Step 3: Compile Minimal Evidence, Dedup-Merge & Export
```bash
python3 /skills/weekly-skill/scripts/nanopub_tool.py export \
  --draft /app/work/draft_nanopubs.json \
  --index /app/work/corpus_index.json \
  --case-json /input/case.json \
  --output-dir /app/output \
  --status completed
```
`export` trims full paragraphs to minimal 1–2 sentence verbatim spans when `quote_hint` is omitted, merges duplicate claims into `provenance.additional_evidence` + `merge_log`, mirrors `assertions`/`claims` aliases if declared in `output_contract`, and syncs `.jsonld`, `.trig`, and `_report.md` (or use `--result /app/output/result.json` if directly edited).

### Step 4: Strict Grounding & Consistency Gate (`verify_nanopub.py --strict`)
```bash
python3 /skills/weekly-skill/scripts/verify_nanopub.py \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --jsonld /app/output/nanopubs.jsonld \
  --trig /app/output/nanopubs.trig \
  --result /app/output/result.json \
  --strict
```
Resolve every `error` (numeric grounding, quote mismatch, JATS fake `page`, weak subjects, attribution conflict, missing `output_contract` key, TriG desync), then re-run `export` + `verify --strict` until `"ok": true`.

### Step 5: Semantic Self-Audit
Check any `warnings` from `verify_nanopub.py` across: (1) secondary vs. direct attribution, (2) hedge fidelity (`E4_speculative` < 0.8), (3) preserved conditions/p-values, (4) main-predicate polarity, and (5) full `output_contract` & uncertainty coverage (`NP_###` cited).

## Dependencies, Scope & Limitations

- **Runtime:** Python 3.9+ standard library (`nanopub_tool.py`, `verify_nanopub.py`); optional `PyMuPDF` (`fitz`), `pdftotext`, and bounded `tesseract` OCR (200 DPI, max 6 pages / 60s) for PDF parsing.
- **Scope & Failure Handling:** Deterministic scripts handle text triage (A/B/C/X), coordinate compilation, 5-dimension auditing, deduplication, and verbatim/numeric verification; semantic claim decomposition relies on Step 2 LLM reasoning. Missing, encrypted, corrupted, or OCR-capped pages are logged in `uncertainty` (`status: "partial"` / `"failed"`) and never back-filled. On invalid `unit_id`, `export` exits `1` with top-3 candidate `suggestions`.

## References & Examples
- [references/schema_dict.md](references/schema_dict.md)
- [references/relation_vocabulary.json](references/relation_vocabulary.json)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
- [examples/reusable_quiz_set.md](examples/reusable_quiz_set.md)
