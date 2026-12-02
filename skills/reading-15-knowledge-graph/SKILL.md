---
name: reading-15-knowledge-graph
description: Construct, align, incrementally merge, and query grounded scientific literature knowledge graphs across JATS/manifest/XML and PDF corpora with XML formula diff annotation, cross-paper non-merge guardrails, real graph queries, and GraphML export.
---

# Reading 15: Scientific Literature Knowledge Graph Construction

Build, align, incrementally update, and query grounded scientific literature knowledge graphs (`nodes`, `edges`, `merge_records`, `non_merge_records`, `homonym_conflicts`, `uncertain_relations`, `queries`) across single or multi-paper corpora (JATS JSON + `corpus-manifest.json` + `secondary-publisher.xml`, PDF, Markdown/TXT) via **Clean Coordinate-Indexed Substrate + Per-Paper KGGen Two-Stage Extraction + Cross-Paper Conflict/Non-Merge Radar + Real Graph-Algorithm Queries**.

## When to Use

Use this skill whenever:
- Constructing or incrementally updating a grounded knowledge graph of scientific entities and evidence-bound relationships from one or more papers.
- Reconciling entities across multiple papers (preserving distinct physical samples, model instances, experimental conditions, and homonyms separately rather than force-merging shared terminology).
- Executing parameterized multi-hop, path, conflict, or cross-paper queries backed by exact `source_id` + `paragraph_id` (JATS) or `page` (PDF) provenance and GraphML/JSON exports.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task asks solely for prose translation (`reading-03`), narrative section notes (`reading-10`), atomic Nanopublication TriG/JSON-LD export without interactive KG queries (`reading-14`), or reference formatting (`writing-04`).
- No source files exist (`ingest` emits `status: "failed"` with `missing_source` instead of hallucinating graph content).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source paper(s) / `corpus-manifest.json` / `existing_kg.json`.
- **Outputs:** `/app/output/result.json` (preserving `case_id` and every declared `output_contract` key), `/app/output/knowledge_graph.json`, `/app/output/knowledge_graph.graphml`, and `/app/output/kg_summary.md`.
- **Anti-Early-Stop Rule:** `kg_tool.py ingest` builds `/app/work/corpus_index.json`, `/app/work/reading_pack.md`, and writes `result.json` with `status: "in_progress"`. Never stop after `ingest`.
- **Per-Paper Compact Drafts (`unit_id` Compilation):** Write one compact draft JSON per paper (`/app/work/kg_S1.json`, `/app/work/kg_S2.json`) + optional `/app/work/merge_decisions.json`, rather than writing a giant multi-paper graph in one 16k output. `kg_tool.py merge` hydrates exact verbatim snippets/coordinates from `unit_id` and preserves all existing `N_NNN` IDs.

## 4-Step Workflow (Target: 8–14 Model Requests)

### Step 1: Ingest, XML Formula Diff & Metadata Isolation Check
```bash
python3 /skills/weekly-skill/scripts/kg_tool.py ingest \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Read `task.md` and `/app/work/reading_pack.md` (if chunked into `/app/work/chunks/chunk_*.md`, read chunks sequentially):
- Check **`## Output Contract & Task Brief`** and **`## Isolated Per-Paper Manifest & Metadata`** (never copy Paper 1's DOI/title/authors onto Paper 2).
- Pay special attention to auto-generated **`[XML_FORMULA_NOTE: ...]`** lines where `secondary-publisher.xml` recovers super/subscripts or inline formulas flattened in JSON text.
- If an existing graph (`existing_kg.json`) was detected, review its `N_NNN` registry so `merge` preserves all prior node IDs.

### Step 2: Per-Paper KGGen Extraction & Early Partial Checkpoint
For each paper `S1`, `S2`, ..., reason first to converge on a **clean canonical entity list** before emitting relations, then write compact `/app/work/kg_S1.json` (and `/app/work/kg_S2.json`):
- **Core Entity Types** (plus `domain:<snake_case>` subtypes when needed): `researcher`, `material`, `method`, `task`, `dataset_or_benchmark`, `metric`, `experimental_condition`, `finding_or_claim`. Avoid stopwords, author/affiliation headers, or journal names.
- **Controlled Relations:** `outperforms`, `compares`, `evaluated_on`, `improves`, `increases`, `decreases`, `uses`, `supports`, `contradicts`, `derived_from`, `measures`, `achieves`, `correlates_with`, or `domain:<snake_case>`. Verify passive voice (`is outperformed by`) reverses direction accurately.
- **Provenance & Attribution:** Attach `unit_id` (plus optional `quote_hint`), `conditions` (temperature, dataset, cohort, method hyperparams), `attribution` (`author_claim` vs. `reported_prior_work`), and `evidence_level` (`E1_direct_explicit`, `E2_table_or_derived`, `E3_secondary_reported`, `E4_speculative`). Put speculative co-occurrences in `uncertain_relations` instead of forcing an edge. Do **NOT** extrapolate from absent figures/pixels or supplementary attachments.
- **Early Partial Checkpoint:** Once Paper 1 (`kg_S1.json`) is written, merge + export a `--status partial` checkpoint so durable output exists before multi-paper alignment.

### Step 3: Radar-Assisted Cross-Paper Alignment & Non-Merge Guardrail
Run the cross-paper alignment radar on your per-paper drafts (or against `--base existing_kg.json`):
```bash
python3 /skills/weekly-skill/scripts/kg_tool.py merge \
  --base /app/work/kg_S1.json \
  --incoming /app/work/kg_S2.json \
  --index /app/work/corpus_index.json \
  --audit
```
Inspect `/app/work/merge_audit.json` (`homonym_candidates`, `non_merge_candidates`, `conflict_candidates`) and write `/app/work/merge_decisions.json`:
- **`merge_records`**: Only align entities referring to the genuinely identical concept/method/benchmark across papers (`rationale` + `evidence_units`).
- **`non_merge_records` & `homonym_conflicts`**: **Strictly forbid merging** distinct physical samples, different model instances/checkpoints, distinct experimental conditions, conflicting quantitative results, or shared acronyms with different expansions (e.g., use disambiguated labels like `SC [S1: Bi2Te3 film]` vs. `SC [S2: Au-doped]`).
Then compile the merged graph:
```bash
python3 /skills/weekly-skill/scripts/kg_tool.py merge \
  --base /app/work/kg_S1.json \
  --incoming /app/work/kg_S2.json \
  --decisions /app/work/merge_decisions.json \
  --index /app/work/corpus_index.json \
  --out /app/output/knowledge_graph.json
```

### Step 4: Real Graph Queries, Export & Zero-Tolerance Audit
1. Write `/app/work/queries_spec.json` with **>= 3 real queries** tailored to `task.md` (using `neighbors`, `shortest-path`, `filter-edges`, `cross-paper-bridge`, `conflicts`; see `references/query_templates.json`), execute them against the KG, and export everything:
```bash
python3 /skills/weekly-skill/scripts/kg_tool.py query \
  --kg /app/output/knowledge_graph.json \
  --spec /app/work/queries_spec.json \
  --update-kg

python3 /skills/weekly-skill/scripts/kg_tool.py export \
  --kg /app/output/knowledge_graph.json \
  --case-json /input/case.json \
  --output-dir /app/output \
  --status completed
```
2. Run strict verification and resolve every error before concluding:
```bash
python3 /skills/weekly-skill/scripts/verify_kg.py \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --kg /app/output/knowledge_graph.json \
  --result /app/output/result.json \
  --graphml /app/output/knowledge_graph.graphml \
  --strict
```
Finally confirm honest reporting of unreported items, within-source contradictions, non-inferred image/supplementary gaps in `uncertainty`, and complete coverage of all `output_contract` fields.

## References & Examples
- [references/schema_dict.md](references/schema_dict.md)
- [references/kg_schema.json](references/kg_schema.json)
- [references/query_templates.json](references/query_templates.json)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
