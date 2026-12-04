---
name: reading-01-doc-parsing
description: Structured scientific PDF parsing and evidence-anchored case answering with multi-column reading-order reconstruction, table/equation/caption extraction, OCR fallback, block-level page/bbox provenance, and strict answer-contract verification for Harbor reading tasks.
---

# Reading 01: Scientific PDF Document Parsing

Parse real scientific PDFs into structured, source-traceable deliverables and answer the actual case questions without fabricating missing or unreadable content.

## When to Use

Use for extracting, structuring, auditing, or answering questions from scientific PDFs—especially multi-column layouts, complex tables, equations/symbols, section hierarchies, notes/references, and scans—with `page + block_id + bbox + quote` evidence and explicit uncertainty.

## When NOT to Use

Do not use for translation/polishing without structural parsing, bibliography-only inputs, scientific interpretation of images, numerical reproduction without a parsing deliverable, or bypassing encryption.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, and `environment/resources.yaml` (if present). Read the actual PDF and actual questions; labels are not source content.
- **Working directory:** `/app/work` for triage, page/block JSON, retrieval results, rendered images, and OCR intermediates.
- **Deliverables:** `/app/output/result.json`, `parsed_document.md`, and `verification.json`. Preserve `case_id` and every `output_contract` field, plus honest `status`, `parse_status`, `case_status`, `sources`, `uncertainty`, `missing_information`, `evidence`, and `change_records`.
- **Budget guard:** 64 model requests / 900 seconds. Run deterministic extraction first, save an honest partial draft immediately, then answer case fields and refine high-value pages. Never spend the whole budget parsing while leaving the actual questions unanswered.

## 6-Step Execution Workflow

### Step 1: Inspect the Case Contract and PDF Tools

Read `/input/case.json` and `task.md`. List the exact questions, required filenames, and every `output_contract` key. Then run:

```bash
python3 -B /skills/weekly-skill/scripts/inspect_pdf.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --resources-yaml environment/resources.yaml
```

Review `/app/work/triage.json` for backends, encryption/corruption, page classes, multi-column layout, and repeated headers/footers. Outside Harbor, replace `/skills/weekly-skill` with the loaded Skill directory.

### Step 2: Extract and Save an Honest Draft

```bash
python3 -B /skills/weekly-skill/scripts/extract_pdf.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --triage /app/work/triage.json
```

The extractor reconstructs reading order, removes running headers/footers, extracts structured elements, performs capped OCR fallback, and writes page/block/bbox units to `pages.json` and `evidence_index`. Case-specific contract fields deliberately remain unfilled: **the abstract is never an automatic answer**. The initial draft has `case_status: "incomplete"` when question-answering is still required.

### Step 3: Retrieve Evidence for Each Actual Question

Run retrieval using questions from `case.json`; repeat with `--question` for questions found only in `task.md`:

```bash
python3 -B /skills/weekly-skill/scripts/query_evidence.py \
  --case-json /input/case.json \
  --pages-json /app/work/pages.json \
  --output /app/work/evidence_retrieval.json \
  --topk 6
```

Inspect the returned blocks and, for tables/formulas or weak retrieval, the rendered source page. Search again with exact symbols, numbers, units, captions, or synonyms when needed. Retrieval ranking is only a navigation aid; it does not establish that a passage answers the question.

### Step 4: Fill the Case Contract and Bind Every Answer to Evidence

Populate every case-specific `output_contract` field at the result root from the source, not from field-name guesses. Add each answer's evidence to the root `evidence` list:

```json
{
  "field": "answer",
  "page": 3,
  "block_id": "p3b004",
  "bbox": [72.0, 210.4, 300.1, 245.8],
  "quote": "An exact, contiguous quotation copied from this source block."
}
```

- Keep the answer text and its evidence separate; do not substitute a generic summary or the abstract for the requested answer.
- Each material answer field needs at least one exact quote on the cited page/block. Use multiple evidence records when the answer combines facts.
- Every scientific number in the answer must occur in its evidence quote(s). Page/block locators are not scientific numbers.
- For tables, verify row, column, value, unit, and page against the grid or rendered page. For formulas, preserve symbols and equation labels.
- If the source does not report an answer, keep the contract value empty or `null` and replace the corresponding `missing_information` entry with a terminal reason such as `not_reported_in_source`, `unreadable_source`, or `not_applicable`, including the searched pages/scope. Do not invent an answer to obtain `complete` status.
- Remove or update stale `case_specific_answer_required` entries as fields are resolved.

`parse_status` describes PDF readability; `case_status` describes contract completion. They are independent. The verifier computes both and the overall `status` from actual checks.

### Step 5: Refine Complex Pages Without Losing the Draft

Inspect `triage.json`, `uncertainty`, and retrieved evidence:

- Render only critical table/equation pages and verify cell alignment, merged cells, continuation rows, sub/superscripts, and Greek letters against the images.
- For `sparse_text`, `garbled_text`, or `image_only` pages, record exact unresolved ranges and their impact on case answers.
- Keep heuristic or OCR-derived content marked in `uncertainty`; never silently promote it to visually verified content.
- After manual edits, preserve block IDs and use quotes that remain exact substrings of the cited block/page.

### Step 6: Run Independent Verification and Finalize

```bash
python3 -B /skills/weekly-skill/scripts/verify_result.py \
  --case-json /input/case.json \
  --pages-json /app/work/pages.json \
  --result /app/output/result.json
```

The verifier fails on missing contract keys, unanswered case fields, abstract substitution, missing evidence, invalid pages/blocks, non-verbatim quotes, untraceable numbers, and poor structural-anchor grounding. It writes `verification.json`, updates `result["verification"]` and `change_records`, and derives status as follows:

| State | Required meaning |
|---|---|
| `case_status: complete` | Every case field has a validated answer and evidence; pure parsing contracts pass structural checks. |
| `case_status: blocked` | One or more answers are honestly unavailable with terminal missing-information reasons. |
| `case_status: incomplete` | Required answers or evidence remain unresolved; this is a failing final verification. |
| `status: completed` | Both parsing and case completion are complete. |
| `status: partial` | Parsing has warnings or the case is valid but blocked. |
| `status: failed` | The source cannot be processed. |

A nonzero verifier exit requires correction or an explicit terminal missing-information record. If you edit `result.json` afterward, rerun verification. Do not claim a check passed unless its persisted result says so.

## Validation

- Re-run `verify_result.py` after final edits and confirm `verification.json` reports `"ok": true` (`status` = `completed` or honest `partial`).
- Verify every `output_contract` key is populated at root, every answer field has exact page/block/bbox verbatim quotes, and every answer number appears in its cited quote(s).
- Inspect `parsed_document.md` and `pages.json` / rendered PNGs to verify multi-column reading order, tables, formulas, and unparsed/OCR ranges in `uncertainty`.

## Failure Modes

| Symptom | Required action |
|---|---|
| `answer` equals the abstract | Replace it with the requested case-specific result and exact evidence. |
| Contract field exists but is empty | Answer it, or record a terminal missing-information reason; key presence alone is insufficient. |
| Evidence page exists but quote does not match | Copy a contiguous quote from `pages.json`; do not paraphrase inside `quote`. |
| Answer number is absent from the quote | Add the correct source passage/table cell or remove the unsupported number. |
| No text layer / broken glyphs | Use OCR or rendering, mark affected pages, and lower parse status honestly. |
| Time budget is nearly exhausted | Preserve the verified partial result and identify unresolved fields/pages; never save an empty success. |

## References, Dependencies & Limitations

See [references/edge_cases.md](references/edge_cases.md), [references/schema_dict.md](references/schema_dict.md), and [examples/minimal_example.md](examples/minimal_example.md). Python 3.9+ standard library is sufficient for orchestration and verification. Optional auto-detected backends are PyMuPDF, pdfplumber, pypdf/PyPDF2, Poppler, and Tesseract; no network access is required.

The parser handles born-digital single/two-column PDFs and capped OCR. It does not crack passwords, guarantee borderless/merged table recovery without visual verification, or recover severe encoding failures when OCR is unavailable. Retrieval is lexical and must be followed by source inspection.
