#!/usr/bin/env python3
"""Grounded scientific literature knowledge graph builder, query runner, and incremental merger."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ACR_RE = re.compile(r"\b([A-Z][A-Za-z0-9-]{2,}(?:\s+[A-Za-z0-9-]+){1,4})\s*\(([A-Z][A-Z0-9-]{1,10})\)")
CAP_ENTITY_RE = re.compile(r"\b(?:[A-Z][A-Za-z-]+\s+et\s+al\.|[A-Z][A-Za-z0-9-]+(?:\s+[A-Z][A-Za-z0-9-]+){1,3}|[A-Z][A-Z0-9-]{2,12}|[A-Z][a-z]+[A-Z][A-Za-z0-9-]*|(?:[A-Z][a-z]?\d+){2,}[A-Za-z0-9]*)(?:\b|(?<=\.))")
REL_PATTERNS = [
    ("outperforms", re.compile(r"\b(outperforms?|surpass(?:es|ed)?|exceeds?|beats?)\b|优于", re.I)),
    ("compares", re.compile(r"\b(compar(?:es?|ed)\s+(?:with|to)|versus|vs\.?)\b|比较|对比", re.I)),
    ("evaluated_on", re.compile(r"\b(evaluat(?:es?|ed)\s+on|tested\s+on|trained\s+on|fine-tuned\s+on|benchmark(?:ed)?\s+on)\b|评测于|训练于", re.I)),
    ("improves", re.compile(r"\b(improves?|achieves?|boosts?|enhances?|reduces?)\b|提升|降低", re.I)),
    ("uses", re.compile(r"\b(us(?:es?|ed|ing)|employs?|applies?|adopts?|based\s+on)\b|采用|使用|基于", re.I)),
    ("supports", re.compile(r"\b(supports?|confirms?|consistent\s+with|validates?)\b|支持|验证", re.I)),
    ("contradicts", re.compile(r"\b(contradicts?|conflicts?\s+with|inconsistent\s+with|refutes?)\b|矛盾|反驳", re.I)),
    ("derived_from", re.compile(r"\b(derived\s+from|extends?|builds?\s+on|adapted\s+from)\b|源自|扩展自", re.I)),
]
CITE_RE = re.compile(r"(\[\d+\]|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?\))")


def _find_sources(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> list[Path]:
    found: list[Path] = []
    if explicit and explicit.is_file():
        found.append(explicit)
    for k in ("pdf_path", "input_pdf", "source_path", "text_path", "file_path"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            p = Path(v.strip())
            if not p.is_absolute():
                p = base_dir / p
            if p.is_file() and p not in found:
                found.append(p)
    if not found and base_dir.is_dir():
        for ext in ("*.pdf", "*.md", "*.txt"):
            for p in sorted(base_dir.glob(ext)):
                if p.name != "task.md" and p not in found:
                    found.append(p)
    return found


def _load_pages(src: Path) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    if src.suffix.lower() != ".pdf":
        return [{"page": 1, "text": src.read_text(encoding="utf-8", errors="replace").strip()}], "plain_text", []
    try:
        import fitz

        doc = fitz.open(str(src))
        if doc.is_encrypted and doc.needs_pass:
            return [], "fitz", [{"page": None, "issue": "encrypted_pdf", "detail": "Encrypted PDF."}]
        return [{"page": i + 1, "text": (p.get_text("text") or "").strip()} for i, p in enumerate(doc)], "fitz", []
    except Exception:
        pass
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            parts = proc.stdout.split("\f")
            if parts and not parts[-1].strip():
                parts = parts[:-1]
            return [{"page": i + 1, "text": t.strip()} for i, t in enumerate(parts)], "pdftotext", []
    return [], "none", [{"page": None, "issue": "missing_backend", "detail": "No fitz or pdftotext available."}]


def _norm_key(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip().lower())


def _make_paper_id(src: Path) -> str:
    generic = {"paper.pdf", "source.pdf", "document.pdf", "main.pdf", "paper.txt", "paper.md"}
    if src.name.lower() in generic and src.parent.name and src.parent.name not in {"input", "work", "output", "."}:
        return f"{src.parent.name}/{src.name}"
    return src.name


def _infer_entity_type(name: str) -> str:
    low = name.lower()
    if "et al." in low:
        return "researcher"
    if re.search(r"(?:[A-Z][a-z]?\d+){2,}", name):
        return "material"
    if any(k in low for k in ("bleu", "f1", "accuracy", "score", "perplexity", "loss", "rouge", "rmse")):
        return "metric"
    if any(k in low for k in ("glue", "squad", "wmt", "mnli", "imagenet", "benchmark", "corpus", "dataset")):
        return "dataset_or_benchmark"
    if any(k in low for k in ("transformer", "bert", "lora", "attention", "network", "model", "layer", "encoder", "decoder")):
        return "method_or_model"
    return "concept_or_term"


def build_graph(pages: list[dict[str, Any]], paper_id: str) -> dict[str, Any]:
    alias_to_canonical: dict[str, str] = {}
    alias_records: list[dict[str, Any]] = []
    entity_mentions: dict[str, list[dict[str, Any]]] = defaultdict(list)

    clean_pages = [{"page": p["page"], "text": re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "", p["text"]))} for p in pages]

    # Pass 1: discover explicit acronym pairs Full Name (ACR) with homonym protection
    acr_expansions: dict[str, set[str]] = defaultdict(set)
    for p in clean_pages:
        for full, acr in ACR_RE.findall(p["text"]):
            acr_expansions[_norm_key(acr)].add(_norm_key(full))

    homonym_conflicts: list[dict[str, Any]] = []
    for p in clean_pages:
        pno = p["page"]
        txt = p["text"]
        for full, acr in ACR_RE.findall(txt):
            full_clean = full.strip()
            ak = _norm_key(acr)
            if len(acr_expansions[ak]) > 1:
                if not any(h["acronym"] == acr for h in homonym_conflicts):
                    homonym_conflicts.append(
                        {
                            "issue": "homonym_acronym_conflict",
                            "acronym": acr,
                            "expansions": sorted(acr_expansions[ak]),
                            "detail": f"Skipped auto-merge for '{acr}' because multiple expansions were observed.",
                        }
                    )
                continue
            if ak not in alias_to_canonical:
                alias_to_canonical[ak] = full_clean
                alias_to_canonical[_norm_key(full_clean)] = full_clean
                alias_records.append(
                    {
                        "canonical": full_clean,
                        "aliases": [full_clean, acr],
                        "merge_basis": f"explicit_parenthetical_definition on page {pno}",
                        "page": pno,
                    }
                )

    # Pass 2: collect grounded entities across pages
    freq: Counter[str] = Counter()
    for p in clean_pages:
        pno = p["page"]
        flat = p["text"]
        sentences = re.split(r"(?<=[.!?。！？])\s+", flat)
        for sent in sentences:
            for m in CAP_ENTITY_RE.findall(sent):
                if (len(m) < 4 and _norm_key(m) not in alias_to_canonical) or len(m) < 3 or m.split()[0] in {"The", "This", "These", "Those", "In", "On", "For", "As", "We", "However", "Table", "Figure"}:
                    continue
                canon = alias_to_canonical.get(_norm_key(m), m.strip())
                freq[canon] += 1
                if len(entity_mentions[canon]) < 5:
                    entity_mentions[canon].append({"paper_id": paper_id, "page": pno, "evidence_snippet": sent[:220]})

    # Keep top grounded entities (>=2 mentions or acronym-linked)
    selected = [
        name for name, cnt in freq.most_common(45) if cnt >= 2 or _norm_key(name) in alias_to_canonical
    ][:30]
    if not selected:
        selected = [name for name, _ in freq.most_common(15)]

    nodes: list[dict[str, Any]] = []
    name_to_id: dict[str, str] = {}
    for idx, name in enumerate(selected, start=1):
        nid = f"N_{idx:03d}"
        name_to_id[name] = nid
        aliases = next((a["aliases"] for a in alias_records if a["canonical"] == name), [name])
        ev = entity_mentions[name]
        nodes.append(
            {
                "id": nid,
                "label": name,
                "entity_type": _infer_entity_type(name),
                "aliases": aliases,
                "provenance": ev,
            }
        )

    # Pass 3: extract directed evidence-backed edges between grounded entities
    edges: list[dict[str, Any]] = []
    uncertain_relations: list[dict[str, Any]] = []
    edge_seen: set[tuple[str, str, str]] = set()

    for p in clean_pages:
        pno = p["page"]
        flat = p["text"]
        for sent in re.split(r"(?<=[.!?。！？])\s+", flat):
            present = [
                n["label"]
                for n in nodes
                if any(
                    len(al) >= 3 and re.search(r"\b" + re.escape(al) + r"(?:\b|(?<=\.))", sent)
                    for al in n.get("aliases", [n["label"]])
                )
            ]
            if len(present) < 2:
                continue
            src_ent, dst_ent = present[0], present[1]
            matched_rel = None
            for rtype, rpat in REL_PATTERNS:
                if rpat.search(sent):
                    matched_rel = rtype
                    break
            attribution = "reported_prior_work" if CITE_RE.search(sent) else "author_claim"
            if matched_rel:
                key = (name_to_id[src_ent], matched_rel, name_to_id[dst_ent])
                if key not in edge_seen and len(edges) < 40:
                    edge_seen.add(key)
                    edges.append(
                        {
                            "id": f"E_{len(edges) + 1:03d}",
                            "source": name_to_id[src_ent],
                            "target": name_to_id[dst_ent],
                            "relation": matched_rel,
                            "conditions": "context_dependent",
                            "attribution": attribution,
                            "evidence_strength": "E1_explicit",
                            "provenance": {"paper_id": paper_id, "page": pno, "evidence_snippet": sent[:240]},
                        }
                    )
            elif len(uncertain_relations) < 15:
                uncertain_relations.append(
                    {
                        "source": name_to_id[src_ent],
                        "target": name_to_id[dst_ent],
                        "paper_id": paper_id,
                        "page": pno,
                        "reason": "co-occurrence_without_explicit_typed_relation_verb",
                        "evidence_snippet": sent[:200],
                    }
                )

    return {
        "nodes": nodes,
        "edges": edges,
        "alias_map": alias_records,
        "uncertain_relations": uncertain_relations,
        "homonym_conflicts": homonym_conflicts,
    }


def run_queries(kg: dict[str, Any]) -> list[dict[str, Any]]:
    """Execute >=3 deterministic queries on the constructed graph."""
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])
    deg: Counter[str] = Counter()
    for e in edges:
        deg[e["source"]] += 1
        deg[e["target"]] += 1

    queries: list[dict[str, Any]] = []
    # Query 1: Hub entity neighborhood
    hub = (nodes[0] if nodes else None) if not deg else next((n for n in nodes if n["id"] == deg.most_common(1)[0][0]), nodes[0] if nodes else None)
    hub_id = hub["id"] if hub else None
    hub_edges = [e for e in edges if e["source"] == hub_id or e["target"] == hub_id][:10]
    queries.append(
        {
            "query_id": "Q1",
            "query": f"1-hop neighborhood of hub entity {hub['label'] if hub else 'none'}",
            "status": "answered" if hub else "empty_graph",
            "matched_node_ids": sorted({hub_id} | {e["source"] for e in hub_edges} | {e["target"] for e in hub_edges}) if hub_id else [],
            "matched_edges": hub_edges,
        }
    )

    # Query 2: Comparative / outperformance relations
    comp_edges = [e for e in edges if e["relation"] in ("outperforms", "compares", "contradicts")][:10]
    queries.append(
        {
            "query_id": "Q2",
            "query": "All evidence-backed comparative or conflicting relations (outperforms/compares/contradicts)",
            "status": "answered" if comp_edges else "no_matching_relations_reported",
            "matched_node_ids": sorted({e["source"] for e in comp_edges} | {e["target"] for e in comp_edges}),
            "matched_edges": comp_edges,
        }
    )

    # Query 3: Secondary / prior-work attributed relations vs uncertain relations
    sec_edges = [e for e in edges if e.get("attribution") == "reported_prior_work"][:10]
    queries.append(
        {
            "query_id": "Q3",
            "query": "Relations attributed to cited prior work and unresolved co-occurrences",
            "status": "answered" if (sec_edges or kg.get("uncertain_relations")) else "no_secondary_relations_detected",
            "matched_edges": sec_edges,
            "uncertain_relations_count": len(kg.get("uncertain_relations", [])),
        }
    )
    return queries


def merge_graphs(existing: dict[str, Any], incoming: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Incrementally merge incoming KG into existing KG preserving existing node IDs."""
    nodes = [
        {**n, "aliases": list(n.get("aliases", [])), "provenance": list(n.get("provenance", []))}
        for n in existing.get("nodes", [])
    ]
    edges = [dict(e) for e in existing.get("edges", [])]
    label_to_id = {_norm_key(n["label"]): n["id"] for n in nodes}
    node_by_id = {n["id"]: n for n in nodes}
    old_to_new: dict[str, str] = {}
    added_nodes = 0
    merged_nodes = 0

    next_n = max([int(n["id"].split("_")[1]) for n in nodes if re.match(r"N_\d+", n["id"])] or [0]) + 1
    for n in incoming.get("nodes", []):
        k = _norm_key(n["label"])
        if k in label_to_id:
            target_id = label_to_id[k]
            old_to_new[n["id"]] = target_id
            ex = node_by_id[target_id]
            ex_alias_keys = {_norm_key(a) for a in ex.get("aliases", [])}
            for al in n.get("aliases", []):
                if _norm_key(al) not in ex_alias_keys:
                    ex.setdefault("aliases", []).append(al)
                    ex_alias_keys.add(_norm_key(al))
            ex.setdefault("provenance", []).extend(n.get("provenance", []))
            merged_nodes += 1
        else:
            new_id = f"N_{next_n:03d}"
            next_n += 1
            old_to_new[n["id"]] = new_id
            label_to_id[k] = new_id
            new_node = {**n, "id": new_id, "aliases": list(n.get("aliases", [])), "provenance": list(n.get("provenance", []))}
            nodes.append(new_node)
            node_by_id[new_id] = new_node
            added_nodes += 1

    edge_keys = {(e["source"], e["relation"], e["target"]) for e in edges}
    pair_rels: dict[tuple[str, str], set[str]] = defaultdict(set)
    for e in edges:
        pair_rels[(e["source"], e["target"])].add(e["relation"])
    conflicts: list[dict[str, Any]] = []
    next_e = max([int(e["id"].split("_")[1]) for e in edges if re.match(r"E_\d+", e["id"])] or [0]) + 1
    added_edges = 0
    for e in incoming.get("edges", []):
        s_id = old_to_new.get(e["source"], e["source"])
        t_id = old_to_new.get(e["target"], e["target"])
        existing_rels = pair_rels[(s_id, t_id)]
        if (e["relation"] == "contradicts" and "supports" in existing_rels) or (e["relation"] == "supports" and "contradicts" in existing_rels):
            conflicts.append(
                {
                    "source": s_id,
                    "target": t_id,
                    "existing": sorted(existing_rels),
                    "incoming": e["relation"],
                    "incoming_provenance": e.get("provenance", {}),
                }
            )
        if (s_id, e["relation"], t_id) not in edge_keys:
            edge_keys.add((s_id, e["relation"], t_id))
            pair_rels[(s_id, t_id)].add(e["relation"])
            ne = dict(e)
            ne["id"] = f"E_{next_e:03d}"
            next_e += 1
            ne["source"] = s_id
            ne["target"] = t_id
            edges.append(ne)
            added_edges += 1

    # Detect cross-paper homonym acronym collisions without force-merging distinct expansions
    acr_to_canons: dict[str, set[str]] = defaultdict(set)
    for entry in existing.get("alias_map", []) + incoming.get("alias_map", []):
        canon = entry.get("canonical", "")
        ck = _norm_key(canon)
        for al in entry.get("aliases", []):
            ak = _norm_key(al)
            if ak and ak != ck:
                acr_to_canons[al.strip()].add(ck)

    homonym_conflicts = list(existing.get("homonym_conflicts", [])) + list(incoming.get("homonym_conflicts", []))
    seen_homonyms = {_norm_key(h.get("acronym", "")) for h in homonym_conflicts}
    new_homonyms: list[dict[str, Any]] = []
    for acr, canons in sorted(acr_to_canons.items()):
        if len(canons) > 1 and _norm_key(acr) not in seen_homonyms:
            seen_homonyms.add(_norm_key(acr))
            rec = {
                "issue": "homonym_acronym_conflict",
                "acronym": acr,
                "expansions": sorted(canons),
                "detail": f"Skipped cross-paper merge for '{acr}' because multiple expansions were observed.",
            }
            homonym_conflicts.append(rec)
            new_homonyms.append(rec)

    alias_map: list[dict[str, Any]] = []
    seen_alias_keys: set[tuple[str, tuple[str, ...]]] = set()
    for entry in existing.get("alias_map", []) + incoming.get("alias_map", []):
        akey = (_norm_key(entry.get("canonical", "")), tuple(sorted(_norm_key(a) for a in entry.get("aliases", []))))
        if akey not in seen_alias_keys:
            seen_alias_keys.add(akey)
            alias_map.append(entry)

    remapped_uncertain = []
    for u in incoming.get("uncertain_relations", []):
        nu = dict(u)
        nu["source"] = old_to_new.get(u.get("source", ""), u.get("source", ""))
        nu["target"] = old_to_new.get(u.get("target", ""), u.get("target", ""))
        remapped_uncertain.append(nu)

    merged_sources: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for src in existing.get("sources", []) + incoming.get("sources", []):
        sp = src.get("path", "")
        if sp and sp not in seen_paths:
            seen_paths.add(sp)
            merged_sources.append(src)

    merged = {
        "nodes": nodes,
        "edges": edges,
        "alias_map": alias_map,
        "uncertain_relations": list(existing.get("uncertain_relations", [])) + remapped_uncertain,
        "homonym_conflicts": homonym_conflicts,
        "sources": merged_sources,
    }
    log = {
        "added_nodes": added_nodes,
        "merged_nodes": merged_nodes,
        "added_edges": added_edges,
        "conflicts": conflicts,
        "homonym_conflicts": new_homonyms,
    }
    return merged, log


def main() -> int:
    parser = argparse.ArgumentParser(description="Build, merge, and query grounded literature KG.")
    parser.add_argument("--mode", choices=("build", "query", "merge"), default="build")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--existing-kg", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    if args.mode == "query":
        kg_file = args.existing_kg or (args.output_dir / "knowledge_graph.json")
        kg = json.loads(kg_file.read_text(encoding="utf-8"))
        print(json.dumps(run_queries(kg), ensure_ascii=False, indent=2))
        return 0

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    sources = _find_sources(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not sources:
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "uncertainty": [{"page": None, "issue": "missing_source", "detail": "No source file found."}],
            "change_records": [{"step": "kg_engine", "summary": "No source found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    paper_id = _make_paper_id(sources[0])
    pages, backend, uncertainty = _load_pages(sources[0])

    sp_path = args.work_dir / "source_pages.json"
    papers_store: dict[str, list[dict[str, Any]]] = {}
    if args.mode == "merge" and sp_path.is_file():
        try:
            old_sp = json.loads(sp_path.read_text(encoding="utf-8"))
            if isinstance(old_sp.get("papers"), dict):
                papers_store.update(old_sp["papers"])
            elif isinstance(old_sp.get("pages"), list):
                old_pid = old_sp.get("paper_id") or "paper_1"
                papers_store[old_pid] = old_sp["pages"]
        except Exception:
            pass
    papers_store[paper_id] = pages
    sp_path.write_text(json.dumps({"paper_id": paper_id, "pages": pages, "papers": papers_store}, ensure_ascii=False, indent=2), encoding="utf-8")

    kg = build_graph(pages, paper_id=paper_id)
    kg["sources"] = [{"path": str(s), "paper_id": paper_id, "backend": backend, "pages": len(pages)} for s in sources]
    merge_log = None
    if args.mode == "merge" and args.existing_kg and args.existing_kg.is_file():
        existing = json.loads(args.existing_kg.read_text(encoding="utf-8"))
        kg, merge_log = merge_graphs(existing, kg)

    queries = run_queries(kg)
    kg_out = {**kg, "queries": queries}
    if merge_log is not None:
        kg_out["merge_log"] = merge_log

    (args.output_dir / "knowledge_graph.json").write_text(json.dumps(kg_out, ensure_ascii=False, indent=2), encoding="utf-8")

    conflict_items = []
    if merge_log is not None:
        for c in merge_log.get("conflicts", []):
            conflict_items.append(
                {
                    "issue": "cross_paper_relation_conflict",
                    "source": c["source"],
                    "target": c["target"],
                    "existing": c["existing"],
                    "incoming": c["incoming"],
                    "detail": f"Conflicting relation polarity between {c['source']} and {c['target']}: existing {c['existing']} vs incoming {c['incoming']}.",
                }
            )

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if uncertainty else "completed"
    result["sources"] = kg.get("sources") or [{"path": str(s), "paper_id": paper_id, "backend": backend, "pages": len(pages)} for s in sources]
    result["nodes"] = kg["nodes"]
    result["edges"] = kg["edges"]
    result["alias_map"] = kg["alias_map"]
    result["uncertain_relations"] = kg["uncertain_relations"]
    result["queries"] = queries
    result["knowledge_graph_path"] = "knowledge_graph.json"
    if merge_log is not None:
        result["merge_log"] = merge_log
    result["uncertainty"] = uncertainty + kg.get("homonym_conflicts", []) + conflict_items
    result["change_records"] = [
        {
            "step": "kg_engine",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Built KG with {len(kg['nodes'])} nodes, {len(kg['edges'])} edges, {len(queries)} executed queries.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote KG ({len(kg['nodes'])} nodes, {len(kg['edges'])} edges) -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
