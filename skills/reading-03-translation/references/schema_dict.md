# Schema Dictionary — Reading 03 Literature Translation

- `case_id`: Exact `case_id` copied from `/input/case.json`.
- `status`: `"completed"` | `"partial"` | `"scaffold_ready"` | `"unverifiable"` | `"refused"` | `"failed"`.
- `glossary`: List of `{term, acronym, target_term, first_page, count, locked}`. Once locked, `target_term` must be enforced consistently across title, abstract, body, captions, and conclusions.
- `bilingual_pairs`: Ordered 1:1 list of `{seg_id, page, page_range, section, source_text, target_text, translation_basis}`. `page_range` is `[start_page, end_page]` (equal for single-page segments, spanning for cross-page joined segments).
- `sources`: Input document path(s), extraction backend, page count.
- `uncertainty`: Unreadable pages, ambiguous terms with alternate translations, truncated/malformed references, or figure-embedded formulas.
- `change_records`: Chronological log of segmentation, glossary locking, translation, and verification passes.
- `segments.json` (`invariants`): Intermediate per-segment object containing `numbers_units`, `chemical_formulas`, `citations`, `labels`, `negation_count`, and `negation_cues`.
