#!/usr/bin/env python3
"""Verify KG grounding (nodes + edges + JATS paragraphs), zero dangling edges/queries, and >=3 executed queries."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00ad": "",
}
VALID_RELATIONS = {
    "outperforms", "compares", "evaluated_on", "improves",
    "uses", "supports", "contradicts", "derived_from",
}
DOMAIN_REL_RE = re.compile(r"^domain:[a-z][a-z0-9_]{1,40}$")


def _norm(s: str) -> str:
    for k, v in LIGATURES.items():
        if k in s:
            s = s.replace(k, v)
    s = re.sub(r"[\^_]\{([^}]*)\}", r"\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _norm_dehyphen(s: str) -> str:
    return _norm(re.sub(r"-\s*\n\s*", "", s))


def _check_snippet_grounding(
    snip: str,
    target_norm: str,
    target_dehy: str,
    label: str,
    total_items: int,
    strict: bool,
    errors: list[str],
) -> bool:
    nq = _norm(snip)
    if not nq:
        return False
    if (nq in target_norm) or (nq in target_dehy):
        return True
    if len(nq) >= 60:
        head_hit = (nq[:45] in target_norm) or (nq[:45] in target_dehy)
        tail_hit = (nq[-45:] in target_norm) or (nq[-45:] in target_dehy)
        mid = nq[len(nq) // 2 - 20 : len(nq) // 2 + 20]
        mid_hit = len(nq) < 120 or (mid in target_norm) or (mid in target_dehy)
        if head_hit and tail_hit and mid_hit:
            return True
        if head_hit:
            errors.append(f"{label}: evidence_snippet prefix matches source but tail/body does not (possible hallucinated/truncated quote).")
            return False
    if total_items <= 3 or strict:
        errors.append(f"{label}: evidence_snippet not grounded verbatim in source.")
    return False


def verify_kg(
    case_path: Path,
    pages_path: Path,
    kg_path: Path,
    result_path: Path,
    strict: bool = False,
) -> dict[str, Any]:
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
            elif strict and res.get("status") == "completed":
                skip_empty = {"uncertainty", "change_records", "uncertain_relations", "alias_map", "merge_log"}
                for k in cd["output_contract"]:
                    if k in skip_empty:
                        continue
                    v = res.get(k)
                    if v == "" or v == {}:
                        errors.append(f"Strict mode: output_contract key {k!r} is empty.")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    kg = json.loads(kg_path.read_text(encoding="utf-8")) if kg_path.is_file() else res
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])
    queries = kg.get("queries", [])

    if kg_path.is_file() and isinstance(res.get("nodes"), list) and isinstance(res.get("edges"), list):
        if len(res["nodes"]) != len(nodes) or len(res["edges"]) != len(edges):
            errors.append(
                f"knowledge_graph.json ({len(nodes)} nodes, {len(edges)} edges) out of sync with result.json ({len(res['nodes'])} nodes, {len(res['edges'])} edges)."
            )

    node_ids = {n["id"] for n in nodes if "id" in n}
    edge_ids = {e["id"] for e in edges if "id" in e}
    if len(node_ids) != len(nodes):
        errors.append("Duplicate node IDs detected.")

    seen_labels: set[str] = set()
    for n in nodes:
        lbl = _norm(n.get("label", ""))
        if lbl in seen_labels:
            msg = f"Unmerged duplicate node label: {n.get('label')}"
            if strict:
                errors.append(msg)
            else:
                warnings.append(msg)
        seen_labels.add(lbl)
        if not n.get("provenance"):
            errors.append(f"Node {n.get('id')} lacks provenance.")

    for e in edges:
        eid = e.get("id", "?")
        if e.get("source") not in node_ids or e.get("target") not in node_ids:
            errors.append(f"Dangling edge {eid}: {e.get('source')} -> {e.get('target')}")
        rel = str(e.get("relation", ""))
        if rel not in VALID_RELATIONS and not DOMAIN_REL_RE.match(rel):
            errors.append(f"Edge {eid}: invalid relation {rel!r} outside controlled schema.")
        if not e.get("provenance") or not e["provenance"].get("evidence_snippet"):
            errors.append(f"Edge {eid} lacks evidence_snippet.")

    for u in kg.get("uncertain_relations", []):
        if u.get("source") not in node_ids or u.get("target") not in node_ids:
            errors.append(f"Dangling uncertain_relation: {u.get('source')} -> {u.get('target')}")

    if len(queries) < 3:
        errors.append(f"Expected >= 3 real queries, found {len(queries)}.")
    for q in queries:
        qid = q.get("query_id", "?")
        for nid in q.get("matched_node_ids", []):
            if nid not in node_ids:
                errors.append(f"Query {qid}: matched_node_ids references non-existent node {nid!r}.")
        for me in q.get("matched_edges", []):
            if isinstance(me, dict):
                meid = me.get("id")
                if meid and meid not in edge_ids:
                    errors.append(f"Query {qid}: matched_edges references non-existent edge {meid!r}.")
                elif me.get("source") not in node_ids or me.get("target") not in node_ids:
                    errors.append(f"Query {qid}: matched_edges has dangling endpoints.")

    # Index source_pages.json (PDF page-based + JATS paragraph_id-based)
    pages_norm: dict[int, str] = {}
    pages_dehy: dict[int, str] = {}
    papers_pages: dict[str, dict[int, tuple[str, str]]] = {}
    papers_paras: dict[str, dict[str, tuple[str, str]]] = {}
    paper_meta: dict[str, dict[str, Any]] = {}

    if pages_path.is_file():
        sp_data = json.loads(pages_path.read_text(encoding="utf-8"))
        paper_meta = sp_data.get("paper_meta", {}) if isinstance(sp_data.get("paper_meta"), dict) else {}
        for p in sp_data.get("pages", []):
            if isinstance(p.get("page"), int):
                pno = int(p["page"])
                pages_norm[pno] = _norm(p.get("text", ""))
                pages_dehy[pno] = _norm_dehyphen(p.get("text", ""))
        for pid, plist in sp_data.get("papers", {}).items():
            pmap: dict[int, tuple[str, str]] = {}
            para_map: dict[str, tuple[str, str]] = {}
            for p in plist:
                nt = _norm(p.get("text", ""))
                nd = _norm_dehyphen(p.get("text", ""))
                if isinstance(p.get("page"), int):
                    pmap[int(p["page"])] = (nt, nd)
                if p.get("paragraph_id"):
                    para_map[str(p["paragraph_id"])] = (nt, nd)
            if pmap:
                papers_pages[pid] = pmap
            if para_map:
                papers_paras[pid] = para_map

    has_sources_index = bool(pages_norm or papers_pages or papers_paras)

    def _lookup_prov(prov: dict[str, Any], label: str) -> tuple[str, str] | None:
        pid = str(prov.get("paper_id") or prov.get("source_id") or "")
        para_id = prov.get("paragraph_id")
        pno = prov.get("page")
        meta = paper_meta.get(pid, {})
        if meta.get("location_type") == "paragraph_id":
            if isinstance(pno, int):
                errors.append(f"{label}: paragraph_id corpus '{pid}' must not fabricate PDF page={pno}.")
                return None
            if not para_id or pid not in papers_paras or str(para_id) not in papers_paras[pid]:
                errors.append(f"{label}: invalid paragraph_id {para_id!r} for paper {pid!r}.")
                return None
            return papers_paras[pid][str(para_id)]
        if para_id and pid in papers_paras and str(para_id) in papers_paras[pid]:
            return papers_paras[pid][str(para_id)]
        if isinstance(pno, int):
            if pid and pid in papers_pages and pno in papers_pages[pid]:
                return papers_pages[pid][pno]
            if pno in pages_norm:
                return (pages_norm[pno], pages_dehy[pno])
        return None

    node_checked = 0
    node_matched = 0
    edge_checked = 0
    edge_matched = 0

    if has_sources_index:
        for n in nodes:
            nid = n.get("id", "?")
            for prov in n.get("provenance", []):
                snip = str(prov.get("evidence_snippet", ""))
                target = _lookup_prov(prov, f"Node {nid}")
                if target is not None and snip:
                    node_checked += 1
                    if _check_snippet_grounding(snip, target[0], target[1], f"Node {nid}", len(nodes), strict, errors):
                        node_matched += 1

        for e in edges:
            eid = e.get("id", "?")
            prov = e.get("provenance", {})
            snip = str(prov.get("evidence_snippet", ""))
            target = _lookup_prov(prov, f"Edge {eid}")
            if target is not None and snip:
                edge_checked += 1
                if _check_snippet_grounding(snip, target[0], target[1], f"Edge {eid}", len(edges), strict, errors):
                    edge_matched += 1

        if node_checked > 0 and (node_matched / node_checked) < 0.85:
            errors.append(f"Node provenance match rate too low: {node_matched}/{node_checked}")
        if edge_checked > 0 and (edge_matched / edge_checked) < 0.85:
            errors.append(f"Edge provenance match rate too low: {edge_matched}/{edge_checked}")

    return {
        "ok": len(errors) == 0,
        "nodes": len(nodes),
        "edges": len(edges),
        "queries": len(queries),
        "papers_indexed": max(len(papers_pages), len(papers_paras), 1 if pages_norm else 0),
        "node_anchors_checked": node_checked,
        "node_anchor_hit_rate": round(node_matched / node_checked, 4) if node_checked else 1.0,
        "edge_anchors_checked": edge_checked,
        "edge_anchor_hit_rate": round(edge_matched / edge_checked, 4) if edge_checked else 1.0,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Knowledge Graph outputs.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/source_pages.json"))
    parser.add_argument("--kg", type=Path, default=Path("/app/output/knowledge_graph.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--strict", action="store_true", help="Enforce strict grounding, sync, deduplication, and output_contract checks.")
    args = parser.parse_args()

    rep = verify_kg(args.case_json, args.pages_json, args.kg, args.result, strict=args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
