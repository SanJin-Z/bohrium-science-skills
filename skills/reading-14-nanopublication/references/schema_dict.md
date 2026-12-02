# Schema Dictionary — Reading 14 Nanopublication

## 1. Per-Nanopublication Structure (`nanopubs[]` & `nanopubs.jsonld` `@graph[]`)

Each Nanopublication unit carries `@id` (`urn:nanopub:NP_###`), `id` (`NP_###`), and three semantic layers:

### 1.1 `assertion` (Atomic Verifiable Claim)
| Field | Type | Description & Constraints |
|---|---|---|
| `subject` | string | Specific entity, method, system, or material; never a bare pronoun (`We`, `It`, `This`). |
| `predicate` | string | Surface claim verb extracted from the source clause (lowercased). |
| `canonical_relation` | string | Orthogonal relation from `references/relation_vocabulary.json` (`canonical_ontology`, 29 core relations aligned to Biolink/OBO RO/CiTO URIs with `opposite` conflict pairs), or `domain:<snake_case>` for irreducible domain-specific verbs. |
| `object` | string | Target effect, metric, phenomenon, or baseline comparison (kept concise, <=220 chars). |
| `conditions` | string | Experimental, boundary, or dataset conditions (`"none_explicit"` if none stated). |
| `scope` | string | Applicability scope (`"reported_in_source_sentence"` or refined scope such as `"superradiant_regime"`). |
| `polarity` | enum | `"positive"` or `"negative"`, scoped strictly to the main predicate (not object modifiers). |

### 1.2 `provenance` (Minimal Sufficient Evidence & Attribution)
| Field | Type | Description & Constraints |
|---|---|---|
| `evidence_quote` | string | Verbatim sentence or clause substring from `source_pages.json` (verified at head, middle, and tail). |
| `page` | integer | 1-based page number in the source document. |
| `section` | string | Section heading anchoring the quote (e.g., `"Abstract"`, `"3.2.1 Scaled Dot-Product Attention"`). |
| `figure_table_refs` | list[str] | Explicit figure, table, or equation references in the evidence (e.g., `["Table 2", "Fig. 3a"]`). |
| `evidence_type` | enum | `"direct_empirical"`, `"table_or_figure_anchored"`, `"reported_literature"`, or `"inferred"`. |
| `confidence_basis` | enum | `"direct_empirical_quote"`, `"conditional_empirical_quote"`, `"table_or_figure_quote"`, or `"secondary_citation"`. |
| `owner` | string | `"paper_authors"` for direct claims; specific cited author/work string (e.g., `"Smith et al. (2019)"`, `"[13]"`) for secondary claims. |
| `reported_by` | string | Usually `"paper_authors"` (who reported the assertion in this document). |
| `transmission` | enum | `"direct"` (paper's own claim/comparison) vs. `"secondary"` (reported prior work). |

### 1.3 `pubinfo` (Source Provenance Metadata)
| Field | Type | Description & Constraints |
|---|---|---|
| `paper_title` | string | Title from Page 1 layout/metadata (or file stem if garbled/encrypted). |
| `authors` | string | Comma-separated authors; `"unknown"` if genuinely absent. |
| `year` | string | 4-digit publication/preprint year (from venue/masthead/arXiv stamp, not body citations); `"unknown"` if absent. |
| `version` | string | Version tag (e.g., `"v1"`, `"v7"`, `"unknown"`). |
| `identifier` | string | `"doi:..."`, `"arXiv:..."`, or `"file:<filename>"`. |
| `source_file` | string | Source filename used for multi-document disambiguation. |

---

## 2. Top-Level `result.json` & RDF Exports

- **`result.json`**: Preserves `case_id` and all keys from `/input/case.json`'s `output_contract`, plus `status` (`"completed"`, `"partial"`, `"failed"`), `sources`, `pubinfo` (and `pubinfo_list` for multi-paper runs), `nanopubs`, `jsonld_path`, `trig_path`, `uncertainty`, and `change_records`.
- **`nanopubs.jsonld`**: JSON-LD document with `@context` (`np`, `prov`, `dce`, `pav`, `ex` + term mappings) and `@graph` mirroring `result.json["nanopubs"]`.
- **`nanopubs.trig`**: W3C TriG serialization with four named graphs per unit:
  - `ex:NP_###_head` (`np:Nanopublication` linking assertion, provenance, pubinfo)
  - `ex:NP_###_assertion` (atomic claim triples)
  - `ex:NP_###_prov` (attaches `prov:value`, `ex:page`, `ex:section`, `ex:owner`, `ex:reported_by`, `ex:transmission` directly to `ex:NP_###_assertion`)
  - `ex:NP_###_pubinfo` (`dce:title`, `dce:creator`, `dce:identifier`, `dce:date`, `pav:version`)

## 3. Standard `uncertainty` Issue Codes
- `missing_source`: No valid input PDF/text file found.
- `encrypted_pdf`: Password-protected PDF cannot be parsed.
- `low_text_or_scanned_page`: Page has `<20` extracted characters after OCR attempt.
- `ocr_derived`: Page text recovered via `tesseract` OCR fallback.
- `garbled_or_mojibake_text`: Corrupted PDF content stream or mojibake detected and excluded from extraction.
