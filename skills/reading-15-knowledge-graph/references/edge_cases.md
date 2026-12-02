# Edge Cases — Reading 15 Knowledge Graph

1. **Dual-Paper JATS Manifest Deduplication & Metadata Isolation**
   - `corpus-manifest.json` serves as the authoritative paper list. Individual `primary-material.json` and `secondary-material.json` are ingested once while combined `material.json` or duplicate same-paper `.md` files are deduplicated—never counted as separate papers.
   - Root DOI, title, and authors belong strictly to Paper 1 and are never copied onto Paper 2.
   - Always record `source_id` + JATS `paragraph_id` + verbatim snippet; **never** fabricate `page: 1` for JATS/JSON sources.

2. **XML Inline Formula / Sub-Superscript Restoration**
   - JSON materials often linearize inline math and super/subscripts (`10^{3}` -> `103`, `Bi_{2}Te_{3}` -> `Bi2Te3`, `T_{c}` -> `Tc`).
   - `kg_tool.py ingest` automatically diffs any accompanying `secondary-publisher.xml` against JSON paragraphs and injects `[XML_FORMULA_NOTE: ...]` directly under affected units in `reading_pack.md`—no need to load large raw XML files manually.

3. **Shared Terminology Without Over-Merging (Non-Merge Guardrail)**
   - Identical generic terms (`Bi2Te3`, `catalyst`, `CNN`, `accuracy`, `SC`) appearing in two papers do **not** imply the same physical sample, model checkpoint, dataset split, or experimental conditions.
   - Keep distinct experimental instances as separate nodes (e.g., `Bi2Te3 film [S1: 300K]` vs. `Bi2Te3 film [S2: annealed 500K]`), record them in `non_merge_records`, and let `verify_kg.py` validate them cleanly without false duplicate errors.

4. **Passive Voice, Comparative Lead-Ins & Secondary Citations**
   - Reverse agent/patient on passive predicates (`"Baseline GCN is outperformed by GraphSAGE"` -> `GraphSAGE --(outperforms)--> Baseline GCN`).
   - Tag cited literature findings as `attribution: "reported_prior_work"` and never merge prior author comparisons into the current paper's experimental conclusions.

5. **Honest Boundaries & Missing Modalities**
   - Never hallucinate image pixel measurements, figure-only axis values absent from text/captions, or supplementary tables not present in `/input/`.
   - Preserve within-source contradictions and cross-paper conflicts (`supports` vs. `contradicts`, reciprocal `outperforms` under different benchmarks) explicitly in `merge_log.conflicts` and `conflicts` query results.

6. **Empty Query Results & Honest Partial Checkpoints**
   - If a parameterized query yields zero matching edges, `kg_tool.py query` reports `status: "no_matching_relations_reported"` rather than inventing subgraph hits.
   - Always emit an early `--status partial` checkpoint after Paper 1 so partial progress is safely preserved well within the 900s / 64-request budget.
