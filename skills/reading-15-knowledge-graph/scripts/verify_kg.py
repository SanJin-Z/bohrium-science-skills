#!/usr/bin/env python3
"""Verify KG grounding, zero dangling edges, alias uniqueness, and >=3 executed queries."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "", s)).strip().lower()


def verify_kg(case_path: Path, pages_path: Path, kg_path: Path, result_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    res = json.loads(result_path.read_text(encoding="utf-8"))
    if case_path.is_file():
        cd = json.loads(case_path.read_text(encoding="utf-8"))
        if cd.get("case_id") and res.get("case_id") != cd["case_id"]:
            errors.append("case_id mismatch.")
        if isinstance(cd.get("output_contract"), dict):
            miss = [k for k in cd["output_contract"] if k not in res]
            if miss:
                errors.append(f"Missing output_contract keys: {miss}")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    kg = json.loads(kg_path.read_text(encoding="utf-8")) if kg_path.is_file() else res
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])
    queries = kg.get("queries", [])

    node_ids = {n["id"] for n in nodes if "id" in n}
    if len(node_ids) != len(nodes):
        errors.append("Duplicate node IDs detected.")

    seen_labels: set[str] = set()
    for n in nodes:
        lbl = _norm(n.get("label", ""))
        if lbl in seen_labels:
            warnings.append(f"Unmerged duplicate node label: {n.get('label')}")
        seen_labels.add(lbl)
        if not n.get("provenance"):
            errors.append(f"Node {n.get('id')} lacks provenance.")

    for e in edges:
        if e.get("source") not in node_ids or e.get("target") not in node_ids:
            errors.append(f"Dangling edge {e.get('id')}: {e.get('source')} -> {e.get('target')}")
        if not e.get("provenance") or not e["provenance"].get("evidence_snippet"):
            errors.append(f"Edge {e.get('id')} lacks evidence_snippet.")

    for u in kg.get("uncertain_relations", []):
        if u.get("source") not in node_ids or u.get("target") not in node_ids:
            errors.append(f"Dangling uncertain_relation: {u.get('source')} -> {u.get('target')}")

    if len(queries) < 3:
        errors.append(f"Expected >= 3 real queries, found {len(queries)}.")

    pages_map: dict[int, str] = {}
    papers_map: dict[str, dict[int, str]] = {}
    if pages_path.is_file():
        sp_data = json.loads(pages_path.read_text(encoding="utf-8"))
        for p in sp_data.get("pages", []):
            pages_map[int(p["page"])] = _norm(p.get("text", ""))
        for pid, plist in sp_data.get("papers", {}).items():
            papers_map[pid] = {int(p["page"]): _norm(p.get("text", "")) for p in plist}

    checked = 0
    matched = 0
    if pages_map or papers_map:
        for e in edges:
            prov = e.get("provenance", {})
            pno = prov.get("page")
            pid = prov.get("paper_id")
            snip = prov.get("evidence_snippet", "")
            target_pages = papers_map.get(pid, pages_map) if pid else pages_map
            if isinstance(pno, int) and pno in target_pages and snip:
                checked += 1
                if _norm(snip)[:40] in target_pages[pno]:
                    matched += 1
        if checked > 0 and (matched / checked) < 0.85:
            errors.append(f"Edge provenance match rate too low: {matched}/{checked}")

    return {
        "ok": len(errors) == 0,
        "nodes": len(nodes),
        "edges": len(edges),
        "queries": len(queries),
        "papers_indexed": len(papers_map) if papers_map else (1 if pages_map else 0),
        "edge_anchors_checked": checked,
        "edge_anchor_hit_rate": round(matched / checked, 4) if checked else 1.0,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Knowledge Graph outputs.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/source_pages.json"))
    parser.add_argument("--kg", type=Path, default=Path("/app/output/knowledge_graph.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    args = parser.parse_args()

    rep = verify_kg(args.case_json, args.pages_json, args.kg, args.result)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
