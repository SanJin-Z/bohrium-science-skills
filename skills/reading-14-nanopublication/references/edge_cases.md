# Edge Cases — Reading 14 Nanopublication

1. **Secondary Attribution vs. Direct Baseline Comparison**
   - *Secondary literature report:* `"Smith et al. (2019) showed that Analog C does not inhibit Enzyme B."` -> `subject: "Analog C"`, `polarity: "negative"`, `owner: "Smith et al. (2019)"`, `reported_by: "paper_authors"`, `transmission: "secondary"`, `evidence_level: "E3_secondary_reported"`.
   - *Direct baseline comparison:* `"KnitNet outperforms target-specific RL (Hu et al., 2026) by 7.8%."` -> Authors' own empirical finding, so keep `owner: "paper_authors"`, `transmission: "direct"`, `evidence_level: "E1_direct_explicit"`.

2. **Numeric Zero-Hallucination & Table-Derived Claims**
   - Every salient quantitative value (`94.2%`, `300 K`, `p = 0.004`, `2.4x`) inside `assertion` MUST match a value present in the cited `evidence_quote`/`unit_id`.
   - When computing a delta or ratio across two table cells or rows (e.g., `+7.8%` improvement computed from `81.2%` vs. `73.4%` in Table 2), cite all relevant units (`unit_ids: ["U041", "U042"]`), set `evidence_level: "E2_table_or_derived"`, and explicitly state the table cells and arithmetic in `confidence_basis`.

3. **Predicate-Scoped Polarity vs. Object Modifiers**
   - Use `polarity: "negative"` only when the **main predicate** fails or is negated (`does not inhibit`, `fails to converge`, `并未提高`).
   - Phrases inside the object/scope (`"outperforms dot-product attention without scaling"`, `"not limited by critical slowing down"`) or non-negating Chinese compounds (`不断`, `不同`, `无线`, `无损`) keep `polarity: "positive"` unless the main verb itself is negated.
   - Heuristic polarity hints from `verify_nanopub.py` are surfaced as `warnings` (never `--strict` failures) for Step 5 human/agent review.

4. **JATS / JSON Paragraph Corpora vs. PDF Pages**
   - When `location_type == "paragraph_id"`, cite `source_id` + `paragraph_id` only; **never** fabricate `page: 1`.
   - When multiple independent papers are provided, keep `pubinfo` strictly isolated per `source_id`.

5. **Cross-Page Sentences & Table Blocks**
   - `ingest` preserves multi-column row structures for tables (`is_table: true`) and adds a 300-character continuation buffer (`cross_page_bridge`) across adjacent PDF pages. Pass `unit_ids: ["U012", "U013"]` in `draft_nanopubs.json` if an assertion spans two consecutive units across a page break.

6. **Scanned, Encrypted, Garbled, and Budget-Capped PDFs**
   - `ingest` runs philref-style A/B/C/X triage: tests `pdftotext` on B-grade degraded pages and runs bounded `tesseract` OCR on C-grade scanned pages (200 DPI, max 6 pages, 15s/page, 60s total budget).
   - Encrypted, corrupted, or budget-capped pages are logged in `uncertainty` (`encrypted_pdf`, `garbled_or_mojibake_text`, `unreadable_needs_ocr_budget_capped`), exported with `status: "partial"`, and never back-filled with guessed claims.

7. **Mode B Tasks (Assertion Auditing & Evidence-Bound QA)**
   - When `case.json` supplies `candidate_claims` or `questions` with custom `output_contract` fields, treat `candidate_claims` as hypotheses to verify against `reading_pack.md`, mark unsupported/contradicted ones honestly in `output_contract_answers` (`verified_claims`, `answers`, etc.), and cite compiled `NP_###` units.
   - If `output_contract` declares `assertions` or `claims` instead of `nanopubs`, `nanopub_tool.py export` auto-mirrors hydrated items and `verify_nanopub.py` accepts either key cleanly.

8. **Structured `table_anchor` & Format-Equivalent Numeric Grounding**
   - Quantitative claims taken from a table block should attach `table_anchor: {"table_id": "Table 2", "row": "...", "column": "...", "value": "..."}`; `verify_nanopub.py` validates that `value` matches the cited unit/quote (`table_anchor_consistency`).
   - Exact mathematical/format equivalents (`1e-4` vs. `0.0001`, `10,000` vs. `10000`, `0.64` vs. `64%`, `21 percentage points` vs. `21%`) are recognized by numeric grounding while ungrounded/altered numbers still fail `--strict`.

9. **Dual Status (`parse_status` vs. `case_status`) & Embedded `verification`**
   - Keep text readability (`parse_status`: `ok` / `partial` / `failed`) distinct from task completion (`case_status`: `complete` / `incomplete` / `blocked` / `failed`). Always pass `--write-verification` on the final `verify_nanopub.py` run so `result.json` embeds the self-verifying `verification` report.
