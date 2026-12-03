# Schema Dictionary — Reading 01 Document Parsing

## 1. Page Anchor Convention
- Every page break in `/app/work/full_anchored.md` starts with `[[p.N]]` where `N` is the **1-based PDF page index**.
- Every structured record (`sections`, `tables`, `equations`, `figures`, `footnotes`, `references`, `uncertainty`) includes `page` (or `page_start` / `page_end`) referencing the 1-based PDF page index.

## 2. Page Classification (`triage.json` & `page_index`)
| Class | Meaning | Default Action |
|---|---|---|
| `native_text` | Reliable embedded text layer (`chars >= 40`, `alnum_ratio >= 0.55`, low garble score) | Extract with geometry column ordering + header/footer stripping |
| `sparse_text` | Low text density (`10 <= chars < 40`) or high image coverage with thin text | Extract available text, flag for OCR/image check |
| `image_only` | Fewer than 10 chars with image coverage >= 0.05 | Attempt `pdftoppm` + `tesseract` OCR fallback; else mark unreadable |
| `garbled_text` | High non-alphanumeric ratio (`< 0.55`), PDF operator leaks, or severe CJK spacing | Flag in `uncertainty`; render PNG / OCR if tools available |
| `blank` | Fewer than 10 chars and negligible image coverage | Record as blank page without fabricating content |

## 3. Output Contract & `result.json` Fields
The extractor reads `/input/case.json`, copies `case_id`, initializes every key in `output_contract` (mapping extracted data into matching keys where applicable and preserving all declared keys), and includes the core audit block:

- `case_id` (`string`): Exact `case_id` from `/input/case.json`.
- `status` (`"completed" | "partial" | "failed"`):
  - `"completed"`: All pages parsed cleanly with verified anchors and contract keys.
  - `"partial"`: Some pages are `image_only`/`garbled_text`/unverified tables or OCR is unavailable, or task completed under fallback constraints.
  - `"failed"`: Input PDF missing, corrupted, or encrypted without decryption key.
- `sources` (`list[object]`): Input files and extraction backends used (`path`, `type`, `backend`, `pages_total`).
- `uncertainty` (`list[object]`): Explicit list of unreadable pages, OCR-derived pages, heuristic table extractions, or column-order warnings (`page`, `issue`, `detail`, `severity`).
- `change_records` (`list[object]`): Chronological log of automated script runs and manual refinements (`step`, `action`, `timestamp_utc`, `summary`).
- `document` (`object`): `title`, `authors_affiliations`, `abstract`, `page_count`, `layout_type` (`single_column` / `two_column` / `mixed` / `unknown`), `headers_footers`.
- `sections` (`list[object]`): Hierarchical section headings (`id`, `heading`, `level`, `page_start`, `page_end`, `text_preview`, `paragraph_count`). Wrapped 2-line ALL-CAPS headings are merged automatically.
- `tables` (`list[object]`): Extracted tables (`id`, `caption`, `page`, `source_method`, `headers`, `rows`, `notes`, optional `header_uncertain`, `page_end`, `continued_from_page`). Explicit compatible continuations are merged in row order with `page_end`; ambiguous layouts remain separate with `continued_from_page`. Degenerate vector-figure boxes are filtered out.
- `equations` (`list[object]`): Numbered equations and special-symbol lines (`id`, `label`, `page`, `text`, `has_greek_or_math_symbols`) preserving `^{...}` / `_{...}` sub/superscript markup from PDF span geometry.
- `figures` (`list[object]`): Detected multi-line figure captions (`id`, `label`, `page`, `caption`).
- `footnotes` (`list[object]`): Column-bottom / rule-delimited / marker-anchored footnotes (`page`, optional `marker`, `text`).
- `annotation_links` (`list[object]`): Explicit mappings from author or inline superscript markers (`^{1, a)}`, `^{15}`) to matching `authors_affiliations`, `footnotes`, or `references` targets (`kind`, `marker`, `anchor_text`, `target_type`, `target_text`, `page`).
- `references` (`list[object]`): Reference entries detected in explicit or unheaded bibliography sections (`index`, `page`, `text`).
- `page_index` (`list[object]`): Per-page triage classification, char count, column mode, and extraction source.
- Text normalization note: span-level superscripts and subscripts detected via PDF font size and baseline `origin_y` are emitted as `^{...}` and `_{...}` (e.g., `Bi_{2}Te_{3}`, `ARPES.^{15}`).
