# Illustrative Examples & Reusable 20-Claim Bank — Reading 14 Nanopublication

> **Note:** All CLI invocations and 20 Nanopublication examples below are **illustrative examples only** (not formal test outputs).

## End-to-End CLI Workflow
```bash
# Step 1: Extract pages, pubinfo, sections, and atomic candidate nanopubs
python3 /skills/weekly-skill/scripts/build_nanopub.py \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output

# Step 2-3: Refine result.json (split compound claims, verify attribution/conditions, fill output_contract)
# Step 4: Re-sync JSON-LD & TriG and run strict verification
python3 /skills/weekly-skill/scripts/build_nanopub.py \
  --sync-from-result /app/output/result.json \
  --output-dir /app/output

python3 /skills/weekly-skill/scripts/verify_nanopub.py \
  --case-json /input/case.json \
  --pages-json /app/work/source_pages.json \
  --jsonld /app/output/nanopubs.jsonld \
  --trig /app/output/nanopubs.trig \
  --result /app/output/result.json \
  --strict
```

---

## 20 Reusable Multi-Discipline Nanopublication Examples

1. **Quantum Physics — Direct Conditional Mechanism (`demonstrates`)**
   - `assertion`: `{"subject": "estimation of collective-spin amplitude r in CRSS", "predicate": "benefits", "canonical_relation": "demonstrates", "object": "critical metrological gain scaling as N^{-2/3} from enhanced susceptibility", "conditions": "near criticality r = 1", "polarity": "positive"}`
   - `provenance`: `{"page": 1, "section": "Abstract", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

2. **Quantum Physics — Compound Contrast Split Partner (`increases` / `scales_with`)**
   - `assertion`: `{"subject": "estimation of intrinsic phase phi in CRSS", "predicate": "enhances", "canonical_relation": "increases", "object": "measurement sensitivity scaling as N^{-2/3} via suppressed quantum noise without enhanced response", "conditions": "near criticality r = 1", "polarity": "positive"}`
   - `provenance`: `{"page": 1, "section": "Abstract", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`
   - *Note:* Use `scales_with` when isolating the quantitative scaling law (`"estimation error"` `scales_with` `"N^{-2/3}"`), and use `domain:<snake_case_relation>` (e.g., `domain:anneals`, `domain:phosphorylates`) for domain-specific verbs outside the 29 core ontology relations.

3. **Quantum Physics — Negative Slowing-Down Absence (`requires` / `negative`)**
   - `assertion`: `{"subject": "steady-state preparation time of CRSS", "predicate": "increase", "canonical_relation": "increases", "object": "with particle number N at criticality", "conditions": "at criticality due to gap opening", "polarity": "negative"}`
   - `provenance`: `{"page": 4, "section": "CRSS and physical realizations", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

4. **Materials Science — Optical Witness Measurement (`measures`)**
   - `assertion`: `{"subject": "25 nm Te-on-GaAs witness cap", "predicate": "transmits", "canonical_relation": "measures", "object": "1.00 +/- 0.04 of bare GaAs substrate terahertz amplitude", "conditions": "between 0.2 and 1.5 THz", "polarity": "positive"}`
   - `provenance`: `{"page": 1, "section": "Abstract", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

5. **Materials Science — Secondary Literature Attribution (`decreases`)**
   - `assertion`: `{"subject": "6 nm Te cap", "predicate": "lowers", "canonical_relation": "decreases", "object": "sheet resistance of an intrinsically insulating Bi_{2}Te_{3} film by ~200 ohm out of 1 kohm", "conditions": "none_explicit", "polarity": "positive"}`
   - `provenance`: `{"page": 2, "section": "I. INTRODUCTION", "evidence_type": "reported_literature", "owner": "Hoefer et al.", "reported_by": "paper_authors", "transmission": "secondary"}`

6. **Materials Science — Approximation Failure Boundary (`contradicts`)**
   - `assertion`: `{"subject": "cascaded independent Fabry-Perot factor approximation", "predicate": "contradicts", "canonical_relation": "contradicts", "object": "exact three-layer transfer-matrix transmission for adjacent thin cap and film", "conditions": "two adjacent thin films on time-gated substrate", "polarity": "positive"}`
   - `provenance`: `{"page": 1, "section": "Abstract", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

7. **Chemistry — Conditional Inhibition (`inhibits`)**
   - `assertion`: `{"subject": "Compound A", "predicate": "inhibits", "canonical_relation": "inhibits", "object": "Enzyme B catalytic activity by 64%", "conditions": "Under 300 K and pH 7.4", "polarity": "positive"}`
   - `provenance`: `{"page": 3, "section": "3.2 Kinetic Assays", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

8. **Chemistry — Secondary Null Finding (`inhibits` / `negative`)**
   - `assertion`: `{"subject": "Analog C", "predicate": "inhibit", "canonical_relation": "inhibits", "object": "Enzyme B catalytic activity", "conditions": "Under 300 K and pH 7.4", "polarity": "negative"}`
   - `provenance`: `{"page": 3, "section": "3.2 Kinetic Assays", "evidence_type": "reported_literature", "owner": "Smith et al. (2019)", "reported_by": "paper_authors", "transmission": "secondary"}`

9. **Catalysis — Surface Active-Site Catalysis (`catalyzes`)**
   - `assertion`: `{"subject": "Pt/CeO2 single-atom catalyst", "predicate": "catalyzes", "canonical_relation": "catalyzes", "object": "CO oxidation with 98% conversion", "conditions": "at 423 K under 1 bar", "polarity": "positive"}`
   - `provenance`: `{"page": 4, "section": "Results", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

10. **Structural Biology — Molecular Binding (`binds`)**
    - `assertion`: `{"subject": "small-molecule ligand L1", "predicate": "binds", "canonical_relation": "binds", "object": "allosteric pocket of kinase K2 with Kd = 14 nM", "conditions": "in HEPES buffer at 298 K", "polarity": "positive"}`
    - `provenance`: `{"page": 5, "section": "Biophysical Characterization", "evidence_type": "table_or_figure_anchored", "figure_table_refs": ["Fig. 2b"], "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

11. **RNA Inverse Design — Multi-Benchmark Solve Rate Gain (`increases`)**
    - `assertion`: `{"subject": "KnitNet inference-time search", "predicate": "increases", "canonical_relation": "increases", "object": "exact secondary-structure solve rates by 21 percentage points over continued sampling", "conditions": "across five secondary-structure benchmarks with 70% less time-to-solve", "polarity": "positive"}`
    - `provenance`: `{"page": 1, "section": "ABSTRACT", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

12. **RNA Inverse Design — Direct Baseline Comparison (`outperforms`)**
    - `assertion`: `{"subject": "KnitNet search", "predicate": "outperforms", "canonical_relation": "outperforms", "object": "target-specific RL (Hu et al., 2026) in 3D structural self-consistency by 7.8% while 39.3% faster", "conditions": "on PDB-derived 3D RNA benchmarks", "polarity": "positive"}`
    - `provenance`: `{"page": 3, "section": "1 INTRODUCTION", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

13. **RNA Inverse Design — Pseudoknot Benchmark Coverage (`achieves`)**
    - `assertion`: `{"subject": "KnitNet", "predicate": "achieves", "canonical_relation": "achieves", "object": "57/57 exact computational matches in individual runs (56.3/57 mean over 3 seeds)", "conditions": "on OpenKnot57", "polarity": "positive"}`
    - `provenance`: `{"page": 2, "section": "1 INTRODUCTION", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

14. **Machine Learning (Transformer) — Table-Anchored Quantitative Claim (`achieves`)**
    - `assertion`: `{"subject": "Transformer (big)", "predicate": "achieves", "canonical_relation": "achieves", "object": "28.4 BLEU on WMT 2014 English-to-German translation", "conditions": "reported in Table 2", "polarity": "positive"}`
    - `provenance`: `{"page": 8, "section": "6.1 Machine Translation", "evidence_type": "table_or_figure_anchored", "figure_table_refs": ["Table 2"], "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

15. **Machine Learning (Transformer) — Non-Negated Modifier Preserved (`outperforms`)**
    - `assertion`: `{"subject": "scaled dot-product attention", "predicate": "outperforms", "canonical_relation": "outperforms", "object": "dot-product attention without scaling for larger values of d_{k}", "conditions": "for large values of d_{k}", "polarity": "positive"}`
    - `provenance`: `{"page": 4, "section": "3.2.1 Scaled Dot-Product Attention", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

16. **Machine Learning (LoRA) — Parameter & Memory Reduction (`decreases`)**
    - `assertion`: `{"subject": "LoRA adaptation", "predicate": "reduces", "canonical_relation": "decreases", "object": "trainable parameters by 10,000x and GPU memory requirement by 3x relative to Adam fine-tuning", "conditions": "on GPT-3 175B", "polarity": "positive"}`
    - `provenance`: `{"page": 1, "section": "ABSTRACT", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

17. **Machine Learning (LoRA) — Secondary Prior Hypothesis (`demonstrates`)**
    - `assertion`: `{"subject": "learned over-parametrized language models", "predicate": "show", "canonical_relation": "demonstrates", "object": "residence on a low intrinsic dimension during adaptation", "conditions": "none_explicit", "polarity": "positive"}`
    - `provenance`: `{"page": 2, "section": "1 INTRODUCTION", "evidence_type": "reported_literature", "owner": "Aghajanyan et al. (2020)", "reported_by": "paper_authors", "transmission": "secondary"}`

18. **Biomedical / Clinical — Statistical Association (`correlates_with`)**
    - `assertion`: `{"subject": "elevated baseline serum IL-6 (>12 pg/mL)", "predicate": "correlates", "canonical_relation": "correlates_with", "object": "higher 28-day ICU mortality (HR = 2.14, p = 0.004)", "conditions": "in sepsis cohort (n = 312)", "polarity": "positive"}`
    - `provenance`: `{"page": 6, "section": "3.3 Survival Analysis", "evidence_type": "table_or_figure_anchored", "figure_table_refs": ["Table 3"], "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

19. **Chinese Humanities / History of Science — Causation (`causes`)**
    - `assertion`: `{"subject": "12世纪中叶阿伯拉尔等哲人将逻辑学/辩证法应用于神圣事务", "predicate": "导致", "canonical_relation": "causes", "object": "一种作为辩证论述题材的新学科“神学”的创立", "conditions": "在12世纪中叶", "polarity": "positive"}`
    - `provenance`: `{"page": 3, "section": "二 近代科学的中世纪理性主义基础", "evidence_type": "direct_empirical", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}`

20. **Chinese Catalysis — Bilingual Secondary Negative Contrast (`increases` / `negative`)**
    - `assertion`: `{"subject": "催化剂B", "predicate": "提高", "canonical_relation": "increases", "object": "目标反应速率", "conditions": "在300 K条件下", "polarity": "negative"}`
    - `provenance`: `{"page": 2, "section": "2.1 催化活性对比", "evidence_type": "reported_literature", "owner": "Zhang等(2022)", "reported_by": "paper_authors", "transmission": "secondary"}`
