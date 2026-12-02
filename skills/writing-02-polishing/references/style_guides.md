# Academic Register Style Guides — Writing 02 Polishing

## 1. Five Target Registers

1. **`journal_article`**
   - Tone: Objective third-person or restrained first-person plural ("we"); avoid informal contractions (`doesn't` -> `does not`), hype (`revolutionary`, `first ever`), and exclamation marks.
   - Tense discipline: Present tense for established facts/theorems and figure/table pointers (`Figure 1 shows`); past tense for specific experimental steps and obtained results (`We trained...`, `Accuracy reached...`).
   - Units & numbers: Consistent SI units, single space between value and unit (`50 mg/mL`, no space before `%`), uniform US or UK spelling throughout.

2. **`thesis`**
   - Tone: Formal, pedagogical, and explicit in section signposting (`Section 3.2 introduces...`).
   - Terminology: Define every domain acronym on first appearance (`Full Name (ACR)`) and maintain strict cross-chapter term consistency.

3. **`grant_proposal`**
   - Tone: Clear, confident, milestone-oriented, and persuasive without making unsupported guarantees (`aims to`, `is expected to`, `preliminary results suggest` rather than `guarantees` or `proves`).
   - Structure: Highlight feasibility, measurable deliverables, and risk mitigation cleanly.

4. **`rebuttal`**
   - Tone: Polite, constructive, non-defensive, and evidence-first (`We thank the reviewer for raising this point. In Section 4.1 (p. 7), we now clarify...`).
   - Anchoring: Explicitly cite exact sections, tables, figures, and line/page locations of manuscript revisions without altering quantitative claims.

5. **`abstract`**
   - Structure: High information density following `Context -> Gap -> Method -> Quantitative Result -> Scope/Limitation` within the target word limit.
   - Conciseness: Cut meta-discourse (`In this paper, we...`) and undefined acronyms.

## 2. Chinglish & Literal-Translation Avoidance (中英表达质量)

| Pattern | Typical Chinglish / Literal Draft | Preferred Academic Revision |
|---|---|---|
| Formulaic opener | `With the rapid development of deep learning, ...` | `Deep learning has become central to...` or direct gap statement |
| Self-referential filler | `In our paper, we propose a new method to...` | `We propose a method that...` |
| Heavy nominalization | `We make an analysis of the error and give an improvement to speed.` | `We analyze the error and improve runtime speed.` |
| Connector spam | `Moreover, ... Furthermore, ... In addition, ...` on consecutive sentences | Retain connectors only at genuine logical pivots (`However`, `In contrast`) |
| Topic-comment subject | `For Catalyst A, it improves yield by 12%.` | `Catalyst A improves yield by 12%.` |
| Chinese literal phrasing | `实验数据表明了一个显著的提升在准确率方面。` | `实验结果表明准确率显著提升。` |

## 3. Semantic Preservation Red Lines

- **Never** turn correlation (`associated with`, `correlated with`, `相关`) into causation (`causes`, `leads to`, `导致`).
- **Never** escalate weak hedging (`may`, `suggests`, `可能`, `提示`) into certainty (`proves`, `demonstrates`, `充分证明`, `绝对`).
- **Never** drop or silently change numbers, percentages, p-values, units, formulas, citations, or figure/table/equation references.
