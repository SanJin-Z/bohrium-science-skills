# Schema Dictionary — Writing 04 Reference & Citation Management

- `synced_manuscript`: Manuscript text with updated/renumbered in-text citations.
- `synced_bibliography`: Deduplicated structured entries (`key`, `entry_type`, `author`, `title`, `year`, `venue`, `doi`).
- `formatted_bibliography`: Rendered entries in requested style (e.g. GB/T 7714-2015).
- `deduplication_merges`: Explicit merge log `{dropped_key, kept_key, basis}`.
- `orphan_citations` / `uncited_references`: Audit lists for broken or unused references.
