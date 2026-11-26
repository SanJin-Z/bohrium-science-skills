# Schema Dictionary — Reading 03 Literature Translation

- `case_id`: Exact `case_id` copied from `/input/case.json`.
- `status`: `"completed"` | `"partial"` | `"scaffold_ready"` | `"failed"`.
- `glossary`: List of `{term, acronym, target_term, first_page, count, locked}`. Once locked, `target_term` must be enforced consistently across title, abstract, body, captions, and conclusions.
- `bilingual_pairs`: Ordered 1:1 list of `{seg_id, page, section, source_text, target_text, translation_basis}`.
- `sources`: Input document path(s), extraction backend, page count.
- `uncertainty`: Unreadable pages, ambiguous terms with alternate translations, or figure-embedded formulas.
- `change_records`: Chronological log of segmentation, glossary locking, translation, and verification passes.
