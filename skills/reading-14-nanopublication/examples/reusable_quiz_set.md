# Reusable Nanopublication Audit & Decomposition Quiz Set

> **[ILLUSTRATIVE REUSABLE QUIZ SET — NOT FORMAL BENCHMARK ANSWERS]**
> Standalone 10-item diagnostic & decomposition exercise set across 5 disciplines for testing `nanopub_tool.py` (`audit`, `export`, `verify_nanopub.py --strict`) and training/evaluating extraction rules.

---

## Part A: 5-Dimension Quality Audit Cases (`nanopub_tool.py audit`)

1. **Dimension 1 — Overbroad / Compound Claim (`needs_revision`)**
   - *Source excerpt:* `"Compound A inhibits Enzyme B by 64% at 300 K, whereas Analog C shows no inhibition under identical conditions."`
   - *Flawed candidate:* `subject: "Compound A"`, `predicate: "inhibits"`, `object: "Enzyme B by 64%, whereas Analog C shows no inhibition"`
   - *Expected audit finding:* `overbroad_or_compound` (`whereas` contrast marker inside single assertion).
   - *Fix:* Split into `NP_001` (`Compound A` inhibits `Enzyme B by 64%`, `positive`) and `NP_002` (`Analog C` inhibits `Enzyme B`, `negative`).

2. **Dimension 2 — Insufficient Evidence / Hedging Inflation (`major`) & Numeric Mismatch (`critical`)**
   - *Source excerpt:* `"Preliminary DFT calculations suggest that Vacancy V_{Te} may slightly lower the formation barrier by ~0.12 eV."`
   - *Flawed candidate:* `canonical_relation: "causes"`, `object: "barrier drop of 0.85 eV"`, `evidence_level: "E1_direct_explicit"`, `confidence: 0.95`
   - *Expected audit findings:* `insufficient_or_ungrounded_evidence` (number `0.85` absent from source; hedging cues `Preliminary`/`suggest`/`may` inflated to `causes` + confidence `0.95`).
   - *Fix:* Restore `0.12 eV`, downgrade to `E4_speculative` (`confidence < 0.8`), preserve tentative modality.

3. **Dimension 3 — Relation / Polarity Direction Error (`major`)**
   - *Source excerpt:* `"Serum marker M correlates with hospitalization duration (r = 0.41) but does not improve early triage accuracy."`
   - *Flawed candidate:* `canonical_relation: "causes"`, `object: "hospitalization duration"`, `polarity: "positive"` (for triage improvement)
   - *Expected audit findings:* `relation_or_direction_error` (`causes` asserted from correlation-only cue `correlates with`; `does not improve` contradicted by `positive` polarity).
   - *Fix:* Use `correlates_with` for duration and `polarity: "negative"` for triage improvement.

4. **Dimension 4 — Subject / Secondary Attribution Confusion (`critical`/`major`)**
   - *Source excerpt:* `"Smith et al. (2019) reported that Protocol P reduces baseline drift by 18%."`
   - *Flawed candidate:* `subject: "We"`, `owner: "paper_authors"`, `transmission: "direct"`
   - *Expected audit findings:* `subject_or_attribution_confusion` (pronoun `We`; third-party report `Smith et al. (2019)` misattributed to `paper_authors` / `direct`).
   - *Fix:* `subject: "Protocol P"`, `owner: "Smith et al. (2019)"`, `reported_by: "paper_authors"`, `transmission: "secondary"`, `evidence_level: "E3_secondary_reported"`.

5. **Dimension 5 — Missing Provenance / Fabricated JATS Page (`critical`)**
   - *Source excerpt (JATS `paragraph_id: "sec3_p2"`):* `"KnitNet outperforms RL baselines by 7.8% on PDB-derived RNA structures."`
   - *Flawed candidate:* `location_type: "paragraph_id"`, `paragraph_id: "sec3_p2"`, `page: 1`, missing `section`
   - *Expected audit finding:* `missing_provenance_or_metadata` (`page: 1` fabricated on `paragraph_id` source; missing `section`).
   - *Fix:* Omit `page` cleanly and hydrate via `nanopub_tool.py export`.

---

## Part B: 5 Extraction, Minimal-Span & Dedup-Merge Cases

6. **Physics — Minimal Sufficient Evidence Span Extraction (Auto-Trim)**
   - *Setup:* 4-sentence paragraph (`>380 chars`) mentioning motivation, setup, `"critical metrological gain scales as N^{-2/3} at r = 1"`, and future work; draft omits `quote_hint`.
   - *Expected behavior:* `export` automatically extracts only the minimal 1–2 sentence span containing `N^{-2/3}` and `r = 1` instead of dumping all 4 sentences.

7. **Biology — Cross-Page Sentence Continuation (`unit_ids: ["U018", "U019"]`)**
   - *Setup:* Claim starts at bottom of p. 4 (`"The mutant strain exhibits..."`) and ends at top of p. 5 (`"...a 2.3-fold recovery in ATP yield."`).
   - *Expected behavior:* `export` hydrates `page: [4, 5]` and passes `verify_nanopub.py --strict` via cross-page buffer.

8. **Materials — Multi-Evidence Semantic Deduplication (`merge_log`)**
   - *Setup:* Abstract (`U001`) and Conclusion (`U042`) both state `"25 nm Te cap transmits 1.00 of bare GaAs THz amplitude"` (`E1_direct_explicit` vs `E2_table_or_derived`).
   - *Expected behavior:* `export` keeps 1 canonical unit, appends the second anchor to `provenance.additional_evidence`, and records the merge in `merge_log`.

9. **Computer Science — Distinct Numeric Thresholds Must NOT Merge**
   - *Setup:* `"LoRA (rank r=4) achieves 73.4% accuracy"` vs `"LoRA (rank r=8) achieves 74.1% accuracy"`.
   - *Expected behavior:* Same subject/relation, but different `conditions`/salient numbers -> kept as 2 separate Nanopublications (`merge_log` untouched).

10. **Chemistry — Derived Table Delta (`E2_table_or_derived`)**
    - *Setup:* Table row reports `Control = 73.4%`, `Treated = 81.2%`; claim states `+7.8 percentage points` with `table_anchor` and `confidence_basis` explaining `81.2% - 73.4%`.
    - *Expected behavior:* Passes `verify_nanopub.py --strict` with zero false-positive failure while still blocking unexplained fabricated numbers.
