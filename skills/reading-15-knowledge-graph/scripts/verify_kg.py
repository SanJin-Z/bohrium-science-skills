#!/usr/bin/env python3
"""Zero-tolerance verifier for Knowledge Graph grounding, dual-paper isolation, non-merge guardrails, and queries."""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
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
    "outperforms", "compares", "evaluated_on", "improves", "increases", "decreases",
    "uses", "supports", "contradicts", "derived_from", "measures", "achieves", "correlates_with",
}
DOMAIN_REL_RE = re.compile(r"^domain:[a-z][a-z0-9_]{1,48}$")
PLACEHOLDER_STRINGS = {"todo", "tbd", "placeholder", "in_progress", "n/a_todo"}
SALIENT_NUM_RE = re.compile(
    r"(?:\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|fold|x|×|K|mK|eV|meV|THz|GHz|MHz|kHz|Hz|nm|um|μm|mm|cm|mg|kg|mM|μM|nM|ms|hrs|dB|°C)\b|"
    r"\bp\s*[<>=≤≥]\s*0?\.\d+(?:e[+-]?\d+)?|"
    r"(?<![A-Za-z0-9_.])\d+\.\d+(?![A-Za-z0-9_.]))",
    re.I,
)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    for k, v in LIGATURES.items():
        if k in s:
            s = s.replace(k, v)
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\^_]\{([^}]*)\}", r"\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _norm_dehyphen(s: str) -> str:
    return _norm(re.sub(r"-\s*\n\s*", "", s))


def _norm_num_token(tok: str) -> str:
    t = unicodedata.normalize("NFKC", tok).replace("\u2212", "-").replace(",", "").strip().lower()
    return re.sub(r"\s+", "", t)


def _extract_salient_numbers(text: str) -> list[str]:
    found: list[str] = []
    for m in SALIENT_NUM_RE.finditer(text):
        core = re.search(r"\d+(?:,\d{3})*(?:\.\d+)?(?:e[+-]?\d+)?", m.group(0), re.I)
        if core:
            found.append(core.group(0))
    return list(dict.fromkeys(found))


def _number_in_source(num_tok: str, source_text: str) -> bool:
    nn = _norm_num_token(num_tok)
    ns = _norm_num_token(source_text)
    if nn in ns:
        return True
    if "." in nn:
        trimmed = nn.rstrip("0").rstrip(".")
        if trimmed and trimmed in ns:
            return True
    return False


def _match_snippet(snip: str, targets: list[tuple[str, str]]) -> tuple[bool, str]:
    nq = _norm(snip)
    if not nq:
        return False, "empty"
    for nt, nd in targets:
        if (nq in nt) or (nq in nd):
            return True, "exact"
    if "..." in snip or "…" in snip:
        segs = [s for s in (_norm(p) for p in re.split(r"\.\.\.|…", snip)) if len(s) >= 12]
        if segs:
            for nt, nd in targets:
                pos = 0
                ok = True
                for seg in segs:
                    idx = nt.find(seg, pos)
                    if idx < 0:
                        idx = nd.find(seg, pos)
                        if idx < 0:
                            ok = False
                            break
                    pos = idx + len(seg)
                if ok:
                    return True, "ellipsis_segments"
    if len(nq) >= 60:
        head, tail = nq[:45], nq[-45:]
        mid = nq[len(nq) // 2 - 20 : len(nq) // 2 + 20]
        for nt, nd in targets:
            hh = (head in nt) or (head in nd)
            th = (tail in nt) or (tail in nd)
            mh = len(nq) < 120 or (mid in nt) or (mid in nd)
            if hh and th and mh:
                return True, "dual_end"
            if hh:
                return False, "tail_mismatch"
    return False, "not_found"


def verify_kg(
    case_path: Path,
    index_path: Path,
    kg_path: Path,
    result_path: Path,
    graphml_path: Path | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    res = json.loads(result_path.read_text(encoding="utf-8"))
    status = str(res.get("status", "")).strip().lower()
    if status == "in_progress":
        errors.append("Result status is still 'in_progress'; complete KG merge, queries, and export before verification.")

    contract_keys: dict[str, Any] = {}
    if case_path.is_file():
        cd = json.loads(case_path.read_text(encoding="utf-8"))
        if cd.get("case_id") and res.get("case_id") != cd["case_id"]:
            errors.append("case_id mismatch.")
        if isinstance(cd.get("output_contract"), dict):
            contract_keys = cd["output_contract"]
            miss = [k for k in contract_keys if k not in res]
            if miss:
                errors.append(f"Missing output_contract keys: {miss}")
            elif strict and status == "completed":
                skip_empty = {"uncertainty", "change_records", "uncertain_relations", "alias_map", "merge_log", "homonym_conflicts", "merge_records", "non_merge_records"}
                for k in contract_keys:
                    if k in skip_empty:
                        continue
                    v = res.get(k)
                    if v is None or v == {} or (isinstance(v, str) and (not v.strip() or v.strip().lower() in PLACEHOLDER_STRINGS)):
                        errors.append(f"Strict mode: output_contract key {k!r} is missing/placeholder ({v!r}).")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    kg = json.loads(kg_path.read_text(encoding="utf-8")) if kg_path.is_file() else res
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])
    queries = kg.get("queries", [])

    if kg_path.is_file() and isinstance(res.get("nodes"), list) and isinstance(res.get("edges"), list):
        if len(res["nodes"]) != len(nodes) or len(res["edges"]) != len(edges):
            errors.append(f"knowledge_graph.json ({len(nodes)} nodes, {len(edges)} edges) out of sync with result.json ({len(res['nodes'])} nodes, {len(res['edges'])} edges).")

    # GraphML sync check when path given or declared
    resolved_graphml = graphml_path
    if resolved_graphml is None and isinstance(res.get("graphml_path"), str) and res["graphml_path"].strip():
        cand_gml = result_path.parent / res["graphml_path"].strip()
        if cand_gml.is_file() or status == "completed":
            resolved_graphml = cand_gml
    if resolved_graphml is not None:
        if not resolved_graphml.is_file():
            errors.append(f"Missing GraphML file: {resolved_graphml}")
        else:
            try:
                gml_tree = ET.parse(str(resolved_graphml))
                gml_root = gml_tree.getroot()
                gml_nodes = [el for el in gml_root.iter() if el.tag.split("}")[-1] == "node"]
                gml_edges = [el for el in gml_root.iter() if el.tag.split("}")[-1] == "edge"]
                if len(gml_nodes) != len(nodes) or len(gml_edges) != len(edges):
                    errors.append(f"GraphML ({len(gml_nodes)} nodes, {len(gml_edges)} edges) out of sync with knowledge_graph.json ({len(nodes)} nodes, {len(edges)} edges).")
            except Exception as exc:
                errors.append(f"Invalid GraphML XML: {exc}")

    # Load corpus index
    units_by_id: dict[str, dict[str, Any]] = {}
    pages_by_num: dict[int, tuple[str, str]] = {}
    papers_pages: dict[str, dict[int, tuple[str, str]]] = {}
    papers_paras: dict[str, dict[str, tuple[str, str]]] = {}
    paper_meta: dict[str, dict[str, Any]] = {}
    active_sources: set[str] = set()

    if index_path.is_file():
        idx_data = json.loads(index_path.read_text(encoding="utf-8"))
        paper_meta = idx_data.get("paper_meta", {}) if isinstance(idx_data.get("paper_meta"), dict) else {}
        for u in idx_data.get("units", []):
            uid = str(u.get("unit_id", ""))
            raw_t = str(u.get("text", ""))
            nt, nd = _norm(raw_t), _norm_dehyphen(raw_t)
            sid = str(u.get("source_id") or "")
            if uid:
                units_by_id[uid] = u
            if not u.get("is_reference") and not u.get("garbled") and sid:
                active_sources.add(sid)
            if sid and u.get("paragraph_id"):
                papers_paras.setdefault(sid, {})[str(u["paragraph_id"])] = (nt, nd)
            if isinstance(u.get("page"), int):
                pno = int(u["page"])
                if sid:
                    papers_pages.setdefault(sid, {})[pno] = (nt, nd)
        for p in idx_data.get("pages", []):
            raw_t = str(p.get("text", ""))
            nt, nd = _norm(raw_t), _norm_dehyphen(raw_t)
            sid = str(p.get("source_id") or p.get("paper_id") or "")
            if isinstance(p.get("page"), int):
                pno = int(p["page"])
                pages_by_num[pno] = (nt, nd)
                if sid and pno not in papers_pages.get(sid, {}):
                    papers_pages.setdefault(sid, {})[pno] = (nt, nd)
            if p.get("paragraph_id") and sid and str(p["paragraph_id"]) not in papers_paras.get(sid, {}):
                papers_paras.setdefault(sid, {})[str(p["paragraph_id"])] = (nt, nd)
        for pid, plist in idx_data.get("papers", {}).items():
            for p in plist:
                nt, nd = _norm(p.get("text", "")), _norm_dehyphen(p.get("text", ""))
                if isinstance(p.get("page"), int):
                    papers_pages.setdefault(pid, {})[int(p["page"])] = (nt, nd)
                if p.get("paragraph_id"):
                    papers_paras.setdefault(pid, {})[str(p["paragraph_id"])] = (nt, nd)

    if status == "completed" and active_sources and (not nodes or not edges):
        errors.append("Completed status with readable corpus requires non-empty nodes and edges.")

    # Track documented non-merge & homonym protections so legitimate duplicate/shared-term nodes pass!
    documented_non_merge_tokens: set[str] = set()
    for nm in kg.get("non_merge_records", []):
        if isinstance(nm, dict):
            for tok in (nm.get("labels_or_ids") or nm.get("nodes") or []):
                documented_non_merge_tokens.add(str(tok).strip())
                documented_non_merge_tokens.add(_norm(str(tok)))
            if nm.get("shared_term"):
                documented_non_merge_tokens.add(_norm(str(nm["shared_term"])))
    for hc in kg.get("homonym_conflicts", []):
        if isinstance(hc, dict):
            for k in ("acronym", "short_form", "shared_term"):
                if hc.get(k):
                    documented_non_merge_tokens.add(_norm(str(hc[k])))
            for tok in hc.get("nodes", []) + hc.get("labels_or_ids", []):
                documented_non_merge_tokens.add(str(tok).strip())
                documented_non_merge_tokens.add(_norm(str(tok)))

    node_ids = {n["id"] for n in nodes if "id" in n}
    edge_ids = {e["id"] for e in edges if "id" in e}
    if len(node_ids) != len(nodes):
        errors.append("Duplicate node IDs detected.")

    seen_label_type: dict[tuple[str, str], dict[str, Any]] = {}
    node_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    node_sources_covered: set[str] = set()
    edge_sources_covered: set[str] = set()

    for n in nodes:
        nid = str(n.get("id", "?"))
        lbl = str(n.get("label", "")).strip()
        etype = str(n.get("entity_type", "")).strip()
        nlbl = _norm(lbl)
        if not lbl:
            errors.append(f"Node {nid}: empty label.")
        lt_key = (nlbl, etype)
        if lt_key in seen_label_type:
            prev_n = seen_label_type[lt_key]
            is_documented = (
                nid in documented_non_merge_tokens
                or prev_n.get("id", "") in documented_non_merge_tokens
                or nlbl in documented_non_merge_tokens
                or re.sub(r"\s*\[[^\]]+\]$", "", nlbl) in documented_non_merge_tokens
            )
            if not is_documented:
                msg = f"Unmerged duplicate (label, entity_type): ({lbl!r}, {etype!r}); merge nodes or document distinction in non_merge_records/homonym_conflicts."
                if strict:
                    errors.append(msg)
                else:
                    warnings.append(msg)
        else:
            seen_label_type[lt_key] = n
        if not n.get("provenance"):
            errors.append(f"Node {nid} lacks provenance.")
        else:
            for pr in n.get("provenance", []):
                sid = str(pr.get("source_id") or pr.get("paper_id") or "").strip()
                if sid:
                    node_sources_covered.add(sid)

    for e in edges:
        eid = str(e.get("id", "?"))
        src_id, tgt_id = e.get("source"), e.get("target")
        if src_id not in node_ids or tgt_id not in node_ids:
            errors.append(f"Dangling edge {eid}: {src_id} -> {tgt_id}")
        else:
            node_degree[src_id] = node_degree.get(src_id, 0) + 1
            node_degree[tgt_id] = node_degree.get(tgt_id, 0) + 1
        rel = str(e.get("relation", ""))
        if rel not in VALID_RELATIONS and not DOMAIN_REL_RE.match(rel):
            errors.append(f"Edge {eid}: invalid relation {rel!r} outside controlled schema.")
        prov = e.get("provenance", {})
        if not prov or not prov.get("evidence_snippet"):
            errors.append(f"Edge {eid} lacks evidence_snippet.")
        sid = str(prov.get("source_id") or prov.get("paper_id") or "").strip()
        if sid:
            edge_sources_covered.add(sid)
        if rel in ("outperforms", "compares") and not str(e.get("conditions", "")).strip():
            warnings.append(f"Edge {eid} ({rel}) lacks explicit experimental conditions.")

    for nid, deg in node_degree.items():
        if deg == 0 and len(nodes) > 1:
            warnings.append(f"Isolated node {nid} has degree 0.")

    for u in kg.get("uncertain_relations", []):
        if u.get("source") not in node_ids or u.get("target") not in node_ids:
            errors.append(f"Dangling uncertain_relation: {u.get('source')} -> {u.get('target')}")

    # Query verification
    if len(queries) < 3:
        errors.append(f"Expected >= 3 real queries, found {len(queries)}.")
    seen_qids: set[str] = set()
    non_empty_queries = 0
    for q in queries:
        qid = str(q.get("query_id", "?"))
        if qid in seen_qids:
            errors.append(f"Duplicate query_id: {qid}")
        seen_qids.add(qid)
        mn = q.get("matched_node_ids", [])
        me_list = q.get("matched_edges", [])
        if mn or me_list:
            non_empty_queries += 1
        for nid in mn:
            if nid not in node_ids:
                errors.append(f"Query {qid}: matched_node_ids references non-existent node {nid!r}.")
        for me in me_list:
            if isinstance(me, dict):
                meid = me.get("id")
                if meid and meid not in edge_ids:
                    errors.append(f"Query {qid}: matched_edges references non-existent edge {meid!r}.")
                elif me.get("source") not in node_ids or me.get("target") not in node_ids:
                    errors.append(f"Query {qid}: matched_edges has dangling endpoints.")
    if edges and len(queries) >= 3 and non_empty_queries < 2:
        errors.append(f"At least 2 queries must match real subgraph nodes/edges when graph has edges (got {non_empty_queries}).")

    # Multi-paper integrity checks (only when >=2 distinct active sources exist in index)
    if len(active_sources) >= 2 and status == "completed":
        missing_node_srcs = sorted(active_sources - node_sources_covered)
        missing_edge_srcs = sorted(active_sources - edge_sources_covered)
        if missing_node_srcs:
            errors.append(f"Multi-paper coverage gap: source(s) {missing_node_srcs} contributed 0 nodes.")
        if missing_edge_srcs:
            errors.append(f"Multi-paper coverage gap: source(s) {missing_edge_srcs} contributed 0 edges.")
        # Check for duplicated non-empty DOI or title across sources in result.json
        seen_dois: dict[str, str] = {}
        seen_titles: dict[str, str] = {}
        for sr in res.get("sources", []):
            if not isinstance(sr, dict):
                continue
            sid = str(sr.get("source_id") or sr.get("name") or "")
            doi = str(sr.get("doi") or "").strip().lower()
            title = _norm(str(sr.get("title") or ""))
            if doi and doi != "unknown":
                if doi in seen_dois and seen_dois[doi] != sid:
                    errors.append(f"Metadata cross-contamination: duplicate DOI {doi!r} shared by {seen_dois[doi]} and {sid}.")
                seen_dois[doi] = sid
            if title and len(title) >= 12:
                if title in seen_titles and seen_titles[title] != sid:
                    errors.append(f"Metadata cross-contamination: duplicate title shared by {seen_titles[title]} and {sid}.")
                seen_titles[title] = sid
        if not (kg.get("merge_records") or kg.get("non_merge_records") or kg.get("homonym_conflicts")):
            errors.append("Multi-paper corpus requires explicit cross-paper alignment decisions in merge_records, non_merge_records, or homonym_conflicts.")

    # Grounding + Numeric audit
    def _lookup_targets(prov: dict[str, Any], label: str) -> tuple[list[tuple[str, str]], list[str]]:
        pid = str(prov.get("source_id") or prov.get("paper_id") or "")
        uid_ref = prov.get("unit_id")
        para_id = prov.get("paragraph_id")
        pno = prov.get("page")
        meta = paper_meta.get(pid, {})
        targets: list[tuple[str, str]] = []
        raw_texts: list[str] = []

        if meta.get("location_type") == "paragraph_id" or prov.get("location_type") == "paragraph_id":
            if isinstance(pno, int):
                errors.append(f"{label}: paragraph_id corpus '{pid}' must NOT fabricate PDF page={pno}.")
                return [], []
            if not para_id or pid not in papers_paras or str(para_id) not in papers_paras[pid]:
                errors.append(f"{label}: invalid paragraph_id {para_id!r} for source {pid!r}.")
                return [], []
            targets.append(papers_paras[pid][str(para_id)])

        if isinstance(uid_ref, str) and uid_ref in units_by_id:
            u = units_by_id[uid_ref]
            raw_texts.append(u.get("text", ""))
            pair = (_norm(u.get("text", "")), _norm_dehyphen(u.get("text", "")))
            if pair not in targets:
                targets.append(pair)
        if not targets and para_id and pid in papers_paras and str(para_id) in papers_paras[pid]:
            targets.append(papers_paras[pid][str(para_id)])
        if not targets and isinstance(pno, int):
            if pid and pid in papers_pages and pno in papers_pages[pid]:
                targets.append(papers_pages[pid][pno])
            elif pno in pages_by_num:
                targets.append(pages_by_num[pno])
            else:
                errors.append(f"{label}: invalid page {pno!r} for source {pid!r}.")
        return targets, raw_texts

    has_index = bool(units_by_id or pages_by_num or papers_pages or papers_paras)
    node_map_by_id = {str(n.get("id", "")): n for n in nodes if "id" in n}
    node_checked = node_matched = edge_checked = edge_matched = 0

    if has_index:
        for n in nodes:
            nid = str(n.get("id", "?"))
            for pr in n.get("provenance", []):
                snip = str(pr.get("evidence_snippet", ""))
                targets, raw_txts = _lookup_targets(pr, f"Node {nid}")
                if targets and snip:
                    node_checked += 1
                    ok_s, reason = _match_snippet(snip, targets)
                    if ok_s:
                        node_matched += 1
                    elif reason == "tail_mismatch":
                        errors.append(f"Node {nid}: evidence_snippet prefix matches source but body/tail diverges.")
                    else:
                        errors.append(f"Node {nid}: evidence_snippet not grounded verbatim in source.")
                    # Numeric audit on node label
                    n_nums = _extract_salient_numbers(str(n.get("label", "")))
                    if n_nums:
                        back = snip + " " + " ".join(raw_txts)
                        miss_n = [x for x in n_nums if not _number_in_source(x, back)]
                        if miss_n:
                            errors.append(f"Node {nid}: numeric value(s) {miss_n} in label not found in cited source.")

        for e in edges:
            eid = str(e.get("id", "?"))
            pr = e.get("provenance", {})
            snip = str(pr.get("evidence_snippet", ""))
            targets, raw_txts = _lookup_targets(pr, f"Edge {eid}")
            if targets and snip:
                edge_checked += 1
                ok_s, reason = _match_snippet(snip, targets)
                if ok_s:
                    edge_matched += 1
                elif reason == "tail_mismatch":
                    errors.append(f"Edge {eid}: evidence_snippet prefix matches source but body/tail diverges.")
                else:
                    errors.append(f"Edge {eid}: evidence_snippet not grounded verbatim in source.")
                e_nums = _extract_salient_numbers(f"{e.get('conditions', '')} {e.get('object', '')}")
                if e_nums:
                    ep_texts: list[str] = [snip, *raw_txts]
                    for ep_id in (e.get("source"), e.get("target")):
                        ep_node = node_map_by_id.get(str(ep_id or ""))
                        if ep_node:
                            for ep_pr in ep_node.get("provenance", []):
                                ep_texts.append(str(ep_pr.get("evidence_snippet", "")))
                                ep_uid = ep_pr.get("unit_id")
                                if isinstance(ep_uid, str) and ep_uid in units_by_id:
                                    ep_texts.append(str(units_by_id[ep_uid].get("text", "")))
                    back = " ".join(ep_texts)
                    miss_n = [x for x in e_nums if not _number_in_source(x, back)]
                    if miss_n and e.get("evidence_level") != "E2_table_or_derived":
                        errors.append(f"Edge {eid}: numeric value(s) {miss_n} in edge/conditions not found in cited quote/unit.")

        if node_checked > 0 and (node_matched / node_checked) < 0.85:
            errors.append(f"Node provenance match rate too low: {node_matched}/{node_checked}")
        if edge_checked > 0 and (edge_matched / edge_checked) < 0.85:
            errors.append(f"Edge provenance match rate too low: {edge_matched}/{edge_checked}")

    return {
        "ok": len(errors) == 0,
        "status": status,
        "nodes": len(nodes),
        "edges": len(edges),
        "queries": len(queries),
        "papers_indexed": max(len(active_sources), len(papers_pages), len(papers_paras), 1 if pages_by_num else 0),
        "node_anchors_checked": node_checked,
        "node_anchor_hit_rate": round(node_matched / node_checked, 4) if node_checked else 1.0,
        "edge_anchors_checked": edge_checked,
        "edge_anchor_hit_rate": round(edge_matched / edge_checked, 4) if edge_checked else 1.0,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Knowledge Graph grounding, dual-paper isolation, non-merge guardrails & queries.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--index", "--pages-json", dest="index", type=Path, default=Path("/app/work/corpus_index.json"))
    parser.add_argument("--kg", type=Path, default=Path("/app/output/knowledge_graph.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--graphml", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Enforce strict grounding, sync, non-merge registration, and output_contract completion checks.")
    args = parser.parse_args()

    rep = verify_kg(args.case_json, args.index, args.kg, args.result, graphml_path=args.graphml, strict=args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
