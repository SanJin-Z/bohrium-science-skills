# Bohrium Campus Challenge (ZZU Station · Period 1) — Contract Matrix

> Generated from downloaded official task specs (`tasks/product-arena-*/{challenge.json,task.md}`).
> Note: `interface-example`, `execution-contract`, `environment/resources.yaml`, and `scientific-tools-provenance` are Harbor container runtime resources (injected inside the evaluation container, not publicly downloadable via CLI/API).

## 1. Shared Harbor Runtime Contract (All 10 Challenges)

- **Submission target inside container:** `/app/submission/SKILL.md` + required UTF-8 text resources (installed by evaluator under `/skills/weekly-skill`).
- **Bundle limits:**
  - Must include `SKILL.md` with valid YAML frontmatter (`name`, `description`).
  - At most **50 UTF-8 text files**, **500 KB** per file, **2 MB** total, **no symlinks**.
  - Do **not** submit prepared answers, formal test outputs, or hidden whiteboards.
- **Runtime I/O contract (inside Harbor container):**
  - Inputs: `/input/case.json` and `task.md` (and `environment/resources.yaml` if present). PDF parsing receives the actual PDF without a pre-extracted answer layer.
  - Working directory: `/app/work`
  - Final output directory: `/app/output/`, including `/app/output/result.json` preserving `case_id` and all original `output_contract` fields from `/input/case.json`, plus honest `status`, `sources`, `uncertainty`, and `change_records`.
  - Editable Office/slide/diagram artifacts (if any) must also include real rendered PDF/PNG previews.
- **Execution & grading conditions:**
  - Harness: `Official DeepSeek Harness` comparing Base Agent vs. Skill-loaded Agent on **3 fixed hidden cases** (3 repetitions per condition).
  - Budget per run: **64 model requests**, **900 seconds**, **16,384 tokens** per response (including reasoning).
  - Trace gate: valid native JSONL trace required (`playground submit ... --trace ...`); `harbor_x_trace_gate30_full70_v2` (trace < 30 zeroes score; trace >= 70 unlocks full reward).
  - Contest round limit: **10 scored submissions per challenge**.
- **Shared 100-point rubric:**
  - Actual Effectiveness (`40`: Completion `15`, Correctness `15`, Completeness `5`, Verifiability `5`)
  - Usage Gain (`25`: Quality Gain `15`, Efficiency Gain `5`, Verifiable Gain `5`)
  - Innovation Gain (`15`: New Capability `5`, Method Improvement `5`, Innovation Evidence `5`)
  - Reliable Experience (`10`: Invocation/Usability `3`, Stability `4`, Exception Handling `3`)
  - Ecosystem Contribution (`10`: Docs `3`, Reusability `4`, Sharing Value `3`)
- **Declared runtime resource tags (discover dynamically at runtime):**
  `interface-example`, `execution-contract`, `scientific-python`, `scientific-tools-provenance`, `official-deepseek-harness`, `pdf-text-tool`, `pdf-render-tool`, `ocr-tool`, `latex-compiler`, `office-renderer`, `browser-automation`, `font-discovery`.

---

## 2. Period 1 Challenges (10 Total)

| # | Challenge ID (slug) | Title | ARMI ID | GitHub +5 Bonus (`GITHUB_URL.txt`) | Core Breakthrough Directions | Skill Folder |
|---|---|---|---|---|---|---|
| 1 | `product-arena-08-3027d350` | 阅读01｜文献文档解析 | `ARMI:2611.000030v14` | **Yes (+5)** | Multi-column reading order, complex/merged/multi-page tables, section hierarchy, formulas & special symbols, scanned PDF OCR | `skills/reading-01-doc-parsing` |
| 2 | `product-arena-01-5a9928c1` | 阅读03｜文献翻译 | `ARMI:2611.000023v6` | **Yes (+5)** | Terminology glossary lock, long-document segmented translation, bilingual paragraph alignment, numerical/unit/formula/negation verification | `skills/reading-03-translation` |
| 3 | `product-arena-06-6d8cf72b` | 阅读10｜文献总结与结构化笔记 | `ARMI:2611.000028v6` | **Yes (+5)** | Section-aligned summaries, structured paper cards, knowledge-point extraction, exact section/page/figure anchors, reusable templates | `skills/reading-10-structured-notes` |
| 4 | `product-arena-09-0e8befd4` | 阅读14｜Nanopublication | `ARMI:2611.000031v6` | **Yes (+5)** | Atomic verifiable assertions, minimal sufficient evidence binding + location, provenance metadata, quality/over-broadness checks | `skills/reading-14-nanopublication` |
| 5 | `product-arena-10-760d1a0b` | 阅读15｜文献知识图谱构建 | `ARMI:2611.000032v6` | **Yes (+5)** | Grounded entity extraction, alias/abbreviation alignment, evidence-backed relation extraction, >=3 real queries, incremental updates | `skills/reading-15-knowledge-graph` |
| 6 | `product-arena-02-7051d92d` | 写作02｜学术语言润色 | `ARMI:2611.000024v5` | No (100 max) | Grammar/syntax fixes, full-text terminology consistency, academic register, semantic/hedging preservation (minimal edit), Chinglish/C2E phrasing | `skills/writing-02-polishing` |
| 7 | `product-arena-03-429cc14d` | 写作04｜参考文献与引用管理 | `ARMI:2611.000025v5` | No (100 max) | Claim-to-citation insertion, renumbering & cross-ref sync, deduplication/merging, format conversion (BibTeX/RIS/GB-T 7714/APA), provenance check | `skills/writing-04-citations` |
| 8 | `product-arena-04-4b82ad21` | 写作08｜引言与相关工作写作 | `ARMI:2611.000026v5` | No (100 max) | Research background, grouped comparative related work, literature-derived research gap, verifiable contribution claims, citation coverage | `skills/writing-08-intro-related` |
| 9 | `product-arena-05-64faa4a2` | 写作09｜方法与实验章节写作 | `ARMI:2611.000027v5` | No (100 max) | Executable method steps, train/val/test setup, parameter table with units & code/log sources, dataset splits, fair baselines, reproducibility & limits | `skills/writing-09-methods-exp` |
| 10 | `product-arena-07-865de7e4` | 写作13｜LaTeX 写作与编译 | `ARMI:2611.000029v5` | No (100 max) | `.tex` modularity & packages, multi-line math & symbols, wide/complex tables & floats, `\cite`/`\ref`/`.bib` convergence, template migration, build error repair | `skills/writing-13-latex` |
