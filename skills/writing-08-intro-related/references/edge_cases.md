# Edge Cases — Writing 08 Introduction & Related Work

1. **Zero Hallucinated Citations:** Never invent `[Author, Year]`, `(Author, Year)`, or `[N]` outside `citation_map`. Multi-citations (`[1, 2]`) are split and checked token-by-token.
2. **Avoid Chronological Listing:** Always group related work by shared dimensions (`problem_setting`, `method_family`, `data_and_eval`, `limitation`).
3. **Overclaiming & Unaligned Contributions (`--strict`):** Unsupported superlatives (`first ever`, `outperforms all prior`, `solves completely`, `universally best`, `首次彻底解决`, etc.) and contributions with `pending` / empty `evidence_anchor` trigger warnings by default and fail under `--strict`.
4. **Research Gap Grounding:** Every entry in `research_gaps` must reference a valid `ref_id` via `derived_from_ref`; ungrounded gaps fail verification.
5. **Empty or Incomplete Inputs:** When both references and `our_work` are missing, `plan_intro_related.py` outputs `status: "failed"` and exits `1` without fabricating literature; missing limitations or duplicate reference IDs are surfaced in `uncertainty`.
