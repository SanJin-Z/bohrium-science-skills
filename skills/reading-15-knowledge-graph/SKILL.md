---
name: reading-15-knowledge-graph
description: Construct, align, incrementally merge, and query grounded scientific literature knowledge graphs across JATS/manifest/XML and PDF corpora with scoped XML formula annotation, cross-paper non-merge guardrails, real graph queries, and GraphML export.
---

# Reading 15: Scientific Literature Knowledge Graph Construction

Build, align, incrementally update, and query grounded scientific literature knowledge graphs (`nodes`, `edges`, `merge_records`, `non_merge_records`, `homonym_conflicts`, `uncertain_relations`, `queries`) across single- or multi-paper corpora (JATS JSON + `corpus-manifest.json` + `secondary-publisher.xml`, PDF, Markdown/TXT) via **Clean Coordinate-Indexed Substrate + Per-Paper Compact `unit_id` Extraction + Cross-Paper Non-Merge Radar + Real Graph Queries**.

## When to Use / When NOT to Use

- **Use** when building or updating an evidence-backed entity-relation KG, reconciling multi-paper terminology without force-merging distinct samples/conditions, or running `>= 3` grounded graph queries with JSON + GraphML export.
- **Do NOT use** for prose translation (`reading-03`), narrative section notes (`reading-10`), Nanopublication TriG export (`reading-14`), or citation formatting (`writing-04`). When no source exists, `ingest` emits `status: "failed"` (`missing_source`).

## Runtime Contract & Budget Discipline

- **Envelope:** Target **6–9 model requests** (hard cap: **64 requests / 900s / 16,384 output tokens**). Save `--status partial` only when approaching budget or encountering unreadable/encrypted PDFs.
- **Deliverables:** `/app/output/result.json` (preserving `case_id` and every declared `output_contract` key, including aliases/nested objects), `/app/output/knowledge_graph.json`, `/app/output/knowledge_graph.graphml`, and `/app/output/kg_summary.md`.
- **Anti-Early-Stop Rule:** `ingest` sets `status: "in_progress"` and `case_status: "incomplete"`; never stop after `ingest`. Use compact per-paper `unit_id` drafts (`kg_S1.json`, `kg_S2.json`) so `merge` hydrates exact snippets/coordinates and preserves `N_NNN` IDs.

## 4-Step Workflow

### Step 1: Inspect Contract & Ingest Clean Substrate
Read `/input/case.json` and `task.md` first (exact `output_contract` keys/aliases and required query focus), then run:
```bash
python3 -B /skills/weekly-skill/scripts/kg_tool.py ingest \
  --case-json /input/case.json --work-dir /app/work --output-dir /app/output
```
Read `/app/work/reading_pack.md` (or sequential `/app/work/chunks/chunk_*.md`):
- Check **`## Isolated Per-Paper Manifest & Metadata`** — never copy Paper 1's DOI/title/authors onto Paper 2+, and never fabricate PDF `page: 1` on JATS `paragraph_id` sources.
- Inspect scoped **`[XML_FORMULA_NOTE: ...]`** lines recovering super/subscripts (`10^{3}` vs `103`, `Bi_{2}Te_{3}` vs `Bi2Te3`), and any `existing_kg.json` `N_NNN` registry.

### Step 2: Per-Paper Compact Extraction
Write compact `/app/work/kg_S1.json` (and `kg_S2.json`) referencing `unit_id` (`U001`, ...):
- **Entities:** `researcher`, `material`, `method`, `task`, `dataset_or_benchmark`, `metric`, `experimental_condition`, `finding_or_claim`, or `domain:<snake_case>` (reject pronouns like `it`/`we`/`this study`).
- **Relations:** `outperforms`, `compares`, `evaluated_on`, `improves`, `increases`, `decreases`, `uses`, `supports`, `contradicts`, `derived_from`, `measures`, `achieves`, `correlates_with`, or `domain:<snake_case>`. Reverse passive voice accurately.
- **Provenance & Scope:** Attach `unit_id`, optional `quote_hint` / `table_anchor` (`{table_id, row, column, value, unit_id}`), applicability `conditions`, `attribution` (`author_claim` | `reported_prior_work` | `uncertain`), and `evidence_level` (`E1_direct_explicit`..`E4_speculative`). Put hedged co-occurrences in `uncertain_relations`; never extrapolate from absent images or supplementary files.

### Step 3: Cross-Paper Radar & Non-Merge Guardrail
Cross-paper auto-merging is disabled; run the audit radar first:
```bash
python3 -B /skills/weekly-skill/scripts/kg_tool.py merge \
  --base /app/work/kg_S1.json --incoming /app/work/kg_S2.json \
  --index /app/work/corpus_index.json --audit
```
Inspect `/app/work/merge_audit.json` (`merge_candidates`, `non_merge_candidates`, `homonym_candidates`, `conflict_candidates`) and write `/app/work/merge_decisions.json`:
- **`merge_records`:** Align only genuinely identical concepts/methods/benchmarks (`rationale` + `evidence_units`).
- **`non_merge_records` & `homonym_conflicts`:** Keep distinct physical samples, model checkpoints, experimental conditions, conflicting quantitative results, or homonymous acronyms separate (`SC [S1: 300K]` vs. `SC [S2: 500K]`).
Compile the merged KG (or increment `existing_kg.json` preserving `N_NNN` IDs):
```bash
python3 -B /skills/weekly-skill/scripts/kg_tool.py merge \
  --base /app/work/kg_S1.json --incoming /app/work/kg_S2.json \
  --decisions /app/work/merge_decisions.json --index /app/work/corpus_index.json \
  --out /app/output/knowledge_graph.json
```

### Step 4: Real Graph Queries, Export & Strict Verification
Write `/app/work/queries_spec.json` (`>= 3` queries using `neighbors`, `shortest-path`, `filter-edges`, `cross-paper-bridge`, `conflicts`; see `references/query_templates.json`), execute, export, and verify strictly:
```bash
python3 -B /skills/weekly-skill/scripts/kg_tool.py query --kg /app/output/knowledge_graph.json --spec /app/work/queries_spec.json --update-kg
python3 -B /skills/weekly-skill/scripts/kg_tool.py export --kg /app/output/knowledge_graph.json --case-json /input/case.json --index /app/work/corpus_index.json --output-dir /app/output --status completed
python3 -B /skills/weekly-skill/scripts/verify_kg.py --case-json /input/case.json --index /app/work/corpus_index.json --kg /app/output/knowledge_graph.json --result /app/output/result.json --graphml /app/output/knowledge_graph.graphml --strict --write-verification
```
If `merge`/`verify_kg.py` reports any error, use its printed `suggestions` / `valid_unit_id_range` to fix in one step (`export --sync-from-result` if `result.json` was edited directly) and re-run verification until `"ok": true`.

## Dependencies, Scope & Limitations

- **Runtime:** Python 3.9+ standard library only; optional `PyMuPDF` (`fitz`), `pdftotext`, and `tesseract` OCR fallback for scanned PDFs (capped at 6 pages / 60s).
- **Boundaries:** Never invents unextracted pixels, absent supplementary tables, or cross-paper identity from shared generic terms. Encrypted, garbled, or unreadable inputs emit honest `parse_status` (`partial`/`failed`), `missing_information`, and verify cleanly via `--allow-partial --write-verification`.

## References & Examples
- [references/schema_dict.md](references/schema_dict.md) | [references/kg_schema.json](references/kg_schema.json) | [references/query_templates.json](references/query_templates.json) | [references/edge_cases.md](references/edge_cases.md) | [examples/minimal_example.md](examples/minimal_example.md)
