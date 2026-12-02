# Edge Cases — Writing 04 Reference & Citation Management

1. **Same-Author Different Works, Key Collisions & Disambiguation:** Never merge entries solely by author + year; assign `2020a`/`2020b` suffixes for disambiguating distinct works by the same first author in the same year while flagging bare `(Smith, 2020)` ambiguity. Distinct papers sharing a BibTeX key are disambiguated (`<key>_dup2`) and logged in `uncertainty`.
2. **JabRef-Style Preprint Upgrade, Conflicts & Review Queue:** Prefer formal publications over preprints (via DOI/ISBN/PMID/arXiv ID, exact title, or `>= 0.85` fuzzy title + same author + compatible type), backfill missing fields, log conflicting non-empty fields in `field_conflicts`, and route `0.65..0.85` or bilingual same-year-and-pages pairs to `suspected_duplicates`.
3. **Superscripts, En-Dash Ranges & Appendix Isolation:**
   - Renumbering preserves wrapper markup across `[1–3]`, `^{1,2}`, `<sup>1,2</sup>`, and `\textsuperscript{[1,2]}`.
   - `split_manuscript_and_refs` isolates `## References` / `参考文献` up to any subsequent `## Appendix` / `附录` section, keeping appendix citations synced and excluded from reference-list false positives.
4. **BibTeX `@string` Macros, CSL-JSON & Corrupted Inputs:**
   - Expands `@string` macros and `#` concatenations; reports `malformed_bibtex_unbalanced_braces`, `malformed_csl_json`, `unsupported_bib_format`, corrupted `.docx`, and `encoding_anomaly` honestly in `uncertainty`.
5. **Claim-Level Alignment & Topical Overlap:**
   - Flags both EN (`Smith et al. (2020) \cite{jones2021}`) and ZH (`张三等（2023）[1]`) prose-vs-citation contradictions (`citation_metadata_mismatch`), surfaces 0-overlap substantive sentences as `potential_topic_mismatch`, and excludes captions/headings from `suggested_insertions`.
