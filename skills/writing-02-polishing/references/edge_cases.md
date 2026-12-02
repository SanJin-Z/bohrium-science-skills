# Edge Cases — Writing 02 Academic Language Polishing

1. **Hedging, Quantifiers, Conditions & Correlation vs. Causation:**
   - Never upgrade `may`/`suggests`/`可能`/`提示` to `proves`/`demonstrates`/`充分证明`/`绝对` (note: physical terms like `绝对误差` or `绝对温度` are preserved as non-hedging nouns).
   - Never escalate quantifiers (`some`/`most`/`部分` -> `all`/`every`/`所有`; idioms like `in all likelihood` and `完全图` are exempted).
   - Never drop explicit conditional/scope restrictions (`if`, `unless`, `under ... conditions`, `在……条件下`); shifting `If X` -> `When X` keeps a scope cue with at most a soft warning if reworded cleanly.
   - Never shift `associated with`/`correlated with`/`相关` into `causes`/`leads to`/`导致` (note: Chinese compounds like `相关工作` or `相关参数` are excluded from false correlation alarms).
2. **Data, Units, Formulas & Typography Normalization:**
   - Numbers, signs (`-5.2`), scientific notation (`3e-4`), units (`50 mg/mL`, `300 K`), p-values, LaTeX math (`$...$`, `$$...$$`), and citations must keep exact meaning.
   - Safe formatting normalizations are permitted by `verify_polish.py`: `1000` <-> `1,000`, `20 %` <-> `20%`, `p < .05` <-> `p < 0.05`, `[1,2]` <-> `[1, 2]`, `Fig. 1` <-> `Figure 1`, `Eq. (2)` <-> `Equation 2`, `um` <-> `μm`, and APA bare integers `1`–`9` <-> `one`–`nine`.
3. **Negation & Idiomatic Compounds:**
   - Contraction expansion (`doesn't` -> `does not`) and lexical negative equivalence (`does not have` -> `lacks`, `is not significant` -> `is insignificant`) are safe; real polarity flips fail verification.
   - Non-negation idioms (`not only`, `without loss of generality`, Chinese `未来`, `不断`, `不同`, `不可避免`) are masked so legitimate rewrites (e.g., `未来` -> `后续`) do not trigger false alarms.
4. **Acronyms, Headings & Locked Glossaries:**
   - ALL-CAPS structural headings (`METHODS`, `RESULTS`), Roman numerals (`Section III`), LaTeX keys, URLs, and universal scientific acronyms (`ANOVA`, `MRI`, `DFT`, `CNN`) are exempted from undefined-acronym errors; novel domain acronyms (`XYZQ`) still require `Full Name (ACR)` definition under `--strict`.
   - Glossary conflicts and locked-term violations fail verification.
5. **Input Robustness & Idempotence:**
   - Supports `.md`, `.txt`, `.tex`, `.docx`, UTF-8/UTF-16/GB18030 decoding (logging `encoding_anomaly`), mixed CJK/Japanese flagging, and defaults unspecified register to `journal_article` with an explicit `uncertainty` notice.
   - Re-running `prepare_polish.py` on unchanged input is deterministic and idempotent; always run `prepare_polish.py --mode sync` after editing `edits[]` so `polished_text` stays synchronized.
