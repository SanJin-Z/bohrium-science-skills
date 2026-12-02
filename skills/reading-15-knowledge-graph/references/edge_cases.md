# Edge Cases — Reading 15 Knowledge Graph

1. **Dual-Paper JATS Manifest Deduplication & Metadata Isolation**
   - `corpus-manifest.json` serves as the authoritative paper list. When it loads papers, redundant `case.json` paths or combined `material.json` are skipped so two papers are never triple-counted.
   - Root `case.json` DOI, title, and authors belong strictly to Paper 1 (selected safely even if manifest entries are reordered) and are never copied onto Paper 2+.
   - Always record `source_id` + JATS `paragraph_id` + verbatim snippet; **never** fabricate `page: 1` for JATS/JSON sources.

2. **Scoped XML Inline Formula / Sub-Superscript Restoration**
   - JSON materials often linearize inline math and super/subscripts (`10^{3}` -> `103`, `Bi_{2}Te_{3}` -> `Bi2Te3`, `T_{c}` -> `Tc`).
   - `kg_tool.py ingest` scopes `secondary-publisher.xml` strictly by manifest `xml_path`, non-conflicting DOI, non-primary target, and normalized text similarity (`>= 0.72`) before injecting `[XML_FORMULA_NOTE: ...]`, preventing shared `paragraph_id`s from leaking onto Paper 1.
   - `verify_kg.py` validates mathematical equivalence (`10^{3}` = `1000`, `1e-4` = `0.0001`, `0.64` = `64%`, `10,000` = `10000`) against both source text and XML notes.

3. **Shared Terminology Without Over-Merging (Non-Merge Guardrail)**
   - Identical generic terms (`Bi2Te3`, `catalyst`, `BERT`, `CNN`, `accuracy`, `SC`) appearing in two papers do **not** imply the same physical sample, model checkpoint, dataset split, or experimental conditions.
   - Cross-paper auto-merging is disabled; keep distinct experimental instances separate, record them in `non_merge_records` or `homonym_conflicts` (draft local IDs or audit dicts are remapped cleanly to `N_NNN` during `merge`), and verify cleanly under `--strict`.

4. **Incremental Updates on `existing_kg.json`**
   - Historical nodes (`N_NNN`), edges (`E_NNN`), and sources from `existing_kg.json` are preserved with their exact IDs and provenance untouched (never overwritten by new papers sharing `"U001"`). `verify_kg.py` recognizes `existing_kg_source_ids` cleanly without false unindexed-anchor errors.

5. **Passive Voice, Secondary Citations & Table Anchors**
   - Reverse agent/patient on passive predicates (`"Baseline GCN is outperformed by GraphSAGE"` -> `GraphSAGE --(outperforms)--> Baseline GCN`).
   - Tag cited literature findings as `attribution: "reported_prior_work"` and `evidence_level: "E3_secondary_reported"`.
   - When citing quantitative table cells, attach `table_anchor: {table_id, row, column, value, unit_id}` so `verify_kg.py` audits cell grounding directly against table units.

6. **Honest Boundaries, Direct `result.json` Edits & Dual Status**
   - Keep `parse_status` (`ok`/`partial`/`failed`) separate from `case_status` (`complete`/`incomplete`/`blocked`/`failed`). Never claim `status: "completed"` before `--strict --write-verification` passes.
   - If `result.json` is edited directly or uses `output_contract` aliases (`entities`, `relations`, `query_results`, nested `knowledge_graph`), use `kg_tool.py export --sync-from-result` followed by `verify_kg.py --strict --write-verification` to keep all artifacts synced.
