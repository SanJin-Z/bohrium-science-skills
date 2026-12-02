---
name: writing-04-citations
description: Reference and citation management including BibTeX/RIS/EndNote/CNKI/CSL-JSON parsing, GB/T 7714-2015/APA 7th/IEEE/BibTeX/RIS/CSL-JSON formatting, superscript/bracket/LaTeX/author-year syncing with Appendix preservation, JabRef-style explainable deduplication, claim-citation alignment audit, and bi-directional verification.
---

# Writing 04: Reference & Citation Management

Synchronize in-text citations (numeric brackets `[1-3]`, superscripts `^{1,2}` / `<sup>1,2</sup>` / `\textsuperscript{[1,2]}`, LaTeX `\cite*`/`\textcite`/`\parencite`, and English/Chinese author-year with `2020a`/`2020b` disambiguation) with bibliography lists across BibTeX (`@string` macros), RIS, EndNote (`.enw`), CNKI exports, CSL-JSON, and numbered references—delivering explainable deduplication, contiguous cascading renumbering, standard-compliant formatting, claim-level alignment auditing, and zero broken cross-references.

## When to Use

Use this skill whenever inserting claim-grounded citations, deduplicating `.bib`/`.ris`/`.enw`/CNKI/CSL-JSON bibliographies, renumbering numeric or superscript citations, converting between GB/T 7714—2015, APA 7th, IEEE, BibTeX, RIS, and CSL-JSON formats, or auditing prose-to-citation consistency.

## When NOT to Use

Do **NOT** trigger this skill when:
- The task only needs PDF structural extraction (`reading-01`), academic prose polishing without bibliography management (`writing-02`), or LaTeX multi-file compilation debugging (`writing-13`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, manuscript (`.md`, `.txt`, `.tex`, `.docx`), and bibliography files (`.bib`, `.ris`, `.enw`, `.json` CSL-JSON, CNKI `.txt`, or embedded numbered list; `--bib` may be repeated).
- **Working directory:** `/app/work` (`citation_audit.json`).
- **Deliverable:** `/app/output/result.json` (`synced_manuscript`, `synced_bibliography`, `formatted_bibliography`, `bib_snapshot_sha256`, `suggested_insertions`, `deduplication_merges`, `suspected_duplicates`, `orphan_citations`, `uncited_references`, `edit_log`, `case_id`, `output_contract`, `status`, `sources`, `uncertainty`, `change_records`).

## 5-Step Workflow

### Step 1: Parse In-Text Citations, Bibliography Entries & Deduplicate
```bash
python3 /skills/weekly-skill/scripts/citation_manager.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
- Pass `--renumber` to deterministically renumber numeric/superscript citations across both body and `## Appendix` sections in order of first appearance (compressing 3+ ranges to `[1-3]` / `^{1-3}`) and rebuild any embedded `## References` / `参考文献` block while preserving trailing sections.
- Pass `--bib <path>` (repeatable) to combine multiple `.bib`/`.ris`/`.enw`/CNKI/CSL-JSON inputs, or `--style gbt7714|apa|ieee|bibtex|ris|csljson|preserve` to format entries.

### Step 2: Review Deduplication, Suspected Duplicates, Alignment & Uncited Claims
Inspect `deduplication_merges`, `suspected_duplicates`, `suggested_insertions`, `bib_snapshot_sha256`, `/app/work/citation_audit.json`, and `uncertainty`:
- Merges follow JabRef-inspired 3-tier rules (Tier 1 DOI/ISBN/PMID/arXiv; Tier 2 exact normalized title; Tier 3 weighted fuzzy title `>= 0.85` + same author + compatible type), preferring formal publications over preprints, logging `field_conflicts`, and queueing borderline/bilingual candidates in `suspected_duplicates` without unsafe auto-merging.
- Missing `doi`/`year`/`venue`, `malformed_doi`, `implausible_year`, `malformed_bibtex_unbalanced_braces`, `malformed_csl_json`, `unsupported_bib_format`, `citation_metadata_mismatch`, and `potential_topic_mismatch` are flagged rather than fabricated.
- Empirical or prior-work claims in body text (excluding headings and Figure/Table captions) lacking citations are surfaced in `suggested_insertions` with `suggested_position` and `matched_tokens`.

### Step 3: Resolve Orphan Citations, Disambiguate & Sync Post-Edits
Resolve any unmatched citations or ambiguous bare author-year references (`2020a`/`2020b` supported), update `result.json` if needed, and re-run sync deterministically:
```bash
python3 /skills/weekly-skill/scripts/citation_manager.py \
  --mode sync \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --result /app/output/result.json
```

### Step 4: Run Bi-Directional, Embedded-List & Alignment Verifier (`verify_citations.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_citations.py \
  --case-json /input/case.json \
  --result /app/output/result.json \
  --strict
```
Confirms 0 orphan citations across body + appendix (excluding the embedded reference block), zero duplicate bibliography keys, `bib_snapshot_sha256` validity, `formatted_bibliography` length sync, and (with `--strict`) embedded reference-block sync, zero residual duplicates, valid DOI/year syntax, zero EN/ZH prose-vs-cite mismatches, and contiguous numeric keys.

### Step 5: `output_contract` Completion & Finalize Audit Metadata
Inspect `task.md` and every key in `/input/case.json`'s `output_contract`; ensure all declared keys are genuinely populated, confirm `status`, `sources`, `uncertainty`, and `change_records`, and re-run `verify_citations.py` after any final edit.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library only (`.docx` parsed via stdlib `zipfile` + `xml.etree.ElementTree`).
- **Limits:** Never fabricates missing DOIs, years, or venues; reports incomplete metadata, suspected duplicates, topical mismatches, and uncited empirical claims explicitly for author confirmation.

## References
- [references/format_mapping.md](references/format_mapping.md)
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
