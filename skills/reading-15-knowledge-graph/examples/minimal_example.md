# Illustrative Examples & Reference Dual-Paper JATS+XML Workflow — Reading 15

> **[ILLUSTRATIVE EXAMPLE ONLY]** All CLI commands, draft JSONs, merge decisions, and query outputs below are **illustrative examples** (not formal case answers).

## 6-Step `kg_tool.py` + `verify_kg.py` Workflow

```bash
# Step 0-1: Read /input/case.json & task.md, then ingest manifest + primary/secondary materials + scoped XML formula diff
python3 -B /skills/weekly-skill/scripts/kg_tool.py ingest \
  --case-json /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output

# Step 2-3: Write compact per-paper drafts (kg_S1.json, kg_S2.json), run audit radar, apply merge decisions
python3 -B /skills/weekly-skill/scripts/kg_tool.py merge \
  --base /app/work/kg_S1.json \
  --incoming /app/work/kg_S2.json \
  --index /app/work/corpus_index.json \
  --audit

python3 -B /skills/weekly-skill/scripts/kg_tool.py merge \
  --base /app/work/kg_S1.json \
  --incoming /app/work/kg_S2.json \
  --decisions /app/work/merge_decisions.json \
  --index /app/work/corpus_index.json \
  --out /app/output/knowledge_graph.json

# Step 4-5: Execute >=3 real graph queries, export GraphML + result.json, and run self-verifying strict check
python3 -B /skills/weekly-skill/scripts/kg_tool.py query \
  --kg /app/output/knowledge_graph.json \
  --spec /app/work/queries_spec.json \
  --update-kg

python3 -B /skills/weekly-skill/scripts/kg_tool.py export \
  --kg /app/output/knowledge_graph.json \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --output-dir /app/output \
  --status completed

python3 -B /skills/weekly-skill/scripts/verify_kg.py \
  --case-json /input/case.json \
  --index /app/work/corpus_index.json \
  --kg /app/output/knowledge_graph.json \
  --result /app/output/result.json \
  --graphml /app/output/knowledge_graph.graphml \
  --strict \
  --write-verification
```

## Reference Dual-Paper Draft + Merge + Query Example `[ILLUSTRATIVE EXAMPLE]`

### Paper 1 Draft (`/app/work/kg_S1.json`)
```json
{
  "source_id": "paper_primary",
  "nodes": [
    {"id": "P1_N1", "label": "GraphSAGE", "entity_type": "method", "aliases": ["GraphSAGE"], "unit_id": "U001"},
    {"id": "P1_N2", "label": "GCN", "entity_type": "method", "aliases": ["GCN"], "unit_id": "U001"},
    {"id": "P1_N3", "label": "PPI [S1: inductive]", "entity_type": "dataset_or_benchmark", "aliases": ["PPI"], "unit_id": "U001"}
  ],
  "edges": [
    {"source": "P1_N1", "target": "P1_N2", "relation": "outperforms", "conditions": "on PPI benchmark", "attribution": "author_claim", "unit_id": "U001", "quote_hint": "GraphSAGE outperforms GCN on PPI benchmarks"},
    {"source": "P1_N1", "target": "P1_N3", "relation": "evaluated_on", "conditions": "inductive split", "attribution": "author_claim", "unit_id": "U001"}
  ]
}
```

### Alignment Decisions (`/app/work/merge_decisions.json`)
```json
{
  "merge_records": [
    {
      "labels_or_ids": ["P1_N1", "P2_N1"],
      "canonical_label": "GraphSAGE",
      "entity_type": "method",
      "rationale": "Both papers evaluate the identical Hamilton et al. GraphSAGE architecture.",
      "evidence_units": ["U001", "U004"]
    }
  ],
  "non_merge_records": [
    {
      "labels_or_ids": ["P1_N3", "P2_N3"],
      "shared_term": "Benchmark Split",
      "reason": "different_dataset_and_condition",
      "rationale": "Paper 1 evaluates inductive PPI while Paper 2 evaluates low-label Cora; conditions and graphs cannot be merged."
    }
  ]
}
```

### Real Query Specification (`/app/work/queries_spec.json`)
```json
[
  {"query_id": "Q1", "question": "What methods and benchmarks are linked to GraphSAGE?", "op": "neighbors", "node": "GraphSAGE", "hops": 1},
  {"query_id": "Q2", "question": "Which shared entities bridge Paper 1 and Paper 2 vs. distinct benchmark conditions?", "op": "cross-paper-bridge"},
  {"query_id": "Q3", "question": "Are there conflicting outperforms edges between GraphSAGE and GCN across regimes?", "op": "conflicts"}
]
```
