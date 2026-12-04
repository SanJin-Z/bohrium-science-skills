# Writing Rubric — Introduction & Related Work (`writing-08`)

## 1. Swales CARS 4-Move Structure (Introduction)

1. **Move 1 — Concrete Domain Problem & Constraints (立得住):**
   - Open with specific domain mechanics, problem formulation, and operational bottlenecks (e.g., *"Multi-column layouts and merged table cells cause linear PDF extractors to scramble reading order"*).
   - Avoid generic filler openings (`"In recent years, X has attracted widespread attention..."`, `"近年来，X受到了广泛关注..."`).
2. **Move 2 — Grouped Limitations of Existing Routes (分得清):**
   - Summarize what prior families achieve AND where each family breaks down under concrete conditions (`applicability` vs. `limitation`).
3. **Move 3 — Literature-Derived Research Gap (说得实):**
   - Derive each gap (`GAP_01`, `GAP_02`, ...) directly from cited prior limitations (`derived_from_ref` / `derived_from_refs`).
   - Clearly label author syntheses bridging multiple papers as `[Author Judgment]` or `作者判断` when not directly stated by a single source.
4. **Move 4 — Verifiable Contributions (对得上):**
   - State concrete method/evaluation contributions paired 1:1 with real anchors (`Section 3.2`, `Table 2`, `Fig. 3`, `supplied_our_work`) and bounded scope (no unverified absolutes).

## 2. Grouped Comparative Related Work Template

Organize Related Work by **methodological family / problem dimension** rather than chronological per-paper paragraphs:

| Dimension | What to Include |
|---|---|
| `problem_setting` | Task formulation, input assumptions, target domain |
| `method_family` | Shared algorithmic or experimental paradigm |
| `data_and_eval` | Datasets, benchmarks, evaluation metrics |
| `applicability` | Regimes where the approach works reliably |
| `limitation` | Failure modes, scaling bottlenecks, or unaddressed scenarios |

End Related Work with a **Comparative Synthesis & Gap Alignment** subsection explicitly contrasting trade-offs across groups (`whereas`, `in contrast`, `相比之下`, `然而`) and showing how the current work addresses the derived gaps.

## 3. Cliché & Overclaim Guardrail Table

| Category | Avoid (Blocked or Warned) | Replace With (Grounded) |
|---|---|---|
| Empty Cliché (`warning`) | `近年来X受到了广泛关注` / `In recent years, X has become a hot topic` | State the concrete technical bottleneck and why existing constraints matter now |
| Hard Overclaim (`strict_error`) | `first ever`, `outperforms all prior`, `solves completely`, `填补国内外空白`, `完美解决`, `首次彻底解决` | `under the evaluated setting, improves over baselines [1, 2] by ...` |
| Soft Hype (`warning`) | `unprecedented`, `groundbreaking`, `revolutionary`, `突破性` | Precise empirical delta or structural capability (`Table 2`) |
