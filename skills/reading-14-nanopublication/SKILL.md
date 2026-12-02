---
name: reading-14-nanopublication
description: Decompose scientific papers into atomic, verifiable Nanopublication units (`assertion`, minimal sufficient `provenance`, isolated `pubinfo`) exported as JSON, JSON-LD, and TriG using clean coordinate-indexed substrates (`unit_id` compilation), case-contract mirroring, and self-verifying numeric/verbatim grounding.
---

# Reading 14: Scientific Nanopublication Construction & Verification

Convert scientific papers (PDF, JATS JSON/XML, `corpus-manifest.json`, Markdown, or plain text) into atomic, verifiable Nanopublications (`assertion` + `provenance` + `pubinfo`)—or verify/audit candidate assertions and answer evidence-bound questions—via **Contract-First Parsing + Clean Text Substrate + LLM Semantic Decomposition + Deterministic Coordinate Compilation (`unit_id` hydration) + Self-Verifying `result.json` Audit**.

## When to Use

Use this skill whenever:
- Decomposing scientific papers into atomic, independently verifiable Nanopublication claims exported as JSON, W3C JSON-LD, and 4-named-graph TriG.
- Auditing, splitting, or grounding candidate scientific claims (`candidate_claims`), verifying attribution (`direct` vs. `secondary` literature reports), or answering case questions where every conclusion must trace back to verbatim evidence and exact coordinates (`page` or `source_id` + `paragraph_id`).

## When NOT to Use

Do **NOT** trigger this skill when:
- The task requests prose translation (`reading-03`), narrative section-by-section reading notes without RDF/Nanopub triples (`reading-10`), or multi-paper interactive entity-relation graph queries without Nanopub serialization (`reading-15`).
- No source text, PDF, or manifest corpus is supplied (`ingest` writes `status: "failed"`, `parse_status: "failed"`, `case_status: "failed"`, and structured `missing_information`).

## Runtime Budget & Output Contract Discipline

- **Hard Execution Envelope:** Target **6–12 model requests** (never exceed **64 requests / 900s wall-clock / 16k output tokens per turn**). Save an early honest `--status partial` checkpoint once core units are drafted.
- **Inputs & Required Artifacts:** Read `/input/case.json`, `task.md`, and source paper(s) under `/input/`. Write `/app/output/result.json` (preserving `case_id` and every declared `output_contract` key at root), `/app/output/nanopubs.jsonld`, `/app/output/nanopubs.trig`, and `/app/output/nanopubs_report.md`.
- **Dual Status & Anti-Early-Stop Rule:** Keep `parse_status` (`ok` / `partial` / `failed`, reflecting text readability) strictly separate from `case_status` (`complete` / `incomplete` / `blocked` / `failed`, reflecting task completion). `ingest` sets `status: "in_progress"` (or `"partial"` if unreadable); **never stop after `ingest`**, and always let `verify_nanopub.py --strict --write-verification` stamp the final `verification` object and authoritative `case_status` into `/app/output/result.json`.
- **`unit_id` Compilation Principle:** Write compact `/app/work/draft_nanopubs.json` referencing `unit_id`s (`U001`, `U002`, ...) rather than hand-copying repetitive `pubinfo`, `relation_uri`, `@context`, or long quotes. `nanopub_tool.py export` deterministically hydrates quotes, coordinates, `pubinfo`, and URIs—cutting output tokens by ~65% and preventing punctuation drift.

## Workflow

### Step 0: Read `/input/case.json` & `task.md` Line-by-Line First
Inspect `/input/case.json` and `task.md` before drafting anything:
- List `case_id`, every required key and expected type in `output_contract`, and any custom output filenames.
- Identify **Mode A** (full-paper Nanopub decomposition) vs. **Mode B** (`questions`, `candidate_claims`, or custom audit keys such as `assertions`, `claims`, `answers`, `summary`, `missing_information`). Every `output_contract` key MUST be populated at the root of `result.json`.

### Step 1: Ingest Clean Substrate & Document Structure
```bash
python3 /skills/weekly-skill/scripts/nanopub_tool.py ingest \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Read `/app/work/reading_pack.md` (and sequential `/app/work/chunks/chunk_*.md` plus `Table Blocks Index` if chunked):
- Inspect `parse_status`, `document_structure` (title, authors, abstract preview, section tree with coordinates, table/figure captions), and any `uncertainty` / `missing_information` items from A/B/C/X PDF triage.
- Never fabricate claims or parameters from encrypted, garbled, budget-capped OCR, or missing supplementary pages—document them in `missing_information`.

### Step 2: Semantic Decomposition & Full Contract Drafting (`/app/work/draft_nanopubs.json`)
Write `/app/work/draft_nanopubs.json` containing `nanopubs: [...]`, `missing_information: [...]` (if any case requirement/data cannot be answered from the text), and `output_contract_answers: {...}` (or root-level contract keys):
- **Cross-Section Coverage:** Cover main empirical findings, baseline comparisons, quantitative table/figure results, experimental conditions/limitations, and key secondary attributions across Methods/Results/Discussion/Tables (not solely Page 1 / Abstract). Target 8–25 high-signal units on full-paper tasks.
- **Atomicity & Concrete Entities:** One verifiable proposition per unit; split contrast clauses (`whereas`, `however`, `然而`), multi-result chains, and secondary-report frames into separate units citing the same `unit_id`. Never use generic pronouns (`We`, `Our`, `It`, `This paper`, `本文`, `我们`) in `subject` or `object`.
- **Controlled Relation Ontology:** Choose `canonical_relation` from the 29 relations in [references/relation_vocabulary.json](references/relation_vocabulary.json), or `domain:<snake_case>` only for irreducible domain verbs (`export` attaches `relation_uri`).
- **Two Orthogonal Provenance Axes:**
  1. **Attribution Axis:** `owner` (`"paper_authors"` vs. exact cited work e.g. `"Smith et al. (2019)"`), `reported_by` (`"paper_authors"`), `transmission` (`"direct"` | `"secondary"`). Keep authors' own baseline comparisons (`"KnitNet outperforms Hu et al."`) as `"direct"`/`"paper_authors"`.
  2. **Evidence Strength Axis:** `evidence_level` (`"E1_direct_explicit"` | `"E2_table_or_derived"` | `"E3_secondary_reported"` | `"E4_speculative"`) + 1 concise sentence `confidence_basis`. Hedged claims (`may`, `suggests`) stay `E4_speculative` (`confidence < 0.8`).
- **Structured Anchors:** Supply `unit_id` (or `unit_ids: ["U004", "U005"]` for cross-page spans), optional short `quote_hint`, and `table_anchor: {"table_id": "Table 2", "row": "...", "column": "...", "value": "..."}` whenever extracting from a table block. Use batch `nanopub_tool.py locate --queries-file ...` for rapid coordinate lookup on long corpora.

### Step 3: Compile & Sync Export (`/app/output/result.json`, `.jsonld`, `.trig`, `_report.md`)
Save an early `--status partial` checkpoint if midway through a large paper, and run `--status completed` once all sections and `output_contract` fields are populated:
```bash
python3 /skills/weekly-skill/scripts/nanopub_tool.py export \
  --draft /app/work/draft_nanopubs.json \
  --index /app/work/corpus_index.json \
  --case-json /input/case.json \
  --output-dir /app/output \
  --status completed
```
(If you directly edited `/app/output/result.json` or used `assertions`/`claims` per `output_contract`, run `nanopub_tool.py export --result /app/output/result.json ...` to re-hydrate and keep `nanopubs.jsonld`, `nanopubs.trig`, `document_structure`, and aliases synchronized.)

### Step 4: Self-Verifying Gate (`verify_nanopub.py --strict --write-verification`)
```bash
python3 /skills/weekly-skill/scripts/verify_nanopub.py \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --jsonld /app/output/nanopubs.jsonld \
  --trig /app/output/nanopubs.trig \
  --result /app/output/result.json \
  --strict \
  --write-verification
```
This embeds the machine-readable `verification` checklist, `parse_status`, and authoritative `case_status` directly inside `/app/output/result.json`. Fix every reported `error`, re-run `export` + `verify_nanopub.py --strict --write-verification`, and do not stop until `"ok": true`.

### Step 5: 5-Point Semantic Self-Audit
Inspect `warnings` from `verify_nanopub.py` and confirm:
1. **Attribution separation:** Zero `"secondary"` claims labeled `"paper_authors"`.
2. **Hedge fidelity:** Speculative or correlational findings (`E4_speculative`, `correlates_with`) are never inflated to `"causes"` or `"demonstrates"`.
3. **Conditions & scope:** Temperature, pH, cohort size, dataset split, and statistical p-values are preserved.
4. **Predicate-scoped polarity:** Negation belongs to the main predicate rather than object modifiers (`"without scaling"` remains `"positive"`).
5. **Full contract & missing-info honesty:** Every `task.md` question, conflict, unanswerable gap (`missing_information`), and `output_contract` field is grounded with `NP_###` citations. After any edit, re-run `export` + `verify --strict --write-verification`.

## Validation

`verify_nanopub.py --strict --write-verification` enforces and records all 8 deterministic checks inside `result.json["verification"]["checks"]`:
1. `contract_completeness` — `case_id`, audit keys, and every declared `output_contract` key present and non-placeholder.
2. `coordinate_grounding` — real `section`, resolvable `unit_id`/page/`paragraph_id`, and zero fabricated `page` on JATS `paragraph_id` sources.
3. `verbatim_quote_grounding` — `evidence_quote` matches indexed source location (`anchor_hit_rate >= 0.85`, tail divergence blocked).
4. `numeric_grounding` — every salient claim number matches the cited unit/quote (including `1e-4` / `10,000` / `%` ratio equivalence) or documents `E2_table_or_derived`.
5. `attribution_and_evidence` — non-empty concrete `subject`/`object`, valid `canonical_relation`, consistent `(owner, transmission)` and `evidence_level`, valid `pubinfo`, zero duplicates.
6. `table_anchor_consistency` — every `table_anchor.value` matches its cited unit/quote (`not_applicable` if no table claims).
7. `rdf_export_sync` — `nanopubs.jsonld` `@graph` count and 4-named-graph `nanopubs.trig` (`_head`, `_assertion`, `_prov`, `_pubinfo`) match `result.json`.
8. `missing_info_and_status` — `status != "in_progress"`, and `parse_status == "partial"` documents gaps in `missing_information`/`uncertainty`.

## Failure Modes

| Symptom | Cause | Action |
|---|---|---|
| `missing_source` (`rc=1` at `ingest`) | No readable file found under `/input/` | Inspect `result.json` (`parse_status: "failed"`, `case_status: "failed"`, `missing_information`); do not fabricate data. |
| Encrypted / garbled / OCR-capped PDF (`parse_status: "partial"` or `"failed"`) | Locked PDF, corrupted CMap, or C-page scan >6 pages / 60s budget | Extract only from readable `A`-grade/`ocr_derived` units, export `--status partial`, log gaps in `missing_information`, run `--write-verification`. |
| `Unknown unit_id reference(s)` at `export` | Typo or out-of-range `unit_id` | Read the printed `suggestions` and `valid_unit_id_range`, update `draft_nanopubs.json`, re-run `export`. |
| `numeric grounding failure` at `verify` | Claim number missing from cited unit or wrong `unit_id` | Verify exact value via `locate`, cite both cells via `unit_ids` + `E2_table_or_derived` + arithmetic in `confidence_basis`, or fix typo. |
| `must NOT fabricate PDF page` at `verify` | `page` manually set on JATS/JSON `paragraph_id` source | Omit `page` in draft and let `export` hydrate `paragraph_id` + `source_id` cleanly. |
| Custom `output_contract` uses `assertions`/`claims` or direct `result.json` edit | Case contract renames claim list or custom top-level answers | Place values in `output_contract_answers` or run `export --result /app/output/result.json`; aliases auto-mirror and re-sync RDF. |
| Approaching request/time budget (64 req / 900s) | Very long paper or large batch of units | Export current grounded units with `--status partial`, run `verify_nanopub.py --write-verification` so valid partial artifacts are stamped and safe. |

## References & Examples
- [references/schema_dict.md](references/schema_dict.md)
- [references/relation_vocabulary.json](references/relation_vocabulary.json)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
