# Edge Cases — Reading 03 Literature Translation

1. **Missing / Scanned Text Layer:** Record sparse/image-only pages in `uncertainty`; run OCR if available, never guess unreadable words.
2. **Domain Term Ambiguity:** Keep the primary target term in `glossary_locked.json`, attach source English/Greek/Latin term in parentheses at first mention, and note alternatives in `uncertainty`.
3. **Inline Equations & Units:** Preserve exact LaTeX/Unicode symbols, SI units, percentages, and equation numbers `(1)` verbatim; never round numbers during translation.
4. **Citations & References:** Keep citation keys (`[1]`, `(Smith et al., 2020)`) verbatim; bibliographic entries at the end can be preserved in original language unless the task explicitly asks to translate titles.
5. **Negation & Hedging:** Preserve modal strength (`may`, `suggests`, `indicates`, `does not prove`) accurately.
