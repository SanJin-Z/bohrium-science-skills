# Schema Dictionary — Writing 04 Reference & Citation Management

- `synced_manuscript`: Body + trailing Appendix text with deduplicated/renumbered citations (brackets, superscripts, LaTeX, author-year) plus synchronized embedded `## References` / `参考文献` block when present.
- `synced_bibliography`: Deduplicated structured entries (`key`, `entry_type`, `author`, `corporate_authors`, `title`, `year`, `year_disambig?`, `venue`, `doi`, `url`, `isbn?`, `pmid?`, `eprint?`, `address?`, `urldate?`, `raw_fields` with `abstract` bounded to 300 chars).
- `formatted_bibliography`: Rendered entries in the requested style (`gbt7714`, `apa`, `ieee`, `bibtex`, `ris`, `csljson`, or `preserve`), aligned 1-to-1 with `synced_bibliography`.
- `bib_snapshot_sha256`: 64-character lowercase hex SHA-256 digest of the raw input bibliography text for reproducibility.
- `deduplication_merges`: Explainable merge log `{dropped_key, kept_key, basis, matched_fields, similarity?, field_conflicts?}`.
- `suggested_insertions`: Empirical or prior-work sentences (excluding headings/captions) lacking citations `{sentence, reason, suggested_position, candidate_keys, matched_tokens}`.
- `orphan_citations` / `uncited_references`: Audit lists for broken (numeric, superscript, LaTeX, or author-year) or unused references.
- `edit_log`: Traceability map `{renumbered, merges, disambiguated}` recording numeric renumbering, merge remaps, and `2020a`/`2020b` disambiguation.
- `/app/work/citation_audit.json`: Extended diagnostics including `suspected_duplicates`, `key_collisions`, `disambiguation_map`, `metadata_issues`, `alignment_mismatches`, and `claim_citation_audit` (`suspected_duplicates` is also mirrored onto `result.json` only if explicitly declared in `output_contract`).
- `verify_citations.py` output: `{ok, bibliography_count, cited_keys_count, orphans, uncited, bib_snapshot_sha256_valid, suggested_insertions_count, duplicate_keys, metadata_issues, metadata_mismatches, topic_mismatch_warnings, embedded_refs_synced, errors, warnings}`.
