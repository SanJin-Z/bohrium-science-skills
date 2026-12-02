# Schema Dictionary — Writing 02 Academic Language Polishing

## 1. `/app/work/sentences.json`
Array of indexed sentence/block objects emitted by `prepare_polish.py`:
- `sent_id`: Stable identifier (`S001`, `S002`, ...).
- `paragraph`: 1-based structural block index used by `--mode sync` to reassemble paragraphs.
- `section`: Nearest preceding Markdown, LaTeX, ALL-CAPS, or Chinese section heading (`"Main"` if none).
- `is_heading`: Boolean (`true` for isolated section headings).
- `is_protected_block`: Boolean (`true` for Markdown tables, `$$...$$`, `\[...\]`, `\begin{equation|align|table}...`).
- `original`: Exact source sentence/block text.
- `invariants`: `{numbers, units, citations, refs, formulas, pvalues, has_negation, negation_count, has_weak_hedge, has_strong_claim, has_correlation, has_causation, has_weak_quantifier, has_universal_quantifier, has_strong_condition, has_any_condition}`.
- `diagnostics`: List of detected style flags (`chinglish_or_wordy`, `informal_or_promotional`, `connector_spam`, `punctuation_or_spacing`, `long_sentence`).

## 1b. `/app/work/polish_plan.json`
Dynamically injected execution plan emitted by `prepare_polish.py`:
- `case_id`, `target_register`, `register_specified`, `language_profile`, `word_limit`.
- `register_profile`: `{tone, rules[], check_contractions, check_promo_hype, check_exclamation}`.
- `terminology_sweep`: List of `{canonical, issue, locked, occurrences: [{variant, sent_ids}]}` mapping every term variant to exact sentence IDs.
- `priority_sentences`: Sentences flagged with non-empty `diagnostics`.

## 2. `/app/output/result.json`
Preserves `case_id` and all keys declared in `/input/case.json`'s `output_contract`, plus:
- `status`: `"completed"`, `"partial"`, or `"failed"`.
- `target_register`: `"journal_article" | "thesis" | "grant_proposal" | "rebuttal" | "abstract"`.
- `language_profile`: `"en" | "zh" | "mixed_zh_en" | "mixed_cjk_ja"`.
- `polished_text`: Paragraph-preserved reassembly of `edits[].revised` (updated via `--mode sync`).
- `edits`: List of `{sent_id, paragraph, section, original, revised, edit_type, reason, preserved_claim}`.
- `glossary`: List of locked/detected terminology entries `{canonical, acronym?, source_term?, target_term?, variants?, forbidden_variants?, issue, locked?}`.
- `sources`: List of `{path, sentences}`.
- `uncertainty`: Explicit warnings (`encoding_anomaly`, `unspecified_target_register`, `mixed_script_cjk_ja`, `glossary_internal_conflict`, `acronym_definition_conflict`, `acronym_used_before_defined`, `us_uk_spelling_mix`, `terminology_variant`, `missing_manuscript`).
- `change_records`: Chronological audit log (`prepare_polish`, agent edits, `sync_polished_text`).

## 3. `verify_polish.py` Output JSON & Dual-Channel Artifacts
- `ok`: Boolean (`true` when `errors` is empty).
- `edits_checked`: Integer count of verified edit items.
- `semantic_violations`: List of `{sent_id, issue, items}` (`original_text_tampered`, `dropped_or_altered_numbers`, `added_ungrounded_numbers`, `altered_units`, `dropped_citations`, `added_ungrounded_citations`, `dropped_figure_table_refs`, `altered_or_dropped_formula`, `p_value_altered`, `negation_polarity_shift`, `hedging_strength_escalated`, `correlation_to_causation_shift`, `quantifier_escalated`, `conditional_clause_dropped`).
- `terminology_violations`: List of locked/unresolved glossary mismatches with exact `sent_ids` (`variant_sent_ids`).
- `register_violations`: List of post-polish register mismatches (`informal_contraction`, `promotional_hype`, `exclamation_mark`, `abstract_word_limit_exceeded`).
- `undefined_acronyms`: Non-universal standalone uppercase acronyms lacking a `Full Name (ACR)` definition.
- `minimal_edit_summary`: `{modified_count, unchanged_count, avg_similarity, high_rewrite_sent_ids}` computed via `difflib.SequenceMatcher`.
- `diff_preview`: Up to 40 modified sentences with `{sent_id, edit_type, similarity, inline_diff}`.
- `errors` / `warnings`: Actionable diagnostics (`--strict` promotes `undefined_acronyms` to errors; `--report-out` and `--diff-md` persist JSON and Markdown audit tables).
