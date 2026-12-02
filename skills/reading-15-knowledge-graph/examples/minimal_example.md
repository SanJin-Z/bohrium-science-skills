# Illustrative Examples — Reading 15 Knowledge Graph

> **Note:** All CLI invocations and JSON excerpts below are **illustrative examples only** (not formal test outputs).

## CLI Workflow (Build, Merge, Query, Sync, Strict Verify)
```bash
# 1. Build initial KG (PDF or JATS/corpus-manifest.json)
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode build --case-json /input/case.json --work-dir /app/work --output-dir /app/output

# 2. Incrementally merge a second paper while preserving N_NNN IDs
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode merge --existing-kg /app/output/knowledge_graph.json \
  --case-json /input/case_paper2.json --work-dir /app/work --output-dir /app/output

# 3. Inspect or re-run queries standalone
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode query --existing-kg /app/output/knowledge_graph.json

# 4. Sync edited knowledge_graph.json back into result.json and run strict verification
python3 /skills/weekly-skill/scripts/kg_engine.py \
  --mode sync --existing-kg /app/output/knowledge_graph.json --output-dir /app/output

python3 /skills/weekly-skill/scripts/verify_kg.py \
  --case-json /input/case.json --pages-json /app/work/source_pages.json \
  --kg /app/output/knowledge_graph.json --result /app/output/result.json --strict
```

## Illustrative Dual-Paper JATS `result.json` Excerpt
```json
{
  "case_id": "example-kg-15-jats",
  "status": "partial",
  "nodes": [
    {
      "id": "N_001",
      "label": "GraphSAGE",
      "entity_type": "method_or_model",
      "aliases": ["GraphSAGE"],
      "provenance": [
        {"paper_id": "paper_primary", "source_id": "paper_primary", "paragraph_id": "p1_s2_p1", "section": "Experiments", "evidence_snippet": "GraphSAGE outperforms GCN on PPI benchmarks."},
        {"paper_id": "paper_secondary", "source_id": "paper_secondary", "paragraph_id": "p2_s3_p4", "section": "Results", "evidence_snippet": "GCN outperforms GraphSAGE on Cora under low-label regimes."}
      ]
    },
    {
      "id": "N_002",
      "label": "GCN",
      "entity_type": "method_or_model",
      "aliases": ["GCN"],
      "provenance": [
        {"paper_id": "paper_primary", "source_id": "paper_primary", "paragraph_id": "p1_s2_p1", "section": "Experiments", "evidence_snippet": "GraphSAGE outperforms GCN on PPI benchmarks."}
      ]
    }
  ],
  "edges": [
    {
      "id": "E_001",
      "source": "N_001",
      "target": "N_002",
      "relation": "outperforms",
      "conditions": "none_explicit",
      "attribution": "author_claim",
      "evidence_strength": "E1_explicit",
      "provenance": {"paper_id": "paper_primary", "source_id": "paper_primary", "paragraph_id": "p1_s2_p1", "section": "Experiments", "evidence_snippet": "GraphSAGE outperforms GCN on PPI benchmarks."}
    },
    {
      "id": "E_002",
      "source": "N_002",
      "target": "N_001",
      "relation": "outperforms",
      "conditions": "under low-label regimes",
      "attribution": "author_claim",
      "evidence_strength": "E1_explicit",
      "provenance": {"paper_id": "paper_secondary", "source_id": "paper_secondary", "paragraph_id": "p2_s3_p4", "section": "Results", "evidence_snippet": "GCN outperforms GraphSAGE on Cora under low-label regimes."}
    }
  ],
  "queries": [
    {"query_id": "Q1", "status": "answered", "matched_node_ids": ["N_001", "N_002"]},
    {"query_id": "Q2", "status": "answered", "matched_node_ids": ["N_001", "N_002"]},
    {"query_id": "Q3", "status": "no_secondary_relations_detected", "matched_edges": []},
    {"query_id": "Q4", "status": "answered", "shared_cross_paper_nodes": ["N_001", "N_002"]}
  ],
  "uncertainty": [
    {"issue": "cross_paper_relation_conflict", "source": "N_002", "target": "N_001", "existing": ["outperforms"], "incoming": "outperforms"}
  ]
}
```
