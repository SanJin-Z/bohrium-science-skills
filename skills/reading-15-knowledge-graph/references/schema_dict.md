# Schema Dictionary — Reading 15 Knowledge Graph

- `nodes`: `{id, label, entity_type, aliases, provenance: [{paper_id, page, evidence_snippet}]}`.
- `edges`: `{id, source, target, relation, conditions, attribution, evidence_strength, provenance}`.
- `alias_map`: `{canonical, aliases, merge_basis, page}` explaining why terms were merged.
- `uncertain_relations`: Co-occurrences lacking explicit relation verbs (never forced into false edges).
- `queries`: List of >= 3 executed graph queries with `query_id`, `query`, `status`, `matched_node_ids`, `matched_edges`.
