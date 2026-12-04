# Schema Dictionary — Reading 01 Document Parsing

## 1. Page and Block Anchor Convention
- Every page in `/app/work/pages.json` has a 1-based `page` number and full extracted `text`.
- Every page contains `blocks`: stable `block_id` (`p{N}b{NNN}`), `page`, `bbox` (when geometry is available, otherwise `null`), and exact block `text`.
- `/app/work/full_anchored.md` and `/app/output/parsed_document.md` expose the same IDs. `result.evidence_index` maps each ID to page, bbox, and a possibly truncated preview; use `pages.json` for complete exact quotes.
- Structured records (`sections`, `tables`, `equations`, `figures`, `footnotes`, `references`, `uncertainty`) retain page fields. Case answers additionally use the root evidence records below.

## 2. Page Classification (`triage.json` & `page_index`)
| Class | Meaning | Default Action |
|---|---|---|
| `native_text` | Reliable embedded text layer | Extract with geometry column ordering and header/footer stripping |
| `sparse_text` | Low text density or high image coverage with thin text | Extract available text; flag for OCR/image check |
| `image_only` | No usable text layer with image coverage | Attempt rendering + OCR; otherwise mark unreadable |
| `garbled_text` | High non-alphanumeric ratio, PDF operator leaks, or severe CJK spacing | Flag, render, and use OCR where available |
| `blank` | Negligible text and image content | Record as blank without fabricating content |

## 3. Output Contract and Completion States
The extractor copies `case_id`, initializes every `output_contract` key, and fills only deterministic parsing/audit fields. It never turns the abstract into an answer.

- `parse_status`: `completed | partial | failed`; describes source readability and parsing warnings.
- `case_status`: `complete | incomplete | blocked | failed`; describes case-contract completion.
  - `complete`: all case-specific fields have validated answers and evidence, or the contract only requests parsing.
  - `incomplete`: answers/evidence remain unresolved; final verification fails.
  - `blocked`: unavailable answers have terminal missing-information reasons; verification can pass with overall `status: partial`.
  - `failed`: the source cannot be processed.
- `status`: overall result. `completed` requires clean parsing plus case completion; `partial` covers parsing warnings or valid blocked cases; `failed` covers unprocessable input.
- `case_questions`: explicit questions collected from recognized case fields; questions in `task.md` must also be handled with `query_evidence.py --question`.
- `missing_information`: records for unavailable fields. Initial `case_specific_answer_required` entries are unresolved and fail verification. Terminal reasons include `not_reported_in_source`, `unreadable_source`, and `not_applicable`, with searched pages/scope in `detail`.
- `verification`: the actual persisted verifier report, also written to `/app/output/verification.json`.

## 4. Case Answer Evidence
Each case-specific contract field (any field outside the deterministic structure and audit schema) must be either answered with evidence or empty with a terminal missing-information reason.

Root `evidence` entries have:

| Field | Requirement |
|---|---|
| `field` | Exact result-root contract field supported by this quote |
| `page` | 1-based source page |
| `block_id` | Source block ID; required when block evidence is available |
| `bbox` | Source block coordinates when available; may be `null` for text-only/OCR fallback |
| `quote` | Exact contiguous substring of the cited block/page, not a paraphrase |

Use multiple records when an answer combines facts. Every scientific number in the answer must be traceable to its evidence quotes. `verify_result.py` rejects missing evidence, invalid pages/blocks, non-verbatim quotes, abstract substitution, and untraceable numbers.

## 5. Deterministic Structure Fields
- `sources`: input path, type, extraction backend, and page count.
- `uncertainty`: unreadable pages, OCR-derived pages, heuristic tables, column-order warnings, and their severity.
- `change_records`: actual extraction and verification events with timestamps.
- `document`: title, authors/affiliations, abstract, page count, layout, and running headers/footers.
- `sections`: hierarchical headings with page ranges and previews.
- `tables`: caption, page, extraction method, headers, rows, notes, continuation information, and uncertainty flags.
- `equations`: labels, page, text, and math-symbol flags, preserving detected sub/superscript markup.
- `figures`: multi-line captions with label and page.
- `footnotes` and `annotation_links`: notes and explicit superscript mappings with pages.
- `references`: bibliography entries with index, page, and text.
- `page_index`: per-page classification, layout, extraction source, and character count.
