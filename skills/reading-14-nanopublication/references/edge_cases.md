# Edge Cases — Reading 14 Nanopublication

1. **Secondary Attribution:** Claims introduced with `"Smith et al. (2020) showed..."` must set `owner: "Smith et al. (2020)"`, `reported_by: "paper_authors"`, and `transmission: "secondary"`.
2. **Compound Clauses:** Split multi-result sentences into distinct atomic Nanopublications sharing the same `evidence_quote` and `page`.
3. **Missing Pubinfo:** Never invent missing DOIs, years, or author names; write `"unknown"` and note in `uncertainty`.
