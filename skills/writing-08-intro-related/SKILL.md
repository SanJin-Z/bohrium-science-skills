---
name: writing-08-intro-related
description: Draft and audit Introduction and Related Work sections with grouped comparative synthesis matrices, literature-derived research gaps, verifiable contribution mapping, and zero hallucinated citations.
---

# Writing 08: Introduction & Related Work Writing

Draft logically cohesive Introduction and Related Work sections grounded strictly in supplied literature and actual method/experiment facts, moving from domain constraints to grouped comparative related work, literature-derived research gaps, and verifiable contributions.

## Runtime Contract & Budget Discipline

- **Inputs:** `/input/case.json`, `task.md`, supplied reference papers/notes, and current paper method/results summary under `/input/`.
- **Working directory:** `/app/work` (`synthesis_matrix.json`).
- **Deliverable:** `/app/output/result.json` (`introduction_text`, `related_work_text`, `synthesis_matrix`, `research_gaps`, `contributions`, `citation_map`, `case_id`, `output_contract`, `status`, `sources`, `uncertainty`, `change_records`).

## 5-Step Workflow

### Step 1: Build Comparative Literature Synthesis Matrix
```bash
python3 /skills/weekly-skill/scripts/plan_intro_related.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output
```
Groups supplied references along shared axes (`problem_setting`, `method_family`, `data_and_eval`, `limitations`) instead of chronological listing, and records candidate gaps & contributions.

### Step 2: Draft Introduction (4-Move Structure)
Write `introduction_text`: (1) concrete domain problem & technical constraints; (2) why existing routes fall short (referencing grouped limitations); (3) explicit research gap derived directly from cited limitations; (4) verifiable contributions matching supplied results without overclaiming.

### Step 3: Draft Grouped Comparative Related Work
Write `related_work_text`: organize literature by thematic/methodological groups, compare trade-offs across shared evaluation dimensions, and highlight how the present work addresses the gap.

### Step 4: Audit Citation Grounding & 4-Pillar Structure (`verify_intro_related.py`)
```bash
python3 /skills/weekly-skill/scripts/verify_intro_related.py \
  --case-json /input/case.json \
  --matrix /app/work/synthesis_matrix.json \
  --result /app/output/result.json
```
Verifies every in-text citation maps to a supplied reference (0 hallucinated citations), checks all 4 pillars, and flags unsupported comparative or contribution claims.

### Step 5: Finalize Audit Metadata
Record any literature gaps or unverified citation details in `uncertainty` and update `change_records`.

## References
- [references/schema_dict.md](references/schema_dict.md)
- [references/edge_cases.md](references/edge_cases.md)
- [examples/minimal_example.md](examples/minimal_example.md)
