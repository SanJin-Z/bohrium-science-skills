# Edge Case Playbook — Scientific PDF Parsing

## 1. Encrypted or Password-Protected PDF
- **Detection:** `fitz.Document.is_encrypted` / `needs_pass`, `pypdf.PdfReader.is_encrypted`, or `pdfinfo` reporting `Encrypted: yes` with extraction error.
- **Action:** Do not guess passwords or brute-force. Write `/app/output/result.json` with `status: "failed"` (or `"partial"` if metadata is readable), `uncertainty` listing `encrypted_pdf`, and `sources` pointing to the input file.

## 2. Scanned / `image_only` PDF
- **Detection:** `chars < 10` (or `< 40` with high image coverage) across pages.
- **Action:**
  1. Check if `pdftoppm` (or `fitz.get_pixmap`) and `tesseract` / `ocrmypdf` are available.
  2. Render at 150–200 DPI into `/app/work/ocr_img/` and run `tesseract` (using `chi_sim+eng` if available, else `eng`).
  3. Prefix OCR text with `[OCR p.N]` in `/app/work/pages.json` and log every OCR page in `uncertainty` (`issue: "ocr_derived"`).
  4. If OCR tools are unavailable, record exact `image_only` page ranges in `uncertainty` and set `status: "partial"`.

## 3. Garbled Font Encoding / Broken ToUnicode Maps
- **Detection:** Printable alphanumeric/CJK ratio `< 0.55`, PDF content-stream operators (`Tj`, `Td`, `Tm`) leaking into text, or excessive replacement chars (`\ufffd`, control chars).
- **Action:** Classify page as `garbled_text`, extract only verifiable fragments, log `issue: "garbled_encoding"` with `ratio` in `uncertainty`, and prefer OCR fallback if `pdftoppm` + `tesseract` are available.

## 4. Two-Column & Multi-Column Interleaving
- **Detection:** With `fitz`, inspect word/block x-intervals relative to `page_width / 2` (excluding full-width spans where `x0 < 0.35*W` and `x1 > 0.65*W`). If both left-only (`x1 <= 0.52*W`) and right-only (`x0 >= 0.48*W`) blocks exceed threshold on a page, classify page as `two_column`.
- **Sorting rule:** Partition vertically by full-width span bands (e.g., title/abstract/wide table/wide figure), and within each band emit all left-column blocks top-to-bottom, then all right-column blocks top-to-bottom.
- **Fallback (`pdftotext` only):** Use `pdftotext` default reading order, inspect for cross-line breaks, and note `layout_verification: "text_only_fallback"` in `uncertainty`.

## 5. Complex / Merged / Multi-Page Tables
- **Action:** Prefer `pdfplumber` or `fitz.find_tables()` and pair grids with `Table N` / `表 N` captions and pages. For an explicit adjacent-page continuation with matching table number and compatible columns, merge rows in source order and set `page_end`; omit a repeated header but retain a numeric first row as data flagged by `header_uncertain`. Keep ambiguous layouts separate with `continued_from_page`. Verify merged/spanning cells against rendered PNGs rather than filling blank cells speculatively.

## 6. Case Answer Missing or Not Reported
- Never fill `answer`, `summary`, or other case-specific fields with the abstract merely to make them nonempty.
- If the answer is present, retrieve the exact block, answer the question, and attach `field/page/block_id/bbox/quote` evidence. Numbers in the answer must appear in the cited evidence.
- If the answer is absent, leave the value empty or `null` and record a terminal `missing_information` reason with searched pages. The verifier accepts this as `case_status: blocked` and `status: partial`, not as complete.

## 7. Evidence or Status Verification Failure
- A contract key's presence does not imply completion. `case_status: complete` requires validated case answers and exact evidence.
- A quotation must be a contiguous substring of the cited block/page. Do not normalize, translate, or paraphrase text inside `quote`.
- `verify_result.py` writes the actual report to `verification.json` and derives statuses from checks. A failing final verification cannot be described as completed.

## 8. Budget / Timeout Salvage
- Always keep the initial `extract_pdf.py` output in `/app/output/result.json` before attempting any slow per-page visual inspection or OCR loop.
- Cap automatic OCR fallback per run (`--max-ocr-pages`, default `12`) so the 900s container budget is never exhausted.
- Reserve time for case answering and final verification. If time runs out, preserve an honest incomplete or blocked result rather than an unsupported success.
