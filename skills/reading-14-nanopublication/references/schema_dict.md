# Schema Dictionary — Reading 14 Nanopublication

## 1. Compact Draft Input (`/app/work/draft_nanopubs.json`)

To stay well below output token limits and guarantee verbatim grounding, write compact draft items and compile them with `nanopub_tool.py export`:

```json
{
  "case_id": "<case_id>",
  "nanopubs": [
    {
      "id": "NP_001",
      "unit_id": "U014",
      "quote_hint": "optional short verbatim substring inside U014",
      "table_anchor": {
        "table_id": "Table 2",
        "row": "KnitNet",
        "column": "Recovery (%)",
        "value": "81.2%"
      },
      "assertion": {
        "subject": "Specific entity/system",
        "predicate": "surface verb",
        "canonical_relation": "outperforms",
        "object": "target effect, metric, or baseline",
        "conditions": "experimental/dataset conditions or none_explicit",
        "scope": "applicability boundary",
        "polarity": "positive"
      },
      "owner": "paper_authors",
      "reported_by": "paper_authors",
      "transmission": "direct",
      "evidence_level": "E1_direct_explicit",
      "confidence": 0.92,
      "confidence_basis": "1-sentence rationale tying claim to U014 evidence"
    }
  ],
  "output_contract_answers": {}
}
```
- Omit `relation_uri`, `opposite_relation`, `pubinfo`, `source_id`, `location_type`, `page`/`paragraph_id`, `section`, and `@id` from the draft: `nanopub_tool.py export` hydrates them deterministically from `/app/work/corpus_index.json` and `references/relation_vocabulary.json`.

---

## 2. Compiled Nanopublication Schema (`nanopubs[]` & `nanopubs.jsonld` `@graph[]`)

Each compiled unit carries `@id` (`urn:nanopub:NP_###_<hash10>`), `id` (`NP_###`), and three semantic layers:

### 2.1 `assertion` (Atomic Verifiable Claim)
| Field | Type | Description & Constraints |
|---|---|---|
| `subject` | string | Specific entity, method, system, or material; never a bare pronoun (`We`, `It`, `This`). |
| `predicate` | string | Surface verb or relation phrase from the source clause. |
| `canonical_relation` | string | One of 29 core relations in `references/relation_vocabulary.json`, or `domain:<snake_case>` for irreducible domain-specific predicates. |
| `relation_uri` | string | Standard RO / Biolink / CiTO / URN URI hydrated automatically by `export`. |
| `opposite_relation` | string\|null | Inverse conflict relation name from `relation_vocabulary.json` (`null` if none). |
| `object` | string | Specific target outcome, metric, or comparison. Any salient numbers must be grounded in `evidence_quote`/`unit_id` (unless `E2_table_or_derived` with derivation explained). |
| `conditions` | string | Experimental, thermal, chemical, cohort, or benchmark conditions (`"none_explicit"` if none stated). |
| `scope` | string | Applicability scope (`"reported_in_source_unit"` or refined boundary). |
| `polarity` | enum | `"positive"` or `"negative"`, scoped strictly to the main predicate. |

### 2.2 `provenance` (Two Orthogonal Axes + Coordinate Anchor)
| Field | Type | Description & Constraints |
|---|---|---|
| `unit_id` | string\|list | Reference to `/app/work/corpus_index.json` unit(s) (`"U014"` or `["U014", "U015"]`). |
| `source_id` | string | Per-paper isolated source identifier (`S1`, `S2`, ...). |
| `location_type` | enum | `"pdf_page"`, `"paragraph_id"`, or `"line_range"`. **Never** emit `page` on `"paragraph_id"` (JATS/JSON) sources. |
| `page` / `paragraph_id` / `line_range` | int\|list\|str | Source-native coordinate corresponding strictly to `location_type`. |
| `section` | string | Anchoring section heading (never `"see_page_context"`). |
| `figure_table_refs` | list[str] | Explicit anchors extracted/linked (`["Table 2", "Fig. 3a"]`). |
| `table_anchor` | dict (optional) | Structured table coordinate `{table_id, row, column, value}` verified against source unit text. |
| `evidence_quote` | string | Exact verbatim quote from `corpus_index.json`, hydrated by `export` and verified verbatim. |
| `owner` | string | **Attribution Axis:** `"paper_authors"` for direct claims; specific cited author/work (`"Smith et al. (2019)"`) for `"secondary"` claims. |
| `reported_by` | string | Usually `"paper_authors"`. |
| `transmission` | enum | **Attribution Axis:** `"direct"` vs. `"secondary"` (prior work reported in current paper). |
| `evidence_level` | enum | **Evidence Strength Axis:** `"E1_direct_explicit"`, `"E2_table_or_derived"`, `"E3_secondary_reported"`, or `"E4_speculative"`. |
| `confidence` | float | `[0.0, 1.0]`; `E4_speculative` must remain `< 0.8`. |
| `confidence_basis` | string | Concise agent rationale explaining evidence basis and caveats (kept distinct from verbatim `evidence_quote`). |

### 2.3 `pubinfo` (Per-Source Isolated Metadata)
`paper_title`, `authors`, `year`, `version`, `identifier` (`doi:...` / `arXiv:...` / `file:...` / `source:...`), `source_file`, `source_id`. Genuinely absent metadata uses `"unknown"` — never cross-contaminate Paper 1 DOI/authors onto Paper 2.

---

## 3. Top-Level `result.json`, Deduplication, Audit & Issue Codes

- **`result.json`**: Preserves `case_id` and every `output_contract` key (auto-mirroring `assertions`/`claims` aliases when declared in `output_contract`), `status` (`"in_progress"` after `ingest`, `"partial"` or `"completed"` after `export`), `sources`, `pubinfo` (`pubinfo_list` if multi-paper), `nanopubs` (each unit may carry `provenance.additional_evidence` when duplicates are merged), `merge_log` (present when duplicates are merged), `jsonld_path`, `trig_path`, `report_path`, `uncertainty`, and `change_records`. Optional audit metadata (`document_structure`, `parse_status`, `case_status`, `missing_information`, `verification`) is kept in `/app/work/corpus_index.json` and only emitted into `result.json` when declared in `output_contract` or explicitly requested via `--write-verification`.
- **`audit_report.json`** (`nanopub_tool.py audit`): Outputs `total_claims`, `verdict_counts` (`pass`/`needs_revision`/`reject`), `summary_by_dimension` across all 5 quality dimensions (`overbroad_or_compound`, `insufficient_or_ungrounded_evidence`, `relation_or_direction_error`, `subject_or_attribution_confusion`, `missing_provenance_or_metadata`), and per-claim `issues[]` with `reproducible_basis` and `matched_units`.
- **`nanopubs.jsonld`** & **`nanopubs.trig`**: Synchronized W3C JSON-LD and 4-named-graph TriG (`_head`, `_assertion`, `_prov`, `_pubinfo`).
- **Standard `uncertainty` codes**: `missing_source`, `encrypted_pdf`, `low_text_or_scanned_page`, `ocr_derived`, `ocr_timeout_or_error`, `unreadable_needs_ocr_budget_capped`, `garbled_or_mojibake_text`, `empty_json_material`.
