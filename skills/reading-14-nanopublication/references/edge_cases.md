# Edge Cases — Reading 14 Nanopublication

1. **Secondary Attribution vs. Direct Baseline Comparison**
   - *Secondary literature report:* `"Smith et al. (2019) showed that Analog C does not inhibit Enzyme B."` -> Strip reporting frame so `subject: "Analog C"`, `polarity: "negative"`, `owner: "Smith et al. (2019)"`, `reported_by: "paper_authors"`, `transmission: "secondary"`.
   - *Direct comparative claim citing a baseline:* `"KnitNet outperforms target-specific RL (Hu et al., 2026) by 7.8%."` -> This is the authors' own benchmark finding, so keep `owner: "paper_authors"`, `transmission: "direct"`.

2. **Compound & Contrast Clause Splitting**
   - Split multi-result or contrast clauses (`;`, `, whereas`, `, while`, `, however`, Chinese `，而`/`，然而`/`，但是`) into separate atomic Nanopublications sharing the same `evidence_quote` and `page`, each with its own `polarity` and `owner`.

3. **Predicate-Scoped Polarity vs. Non-Negating Modifiers**
   - Flip `polarity` to `"negative"` only when the main predicate is negated (`does not inhibit`, `fails to converge`, `并未提高`, `未能改善`).
   - Do **not** flip `polarity` on object modifiers (`"outperforms dot-product attention without scaling"`, `"not limited by usual critical slowing down"`) or Chinese non-negating compounds (`不断`, `不同`, `不可避免`, `无线`, `无损`).

4. **Abbreviation-Safe & Bilingual Sentence Segmentation**
   - Protect abbreviations (`et al.`, `Fig.`, `Eq.`, `Ref.`, `i.e.`, `e.g.`, `vs.`) and decimal numbers (`7.8`, `1.00`) during sentence splitting; split Chinese sentences at `。！？` even when no trailing whitespace is present.

5. **Cross-Table / Cross-Figure Evidence Anchoring**
   - Preserve explicit anchors (`Table 2`, `Fig. 3a`, `Eq. (4)`) in `provenance.figure_table_refs` and set `evidence_type: "table_or_figure_anchored"`. If a claim relies purely on table cells without narrative prose, manually transcribe the table row into an atomic assertion in Step 2 and run `--sync-from-result`.

6. **Pubinfo Disambiguation & arXiv Vertical Stamps**
   - Never pull citation years from the Abstract (e.g., `WMT 2014`) as the paper's publication year. Prioritize explicit venue/date lines (`NIPS 2017`, `2015 年12 月`) and vertical arXiv side-stamps (`arXiv:1706.03762v7 [cs.CL] 2 Aug 2023`), capturing `version` (`v7`). Never invent missing fields: use `"unknown"`.

7. **Encrypted, Scanned, or Garbled PDFs & References Exclusion**
   - Exclude `References` / `Bibliography` / `Acknowledgments` sections from claim extraction. For encrypted, low-text scanned, or mojibake PDFs, record the exact issue in `uncertainty`, keep `status: "partial"`, and never fabricate claims from corrupted text.

8. **Closed-Loop Sync After Manual / LLM Refinement**
   - Whenever `result.json` is edited in Steps 2–3, always run `build_nanopub.py --sync-from-result /app/output/result.json --output-dir /app/output` before `verify_nanopub.py --strict` so `nanopubs.jsonld` and `nanopubs.trig` remain synchronized.
