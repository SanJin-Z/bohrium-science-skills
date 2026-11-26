# Edge Cases — Reading 15 Knowledge Graph

1. **Homonyms & Ambiguous Abbreviations:** Never merge distinct entities sharing an acronym without explicit parenthetical evidence on the source page.
2. **Attribution Separation:** Separate `author_claim` from `reported_prior_work` so cited baseline claims are not misattributed to the paper's authors.
3. **Incremental Updates:** `--mode merge` keeps existing `N_NNN` IDs intact and records `merge_log`.
