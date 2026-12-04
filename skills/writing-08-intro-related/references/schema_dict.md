# Schema Dictionary — Writing 08 Introduction & Related Work

- `case_id`: Case identifier copied verbatim from `/input/case.json`.
- `status`: `"in_progress"` (immediately after `ingest`), `"completed"`, `"partial"` (unparsed PDFs or incomplete inputs), or `"failed"` (empty inputs).
- `introduction_text`: 4-move Introduction (concrete constraints, grouped limitations, literature-derived gap, verifiable contributions).
- `related_work_text`: Grouped comparative review organized by methodological dimensions, ending with comparative gap alignment.
- `synthesis_matrix`: Map `{method_family: [{ref_id, citation_label, title, problem_setting, method_family, data_and_eval, applicability, limitation, authors?, year?, venue?, doi?, conclusion?}]}`.
- `comparison_table_md`: Markdown comparative synthesis table across all methodological families.
- `research_gaps`: Explicit gaps `[{gap_id, gap_type?, derived_from_ref, derived_from_refs?, description, addressed_by_contrib?}]` linked to valid entries in `citation_map`.
- `contributions`: Verifiable claims `[{contrib_id, claim, evidence_anchor}]`; structured entries without an anchor default to `"pending"` and fail `--strict`.
- `gap_to_contribution_map`: Bidirectional trace `[{gap_id, derived_from_refs, addressed_by_contrib, status}]`.
- `citation_map`: Ground-truth lookup map `{ref_id: entry}` derived strictly from `/input/` sources.
- `citation_coverage`: `{cited_count, total_references, coverage_ratio, cited_refs, uncited_refs, uncovered_groups}`.
- `sources`, `uncertainty`, `change_records`: Required Harbor provenance and audit trail fields. (Additional keys such as `verification` or `document_structure` are emitted into `result.json` only when declared in `output_contract`.)
