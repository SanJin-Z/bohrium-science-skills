# Edge Cases — Reading 15 Knowledge Graph

1. **JATS / Manifest Dual-Paper Inputs vs. PDF Pages**
   - When `corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, or JATS `*.xml` are provided without PDFs, record `source_id` and `paragraph_id` in every node/edge provenance and never fabricate `page: 1`. Avoid double-ingesting combined `material.json` or duplicate format files for the same `source_id`/DOI.

2. **Homonym & Ambiguous Acronym Protection**
   - Validate initials alignment for `Full Name (ACR)` (supporting both Title-Case and lowercase expansions like `neural machine translation (NMT)`). Never merge distinct expansions sharing an acronym (e.g., `BERT` = language model vs. `Bit Error Rate Tester`), and record `homonym_acronym_conflict` in `uncertainty`.

3. **Passive Voice & Prepositional Lead-In Directionality**
   - Reverse agent/patient for passive predicates (`"Baseline GCN is outperformed by GraphSAGE"` -> `GraphSAGE --(outperforms)--> Baseline GCN`).
   - Disambiguate lead-ins (`"Compared to GPT-3, LoRA..."` -> `LoRA --(compares)--> GPT-3`; `"On OpenKnot57, KnitNet achieves..."` -> `KnitNet --(evaluated_on)--> OpenKnot57`).

4. **Attribution Separation & Citation Non-Edge Protection**
   - Separate `author_claim` from `reported_prior_work`. Never connect two cited researchers (`Houlsby et al. --(improves)--> Liu et al.`) or treat a researcher citation as a dataset (`evaluated_on -> Radford et al.`).

5. **Non-Content Section & Garbled PDF Exclusion**
   - Exclude `References`, `Acknowledgments`, Page 1 author/email/affiliation headers, and numeric table rows from node/edge extraction. Mark encrypted or mojibake PDFs in `uncertainty` (`status: "partial"`) without emitting corrupted operator tokens (`Tj Tw Tc Tf`).

6. **Incremental Merge & Cross-Paper Contradictions**
   - `--mode merge` preserves existing `N_NNN` IDs, merges nodes via label or unambiguous alias, keeps distinct paper provenances separate, and logs conflicting relations (`supports`/`outperforms` vs. `contradicts` or reciprocal `outperforms`) in `merge_log.conflicts` and `uncertainty`.

7. **Honest Empty Query Status & Sync After Manual Edits**
   - Return `"no_matching_relations_reported"` when no comparative/conflicting edges exist rather than fabricating matches. Always run `kg_engine.py --mode sync` after manual edits to `knowledge_graph.json` before `verify_kg.py --strict`.
