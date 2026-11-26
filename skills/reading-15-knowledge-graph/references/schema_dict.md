# Schema Dictionary — Reading 15 Knowledge Graph

- `nodes`: `{id, label, entity_type, aliases, provenance: [{paper_id, page, evidence_snippet}]}`.
- `edges`: `{id, source, target, relation, conditions, attribution, evidence_strength, provenance}` where `relation` is one of `outperforms`, `compares`, `evaluated_on`, `improves`, `uses`, `supports`, `contradicts`, `derived_from`.
- `alias_map`: `{canonical, aliases, merge_basis, page}` explaining why terms were merged.
- `uncertain_relations`: `{source, target, paper_id, page, reason, evidence_snippet}` for co-occurrences lacking explicit relation verbs (never forced into false edges).
- `homonym_conflicts`: Records same-acronym, different-expansion collisions (within a paper or across merged papers) where auto-merge was skipped.
- `merge_log`: `{added_nodes, merged_nodes, added_edges, conflicts, homonym_conflicts}` emitted by `--mode merge`.
- `queries`: List of >= 3 executed graph queries with `query_id`, `query`, `status`, `matched_node_ids`, `matched_edges`.
