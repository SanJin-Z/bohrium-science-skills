---
name: reading-15-knowledge-graph
description: Construct, align, incrementally update, and query grounded scientific literature knowledge graphs with entity/alias normalization, evidence-bound directed edges, attribution tracking, and >=3 real graph queries.
---

# Reading 15: Literature Knowledge Graph Construction

Build a verifiable scientific literature knowledge graph (`nodes`, `edges`, `alias_map`, `queries`, `uncertain_relations`) where every node and edge is anchored to real source text and supports multi-paper incremental updates.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source paper(s) under `/input/`.
- **Working directory:** `/app/work` (`source_pages.json`, which accumulates per-paper page text across `--mode merge`).
- **Deliverables:** `/app/output/result.json` (preserving `case_id` and `output_contract`) and `/app/output/knowledge_graph.json`.
- **Anti-hallucination rule:** Only instantiate entities and typed edges (`outperforms`, `compares`, `evaluated_on`, `improves`, `uses`, `supports`, `contradicts`, `derived_from`) supported by explicit source evidence.

## 5-Step Workflow

### Step 1: Extract Grounded Entities, Aliases & Evidence-Backed Edges
```bash
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode build \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
`kg_engine.py` reads input PDF/text, extracts `Full Term (ACR)` alias merges (preserving merge justification without collapsing distinct homonyms), extracts typed entities & evidence-bound edges, and executes **>= 3 real queries** (top-degree entity neighborhood, comparison/outperformance subgraph, and support/contradiction or path trace).

### Step 2: Refine Entity Types, Attribution & Uncertain Relations
Inspect `/app/output/knowledge_graph.json`:
- Distinguish author claims (`attribution: "author_claim"`) vs. reported prior work (`attribution: "reported_prior_work"`).
- Place ambiguous or weak co-occurrences in `uncertain_relations` instead of forcing a typed edge.

### Step 3: Incremental Multi-Paper Merge (When Multiple Papers or Existing KG Supplied)
```bash
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode merge \
  --existing-kg /app/output/knowledge_graph.json \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Preserves existing `N_NNN` node IDs, appends new provenance to shared nodes/edges, and records `merge_log` (`added`, `merged`, `conflicts`).

### Step 4: Run Independent KG Verifier (`verify_kg.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_kg.py \
  --case-json /input/case.json \
  --pages-json /app/work/source_pages.json \
  --kg /app/output/knowledge_graph.json \
  --result /app/output/result.json
```
Confirms 0 dangling edge endpoints, 100% node/edge evidence grounding, alias uniqueness, and >= 3 real query outputs.

### Step 5: Finalize Audit Metadata
Confirm `status`, `sources`, `uncertainty`, and `change_records`.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
