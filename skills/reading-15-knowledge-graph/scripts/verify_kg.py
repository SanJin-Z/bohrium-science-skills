#!/usr/bin/env python3
"""Self-verifying zero-tolerance verifier for Knowledge Graph grounding, dual-paper isolation, alignment guardrails, and queries."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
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
VALID_ATTRIBUTIONS = {"author_claim", "reported_prior_work", "uncertain"}
VALID_EVIDENCE_LEVELS = {"E1_direct_explicit", "E2_table_or_derived", "E3_secondary_reported", "E4_speculative"}
VALID_STATUSES = {"completed", "partial", "failed", "unanswerable"}
DOMAIN_REL_RE = re.compile(r"^domain:[a-z][a-z0-9_]{1,48}$")
PLACEHOLDER_STRINGS = {"todo", "tbd", "placeholder", "in_progress", "n/a_todo"}
WEAK_ENTITY_LABELS = {
    "it", "this", "that", "they", "them", "these", "those", "we", "us",
    "our method", "this method", "this study", "this paper", "the authors",
    "the model", "本文", "该研究", "其",
}
THIRD_PARTY_CITE_RE = re.compile(r"\b[A-Z][a-z]+\s+et\s+al\.?\s*(?:\(\d{4}\))?\s+(?:reported|showed|found|demonstrated|observed|proposed)\b")
SALIENT_NUM_RE = re.compile(
    r"(?:(?:\d+(?:,\d{3})*(?:\.\d+)?\s*(?:×|x|\*)\s*)?10\s*\^\s*\{?[+-]?\d+\}?|"
    r"\d+(?:,\d{3})*(?:\.\d+)?(?:e[+-]?\d+)?\s*(?:%|percentage\s+points?|fold|x|×|K|mK|eV|meV|THz|GHz|MHz|kHz|Hz|nm|um|μm|mm|cm|mg|kg|mM|μM|nM|ms|hrs|dB|°C)\b|"
    r"\bp\s*[<>=≤≥]\s*0?\.\d+(?:e[+-]?\d+)?|"
    r"(?<![A-Za-z0-9_.])\d+(?:,\d{3})*\.\d+(?:e[+-]?\d+)?(?![A-Za-z0-9_.])|"
    r"(?<![A-Za-z0-9_.])\d+(?:,\d{3})*e[+-]?\d+\b)",
    re.I,
)
ANY_FLOAT_TOKEN_RE = re.compile(
    r"(?<!\w)(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:×|x|\*)\s*10\s*\^\s*\{?([+-]?\d+)\}?|"
    r"(?<!\w)10\s*\^\s*\{?([+-]?\d+)\}?|"
    r"(?<!\w)(\d+(?:,\d{3})*(?:\.\d+)?e[+-]?\d+)\b|"
    r"(?<!\w)(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(%|percentage\s+points?))?",
    re.I,
)
SKIP_EMPTY_CONTRACT_KEYS = {
    "uncertainty", "change_records", "uncertain_relations", "alias_map",
    "merge_log", "homonym_conflicts", "merge_records", "non_merge_records",
    "missing_information", "conflicts",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    for k, v in LIGATURES.items():
        if k in s:
            s = s.replace(k, v)
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\^_]\{([^}]*)\}", r"\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _norm_bare_scripts(s: str) -> str:
    return re.sub(r"[\^_]([+-]?\d+)", r"\1", _norm(s))


def _norm_dehyphen(s: str) -> str:
    return _norm(re.sub(r"-\s*\n\s*", "", s))


def _norm_num_token(tok: str) -> str:
    t = unicodedata.normalize("NFKC", tok).replace("\u2212", "-").replace(",", "").strip().lower()
    t = re.sub(r"[\^_]\{([^}]*)\}", r"^\1", t)
    return re.sub(r"\s+", "", t)


def _token_to_float(tok: str) -> float | None:
    nt = _norm_num_token(tok)
    m_pow = re.fullmatch(r"(?:(\d+(?:\.\d+)?)[×x\*])?10\^([+-]?\d+)", nt, re.I)
    if m_pow:
        coef = float(m_pow.group(1)) if m_pow.group(1) else 1.0
        try:
            return coef * (10.0 ** int(m_pow.group(2)))
        except Exception:
            return None
    try:
        return float(nt)
    except Exception:
        return None


def _extract_salient_numbers(text: str) -> list[tuple[str, bool]]:
    found: list[tuple[str, bool]] = []
    seen: set[tuple[str, bool]] = set()
    for m in SALIENT_NUM_RE.finditer(text):
        raw = m.group(0).strip()
        is_pct = bool(re.search(r"(?:%|percentage\s+points?)$", raw, re.I))
        core_m = re.search(
            r"(?:\d+(?:,\d{3})*(?:\.\d+)?\s*(?:×|x|\*)\s*)?10\s*\^?\s*\{?[+-]?\d+\}?|"
            r"\d+(?:,\d{3})*(?:\.\d+)?(?:e[+-]?\d+)?",
            raw,
            re.I,
        )
        if core_m:
            pair = (core_m.group(0), is_pct)
            if pair not in seen:
                seen.add(pair)
                found.append(pair)
    return found


def _parse_source_numbers(source_text: str) -> tuple[list[float], list[float]]:
    ns = unicodedata.normalize("NFKC", source_text).replace("\u2212", "-")
    all_vals: list[float] = []
    pct_vals: list[float] = []
    for m in ANY_FLOAT_TOKEN_RE.finditer(ns):
        try:
            if m.group(1) and m.group(2):
                all_vals.append(float(m.group(1).replace(",", "")) * (10.0 ** int(m.group(2))))
            elif m.group(3):
                all_vals.append(10.0 ** int(m.group(3)))
            elif m.group(4):
                all_vals.append(float(m.group(4).replace(",", "")))
            elif m.group(5):
                val = float(m.group(5).replace(",", ""))
                all_vals.append(val)
                if m.group(6):
                    pct_vals.append(val)
        except Exception:
            continue
    return all_vals, pct_vals


def _number_in_source(num_tok: str, source_text: str, is_pct: bool = False) -> bool:
    nn = _norm_num_token(num_tok)
    ns = _norm_num_token(source_text)
    if nn in ns:
        return True
    if "." in nn:
        trimmed = nn.rstrip("0").rstrip(".")
        if trimmed and trimmed in ns:
            return True
    val_n = _token_to_float(num_tok)
    if val_n is None:
        return False
    all_vals, pct_vals = _parse_source_numbers(source_text)
    if any(math.isclose(val_n, vs, rel_tol=1e-4, abs_tol=1e-9) for vs in all_vals):
        return True
    if is_pct and any(math.isclose(val_n / 100.0, vs, rel_tol=1e-4, abs_tol=1e-9) for vs in all_vals):
        return True
    if (not is_pct) and 0.0 < val_n <= 1.0 and any(math.isclose(val_n * 100.0, vp, rel_tol=1e-4, abs_tol=1e-9) for vp in pct_vals):
        return True
    return False


def _match_snippet(snip: str, targets: list[tuple[str, str]], has_xml_note: bool = False) -> tuple[bool, str]:
    nq = _norm(snip)
    if not nq:
        return False, "empty"
    for nt, nd in targets:
        if (nq in nt) or (nq in nd):
            return True, "exact"
    if has_xml_note:
        nq_bare = _norm_bare_scripts(snip)
        for nt, nd in targets:
            if nq_bare in _norm_bare_scripts(nt) or nq_bare in _norm_bare_scripts(nd):
                return True, "xml_script_normalized"
    if "..." in snip or "…" in snip:
        segs = [s for s in (_norm(p) for p in re.split(r"\.\.\.|…", snip)) if len(s) >= 6]
        if len(segs) >= 2 and sum(len(s) for s in segs) >= 15:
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


def _extract_contract_keys(contract: Any) -> tuple[dict[str, Any], set[str]]:
    """Return (top_level_schema_map, required_keys_set) for JSON-Schema, list, or dict contracts."""
    if isinstance(contract, list):
        keys = [str(k) for k in contract if isinstance(k, str) and k.strip()]
        return {k: "" for k in keys}, set(keys)
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            props = contract["properties"]
            reqs = {str(x) for x in contract.get("required", []) if isinstance(x, str)}
            return props, (reqs if reqs else set(props.keys()))
        return contract, set(contract.keys())
    return {}, set()


def _extract_kg_views(doc: dict[str, Any]) -> list[tuple[str, list[Any], list[Any], list[Any]]]:
    """Extract canonical, aliased, and nested KG views from a result.json or knowledge_graph.json dict."""
    views: list[tuple[str, list[Any], list[Any], list[Any]]] = []
    if any(k in doc for k in ("nodes", "edges", "queries")):
        views.append((
            "canonical",
            doc.get("nodes") if isinstance(doc.get("nodes"), list) else [],
            doc.get("edges") if isinstance(doc.get("edges"), list) else [],
            doc.get("queries") if isinstance(doc.get("queries"), list) else [],
        ))
    alias_n = doc.get("entities") if isinstance(doc.get("entities"), list) else None
    alias_e = next((doc[k] for k in ("relations", "relationships", "triples") if isinstance(doc.get(k), list)), None)
    alias_q = doc.get("query_results") if isinstance(doc.get("query_results"), list) else None
    if alias_n is not None or alias_e is not None or alias_q is not None:
        views.append((
            "aliases",
            alias_n if alias_n is not None else (doc.get("nodes") if isinstance(doc.get("nodes"), list) else []),
            alias_e if alias_e is not None else (doc.get("edges") if isinstance(doc.get("edges"), list) else []),
            alias_q if alias_q is not None else (doc.get("queries") if isinstance(doc.get("queries"), list) else []),
        ))
    for nest_k in ("knowledge_graph", "graph"):
        nv = doc.get(nest_k)
        if isinstance(nv, dict):
            nn = nv.get("nodes") if isinstance(nv.get("nodes"), list) else (nv.get("entities") if isinstance(nv.get("entities"), list) else [])
            ne = nv.get("edges") if isinstance(nv.get("edges"), list) else next((nv[k] for k in ("relations", "relationships", "triples") if isinstance(nv.get(k), list)), [])
            nq = nv.get("queries") if isinstance(nv.get("queries"), list) else (nv.get("query_results") if isinstance(nv.get("query_results"), list) else [])
            views.append((f"nested:{nest_k}", nn, ne, nq))
    return views


def _kg_digest(nodes: list[Any], edges: list[Any], queries: list[Any]) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str, str, str]], list[tuple[str, int, int]]]:
    n_dig = sorted(
        (str(n.get("id", "")), str(n.get("label", "")), str(n.get("entity_type", "")))
        for n in nodes if isinstance(n, dict)
    )
    e_dig = sorted(
        (
            str(e.get("id", "")),
            str(e.get("source", "")),
            str(e.get("relation", "")),
            str(e.get("target", "")),
            str((e.get("provenance") or {}).get("evidence_snippet", ""))[:80] if isinstance(e.get("provenance"), dict) else "",
        )
        for e in edges if isinstance(e, dict)
    )
    q_dig = sorted(
        (
            str(q.get("query_id", "")),
            len(q.get("matched_node_ids", [])) if isinstance(q.get("matched_node_ids"), list) else 0,
            len(q.get("matched_edges", [])) if isinstance(q.get("matched_edges"), list) else 0,
        )
        for q in queries if isinstance(q, dict)
    )
    return n_dig, e_dig, q_dig


def _extract_tokens(items: Any) -> list[str]:
    out: list[str] = []
    if not isinstance(items, list):
        return out
    for tok in items:
        if isinstance(tok, dict):
            for k in ("id", "node_id", "label"):
                v = str(tok.get(k) or "").strip()
                if v:
                    out.append(v)
        else:
            v = str(tok).strip()
            if v:
                out.append(v)
    return out


def verify_kg(
    case_path: Path,
    index_path: Path,
    kg_path: Path,
    result_path: Path,
    graphml_path: Path | None = None,
    strict: bool = False,
    write_verification: bool = False,
    allow_partial: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    check_errs: dict[str, list[str]] = {
        "contract_completeness": [],
        "coordinate_grounding": [],
        "verbatim_quote_grounding": [],
        "numeric_and_table_grounding": [],
        "schema_and_attribution": [],
        "alignment_and_non_merge": [],
        "query_and_graphml_sync": [],
        "missing_info_and_status": [],
    }

    def _add_err(cat: str, msg: str) -> None:
        errors.append(msg)
        check_errs.setdefault(cat, []).append(msg)

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    res = json.loads(result_path.read_text(encoding="utf-8"))
    status = str(res.get("status", "")).strip().lower()
    if status == "in_progress":
        _add_err("missing_info_and_status", "Result status is still 'in_progress'; complete KG merge, queries, and export before verification.")
    elif status not in VALID_STATUSES:
        _add_err("missing_info_and_status", f"Invalid result status {status!r}; expected one of {sorted(VALID_STATUSES)}.")

    # Load corpus index first so parse_status and source sets are known for strict status checks
    idx_data: dict[str, Any] = {}
    units_by_id: dict[str, dict[str, Any]] = {}
    pages_by_num: dict[int, tuple[str, str]] = {}
    papers_pages: dict[str, dict[int, tuple[str, str]]] = {}
    papers_paras: dict[str, dict[str, tuple[str, str]]] = {}
    paper_meta: dict[str, dict[str, Any]] = {}
    active_sources: set[str] = set()
    indexed_sources: set[str] = set()
    existing_kg_sources: set[str] = set()
    units_by_source: dict[str, list[dict[str, Any]]] = {}

    if index_path.is_file():
        idx_data = json.loads(index_path.read_text(encoding="utf-8"))
        paper_meta = idx_data.get("paper_meta", {}) if isinstance(idx_data.get("paper_meta"), dict) else {}
        indexed_sources.update(str(x) for x in idx_data.get("indexed_source_ids", []) if str(x).strip())
        existing_kg_sources.update(str(x) for x in idx_data.get("existing_kg_source_ids", []) if str(x).strip())
        for sr in idx_data.get("sources", []):
            if isinstance(sr, dict) and sr.get("source_id"):
                indexed_sources.add(str(sr["source_id"]))
        for u in idx_data.get("units", []):
            uid = str(u.get("unit_id", ""))
            raw_t = str(u.get("text", ""))
            nt, nd = _norm(raw_t), _norm_dehyphen(raw_t)
            sid = str(u.get("source_id") or "")
            if uid:
                units_by_id[uid] = u
            if sid:
                indexed_sources.add(sid)
                units_by_source.setdefault(sid, []).append(u)
            if not u.get("is_reference") and not u.get("garbled") and len(raw_t.strip()) >= 10 and sid:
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
            if sid:
                indexed_sources.add(sid)
            if isinstance(p.get("page"), int):
                pno = int(p["page"])
                pages_by_num[pno] = (nt, nd)
                if sid and pno not in papers_pages.get(sid, {}):
                    papers_pages.setdefault(sid, {})[pno] = (nt, nd)
            if p.get("paragraph_id") and sid and str(p["paragraph_id"]) not in papers_paras.get(sid, {}):
                papers_paras.setdefault(sid, {})[str(p["paragraph_id"])] = (nt, nd)
        for pid, plist in idx_data.get("papers", {}).items():
            indexed_sources.add(str(pid))
            for p in plist:
                nt, nd = _norm(p.get("text", "")), _norm_dehyphen(p.get("text", ""))
                if isinstance(p.get("page"), int):
                    papers_pages.setdefault(pid, {})[int(p["page"])] = (nt, nd)
                if p.get("paragraph_id"):
                    papers_paras.setdefault(pid, {})[str(p["paragraph_id"])] = (nt, nd)

    has_index = bool(units_by_id or pages_by_num or papers_pages or papers_paras)
    parse_status = str(res.get("parse_status") or idx_data.get("parse_status") or ("failed" if status == "failed" else "ok")).strip().lower()
    if strict and status != "failed" and not has_index and not (index_path.is_file() and parse_status == "failed"):
        _add_err("coordinate_grounding", f"Strict mode requires a populated corpus_index.json (--index {index_path}).")

    if strict and status == "partial" and not allow_partial and parse_status not in ("partial", "failed"):
        _add_err("missing_info_and_status", "Strict mode: status='partial' is rejected on readable corpus unless --allow-partial is passed.")
    if strict and parse_status == "partial":
        if not (res.get("missing_information") or res.get("uncertainty")):
            _add_err("missing_info_and_status", "parse_status='partial' requires non-empty missing_information or uncertainty documentation.")

    contract_schema: dict[str, Any] = {}
    contract_required: set[str] = set()
    if case_path.is_file():
        cd = json.loads(case_path.read_text(encoding="utf-8"))
        if cd.get("case_id") and res.get("case_id") != cd["case_id"]:
            _add_err("contract_completeness", "case_id mismatch.")
        contract_schema, contract_required = _extract_contract_keys(cd.get("output_contract"))
        if contract_required:
            miss = [k for k in sorted(contract_required) if k not in res]
            if miss:
                _add_err("contract_completeness", f"Missing output_contract keys: {miss}")
            elif strict and (status == "completed" or (status == "partial" and not allow_partial)):
                for k in sorted(contract_required):
                    if k in SKIP_EMPTY_CONTRACT_KEYS:
                        continue
                    v = res.get(k)
                    if v is None or v == {} or (isinstance(v, str) and (not v.strip() or v.strip().lower() in PLACEHOLDER_STRINGS)):
                        _add_err("contract_completeness", f"Strict mode: output_contract key {k!r} is missing/placeholder ({v!r}).")
                    spec_v = contract_schema.get(k)
                    if isinstance(spec_v, dict) and not (set(spec_v.keys()) <= {"type", "description", "required", "items", "enum", "default"} and "type" in spec_v) and isinstance(v, dict):
                        _, sub_req = _extract_contract_keys(spec_v)
                        sub_miss = [sk for sk in sorted(sub_req) if sk not in v]
                        if sub_miss:
                            _add_err("contract_completeness", f"Missing nested output_contract keys under {k!r}: {sub_miss}")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            _add_err("contract_completeness", f"Missing audit key: {k}")

    # Extract KG payload from result.json (authoritative) AND verify digest sync against knowledge_graph.json + alias/nested mirrors
    res_views = _extract_kg_views(res)
    kg_file_data = json.loads(kg_path.read_text(encoding="utf-8")) if kg_path.is_file() else None

    if res_views:
        _, nodes, edges, queries = res_views[0]
        base_dig = _kg_digest(nodes, edges, queries)
        for vname, vn, ve, vq in res_views[1:]:
            if _kg_digest(vn, ve, vq) != base_dig:
                _add_err("query_and_graphml_sync", f"result.json {vname} view is out of sync with canonical KG fields.")
    elif kg_file_data is not None:
        nodes = kg_file_data.get("nodes", [])
        edges = kg_file_data.get("edges", [])
        queries = kg_file_data.get("queries", [])
    else:
        nodes, edges, queries = [], [], []

    if kg_file_data is not None and res_views:
        kg_dig = _kg_digest(
            kg_file_data.get("nodes", []),
            kg_file_data.get("edges", []),
            kg_file_data.get("queries", []),
        )
        if _kg_digest(nodes, edges, queries) != kg_dig:
            _add_err(
                "query_and_graphml_sync",
                f"knowledge_graph.json ({len(kg_file_data.get('nodes', []))} nodes, {len(kg_file_data.get('edges', []))} edges) content out of sync with result.json ({len(nodes)} nodes, {len(edges)} edges).",
            )

    kg_meta = kg_file_data if isinstance(kg_file_data, dict) else res

    # GraphML sync check
    resolved_graphml = graphml_path
    if resolved_graphml is None and isinstance(res.get("graphml_path"), str) and res["graphml_path"].strip():
        cand_gml = result_path.parent / res["graphml_path"].strip()
        if cand_gml.is_file() or status == "completed":
            resolved_graphml = cand_gml
    if resolved_graphml is not None:
        if not resolved_graphml.is_file():
            _add_err("query_and_graphml_sync", f"Missing GraphML file: {resolved_graphml}")
        else:
            try:
                gml_tree = ET.parse(str(resolved_graphml))
                gml_root = gml_tree.getroot()
                gml_nodes = [el for el in gml_root.iter() if el.tag.split("}")[-1] == "node"]
                gml_edges = [el for el in gml_root.iter() if el.tag.split("}")[-1] == "edge"]
                if len(gml_nodes) != len(nodes) or len(gml_edges) != len(edges):
                    _add_err("query_and_graphml_sync", f"GraphML ({len(gml_nodes)} nodes, {len(gml_edges)} edges) out of sync with KG ({len(nodes)} nodes, {len(edges)} edges).")
            except Exception as exc:
                _add_err("query_and_graphml_sync", f"Invalid GraphML XML: {exc}")

    if status in ("completed", "partial") and parse_status != "failed" and active_sources and not allow_partial:
        if not nodes or not edges:
            _add_err("contract_completeness", "Readable corpus requires non-empty nodes and edges.")

    # Track documented non-merge & homonym protections
    documented_non_merge_tokens: set[str] = set()
    for nm in (kg_meta.get("non_merge_records") or res.get("non_merge_records") or []):
        if isinstance(nm, dict):
            for tok in _extract_tokens(nm.get("resolved_node_ids") or nm.get("labels_or_ids") or nm.get("nodes") or []):
                documented_non_merge_tokens.add(tok)
                documented_non_merge_tokens.add(_norm(tok))
            if nm.get("shared_term"):
                documented_non_merge_tokens.add(_norm(str(nm["shared_term"])))
    for hc in (kg_meta.get("homonym_conflicts") or res.get("homonym_conflicts") or []):
        if isinstance(hc, dict):
            for k in ("acronym", "short_form", "shared_term"):
                if hc.get(k):
                    documented_non_merge_tokens.add(_norm(str(hc[k])))
            for tok in _extract_tokens((hc.get("resolved_node_ids") or []) + (hc.get("nodes") or []) + (hc.get("labels_or_ids") or [])):
                documented_non_merge_tokens.add(tok)
                documented_non_merge_tokens.add(_norm(tok))

    node_ids = {n["id"] for n in nodes if isinstance(n, dict) and "id" in n}
    edge_ids = {e["id"] for e in edges if isinstance(e, dict) and "id" in e}
    if len(node_ids) != len(nodes):
        _add_err("schema_and_attribution", "Duplicate or missing node IDs detected.")

    seen_label_type: dict[tuple[str, str], dict[str, Any]] = {}
    node_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    node_sources_covered: set[str] = set()
    edge_sources_covered: set[str] = set()
    node_has_e2_edge: set[str] = set()

    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id", "?"))
        lbl = str(n.get("label", "")).strip()
        etype = str(n.get("entity_type", "")).strip()
        nlbl = _norm(lbl)
        if not lbl:
            _add_err("schema_and_attribution", f"Node {nid}: empty label.")
        elif nlbl in WEAK_ENTITY_LABELS and not (lbl.isupper() and len(lbl) <= 3):
            _add_err("schema_and_attribution", f"Node {nid}: weak pronoun/generic label {lbl!r}; resolve to concrete named entity.")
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
                    _add_err("alignment_and_non_merge", msg)
                else:
                    warnings.append(msg)
        else:
            seen_label_type[lt_key] = n
        provs = n.get("provenance")
        if not isinstance(provs, list) or not provs:
            _add_err("coordinate_grounding", f"Node {nid} lacks provenance list.")
        else:
            for pr in provs:
                if not isinstance(pr, dict):
                    _add_err("coordinate_grounding", f"Node {nid} has invalid provenance entry.")
                    continue
                sid = str(pr.get("source_id") or pr.get("paper_id") or "").strip()
                snip = str(pr.get("evidence_snippet") or "").strip()
                if not sid:
                    _add_err("coordinate_grounding", f"Node {nid} provenance missing source_id.")
                else:
                    node_sources_covered.add(sid)
                if len(snip) < 5:
                    _add_err("verbatim_quote_grounding", f"Node {nid} provenance missing valid evidence_snippet.")

    for e in edges:
        if not isinstance(e, dict):
            continue
        eid = str(e.get("id", "?"))
        src_id, tgt_id = e.get("source"), e.get("target")
        if src_id not in node_ids or tgt_id not in node_ids:
            _add_err("schema_and_attribution", f"Dangling edge {eid}: {src_id} -> {tgt_id}")
        else:
            node_degree[src_id] = node_degree.get(src_id, 0) + 1
            node_degree[tgt_id] = node_degree.get(tgt_id, 0) + 1
            if e.get("evidence_level") == "E2_table_or_derived":
                node_has_e2_edge.add(str(src_id))
                node_has_e2_edge.add(str(tgt_id))
        rel = str(e.get("relation", ""))
        if rel not in VALID_RELATIONS and not DOMAIN_REL_RE.match(rel):
            _add_err("schema_and_attribution", f"Edge {eid}: invalid relation {rel!r} outside controlled schema.")
        attr = str(e.get("attribution") or "").strip()
        if attr and attr not in VALID_ATTRIBUTIONS:
            _add_err("schema_and_attribution", f"Edge {eid}: invalid attribution {attr!r}; expected {sorted(VALID_ATTRIBUTIONS)}.")
        ev_lvl = str(e.get("evidence_level") or "").strip()
        if ev_lvl and ev_lvl not in VALID_EVIDENCE_LEVELS:
            _add_err("schema_and_attribution", f"Edge {eid}: invalid evidence_level {ev_lvl!r}; expected {sorted(VALID_EVIDENCE_LEVELS)}.")
        if attr == "reported_prior_work" and ev_lvl == "E1_direct_explicit":
            warnings.append(f"Edge {eid}: reported_prior_work paired with E1_direct_explicit (consider E3_secondary_reported).")
        prov = e.get("provenance", {})
        if not isinstance(prov, dict) or len(str(prov.get("evidence_snippet") or "").strip()) < 5:
            _add_err("verbatim_quote_grounding", f"Edge {eid} lacks valid evidence_snippet.")
            sid = ""
        else:
            sid = str(prov.get("source_id") or prov.get("paper_id") or "").strip()
            if attr == "author_claim" and THIRD_PARTY_CITE_RE.search(str(prov.get("evidence_snippet") or "")):
                warnings.append(f"Edge {eid}: attribution='author_claim' cites third-party study phrasing; verify if reported_prior_work.")
        if sid:
            edge_sources_covered.add(sid)
        elif isinstance(prov, dict):
            _add_err("coordinate_grounding", f"Edge {eid} provenance lacks source_id.")
        if rel in ("outperforms", "compares") and not str(e.get("conditions", "")).strip():
            warnings.append(f"Edge {eid} ({rel}) lacks explicit experimental conditions.")

    for nid, deg in node_degree.items():
        if deg == 0 and len(nodes) > 1:
            warnings.append(f"Isolated node {nid} has degree 0.")

    for u in (kg_meta.get("uncertain_relations") or res.get("uncertain_relations") or []):
        if isinstance(u, dict) and (u.get("source") not in node_ids or u.get("target") not in node_ids):
            _add_err("schema_and_attribution", f"Dangling uncertain_relation: {u.get('source')} -> {u.get('target')}")

    # Query verification
    if len(queries) < 3 and not allow_partial and parse_status != "failed":
        _add_err("query_and_graphml_sync", f"Expected >= 3 real queries, found {len(queries)}.")
    seen_qids: set[str] = set()
    non_empty_queries = 0
    for q in queries:
        if not isinstance(q, dict):
            continue
        qid = str(q.get("query_id", "?"))
        if qid in seen_qids:
            _add_err("query_and_graphml_sync", f"Duplicate query_id: {qid}")
        seen_qids.add(qid)
        mn = q.get("matched_node_ids", [])
        me_list = q.get("matched_edges", [])
        if mn or me_list:
            non_empty_queries += 1
        for nid in mn:
            if nid not in node_ids:
                _add_err("query_and_graphml_sync", f"Query {qid}: matched_node_ids references non-existent node {nid!r}.")
        for me in me_list:
            if isinstance(me, dict):
                meid = me.get("id")
                if meid and meid not in edge_ids:
                    _add_err("query_and_graphml_sync", f"Query {qid}: matched_edges references non-existent edge {meid!r}.")
                elif me.get("source") not in node_ids or me.get("target") not in node_ids:
                    _add_err("query_and_graphml_sync", f"Query {qid}: matched_edges has dangling endpoints.")
    if active_sources and parse_status != "failed" and not allow_partial and edges and len(queries) >= 3 and non_empty_queries < min(2, len(edges)):
        _add_err("query_and_graphml_sync", f"At least {min(2, len(edges))} queries must match real subgraph nodes/edges (got {non_empty_queries}).")

    # Metadata isolation check whenever >=2 sources exist in result.json
    res_sources = [sr for sr in res.get("sources", []) if isinstance(sr, dict)]
    if len(res_sources) >= 2:
        seen_dois: dict[str, str] = {}
        seen_titles: dict[str, str] = {}
        for sr in res_sources:
            sid = str(sr.get("source_id") or sr.get("name") or "")
            doi = str(sr.get("doi") or "").strip().lower()
            title = _norm(str(sr.get("title") or ""))
            if doi and doi != "unknown":
                if doi in seen_dois and seen_dois[doi] != sid:
                    _add_err("alignment_and_non_merge", f"Metadata cross-contamination: duplicate DOI {doi!r} shared by {seen_dois[doi]} and {sid}.")
                seen_dois[doi] = sid
            if title and len(title) >= 12:
                if title in seen_titles and seen_titles[title] != sid:
                    _add_err("alignment_and_non_merge", f"Metadata cross-contamination: duplicate title shared by {seen_titles[title]} and {sid}.")
                seen_titles[title] = sid

    # Multi-paper coverage & alignment guardrail checks
    if len(active_sources) >= 2 and status in ("completed", "partial") and not allow_partial:
        missing_node_srcs = sorted(active_sources - node_sources_covered)
        missing_edge_srcs = sorted(active_sources - edge_sources_covered)
        if missing_node_srcs:
            _add_err("alignment_and_non_merge", f"Multi-paper coverage gap: source(s) {missing_node_srcs} contributed 0 nodes.")
        if missing_edge_srcs:
            _add_err("alignment_and_non_merge", f"Multi-paper coverage gap: source(s) {missing_edge_srcs} contributed 0 edges.")
        has_align = bool(
            (kg_meta.get("merge_records") or res.get("merge_records"))
            or (kg_meta.get("non_merge_records") or res.get("non_merge_records"))
            or (kg_meta.get("homonym_conflicts") or res.get("homonym_conflicts"))
        )
        if not has_align:
            _add_err("alignment_and_non_merge", "Multi-paper corpus requires explicit cross-paper alignment decisions in merge_records, non_merge_records, or homonym_conflicts.")

    # Grounding, XML formula & Numeric/Table audit
    def _lookup_targets(prov: dict[str, Any], label: str) -> tuple[list[tuple[str, str]], list[str], bool, bool]:
        pid = str(prov.get("source_id") or prov.get("paper_id") or "").strip()
        uid_ref = prov.get("unit_id")
        para_id = prov.get("paragraph_id")
        pno = prov.get("page")
        if pid and pid in existing_kg_sources and pid not in indexed_sources:
            return [], [], False, True  # Inherited historical source from existing_kg.json

        meta = paper_meta.get(pid, {})
        targets: list[tuple[str, str]] = []
        raw_texts: list[str] = []
        has_xml_note = False

        if meta.get("location_type") == "paragraph_id" or prov.get("location_type") == "paragraph_id":
            if isinstance(pno, int):
                _add_err("coordinate_grounding", f"{label}: paragraph_id corpus '{pid}' must NOT fabricate PDF page={pno}.")
                return [], [], False, False
            if not para_id or pid not in papers_paras or str(para_id) not in papers_paras[pid]:
                _add_err("coordinate_grounding", f"{label}: invalid paragraph_id {para_id!r} for source {pid!r}.")
                return [], [], False, False
            targets.append(papers_paras[pid][str(para_id)])

        if isinstance(uid_ref, str) and uid_ref in units_by_id:
            u = units_by_id[uid_ref]
            raw_u = str(u.get("text", ""))
            raw_texts.append(raw_u)
            if u.get("xml_formula_note"):
                has_xml_note = True
                raw_texts.append(str(u["xml_formula_note"]))
            if u.get("xml_formula_tokens"):
                has_xml_note = True
                raw_texts.append(" ".join(str(x) for x in u["xml_formula_tokens"]))
            pair = (_norm(raw_u), _norm_dehyphen(raw_u))
            if pair not in targets:
                targets.append(pair)
        if not targets and para_id and pid in papers_paras and str(para_id) in papers_paras[pid]:
            targets.append(papers_paras[pid][str(para_id)])
        if not targets and isinstance(pno, int):
            if pid and pid in papers_pages and pno in papers_pages[pid]:
                cur_pair = papers_pages[pid][pno]
                targets.append(cur_pair)
                if (pno + 1) in papers_pages[pid]:
                    nxt_pair = papers_pages[pid][pno + 1]
                    targets.append((f"{cur_pair[0]} {nxt_pair[0][:400]}", f"{cur_pair[1]} {nxt_pair[1][:400]}"))
                if (pno - 1) in papers_pages[pid]:
                    prv_pair = papers_pages[pid][pno - 1]
                    targets.append((f"{prv_pair[0][-400:]} {cur_pair[0]}", f"{prv_pair[1][-400:]} {cur_pair[1]}"))
            elif (not pid or len(indexed_sources) <= 1) and pno in pages_by_num:
                cur_pair = pages_by_num[pno]
                targets.append(cur_pair)
                if (pno + 1) in pages_by_num:
                    nxt_pair = pages_by_num[pno + 1]
                    targets.append((f"{cur_pair[0]} {nxt_pair[0][:400]}", f"{cur_pair[1]} {nxt_pair[1][:400]}"))
                if (pno - 1) in pages_by_num:
                    prv_pair = pages_by_num[pno - 1]
                    targets.append((f"{prv_pair[0][-400:]} {cur_pair[0]}", f"{prv_pair[1][-400:]} {cur_pair[1]}"))
            else:
                _add_err("coordinate_grounding", f"{label}: invalid page {pno!r} for source {pid!r}.")
                return [], [], False, False
        if not targets:
            _add_err("coordinate_grounding", f"{label}: unresolved provenance coordinates (source={pid!r}, unit_id={uid_ref!r}, para={para_id!r}, page={pno!r}).")
        return targets, raw_texts, has_xml_note, False

    def _verify_table_anchor(ta: Any, owner_lbl: str, sid: str, back_text: str) -> None:
        nonlocal table_anchors_checked
        table_anchors_checked += 1
        if not isinstance(ta, dict) or not str(ta.get("table_id", "")).strip() or not str(ta.get("value", "")).strip():
            _add_err("numeric_and_table_grounding", f"{owner_lbl}: table_anchor must be a dict with non-empty 'table_id' and 'value'.")
            return
        tval = str(ta.get("value", "")).strip()
        tid = str(ta.get("table_id", "")).strip()
        extra_tbl_texts: list[str] = [back_text]
        ta_uid = str(ta.get("unit_id") or "").strip()
        if ta_uid and ta_uid in units_by_id:
            extra_tbl_texts.append(str(units_by_id[ta_uid].get("text", "")))
        for su in units_by_source.get(sid, []):
            if su.get("is_table") or tid in (su.get("figure_table_refs") or []) or _norm(tid) in _norm(str(su.get("paragraph_id") or "")):
                extra_tbl_texts.append(str(su.get("text", "")))
        combined_back = " ".join(extra_tbl_texts)
        if not combined_back.strip():
            return
        if _norm(tval) in _norm(combined_back):
            return
        t_nums = _extract_salient_numbers(tval)
        if not t_nums:
            raw_t_nums = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?(?:e[+-]?\d+)?", tval, re.I)
            t_nums = [(rn, "%" in tval) for rn in raw_t_nums]
        if t_nums and all(_number_in_source(tn, combined_back, is_pct=ip) for tn, ip in t_nums):
            return
        _add_err("numeric_and_table_grounding", f"{owner_lbl}: table_anchor value {tval!r} ({tid}) not grounded in cited unit/table.")

    node_map_by_id = {str(n.get("id", "")): n for n in nodes if isinstance(n, dict) and "id" in n}
    node_checked = node_matched = edge_checked = edge_matched = 0
    inherited_unindexed_anchors = 0
    table_anchors_checked = 0
    indexed_node_provs = 0
    indexed_edge_provs = 0

    if has_index:
        for n in nodes:
            if not isinstance(n, dict):
                continue
            nid = str(n.get("id", "?"))
            for pr in (n.get("provenance") or []):
                if not isinstance(pr, dict):
                    continue
                snip = str(pr.get("evidence_snippet", ""))
                targets, raw_txts, has_xml_note, is_inherited = _lookup_targets(pr, f"Node {nid}")
                if is_inherited:
                    inherited_unindexed_anchors += 1
                    continue
                indexed_node_provs += 1
                back = snip + " " + " ".join(raw_txts)
                if pr.get("table_anchor") is not None:
                    _verify_table_anchor(pr["table_anchor"], f"Node {nid}", str(pr.get("source_id") or ""), back)
                if targets and snip:
                    node_checked += 1
                    ok_s, reason = _match_snippet(snip, targets, has_xml_note=has_xml_note)
                    if ok_s:
                        node_matched += 1
                    elif reason == "tail_mismatch":
                        _add_err("verbatim_quote_grounding", f"Node {nid}: evidence_snippet prefix matches source but body/tail diverges.")
                    else:
                        _add_err("verbatim_quote_grounding", f"Node {nid}: evidence_snippet not grounded verbatim in source.")
                    n_nums = _extract_salient_numbers(str(n.get("label", "")))
                    if n_nums:
                        miss_n = [(x, ip) for x, ip in n_nums if not _number_in_source(x, back, is_pct=ip)]
                        is_derived_node = (n.get("evidence_level") == "E2_table_or_derived") or (nid in node_has_e2_edge) or (pr.get("table_anchor") is not None)
                        if miss_n and not is_derived_node:
                            _add_err("numeric_and_table_grounding", f"Node {nid}: numeric value(s) {[x for x, _ in miss_n]} in label not found in cited source.")

        for e in edges:
            if not isinstance(e, dict):
                continue
            eid = str(e.get("id", "?"))
            pr = e.get("provenance", {})
            if not isinstance(pr, dict):
                continue
            snip = str(pr.get("evidence_snippet", ""))
            targets, raw_txts, has_xml_note, is_inherited = _lookup_targets(pr, f"Edge {eid}")
            if is_inherited:
                inherited_unindexed_anchors += 1
                continue
            indexed_edge_provs += 1
            ep_texts: list[str] = [snip, *raw_txts]
            for ep_id in (e.get("source"), e.get("target")):
                ep_node = node_map_by_id.get(str(ep_id or ""))
                if ep_node:
                    for ep_pr in (ep_node.get("provenance") or []):
                        if isinstance(ep_pr, dict):
                            ep_texts.append(str(ep_pr.get("evidence_snippet", "")))
                            ep_uid = ep_pr.get("unit_id")
                            if isinstance(ep_uid, str) and ep_uid in units_by_id:
                                eu = units_by_id[ep_uid]
                                ep_texts.append(str(eu.get("text", "")))
                                if eu.get("xml_formula_note"):
                                    ep_texts.append(str(eu["xml_formula_note"]))
                                if eu.get("xml_formula_tokens"):
                                    ep_texts.append(" ".join(str(x) for x in eu["xml_formula_tokens"]))
            back = " ".join(ep_texts)
            if pr.get("table_anchor") is not None:
                _verify_table_anchor(pr["table_anchor"], f"Edge {eid}", str(pr.get("source_id") or ""), back)
            if targets and snip:
                edge_checked += 1
                ok_s, reason = _match_snippet(snip, targets, has_xml_note=has_xml_note)
                if ok_s:
                    edge_matched += 1
                elif reason == "tail_mismatch":
                    _add_err("verbatim_quote_grounding", f"Edge {eid}: evidence_snippet prefix matches source but body/tail diverges.")
                else:
                    _add_err("verbatim_quote_grounding", f"Edge {eid}: evidence_snippet not grounded verbatim in source.")
                e_nums = _extract_salient_numbers(f"{e.get('conditions', '')} {e.get('object', '')}")
                if e_nums:
                    miss_n = [(x, ip) for x, ip in e_nums if not _number_in_source(x, back, is_pct=ip)]
                    if miss_n and e.get("evidence_level") != "E2_table_or_derived":
                        _add_err("numeric_and_table_grounding", f"Edge {eid}: numeric value(s) {[x for x, _ in miss_n]} in edge/conditions not found in cited quote/unit.")

        if indexed_node_provs > 0 and node_checked == 0:
            _add_err("verbatim_quote_grounding", "Zero indexed node provenance anchors could be checked against corpus_index.")
        if indexed_edge_provs > 0 and edge_checked == 0:
            _add_err("verbatim_quote_grounding", "Zero indexed edge provenance anchors could be checked against corpus_index.")
        if node_checked > 0 and (node_matched / node_checked) < 0.85:
            _add_err("verbatim_quote_grounding", f"Node provenance match rate too low: {node_matched}/{node_checked}")
        if edge_checked > 0 and (edge_matched / edge_checked) < 0.85:
            _add_err("verbatim_quote_grounding", f"Edge provenance match rate too low: {edge_matched}/{edge_checked}")

    if status == "failed":
        case_status = "failed"
    elif not nodes and not active_sources and parse_status in ("partial", "failed"):
        case_status = "blocked"
    elif parse_status == "failed":
        case_status = "failed"
    elif errors or status in ("in_progress", "partial"):
        case_status = "incomplete"
    else:
        case_status = "complete"

    checks = {
        "contract_completeness": "fail" if check_errs["contract_completeness"] else "pass",
        "coordinate_grounding": "fail" if check_errs["coordinate_grounding"] else "pass",
        "verbatim_quote_grounding": "fail" if check_errs["verbatim_quote_grounding"] else "pass",
        "numeric_and_table_grounding": "fail" if check_errs["numeric_and_table_grounding"] else "pass",
        "schema_and_attribution": "fail" if check_errs["schema_and_attribution"] else "pass",
        "alignment_and_non_merge": "fail" if check_errs["alignment_and_non_merge"] else "pass",
        "query_and_graphml_sync": "fail" if check_errs["query_and_graphml_sync"] else "pass",
        "missing_info_and_status": "fail" if check_errs["missing_info_and_status"] else "pass",
    }

    report = {
        "ok": len(errors) == 0,
        "status": status,
        "parse_status": parse_status,
        "case_status": case_status,
        "nodes": len(nodes),
        "edges": len(edges),
        "queries": len(queries),
        "papers_indexed": max(len(active_sources), len(papers_pages), len(papers_paras), 1 if pages_by_num else 0),
        "node_anchors_checked": node_checked,
        "node_anchor_hit_rate": round(node_matched / node_checked, 4) if node_checked else 1.0,
        "edge_anchors_checked": edge_checked,
        "edge_anchor_hit_rate": round(edge_matched / edge_checked, 4) if edge_checked else 1.0,
        "table_anchors_checked": table_anchors_checked,
        "inherited_unindexed_anchors": inherited_unindexed_anchors,
        "checks": checks,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }

    if write_verification:
        res["parse_status"] = parse_status
        res["case_status"] = case_status
        if ("document_structure" in contract_required or "document_structure" in res) and not res.get("document_structure") and idx_data.get("document_structure"):
            res["document_structure"] = idx_data["document_structure"]
        if "missing_information" not in res:
            res["missing_information"] = idx_data.get("missing_information", [])
        ver_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        res["verification"] = {
            "verified_at_utc": ver_ts,
            "ok": report["ok"],
            "strict": strict,
            "parse_status": parse_status,
            "case_status": case_status,
            "nodes": len(nodes),
            "edges": len(edges),
            "queries": len(queries),
            "node_anchor_hit_rate": report["node_anchor_hit_rate"],
            "edge_anchor_hit_rate": report["edge_anchor_hit_rate"],
            "table_anchors_checked": table_anchors_checked,
            "checks": checks,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors[:20],
            "warnings": warnings[:20],
        }
        cr = res.get("change_records")
        if not isinstance(cr, list):
            cr = []
        cr = [x for x in cr if not (isinstance(x, dict) and x.get("step") == "verify")]
        cr.append({
            "step": "verify",
            "timestamp_utc": ver_ts,
            "summary": f"Verification ok={report['ok']}, case_status={case_status!r}, parse_status={parse_status!r}, node_hit={report['node_anchor_hit_rate']}, edge_hit={report['edge_anchor_hit_rate']}.",
        })
        res["change_records"] = cr
        result_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Knowledge Graph grounding, dual-paper isolation, non-merge guardrails & queries.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--index", "--pages-json", dest="index", type=Path, default=Path("/app/work/corpus_index.json"))
    parser.add_argument("--kg", type=Path, default=Path("/app/output/knowledge_graph.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--graphml", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Enforce strict grounding, sync, non-merge registration, and output_contract completion checks.")
    parser.add_argument("--write-verification", action="store_true", help="Write self-verifying checks, parse_status, and case_status into result.json.")
    parser.add_argument("--allow-partial", action="store_true", help="Permit status='partial' under --strict (e.g., partial checkpoint or unreadable corpus).")
    args = parser.parse_args()

    rep = verify_kg(
        args.case_json,
        args.index,
        args.kg,
        args.result,
        graphml_path=args.graphml,
        strict=args.strict,
        write_verification=args.write_verification,
        allow_partial=args.allow_partial,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
