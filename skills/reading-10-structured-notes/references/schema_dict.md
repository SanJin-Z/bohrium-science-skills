# Schema Dictionary — Reading 10 Structured Notes

- `reading_coverage`: `{pages_covered, total_pages}`.
- `section_notes`: Ordered list aligned to original headings (`sec_id`, `heading`, `level`, `page_start`, `page_end`, `summary`, `transition_to_next`, `evidence_anchor`, `evidence_quote`).
- `paper_card`: 6-slot cross-paper comparison card (`research_question`, `data_and_materials`, `method_and_conditions`, `main_findings`, `limitations`, `reusability_notes`); missing facts must be `"not_reported"`.
- `knowledge_points`: Deduplicated atomic entries (`kp_id`, `concept_or_claim`, `conditions`, `section`, `page`, `evidence_quote`, `evidence_grade`, `verification_mode`).
