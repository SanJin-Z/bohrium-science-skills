---
name: reading-15-knowledge-graph
description: Construct, align, incrementally update, and query grounded scientific literature knowledge graphs across PDF and JATS/manifest corpora with entity/alias normalization, passive/comparative edge directionality, and >=3 verified queries.
---

# Reading 15: Literature Knowledge Graph Construction

Build a verifiable scientific literature knowledge graph (`nodes`, `edges`, `alias_map`, `queries`, `uncertain_relations`, `homonym_conflicts`) where every node and edge is anchored to real source text (`page` for PDFs, or `source_id` + `paragraph_id` for JATS/JSON corpora) and supports multi-paper incremental updates.

## When to Use

Use this skill whenever building, incrementally merging, or querying a grounded multi-paper or single-paper scientific knowledge graph (`nodes`, `edges`, `alias_map`, `queries`, `uncertain_relations`) in English or Chinese, whether inputs are PDFs, Markdown/text, JATS XML, or `corpus-manifest.json` + `primary-material.json` / `secondary-material.json`.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task only asks for bilingual translation, single-paper section summarization without graph/entity queries, or BibTeX/RIS bibliography management (use `reading-03`, `reading-10`, or `writing-04`).
- No source text, PDF, or manifest corpus is supplied (report `missing_source` instead of inventing nodes or edges from memory).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source paper(s) under `/input/` (supports `corpus-manifest.json`, `primary-material.json` / `secondary-material.json`, JATS `*.xml`, PDF, Markdown, and plain text).
- **Working directory:** `/app/work` (`source_pages.json`, indexing per-paper pages/paragraphs and `paper_meta` location types).
- **Deliverables:** `/app/output/result.json` (preserving `case_id` and all `output_contract` fields) and `/app/output/knowledge_graph.json`.
- **Provenance & Anti-Hallucination Rules:**
  - Only instantiate entities and typed edges (`outperforms`, `compares`, `evaluated_on`, `improves`, `uses`, `supports`, `contradicts`, `derived_from`, or `domain:<snake_case>`) supported by explicit source evidence.
  - For JATS/JSON paragraph-indexed inputs (`location_type: "paragraph_id"`), **always** record `source_id` + `paragraph_id` + short verbatim snippet and **never** fabricate PDF page numbers (`page: 1`).
  - Do not force-merge distinct experimental samples/conditions or homonyms sharing an acronym across papers; record cross-paper conflicts explicitly.

## 5-Step Workflow

### Step 1: Extract Grounded Entities, Aliases & Directional Edges
```bash
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode build \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
`kg_engine.py`:
- Discovers PDFs or `corpus-manifest.json` / JATS materials without double-counting combined `material.json` or duplicate format files for the same `source_id`/`doi`.
- Strips `References`, `Acknowledgments`, Page 1 affiliations/emails, and table matrices; aligns English/Chinese `Full Term (ACR)` definitions (validating initials and protecting homonyms); parses passive voice (`is outperformed by`) and comparative/benchmark lead-ins (`Compared to A, B...`, `On Benchmark, Method...`) with accurate edge directionality; and executes **4 grounded queries** (`Q1` hub neighborhood, `Q2` comparative/conflicting subgraph, `Q3` secondary prior-work & uncertain relations, `Q4` cross-paper bridge / 2-hop trace).

### Step 2: Refine Entity Types, Attribution & Uncertain Relations
Inspect `/app/output/knowledge_graph.json`:
- Verify `attribution` separates `author_claim` from `reported_prior_work`.
- Place weak co-occurrences or unresolved claims in `uncertain_relations` instead of forcing a typed edge, and preserve cross-paper contradictions (`supports`/`outperforms` vs `contradicts` or reciprocal `outperforms`).

### Step 3: Incremental Multi-Paper Merge (When Appending New Papers)
```bash
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode merge \
  --existing-kg /app/output/knowledge_graph.json \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Preserves existing `N_NNN` node IDs, merges by normalized label or unambiguous alias (blocking homonym collisions), appends distinct per-paper provenance, and logs `merge_log` (`added_nodes`, `merged_nodes`, `added_edges`, `merged_details`, `conflicts`, `homonym_conflicts`).

### Step 4: Synchronize Edited KG & Run Strict Verifier (`verify_kg.py`)
After any manual/LLM edits to `knowledge_graph.json`, re-run queries and synchronize `result.json`, then verify strictly:
```bash
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode sync \
  --existing-kg /app/output/knowledge_graph.json \
  --output-dir /app/output

python3 /skills/weekly-skill/scripts/verify_kg.py \
  --case-json /input/case.json \
  --pages-json /app/work/source_pages.json \
  --kg /app/output/knowledge_graph.json \
  --result /app/output/result.json \
  --strict
```
Confirms 0 dangling edges/queries, dual-end (head/middle/tail) verbatim grounding for **both** `nodes` and `edges`, JATS `paragraph_id` fidelity (no fake PDF pages), `knowledge_graph.json` ↔ `result.json` sync, and `>= 3` grounded query outputs.

### Step 5: `output_contract` Completion & Audit Metadata
Inspect `task.md` and every key in `/input/case.json`'s `output_contract`; populate all declared fields using grounded node/edge IDs and exact citations (`page` or `source_id` + `paragraph_id`), re-run `--mode sync` and `verify_kg.py --strict`, and confirm honest `status`, `sources`, `uncertainty`, and `change_records`.

## Exception Handling & Limitations

- **Missing sources:** Writes `result.json` with `status: "failed"` and `missing_source` in `uncertainty` (`rc=1`).
- **Encrypted, scanned, or garbled PDFs:** Encrypted PDFs log `encrypted_pdf`; low-text pages invoke `tesseract` OCR fallback (`ocr_derived`) or log `low_text_or_scanned_page`; corrupted PDF streams log `garbled_or_mojibake_text` and are excluded from entity extraction (`status: "partial"`).
- **Empty query matches:** Queries with zero matching edges report explicit honest statuses (`"no_matching_relations_reported"`, `"no_secondary_relations_detected"`).
- **Limits:** Deterministic regex extraction handles explicit acronym definitions, passive/active core verbs, and comparative frames; implicit cross-paragraph coreferences should be refined in Step 2 and synchronized via `--mode sync`.

## References & Examples
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
