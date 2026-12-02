---
name: reading-14-nanopublication
description: Decompose scientific papers into atomic, verifiable Nanopublication units (`assertion`, minimal sufficient `provenance`, isolated `pubinfo`) exported as JSON, JSON-LD, and TriG using clean coordinate-indexed substrates (`unit_id` compilation) and strict numeric/verbatim grounding.
---

# Reading 14: Scientific Nanopublication Construction & Verification

Convert one or more scientific papers (PDF, JATS JSON/XML, `corpus-manifest.json`, Markdown, or plain text) into atomic, verifiable Nanopublications (`assertion` + `provenance` + `pubinfo`)—or verify/audit candidate assertions and answer evidence-bound questions—via **Clean Text Substrate + LLM Semantic Decomposition + Deterministic Coordinate Compilation (`unit_id` hydration) + Zero-Tolerance Grounding Audit**.

## When to Use

Use this skill whenever:
- Decomposing scientific papers into atomic, independently verifiable Nanopublication claims exported as JSON, W3C JSON-LD, and 4-named-graph TriG.
- Auditing, splitting, or grounding candidate scientific claims (`candidate_claims`), verifying attribution (`direct` vs. `secondary` literature reports), or answering case questions where every conclusion must trace back to verbatim evidence and exact coordinates (`page` or `source_id` + `paragraph_id`).

## When NOT to Use

Do **NOT** trigger this skill when:
- The task requests prose translation (`reading-03`), narrative section-by-section reading notes without RDF/Nanopub triples (`reading-10`), or multi-paper interactive entity-relation graph queries without Nanopub serialization (`reading-15`).
- No source text, PDF, or manifest corpus is supplied (`ingest` writes `status: "failed"` with `missing_source` instead of inventing claims).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and source paper(s) under `/input/`.
- **Outputs:** `/app/output/result.json` (preserving `case_id` and every declared `output_contract` key), `/app/output/nanopubs.jsonld`, `/app/output/nanopubs.trig`, and `/app/output/nanopubs_report.md`.
- **Anti-Early-Stop Rule:** `nanopub_tool.py ingest` builds `/app/work/corpus_index.json`, `/app/work/reading_pack.md`, and writes `result.json` with `status: "in_progress"`. Never stop after `ingest`.
- **`unit_id` Compilation Principle:** Write compact `/app/work/draft_nanopubs.json` referencing `unit_id`s (`U001`, `U002`, ...) instead of hand-copying repetitive `pubinfo`, `relation_uri`, `@context`, or full long quotes. `nanopub_tool.py export` deterministically hydrates verbatim quotes, real coordinates, `pubinfo`, and URIs—saving ~65% output tokens and preventing 16k truncation or punctuation drift.

## 5-Step Workflow (Target: 6–12 Model Requests)

### Step 1: Ingest & Inspect Task Brief (`Output Contract`, Text Quality, Mode A vs. B)
```bash
python3 /skills/weekly-skill/scripts/nanopub_tool.py ingest \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Read `task.md` and `/app/work/reading_pack.md` (if split into `/app/work/chunks/chunk_*.md`, read those chunks plus the Table Blocks Index):
- Check **`## Output Contract & Task Brief`**:
  - **Mode A (Paper -> Nanopubs):** Extract 8–25 high-signal atomic Nanopublications covering main findings, baseline comparisons, table/figure quantitative results, boundary conditions, and key secondary attributions across sections (not just Abstract/Page 1).
  - **Mode B (Verify / Answer):** Directly address `questions`, `candidate_claims`, and every key in `output_contract`, backing each verdict/answer with grounded `NP_###` IDs and `(source_id, page/paragraph_id, unit_id)` citations.
- Respect `text_quality` triage (`A` clean / `B` degraded / `C` scanned+OCR / `X` blank). Never fabricate data from unreadable scans, corrupted streams, or absent supplementary files.

### Step 2: Semantic Decomposition into `/app/work/draft_nanopubs.json`
Write compact JSON in `/app/work/draft_nanopubs.json` with `nanopubs: [...]` plus any `output_contract` answer fields (`output_contract_answers: {...}` or top-level keys):
- **Atomicity:** One verifiable proposition per unit. Split contrast (`whereas`, `however`, `然而`), multi-result (`;`, `, and`), and secondary-report frames into separate units referencing the same `unit_id`.
- **Concrete Entities:** No generic pronouns (`We`, `Our`, `It`, `This paper`, `本文`, `我们`) in `subject` or `object`.
- **Controlled Relation Mapping:** Pick `canonical_relation` from the 29 orthogonal relations in `references/relation_vocabulary.json` (`increases`, `decreases`, `inhibits`, `activates`, `regulates`, `causes`, `prevents`, `enables`, `requires`, `depends_on`, `correlates_with`, `scales_with`, `outperforms`, `achieves`, `measures`, `predicts`, `demonstrates`, `supports`, `contradicts`, `agrees_with`, `differs_from`, `binds`, `catalyzes`, `treats`, `stabilizes`, `degrades`, `composed_of`, `exhibits`, `yields`), or `domain:<snake_case>` only for irreducible domain verbs (`export` attaches `relation_uri` automatically).
- **Two Strictly Orthogonal Provenance Axes:**
  1. **Attribution Axis:** `owner` (`"paper_authors"` vs. exact cited author/work e.g. `"Smith et al. (2019)"`), `reported_by` (`"paper_authors"`), `transmission` (`"direct"` | `"secondary"`). Never mislabel secondary prior work as `"direct"`/`"paper_authors"`, and keep author's own baseline comparisons (`"KnitNet outperforms Hu et al."`) as `"direct"`/`"paper_authors"`.
  2. **Evidence Strength Axis:** `evidence_level` (`"E1_direct_explicit"` | `"E2_table_or_derived"` | `"E3_secondary_reported"` | `"E4_speculative"`) + 1 concise sentence `confidence_basis` (agent rationale, kept distinct from verbatim `evidence_quote`). Hedged claims (`may`, `suggests`, `preliminary`) are `E4_speculative` (`confidence < 0.8`), never stated as settled fact.
- **Exact Coordinates & `quote_hint`:** Provide `unit_id` (or `unit_ids: ["U004", "U005"]` for cross-page spans) and optional short `quote_hint`. If searching a large document by keyword/number, use batch `nanopub_tool.py locate --queries-file ...`.

### Step 3: Early Honest Partial Checkpoint & Full Export
Save an honest checkpoint once your core units are drafted, and export complete results once all sections and `output_contract` fields are covered:
```bash
python3 /skills/weekly-skill/scripts/nanopub_tool.py export \
  --draft /app/work/draft_nanopubs.json \
  --index /app/work/corpus_index.json \
  --case-json /input/case.json \
  --output-dir /app/output \
  --status completed
```
(Use `--status partial` during intermediate checkpoints or when source pages are missing/encrypted/scanned.)

### Step 4: Zero-Tolerance Structural, Grounding & Numeric Audit (`verify_nanopub.py --strict`)
```bash
python3 /skills/weekly-skill/scripts/verify_nanopub.py \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --jsonld /app/output/nanopubs.jsonld \
  --trig /app/output/nanopubs.trig \
  --result /app/output/result.json \
  --strict
```
Resolve every `error` (numeric mismatches, ungrounded quotes, fabricated JATS `page`, attribution contradictions, weak subjects, missing `output_contract` keys, TriG desync) in `draft_nanopubs.json`, then re-run `export` and `verify_nanopub.py --strict` until `"ok": true`.

### Step 5: Mandatory 5-Point Semantic Self-Audit (Beyond Schema Pass)
Before finishing, inspect any `warnings` from `verify_nanopub.py` and verify all 5 semantic boundaries:
1. **Attribution separation:** Did any `"secondary"` literature claim accidentally receive `owner: "paper_authors"`?
2. **Hedge fidelity:** Were correlation (`correlates_with`) or speculative hypotheses (`E4_speculative`) inflated into `"causes"` or `"demonstrates"`?
3. **Conditions & scope:** Were temperature, pH, cohort size, dataset split, or statistical p-values stripped from `conditions`/`scope`?
4. **Polarity accuracy:** Does `polarity` reflect negation of the **main predicate** rather than an object modifier (e.g., `"without scaling"` stays `"positive"`)?
5. **Coverage & `output_contract`:** Are all `task.md` sub-questions, conflicts, unverified items (`uncertainty`), and `output_contract` fields answered with `NP_###` citations? Re-run `export` + `verify --strict` after any final edit.

## References & Examples
- [references/schema_dict.md](references/schema_dict.md)
- [references/relation_vocabulary.json](references/relation_vocabulary.json)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
