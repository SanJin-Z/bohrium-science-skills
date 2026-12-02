# Schema Dictionary — Reading 15 Knowledge Graph

## 1. Graph Core Entities & Relations

- **`nodes[]`**:
  - `id`: Stable `N_NNN` identifier (preserved across `--mode merge`).
  - `label`: Canonical entity label (never an author/affiliation header, journal name, or generic stopword).
  - `entity_type`: One of `method_or_model`, `material`, `dataset_or_benchmark`, `metric`, `researcher`, `concept_or_term`.
  - `aliases`: List of aligned surface forms (e.g., `["Graph Neural Network", "GNN"]`).
  - `provenance[]`: List of source anchors:
    - PDF/text corpus: `{paper_id, page, section, evidence_snippet}`
    - JATS/manifest corpus: `{paper_id, source_id, paragraph_id, section, evidence_snippet}` (never fabricates `page`).
- **`edges[]`**:
  - `id`: `E_NNN` identifier.
  - `source`, `target`: Valid `N_NNN` node IDs.
  - `relation`: Controlled relation (`outperforms`, `compares`, `evaluated_on`, `improves`, `uses`, `supports`, `contradicts`, `derived_from`, or `domain:<snake_case>`).
  - `conditions`: Explicit experimental/dataset/parameter conditions or `"none_explicit"`.
  - `attribution`: `"author_claim"` (paper's own finding or baseline comparison) vs. `"reported_prior_work"` (secondary citation).
  - `evidence_strength`: `"E1_explicit"` (direct verb-supported edge) or `"E2_inferred"`.
  - `provenance`: Single-source anchor object matching the corpus `location_type`.
- **`alias_map[]`**: `{canonical, aliases, merge_basis, page | paragraph_id}` documenting why terms were aligned.
- **`uncertain_relations[]`**: `{source, target, paper_id, page | paragraph_id, reason, evidence_snippet}` for co-occurrences without explicit typed relation verbs.
- **`homonym_conflicts[]`**: Records same-acronym, different-expansion collisions (`acronym`, `expansions`, `detail`) where auto-merge was explicitly skipped.

## 2. Incremental Merge, Queries & Top-Level `result.json`

- **`merge_log`**: `{added_nodes, merged_nodes, added_edges, merged_details, conflicts, homonym_conflicts}` emitted during multi-paper `--mode build` or `--mode merge`.
- **`queries[]`**: 4 executed queries (`Q1` hub 1-hop neighborhood, `Q2` comparative/conflicting subgraph, `Q3` secondary prior-work & uncertain relations, `Q4` cross-paper shared entity bridge or 2-hop trace), each carrying `query_id`, `query`, `status`, `matched_node_ids`, `matched_edges`.
- **Top-level `result.json`**: Preserves `case_id` and all `output_contract` keys alongside `status` (`completed` / `partial` / `failed`), `sources`, `nodes`, `edges`, `alias_map`, `uncertain_relations`, `queries`, `knowledge_graph_path`, `uncertainty` (combining extraction warnings, `homonym_conflicts`, and `cross_paper_relation_conflict`), and `change_records`.
