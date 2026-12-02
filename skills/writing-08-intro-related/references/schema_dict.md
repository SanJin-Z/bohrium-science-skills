# Schema Dictionary — Writing 08 Introduction & Related Work

- `introduction_text`: 4-move Introduction (background, constraints, literature-derived gap, contributions).
- `related_work_text`: Grouped comparative review organized by methodological dimensions, ending with comparative gap alignment.
- `synthesis_matrix`: Map of `{method_family: [{ref_id, citation_label, title, problem_setting, method_family, data_and_eval, limitation, authors?, year?, venue?, conclusion?}]}` (optional bibliographic fields included only when supplied).
- `research_gaps`: Explicit gaps `[{gap_id, derived_from_ref, description}]` linked to valid entries in `citation_map`.
- `contributions`: Verifiable claims `[{contrib_id, claim, evidence_anchor}]`; structured entries without an anchor default to `"pending"` and fail `--strict` until anchored.
- `citation_map`: Lookup map `{ref_id: entry}` used to verify zero hallucinated citations and `derived_from_ref` grounding.
- `status`: `"completed"`, `"partial"` (missing limitations, references, or concrete contribution anchors), or `"failed"` (empty input).
