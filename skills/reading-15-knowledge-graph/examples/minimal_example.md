# Minimal Illustrative Example (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/kg_engine.py --mode build --case-json /input/case.json --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_kg.py --case-json /input/case.json --pages-json /app/work/source_pages.json --kg /app/output/knowledge_graph.json --result /app/output/result.json
```

## Illustrative `result.json` Excerpt
```json
{
  "case_id": "example-kg-15",
  "status": "completed",
  "nodes": [{"id": "N_001", "label": "Graph Neural Network", "aliases": ["Graph Neural Network", "GNN"]}],
  "edges": [{"id": "E_001", "source": "N_001", "target": "N_002", "relation": "outperforms", "attribution": "author_claim"}],
  "queries": [{"query_id": "Q1"}, {"query_id": "Q2"}, {"query_id": "Q3"}]
}
```
