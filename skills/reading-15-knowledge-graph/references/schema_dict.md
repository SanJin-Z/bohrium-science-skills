# Schema Dictionary — Reading 15 Knowledge Graph

## 1. Per-Paper Compact Draft (`/app/work/kg_S1.json`, `kg_S2.json`)

Write compact per-paper drafts referencing `unit_id` from `/app/work/reading_pack.md`; `kg_tool.py merge` hydrates exact coordinates, verbatim `evidence_snippet`s, `table_anchor`s, and `N_NNN` IDs:

```json
{
  "source_id": "S1",
  "nodes": [
    {
      "id": "S1_N1",
      "label": "GraphSAGE",
      "entity_type": "method",
      "aliases": ["inductive GraphSAGE"],
      "unit_id": "U002",
      "quote_hint": "GraphSAGE outperforms GCN on PPI benchmarks"
    }
  ],
  "edges": [
    {
      "id": "S1_E1",
      "source": "S1_N1",
      "target": "S1_N2",
      "relation": "outperforms",
      "conditions": "on PPI benchmark",
      "attribution": "author_claim",
      "evidence_level": "E1_direct_explicit",
      "unit_id": "U002",
      "quote_hint": "GraphSAGE outperforms GCN on PPI benchmarks",
      "table_anchor": {"table_id": "Table 1", "row": "GraphSAGE", "column": "F1", "value": "0.612", "unit_id": "U002"}
    }
  ],
  "uncertain_relations": [],
  "homonym_conflicts": []
}
```

## 2. Canonical Merged KG (`knowledge_graph.json`)

- **`nodes[]`**:
  - `id`: Stable `N_NNN` identifier (preserved across incremental `merge`).
  - `label`: Canonical entity label (`researcher`, `material`, `method`, `task`, `dataset_or_benchmark`, `metric`, `experimental_condition`, `finding_or_claim`, or `domain:<snake_case>`). Rejects generic pronoun labels (`it`, `we`, `this study`). Never duplicate a `(label, entity_type)` pair without registering it in `non_merge_records` or `homonym_conflicts`.
  - `aliases`: Surface variants and acronyms.
  - `provenance[]`: List of source anchors with `unit_id`, `source_id`, `location_type` (`"paragraph_id"` | `"pdf_page"` | `"line_range"`), native coordinate (`paragraph_id` for JATS/JSON — **never** `page`! — or `page` for PDF), `section`, verbatim `evidence_snippet`, and optional `table_anchor`.
- **`edges[]`**:
  - `id`: `E_NNN`; `source`, `target`: valid `N_NNN` IDs.
  - `relation`: `outperforms`, `compares`, `evaluated_on`, `improves`, `increases`, `decreases`, `uses`, `supports`, `contradicts`, `derived_from`, `measures`, `achieves`, `correlates_with`, or `domain:<snake_case>`.
  - `conditions`: Explicit physical/dataset/parameter applicability (`"none_explicit"` if none stated).
  - `attribution`: `"author_claim"`, `"reported_prior_work"`, or `"uncertain"`.
  - `evidence_level`: `"E1_direct_explicit"`, `"E2_table_or_derived"`, `"E3_secondary_reported"`, or `"E4_speculative"`.
  - `provenance`: Single-source anchor object matching the paper's `location_type` (with optional `table_anchor`).
- **`merge_records[]`**: `{kept_id, canonical_label, merged_from[], rationale, evidence_units[]}` documenting justified cross-paper alignments.
- **`non_merge_records[]`**: `{labels_or_ids[], resolved_node_ids[], shared_term, reason, rationale}` explicitly explaining why distinct physical samples, model instances, experimental conditions, or homonyms sharing a term were **kept separate**.
- **`homonym_conflicts[]`**: Collisions where identical acronyms/short forms map to incompatible expansions or entity types.
- **`uncertain_relations[]`**: Weak/hedged co-occurrences without explicit typed relation verbs.
- **`queries[]`**: Executed parameterized graph queries (`query_id`, `question`, `op`, `params`, `status`, `answer_summary`, `matched_node_ids`, `matched_node_labels`, `matched_edges`, `total_matched_edges`, `truncated`, `paths`, `supporting_evidence`, `unanswered_or_uncertain`).

## 3. Exports & Verification Rigor (`result.json`)

- **`result.json`**:
  - Preserves `case_id` and every declared `output_contract` key (auto-mirroring `entities`, `relations`/`relationships`/`triples`, `query_results`, `conflicts`, `entity_alignment`/`alignments`, and nested `knowledge_graph`/`graph` ONLY when declared).
  - Dual status: `status` (`"in_progress"` -> `"partial"` -> `"completed"` | `"failed"`), `parse_status` (`"ok"` | `"partial"` | `"failed"`), and `case_status` (`"complete"` | `"incomplete"` | `"blocked"` | `"failed"`).
  - Rigor blocks: `missing_information`, `uncertainty`, `change_records`, and `verification` (written by `verify_kg.py --strict --write-verification` with 8 pass/fail `checks`); `document_structure` lives in `/app/work/corpus_index.json` and is mirrored to `result.json` only when requested by `output_contract`.
- **`knowledge_graph.graphml`**: Directed GraphML XML readable by NetworkX / Gephi / Cytoscape (sanitized of illegal XML control bytes).
- **`kg_summary.md`**: Markdown summary of status, sources, nodes, merge/non-merge guardrails, conflicts, executed queries, and `missing_information`.
