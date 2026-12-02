---
name: writing-08-intro-related
description: Draft and audit Introduction and Related Work sections with grouped comparative synthesis matrices, literature-derived research gaps, verifiable contribution mapping, and zero hallucinated citations.
---

# Writing 08: Introduction & Related Work Writing

Draft logically cohesive Introduction and Related Work sections grounded strictly in supplied literature and actual method/experiment facts, moving from domain constraints to grouped comparative related work, literature-derived research gaps, and verifiable contributions. Supports English and Chinese manuscripts, numeric (`[1]`, `[R1]`) and author-year citations, and JSON / BibTeX (`.bib`) / Markdown (`.md`) reference inputs.

## When to Use

Use this skill whenever planning or drafting grounded Introduction and Related Work sections from supplied literature notes/BibTeX and actual project contributions.

## When NOT to Use

Do **NOT** trigger this skill when:
- No reference literature or `our_work` facts are supplied (report `missing_inputs`), or when the task only asks for Methods/Experiments drafting (`writing-09`) or prose polishing (`writing-02`).

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, supplied reference papers/notes (`.json`, `.bib`, or `.md`), and current paper method/results summary (`our_work`) under `/input/`.
- **Working directory:** `/app/work` (`synthesis_matrix.json`).
- **Deliverable:** `/app/output/result.json` (`introduction_text`, `related_work_text`, `synthesis_matrix`, `research_gaps`, `contributions`, `citation_map`, `case_id`, `output_contract`, `status`, `sources`, `uncertainty`, `change_records`).
- **Honest Failure / Partial Handling:** If no references and no `our_work` are provided, `plan_intro_related.py` refuses to fabricate citations, writes `status: "failed"` with `uncertainty` explaining `missing_inputs`, and exits `1`. Missing limitations or unaligned contributions produce `status: "partial"` with explicit `uncertainty` entries.

## 5-Step Workflow

### Step 1: Build Comparative Literature Synthesis Matrix
```bash
python3 /skills/weekly-skill/scripts/plan_intro_related.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Pass `--input <path>` to load an explicit `.json`, `.bib`, or `.md` literature file when not embedded in `case.json`. Groups supplied references along shared axes (`problem_setting`, `method_family`, `data_and_eval`, `limitation`) instead of chronological listing, preserves optional metadata (`authors`, `year`, `venue`, `conclusion`), and records candidate gaps & contributions.

### Step 2: Draft Introduction (4-Move Structure)
Write `introduction_text`: (1) concrete domain problem & technical constraints (`our_work.background` / `constraints`); (2) why existing routes fall short (referencing grouped limitations); (3) explicit research gap derived directly from cited limitations; (4) verifiable contributions matching supplied results without overclaiming.

### Step 3: Draft Grouped Comparative Related Work
Write `related_work_text`: organize literature by thematic/methodological groups, compare trade-offs across shared evaluation dimensions, and highlight how the present work addresses the gap.

### Step 4: Audit Citation Grounding & 4-Pillar Structure (`verify_intro_related.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_intro_related.py \
  --case-json /input/case.json \
  --matrix /app/work/synthesis_matrix.json \
  --result /app/output/result.json \
  --strict
```
Verifies every in-text citation (including multi-citations `[1, 2]` and author-year forms) maps to a supplied reference (0 hallucinated citations), validates `research_gaps[].derived_from_ref`, checks all 4 pillars, and under `--strict` fails on unsupported overclaim phrasing (EN/ZH) or unaligned contributions (`pending` / empty `evidence_anchor`).

### Step 5: `output_contract` & Case Question Completion, Then Finalize Audit Metadata
Inspect `task.md` and every key in `/input/case.json`'s `output_contract`; populate all declared keys without ungrounded citations or overclaims, record literature gaps in `uncertainty` and `change_records`, and re-run `verify_intro_related.py --strict` after any final edit.

## Dependencies, Scope & Limitations

- **Baseline runtime:** Python 3.9+ standard library only.
- **Limits:** Refuses to invent citations when inputs are missing; requires Step 2–3 agent prose refinement grounded strictly in `synthesis_matrix.json`.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
