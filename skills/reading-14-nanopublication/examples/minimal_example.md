# Illustrative Examples & Reusable 20-Claim Bank — Reading 14 Nanopublication

> **[ILLUSTRATIVE EXAMPLE ONLY]** All CLI runs, compact drafts, and 20 cross-disciplinary Nanopublication units below are reusable **illustrative examples** showing the Skill format (not formal benchmark answers).

## End-to-End `unit_id` Compilation Workflow

```bash
# Step 1: Adaptive ingest -> builds /app/work/corpus_index.json, reading_pack.md & status="in_progress" skeleton
python3 /skills/weekly-skill/scripts/nanopub_tool.py ingest \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output

# Optional (for large papers): batch-locate exact unit_ids by keyword/number
python3 /skills/weekly-skill/scripts/nanopub_tool.py locate \
  --index /app/work/corpus_index.json \
  --query "Compound A 64%"

# Optional (Mode B / candidate claim audit): 5-dimension diagnostics
python3 /skills/weekly-skill/scripts/nanopub_tool.py audit \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --out /app/work/audit_report.json

# Step 2-3: Write compact /app/work/draft_nanopubs.json, auto-trim minimal quotes, dedup-merge & export
python3 /skills/weekly-skill/scripts/nanopub_tool.py export \
  --draft /app/work/draft_nanopubs.json \
  --index /app/work/corpus_index.json \
  --case-json /input/case.json \
  --output-dir /app/output \
  --status completed

# Step 4: Zero-tolerance structural, verbatim, attribution, numeric & TriG audit
python3 /skills/weekly-skill/scripts/verify_nanopub.py \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --jsonld /app/output/nanopubs.jsonld \
  --trig /app/output/nanopubs.trig \
  --result /app/output/result.json \
  --strict
```

### Compact Draft Example (`/app/work/draft_nanopubs.json`) -> Auto-Hydrated by `export`
```json
{
  "case_id": "demo_chem_01",
  "nanopubs": [
    {
      "id": "NP_001",
      "unit_id": "U007",
      "quote_hint": "Under 300 K and pH 7.4, Compound A inhibits Enzyme B by 64%",
      "assertion": {
        "subject": "Compound A",
        "predicate": "inhibits",
        "canonical_relation": "inhibits",
        "object": "Enzyme B activity by 64%",
        "conditions": "300 K, pH 7.4",
        "polarity": "positive"
      },
      "owner": "paper_authors",
      "reported_by": "paper_authors",
      "transmission": "direct",
      "evidence_level": "E1_direct_explicit",
      "confidence": 0.94,
      "confidence_basis": "Directly measured enzyme inhibition percentage reported in Section 3.2."
    },
    {
      "id": "NP_002",
      "unit_id": "U007",
      "quote_hint": "whereas Smith et al. (2019) showed that Analog C does not inhibit Enzyme B.",
      "assertion": {
        "subject": "Analog C",
        "predicate": "inhibit",
        "canonical_relation": "inhibits",
        "object": "Enzyme B activity",
        "conditions": "300 K, pH 7.4",
        "polarity": "negative"
      },
      "owner": "Smith et al. (2019)",
      "reported_by": "paper_authors",
      "transmission": "secondary",
      "evidence_level": "E3_secondary_reported",
      "confidence": 0.80,
      "confidence_basis": "Secondary report cited in comparison clause; primary data not in current paper."
    }
  ],
  "output_contract_answers": {
    "summary": "Decomposed 2 contrast claims under 300 K, pH 7.4 separating direct empirical inhibition (NP_001) from secondary null report (NP_002)."
  }
}
```

---

## 20 Reusable Multi-Discipline Nanopublication Examples `[ILLUSTRATIVE EXAMPLE]`

1. **Quantum Physics — Direct Conditional Mechanism (`demonstrates` / `E1_direct_explicit`)**
   - `assertion`: `{"subject": "estimation of collective-spin amplitude r in CRSS", "predicate": "benefits", "canonical_relation": "demonstrates", "object": "critical metrological gain scaling as N^{-2/3} from enhanced susceptibility", "conditions": "near criticality r = 1", "polarity": "positive"}`
   - `provenance`: `{"unit_id": "U002", "location_type": "pdf_page", "page": 1, "section": "Abstract", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

2. **Quantum Physics — Compound Contrast Split Partner (`increases` / `E1_direct_explicit`)**
   - `assertion`: `{"subject": "estimation of intrinsic phase phi in CRSS", "predicate": "enhances", "canonical_relation": "increases", "object": "measurement sensitivity scaling as N^{-2/3} via suppressed quantum noise", "conditions": "near criticality r = 1", "polarity": "positive"}`
   - `provenance`: `{"unit_id": "U002", "location_type": "pdf_page", "page": 1, "section": "Abstract", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

3. **Quantum Physics — Negative Slowing-Down Absence (`increases` / `negative` / `E1_direct_explicit`)**
   - `assertion`: `{"subject": "steady-state preparation time of CRSS", "predicate": "increase", "canonical_relation": "increases", "object": "with particle number N at criticality", "conditions": "at criticality due to gap opening", "polarity": "negative"}`
   - `provenance`: `{"unit_id": "U031", "location_type": "pdf_page", "page": 4, "section": "CRSS and physical realizations", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

4. **Materials Science — Optical Witness Measurement (`measures` / `E1_direct_explicit`)**
   - `assertion`: `{"subject": "25 nm Te-on-GaAs witness cap", "predicate": "transmits", "canonical_relation": "measures", "object": "1.00 +/- 0.04 of bare GaAs substrate terahertz amplitude", "conditions": "0.2 to 1.5 THz", "polarity": "positive"}`
   - `provenance`: `{"unit_id": "U003", "location_type": "pdf_page", "page": 1, "section": "Abstract", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

5. **Materials Science — Secondary Literature Attribution (`decreases` / `E3_secondary_reported`)**
   - `assertion`: `{"subject": "6 nm Te cap", "predicate": "lowers", "canonical_relation": "decreases", "object": "sheet resistance of Bi_{2}Te_{3} film by ~200 ohm out of 1 kohm", "conditions": "none_explicit", "polarity": "positive"}`
   - `provenance`: `{"unit_id": "U011", "location_type": "pdf_page", "page": 2, "section": "I. INTRODUCTION", "owner": "Hoefer et al.", "reported_by": "paper_authors", "transmission": "secondary", "evidence_level": "E3_secondary_reported"}`

6. **Materials Science — Approximation Failure Boundary (`contradicts` / `E1_direct_explicit`)**
   - `assertion`: `{"subject": "cascaded independent Fabry-Perot factor approximation", "predicate": "contradicts", "canonical_relation": "contradicts", "object": "exact three-layer transfer-matrix transmission for adjacent thin cap and film", "conditions": "two adjacent thin films on time-gated substrate", "polarity": "positive"}`
   - `provenance`: `{"unit_id": "U004", "location_type": "pdf_page", "page": 1, "section": "Abstract", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

7. **Chemistry — Conditional Inhibition (`inhibits` / `E1_direct_explicit`)**
   - `assertion`: `{"subject": "Compound A", "predicate": "inhibits", "canonical_relation": "inhibits", "object": "Enzyme B catalytic activity by 64%", "conditions": "300 K, pH 7.4", "polarity": "positive"}`
   - `provenance`: `{"unit_id": "U020", "location_type": "pdf_page", "page": 3, "section": "3.2 Kinetic Assays", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

8. **Chemistry — Secondary Null Finding (`inhibits` / `negative` / `E3_secondary_reported`)**
   - `assertion`: `{"subject": "Analog C", "predicate": "inhibit", "canonical_relation": "inhibits", "object": "Enzyme B catalytic activity", "conditions": "300 K, pH 7.4", "polarity": "negative"}`
   - `provenance`: `{"unit_id": "U020", "location_type": "pdf_page", "page": 3, "section": "3.2 Kinetic Assays", "owner": "Smith et al. (2019)", "reported_by": "paper_authors", "transmission": "secondary", "evidence_level": "E3_secondary_reported"}`

9. **Catalysis — Domain-Specific Surface Reaction (`domain:anneals` / `E1_direct_explicit`)**
   - `assertion`: `{"subject": "Pt/CeO2 single-atom catalyst", "predicate": "catalyzes", "canonical_relation": "catalyzes", "object": "CO oxidation with 98% conversion", "conditions": "at 423 K under 1 bar", "polarity": "positive"}`
   - `provenance`: `{"unit_id": "U028", "location_type": "pdf_page", "page": 4, "section": "Results", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

10. **Structural Biology — Table/Figure Anchored Binding (`binds` / `E2_table_or_derived`)**
    - `assertion`: `{"subject": "small-molecule ligand L1", "predicate": "binds", "canonical_relation": "binds", "object": "allosteric pocket of kinase K2 with Kd = 14 nM", "conditions": "HEPES buffer, 298 K", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U036", "location_type": "pdf_page", "page": 5, "section": "Biophysical Characterization", "figure_table_refs": ["Fig. 2b"], "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E2_table_or_derived"}`

11. **RNA Inverse Design — Solve Rate Gain (`increases` / `E1_direct_explicit`)**
    - `assertion`: `{"subject": "KnitNet inference-time search", "predicate": "increases", "canonical_relation": "increases", "object": "exact secondary-structure solve rates by 21 percentage points over continued sampling", "conditions": "across five secondary-structure benchmarks with 70% less time-to-solve", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U001", "location_type": "pdf_page", "page": 1, "section": "ABSTRACT", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

12. **RNA Inverse Design — Direct Baseline Comparison (`outperforms` / `E1_direct_explicit`)**
    - `assertion`: `{"subject": "KnitNet search", "predicate": "outperforms", "canonical_relation": "outperforms", "object": "target-specific RL (Hu et al., 2026) in 3D structural self-consistency by 7.8% while 39.3% faster", "conditions": "on PDB-derived 3D RNA benchmarks", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U014", "location_type": "pdf_page", "page": 3, "section": "1 INTRODUCTION", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

13. **Machine Learning (JATS `paragraph_id` Source) — Benchmark Score (`achieves` / `E1_direct_explicit`)**
    - `assertion`: `{"subject": "GraphSAGE", "predicate": "outperforms", "canonical_relation": "outperforms", "object": "GCN on PPI inductive node classification", "conditions": "on PPI benchmark", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U005", "source_id": "S1", "location_type": "paragraph_id", "paragraph_id": "sec4_p2", "section": "4 Experiments", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

14. **Machine Learning (Transformer) — Table-Anchored Quantitative Claim (`achieves` / `E2_table_or_derived`)**
    - `assertion`: `{"subject": "Transformer (big)", "predicate": "achieves", "canonical_relation": "achieves", "object": "28.4 BLEU on WMT 2014 English-to-German translation", "conditions": "Table 2 benchmark split", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U052", "location_type": "pdf_page", "page": 8, "section": "6.1 Machine Translation", "figure_table_refs": ["Table 2"], "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E2_table_or_derived"}`

15. **Machine Learning (Transformer) — Non-Negated Object Modifier (`outperforms` / `E1_direct_explicit`)**
    - `assertion`: `{"subject": "scaled dot-product attention", "predicate": "outperforms", "canonical_relation": "outperforms", "object": "dot-product attention without scaling for large d_{k}", "conditions": "for large values of d_{k}", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U022", "location_type": "pdf_page", "page": 4, "section": "3.2.1 Scaled Dot-Product Attention", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

16. **Machine Learning (LoRA) — Parameter & Memory Reduction (`decreases` / `E1_direct_explicit`)**
    - `assertion`: `{"subject": "LoRA adaptation", "predicate": "reduces", "canonical_relation": "decreases", "object": "trainable parameters by 10,000x and GPU memory by 3x relative to Adam fine-tuning", "conditions": "on GPT-3 175B", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U001", "location_type": "pdf_page", "page": 1, "section": "ABSTRACT", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

17. **Speculative Hypothesis Preserved Honestly (`enables` / `E4_speculative`)**
    - `assertion`: `{"subject": "low-rank adaptation subspaces", "predicate": "may enable", "canonical_relation": "enables", "object": "multi-task weight hot-swapping across edge accelerators", "conditions": "proposed in Discussion (untested empirically)", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U068", "location_type": "pdf_page", "page": 11, "section": "7 Discussion", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E4_speculative", "confidence": 0.45, "confidence_basis": "Hedged future capability proposed in Discussion without empirical benchmark in this paper."}`

18. **Biomedical / Clinical — Statistical Association (`correlates_with` / `E2_table_or_derived`)**
    - `assertion`: `{"subject": "elevated baseline serum IL-6 (>12 pg/mL)", "predicate": "correlates", "canonical_relation": "correlates_with", "object": "higher 28-day ICU mortality (HR = 2.14, p = 0.004)", "conditions": "sepsis cohort (n = 312)", "polarity": "positive"}`
    - `provenance`: `{"unit_id": "U041", "location_type": "pdf_page", "page": 6, "section": "3.3 Survival Analysis", "figure_table_refs": ["Table 3"], "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E2_table_or_derived"}`

19. **Chinese Humanities / History of Science — Cross-Page Unit Pair (`causes` / `E1_direct_explicit`)**
    - `assertion`: `{"subject": "12世纪中叶阿伯拉尔等哲人将逻辑学/辩证法应用于神圣事务", "predicate": "导致", "canonical_relation": "causes", "object": "一种作为辩证论述题材的新学科“神学”的创立", "conditions": "在12世纪中叶", "polarity": "positive"}`
    - `provenance`: `{"unit_id": ["U015", "U016"], "location_type": "pdf_page", "page": [3, 4], "section": "二 近代科学的中世纪理性主义基础", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"}`

20. **Chinese Catalysis — Bilingual Secondary Negative Contrast (`increases` / `negative` / `E3_secondary_reported`)**
    - `assertion`: `{"subject": "催化剂B", "predicate": "提高", "canonical_relation": "increases", "object": "目标反应速率", "conditions": "在300 K条件下", "polarity": "negative"}`
    - `provenance`: `{"unit_id": "U008", "location_type": "pdf_page", "page": 2, "section": "2.1 催化活性对比", "owner": "Zhang等(2022)", "reported_by": "paper_authors", "transmission": "secondary", "evidence_level": "E3_secondary_reported"}`
