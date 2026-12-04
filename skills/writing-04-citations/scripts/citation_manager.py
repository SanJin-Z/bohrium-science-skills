#!/usr/bin/env python3
"""Manage citations & bibliographies (.bib/.ris/.enw/CNKI/CSL-JSON/numbered) with JabRef-tier dedup & sync."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _citation_common import (  # noqa: E402
    ALL_NUM_CITE_RE,
    CJK_RE,
    LATEX_CITE_RE,
    TOPIC_STOPWORDS,
    assign_author_year_suffixes,
    audit_claim_citation_alignment,
    check_entry_metadata_sanity,
    clean_doi,
    clean_pages,
    extract_all_numeric_cite_keys,
    extract_arxiv_id,
    extract_author_year_mentions,
    extract_claim_tokens,
    first_author_surname,
    format_apa,
    format_bibtex,
    format_csl_json,
    format_gbt7714,
    format_ieee,
    format_ris,
    is_heading_or_caption,
    is_preprint_entry,
    norm_title,
    parse_bibtex_with_diagnostics,
    parse_cnki,
    parse_csl_json,
    parse_endnote,
    parse_numbered_refs,
    parse_ris,
    read_text_robust,
    replace_all_numeric_cites,
    resolve_author_year,
    split_manuscript_and_refs,
    title_similarity,
    types_compatible,
)

ABBREV_DOT_RE = re.compile(r"\b(et\s+al|e\.g|i\.e|Fig|Figs|Eq|Eqs|vs|Dr|Prof|No|Vol|pp)\.", re.I)
CLAIM_NEED_CITE_RE = re.compile(
    r"\b(?:prior\s+work|previous\s+stud(?:y|ies)|has\s+been\s+shown|et\s+al\.|outperforms?|achieves?)\b"
    r"|\d+(?:\.\d+)?%"
    r"|已有研究|先前研究|研究表明|实验表明|显著提升|准确率",
    re.I,
)
SUPPORTED_BIB_EXTS = {".bib", ".ris", ".enw", ".txt", ".json"}


def _year_diff(y1: str, y2: str) -> int:
    if y1.isdigit() and y2.isdigit():
        return abs(int(y1) - int(y2))
    return 99


def _collect_field_conflicts(target: dict[str, Any], incoming: dict[str, Any]) -> list[dict[str, str]]:
    conflicts: list[dict[str, str]] = []
    t_rf = target.setdefault("raw_fields", {})
    i_rf = incoming.get("raw_fields") or {}
    checks = [
        ("year", str(target.get("year", "")).strip(), str(incoming.get("year", "")).strip()),
        ("doi", clean_doi(target.get("doi", "")).lower(), clean_doi(incoming.get("doi", "")).lower()),
        ("venue", norm_title(target.get("venue", "")), norm_title(incoming.get("venue", ""))),
        ("pages", clean_pages(str(t_rf.get("pages", ""))), clean_pages(str(i_rf.get("pages", "")))),
        ("volume", str(t_rf.get("volume", "")).strip(), str(i_rf.get("volume", "")).strip()),
    ]
    for fname, v1, v2 in checks:
        if v1 and v2 and v1 != v2:
            if fname == "venue" and (is_preprint_entry(target) or is_preprint_entry(incoming)):
                continue
            conflicts.append({"field": fname, "kept_value": v1, "incoming_value": v2})
    return conflicts


def deduplicate_entries(
    entries: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    """JabRef-inspired 3-tier deduplication with field conflict tracking and review queue."""
    ordered_entries = sorted(entries, key=lambda e: 1 if is_preprint_entry(e) else 0)
    kept: list[dict[str, Any]] = []
    merges: list[dict[str, Any]] = []
    key_remap: dict[str, str] = {}
    key_collisions: list[dict[str, Any]] = []
    suspected_dups: list[dict[str, Any]] = []
    used_kept_keys: set[str] = set()

    by_doi: dict[str, dict[str, Any]] = {}
    by_isbn: dict[str, dict[str, Any]] = {}
    by_pmid: dict[str, dict[str, Any]] = {}
    by_arxiv: dict[str, dict[str, Any]] = {}
    by_ty: dict[tuple[str, str], dict[str, Any]] = {}
    by_title: dict[str, list[dict[str, Any]]] = {}
    kept_by_surname: dict[str, list[dict[str, Any]]] = {}
    kept_by_yr_pg: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for ent in ordered_entries:
        orig_key = str(ent.get("key") or "unknown")
        doi = clean_doi(ent.get("doi", "")).lower()
        isbn = re.sub(r"[^0-9Xx]", "", str(ent.get("isbn", "")))
        pmid = str(ent.get("pmid", "")).strip()
        arxiv_id = extract_arxiv_id(ent)
        nt = norm_title(ent.get("title", ""))
        yr = str(ent.get("year", "")).strip()
        is_pre = is_preprint_entry(ent)
        sur = first_author_surname(ent)

        target = None
        basis = ""
        matched_fields: list[str] = []
        sim_score: float | None = None

        # Tier 1: Persistent identifiers
        if doi and doi in by_doi:
            target, basis, matched_fields = by_doi[doi], f"exact_doi:{doi}", ["doi"]
        elif isbn and isbn in by_isbn:
            target, basis, matched_fields = by_isbn[isbn], f"exact_isbn:{isbn}", ["isbn"]
        elif pmid and pmid in by_pmid:
            target, basis, matched_fields = by_pmid[pmid], f"exact_pmid:{pmid}", ["pmid"]
        elif arxiv_id and arxiv_id in by_arxiv:
            target, basis, matched_fields = by_arxiv[arxiv_id], f"exact_arxiv:{arxiv_id}", ["arxiv_id"]
        # Tier 2: Exact normalized title rules
        elif nt and yr and (nt, yr) in by_ty:
            target, basis, matched_fields = by_ty[(nt, yr)], f"normalized_title_and_year:{yr}", ["title", "year"]
        elif nt and nt in by_title:
            for cand in by_title[nt]:
                cand_pre = is_preprint_entry(cand)
                cand_yr = str(cand.get("year", "")).strip()
                cand_sur = first_author_surname(cand)
                yd = _year_diff(yr, cand_yr)
                if (is_pre or cand_pre) and yd <= 2:
                    target, basis, matched_fields = cand, "normalized_title_preprint_vs_published", ["title", "preprint_status"]
                    break
                if len(nt) >= 18 and sur and cand_sur and sur == cand_sur and (not yr or not cand_yr or yd <= 2):
                    target, basis, matched_fields = cand, "normalized_title_and_first_author", ["title", "author"]
                    break

        # Tier 3: Indexed JabRef-style weighted fuzzy title + same author + compatible type
        if target is None and nt and sur and sur in kept_by_surname:
            best_cand = None
            best_sim = 0.0
            for cand in kept_by_surname[sur]:
                if not types_compatible(ent.get("entry_type", ""), cand.get("entry_type", "")):
                    continue
                cand_yr = str(cand.get("year", "")).strip()
                if yr and cand_yr and _year_diff(yr, cand_yr) > 2:
                    continue
                sim = title_similarity(ent.get("title", ""), cand.get("title", ""))
                if sim >= 0.85 and sim > best_sim:
                    best_sim, best_cand = sim, cand
                elif 0.65 <= sim < 0.85:
                    suspected_dups.append({
                        "key_a": cand["key"],
                        "key_b": orig_key,
                        "reason": "medium_title_similarity_same_author",
                        "similarity": sim,
                        "title_a": cand.get("title", "")[:100],
                        "title_b": ent.get("title", "")[:100],
                    })
            if best_cand is not None:
                target = best_cand
                basis = f"fuzzy_title_and_author:{best_sim:.2f}"
                matched_fields = ["fuzzy_title", "author", "year"]
                sim_score = best_sim

        if target is not None:
            key_remap[orig_key] = target["key"]
            f_conflicts = _collect_field_conflicts(target, ent)
            merge_rec: dict[str, Any] = {
                "dropped_key": orig_key,
                "kept_key": target["key"],
                "basis": basis,
                "matched_fields": matched_fields,
            }
            if sim_score is not None:
                merge_rec["similarity"] = sim_score
            if f_conflicts:
                merge_rec["field_conflicts"] = f_conflicts
            merges.append(merge_rec)

            for fk in ("doi", "venue", "year", "author", "url", "isbn", "pmid", "eprint", "address", "urldate"):
                if not target.get(fk) and ent.get(fk):
                    target[fk] = ent[fk]
            if not target.get("corporate_authors") and ent.get("corporate_authors"):
                target["corporate_authors"] = ent["corporate_authors"]
            t_rf = target.setdefault("raw_fields", {})
            e_rf = ent.get("raw_fields") or {}
            for rf_k in ("volume", "number", "pages", "abstract", "note"):
                if not t_rf.get(rf_k) and e_rf.get(rf_k):
                    t_rf[rf_k] = e_rf[rf_k]
        else:
            # Indexed bilingual suspected duplicate check (same year + same non-empty pages + one CJK, one EN)
            ent_pg = clean_pages(str((ent.get("raw_fields") or {}).get("pages", "")))
            ent_cjk = bool(CJK_RE.search(ent.get("title", "")))
            if yr and ent_pg and (yr, ent_pg) in kept_by_yr_pg:
                for cand in kept_by_yr_pg[(yr, ent_pg)]:
                    if bool(CJK_RE.search(cand.get("title", ""))) != ent_cjk:
                        suspected_dups.append({
                            "key_a": cand["key"],
                            "key_b": orig_key,
                            "reason": "bilingual_same_year_and_pages",
                            "year": yr,
                            "pages": ent_pg,
                            "title_a": cand.get("title", "")[:100],
                            "title_b": ent.get("title", "")[:100],
                        })

            assigned_key = orig_key
            if assigned_key in used_kept_keys:
                suffix = 2
                while f"{orig_key}_dup{suffix}" in used_kept_keys:
                    suffix += 1
                assigned_key = f"{orig_key}_dup{suffix}"
                key_collisions.append({
                    "issue": "duplicate_key_collision",
                    "original_key": orig_key,
                    "reassigned_key": assigned_key,
                    "title": ent.get("title", "")[:100],
                })
            ent["key"] = assigned_key
            used_kept_keys.add(assigned_key)
            key_remap.setdefault(orig_key, assigned_key)
            kept.append(ent)
            if doi:
                by_doi[doi] = ent
            if isbn:
                by_isbn[isbn] = ent
            if pmid:
                by_pmid[pmid] = ent
            if arxiv_id:
                by_arxiv[arxiv_id] = ent
            if nt and yr:
                by_ty[(nt, yr)] = ent
            if nt:
                by_title.setdefault(nt, []).append(ent)
            if sur:
                kept_by_surname.setdefault(sur, []).append(ent)
            if yr and ent_pg:
                kept_by_yr_pg.setdefault((yr, ent_pg), []).append(ent)

    return kept, merges, key_remap, key_collisions, suspected_dups


def _split_sentences(text: str) -> list[str]:
    norm = re.sub(r"\s+", " ", text).strip()
    if not norm:
        return []
    placeholder = "<DOT_PROTECT>"
    protected = ABBREV_DOT_RE.sub(lambda m: m.group(1) + placeholder, norm)
    parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？])\s*", protected)
    return [p.replace(placeholder, ".").strip() for p in parts if p.strip()]


def _looks_like_bib_export(txt: str) -> bool:
    return bool(
        re.search(r"^TY\s*-", txt, re.M)
        or re.search(r"^%0\s+", txt, re.M)
        or re.search(r"^RT\s+", txt, re.M)
        or "{Reference Type}:" in txt
    )


def _looks_like_csl_json(txt: str) -> bool:
    s = txt.lstrip()
    return s.startswith("[") or (s.startswith("{") and '"items"' in s[:300])


def _parse_bibliography_blob(blob: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    entries: list[dict[str, Any]] = []
    diags: list[dict[str, str]] = []
    if "@" in blob:
        b_ents, b_diags = parse_bibtex_with_diagnostics(blob)
        entries.extend(b_ents)
        diags.extend(b_diags)
    if re.search(r"^TY\s*-", blob, re.M):
        entries.extend(parse_ris(blob))
    if re.search(r"^%0\s+", blob, re.M):
        entries.extend(parse_endnote(blob))
    if re.search(r"^RT\s+", blob, re.M) or "{Reference Type}:" in blob:
        entries.extend(parse_cnki(blob))
    if _looks_like_csl_json(blob):
        c_ents, c_diags = parse_csl_json(blob)
        entries.extend(c_ents)
        diags.extend(c_diags)
    return entries, diags


def _render_bibliography(deduped: list[dict[str, Any]], style: str) -> list[str]:
    if style == "apa":
        return [format_apa(e) for e in deduped]
    if style == "ieee":
        return [format_ieee(e, i) for i, e in enumerate(deduped, start=1)]
    if style == "bibtex":
        return [format_bibtex(e) for e in deduped]
    if style == "ris":
        return [format_ris(e) for e in deduped]
    if style == "csljson":
        return [format_csl_json(e) for e in deduped]
    if style == "preserve":
        return [e.get("raw") or format_gbt7714(e, i) for i, e in enumerate(deduped, start=1)]
    return [format_gbt7714(e, i) for i, e in enumerate(deduped, start=1)]


def _write_citation_plan_md(
    work_dir: Path,
    case_data: dict[str, Any],
    style: str,
    raw_count: int,
    deduped_count: int,
    merges: list[dict[str, Any]],
    suspected_dups: list[dict[str, Any]],
    orphans: list[str],
    uncited: list[str],
    suggested: list[dict[str, Any]],
    metadata_issues: list[dict[str, Any]],
    alignment_mismatches: list[dict[str, Any]],
) -> None:
    contract = case_data.get("output_contract")
    contract_keys = list(contract.keys()) if isinstance(contract, dict) else (contract if isinstance(contract, list) else [])
    lines = [
        "# Citation Audit & Action Plan",
        f"- **Style:** `{style}` | **Raw refs:** {raw_count} | **Deduped refs:** {deduped_count} | **Merges:** {len(merges)}",
        f"- **Declared `output_contract` keys:** `{contract_keys}`",
        f"- **Orphan cites ({len(orphans)}):** {orphans[:10]}",
        f"- **Uncited refs ({len(uncited)}):** {uncited[:10]}",
        f"- **Suspected duplicates ({len(suspected_dups)}):** {len(suspected_dups)} | **Metadata issues:** {len(metadata_issues)} | **Alignment mismatches:** {len(alignment_mismatches)}",
    ]
    if suggested:
        lines.append("- **Top Suggested Citation Insertions:**")
        for s in suggested[:6]:
            lines.append(f"  - `{s.get('candidate_keys')}` -> {s.get('sentence', '')[:110]}")
    if metadata_issues or alignment_mismatches:
        lines.append("- **Top Issues to Resolve or Log in `uncertainty`:**")
        for mi in (alignment_mismatches + metadata_issues)[:6]:
            lines.append(f"  - `{mi.get('issue')}` ({mi.get('key', '?')}): {str(mi.get('detail', ''))[:100]}")
    (work_dir / "citation_plan.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _export_editable_deliverables(
    output_dir: Path,
    synced_ms: str,
    deduped: list[dict[str, Any]],
    formatted_bib: list[str],
    sources: list[str],
    style: str,
) -> None:
    """Write standalone editable manuscript and synchronized bibliography files alongside result.json."""
    is_tex = any(str(s).lower().endswith(".tex") for s in sources) or "\\cite" in synced_ms or "\\documentclass" in synced_ms
    ms_name = "revised_manuscript.tex" if is_tex else "revised_manuscript.md"
    if synced_ms.strip():
        (output_dir / ms_name).write_text(synced_ms if synced_ms.endswith("\n") else synced_ms + "\n", encoding="utf-8")
    if deduped:
        (output_dir / "references.bib").write_text("\n\n".join(format_bibtex(e) for e in deduped if isinstance(e, dict)) + "\n", encoding="utf-8")
        (output_dir / "references.ris").write_text("\n\n".join(format_ris(e) for e in deduped if isinstance(e, dict)) + "\n", encoding="utf-8")
    if formatted_bib:
        header = f"# Synchronized References ({style})\n\n"
        (output_dir / "formatted_references.md").write_text(header + "\n".join(formatted_bib) + "\n", encoding="utf-8")


def _run_pipeline(
    case_data: dict[str, Any],
    ms_text: str,
    entries: list[dict[str, Any]],
    snapshot_src: str,
    style: str,
    do_renumber: bool,
    sources: list[str],
    io_anomalies: list[dict[str, str]],
    work_dir: Path,
    prior_sha256: str | None = None,
    prior_records: list[dict[str, Any]] | None = None,
    step_name: str = "citation_manager",
    finalize: bool = False,
) -> dict[str, Any]:
    before_refs, ref_header, ref_block, after_refs = split_manuscript_and_refs(ms_text)
    if not entries:
        entries = parse_numbered_refs(ref_block or ms_text)

    deduped, merges, remap, key_collisions, suspected_dups = deduplicate_entries(entries)
    disambig_map = assign_author_year_suffixes(deduped)
    entry_map = {e["key"]: e for e in deduped}

    combined_prose = f"{before_refs}\n{after_refs}".strip()
    in_text_keys: list[str] = []
    for k in extract_all_numeric_cite_keys(combined_prose):
        in_text_keys.append(remap.get(k, k))
    for grp in LATEX_CITE_RE.findall(combined_prose):
        for k in grp.split(","):
            kk = k.strip()
            if kk:
                in_text_keys.append(remap.get(kk, kk))

    ay_mentions = extract_author_year_mentions(combined_prose)
    ay_orphans: list[str] = []
    ay_ambiguous: list[dict[str, Any]] = []
    for m in ay_mentions:
        matched = resolve_author_year(m["surname"], m["year"], deduped)
        if not matched:
            ay_orphans.append(m["raw"])
        else:
            if len(matched) > 1:
                ay_ambiguous.append({"issue": "ambiguous_author_year_citation", "mention": m["raw"], "candidates": matched})
            in_text_keys.append(matched[0])

    appearance_order: list[str] = []
    for k in in_text_keys:
        if k not in appearance_order:
            appearance_order.append(k)

    orphan_citations = [k for k in appearance_order if k not in entry_map]
    for ao in ay_orphans:
        if ao not in orphan_citations:
            orphan_citations.append(ao)

    # Apply deduplication & renumbering across both before_refs and after_refs
    def _remap_latex_text(txt: str) -> str:
        if not any(k != v for k, v in remap.items()):
            return txt

        def _repl_latex(m: re.Match[str]) -> str:
            full = m.group(0)
            inner = m.group(1)
            mapped_keys = list(dict.fromkeys(remap.get(k.strip(), k.strip()) for k in inner.split(",") if k.strip()))
            return full[: -len(inner) - 1] + ",".join(mapped_keys) + "}"

        return LATEX_CITE_RE.sub(_repl_latex, txt)

    synced_before = _remap_latex_text(before_refs)
    synced_after = _remap_latex_text(after_refs)

    num_remap: dict[str, str] = {}
    numeric_order = [k for k in appearance_order if k in entry_map and k.isdigit()]
    if do_renumber and numeric_order and all(e["key"].isdigit() for e in deduped):
        for new_i, old_k in enumerate(numeric_order, start=1):
            num_remap[old_k] = str(new_i)

        def _map_renum(ks: list[str]) -> list[str]:
            return list(dict.fromkeys(num_remap.get(remap.get(k, k), remap.get(k, k)) for k in ks))

        synced_before = replace_all_numeric_cites(synced_before, _map_renum)
        synced_after = replace_all_numeric_cites(synced_after, _map_renum)
        deduped = [entry_map[k] for k in numeric_order] + [e for e in deduped if e["key"] not in numeric_order]
        for idx, e in enumerate(deduped, start=1):
            e["key"] = str(idx)
        entry_map = {e["key"]: e for e in deduped}
        final_cited = {num_remap[k] for k in numeric_order}
    else:
        if any(k != v for k, v in remap.items()):
            def _map_dedup(ks: list[str]) -> list[str]:
                return list(dict.fromkeys(remap.get(k, k) for k in ks))

            synced_before = replace_all_numeric_cites(synced_before, _map_dedup)
            synced_after = replace_all_numeric_cites(synced_after, _map_dedup)
        final_cited = {k for k in appearance_order if k in entry_map}

    uncited_refs = [e["key"] for e in deduped if e["key"] not in final_cited]
    formatted_bib = _render_bibliography(deduped, style)

    if ref_header:
        parts = [synced_before, "", ref_header, "", "\n".join(formatted_bib)]
        if synced_after:
            parts.extend(["", synced_after])
        synced_ms = "\n".join(parts) + "\n"
    else:
        synced_ms = synced_before

    bib_snapshot_sha256 = prior_sha256 or hashlib.sha256(snapshot_src.encode("utf-8", errors="replace")).hexdigest()

    # Claim-grounded suggested insertions (skipping headings & captions)
    synced_prose = f"{synced_before}\n{synced_after}".strip()
    suggested_insertions: list[dict[str, Any]] = []
    for s_clean in _split_sentences(synced_prose):
        if is_heading_or_caption(s_clean):
            continue
        min_len = 12 if CJK_RE.search(s_clean) else 25
        if len(s_clean) < min_len:
            continue
        has_any_cite = bool(
            ALL_NUM_CITE_RE.search(s_clean)
            or LATEX_CITE_RE.search(s_clean)
            or extract_author_year_mentions(s_clean)
        )
        if CLAIM_NEED_CITE_RE.search(s_clean) and not has_any_cite:
            words = extract_claim_tokens(s_clean) - TOPIC_STOPWORDS
            scored: list[tuple[int, list[str], str]] = []
            for e in deduped:
                ew = extract_claim_tokens(f"{e.get('title', '')} {e.get('author', '')}") - TOPIC_STOPWORDS
                shared = sorted(words & ew)
                if shared:
                    scored.append((len(shared), shared, e["key"]))
            scored.sort(key=lambda x: x[0], reverse=True)
            suggested_insertions.append({
                "sentence": s_clean[:200],
                "reason": "empirical_or_prior_work_claim_without_citation",
                "suggested_position": "clause_end_before_period",
                "candidate_keys": [k for _, _, k in scored[:3]],
                "matched_tokens": scored[0][1][:5] if scored else [],
            })

    metadata_issues = check_entry_metadata_sanity(deduped)
    alignment_mismatches, claim_citation_audit = audit_claim_citation_alignment(synced_prose, entry_map)

    uncertainty: list[dict[str, Any]] = []
    uncertainty.extend(io_anomalies)
    uncertainty.extend(key_collisions)
    for m in merges:
        if m.get("field_conflicts"):
            uncertainty.append({
                "issue": "merge_metadata_conflict",
                "kept_key": m["kept_key"],
                "dropped_key": m["dropped_key"],
                "conflicts": m["field_conflicts"],
            })
    for sd in suspected_dups:
        uncertainty.append({"issue": "suspected_duplicate_needs_review", **sd})
    uncertainty.extend(ay_ambiguous)
    for k in orphan_citations:
        uncertainty.append({"issue": "orphan_in_text_citation", "key": k, "detail": f"Citation {k} missing from bibliography."})
    for mi in metadata_issues:
        uncertainty.append(mi)
    for mm in alignment_mismatches:
        uncertainty.append(mm)
    for e in deduped:
        missing_meta = [f for f in ("author", "title", "year", "doi") if not e.get(f)]
        if missing_meta:
            uncertainty.append({"issue": "incomplete_bib_metadata", "key": e["key"], "missing": missing_meta})

    audit_payload = {
        "bib_snapshot_sha256": bib_snapshot_sha256,
        "style": style,
        "raw_entry_count": len(entries),
        "deduped_count": len(deduped),
        "deduplication_merges": merges,
        "suspected_duplicates": suspected_dups,
        "key_collisions": key_collisions,
        "disambiguation_map": disambig_map,
        "key_remap": remap,
        "num_remap": num_remap,
        "orphan_citations": orphan_citations,
        "uncited_references": uncited_refs,
        "metadata_issues": metadata_issues,
        "alignment_mismatches": alignment_mismatches,
        "claim_citation_audit": claim_citation_audit[:40],
        "suggested_insertions": suggested_insertions[:15],
    }
    (work_dir / "citation_audit.json").write_text(json.dumps(audit_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_citation_plan_md(
        work_dir, case_data, style, len(entries), len(deduped), merges, suspected_dups,
        orphan_citations, uncited_refs, suggested_insertions, metadata_issues, alignment_mismatches,
    )

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    if not finalize:
        result["status"] = "in_progress"
    else:
        result["status"] = "partial" if orphan_citations else "completed"
    result["sources"] = [{"path": s} for s in sources] if sources else [{"path": "case.json"}]
    result["synced_manuscript"] = synced_ms
    result["synced_bibliography"] = deduped
    result["formatted_bibliography"] = formatted_bib
    result["bib_snapshot_sha256"] = bib_snapshot_sha256
    result["suggested_insertions"] = suggested_insertions[:15]
    result["deduplication_merges"] = merges
    if isinstance(contract, dict) and "suspected_duplicates" in contract:
        result["suspected_duplicates"] = suspected_dups
    result["orphan_citations"] = orphan_citations
    result["uncited_references"] = uncited_refs
    result["edit_log"] = {"renumbered": num_remap, "merges": merges, "disambiguated": disambig_map}
    result["uncertainty"] = uncertainty
    records = list(prior_records) if prior_records else []
    records.append({
        "step": step_name,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": f"Processed {len(deduped)} refs ({style}), {len(merges)} merges, {len(orphan_citations)} orphans.",
    })
    result["change_records"] = records
    return result


def _detect_style(cli_style: str | None, case_data: dict[str, Any], base_dir: Path) -> str:
    raw = cli_style or case_data.get("style") or case_data.get("target_style") or case_data.get("citation_style") or case_data.get("format")
    if isinstance(raw, str) and raw.strip():
        cand = raw.strip().lower().replace("-", "").replace("_", "")
        alias = {"gbt77142015": "gbt7714", "csl": "csljson", "bib": "bibtex"}
        cand = alias.get(cand, cand)
        if cand in ("preserve", "gbt7714", "apa", "ieee", "bibtex", "ris", "csljson"):
            return cand

    task_md = base_dir / "task.md"
    if task_md.is_file():
        t_txt, _ = read_text_robust(task_md)
        low = t_txt.lower()
        if "gb/t" in low or "gbt7714" in low or "7714" in low:
            return "gbt7714"
        if re.search(r"\bapa\b", low):
            return "apa"
        if re.search(r"\bieee\b", low):
            return "ieee"
        if "csl-json" in low or "csljson" in low:
            return "csljson"
        if "bibtex" in low:
            return "bibtex"
        if re.search(r"\bris\b", low):
            return "ris"
    return "gbt7714"


def _parse_inline_references_field(raw_refs: Any) -> tuple[list[dict[str, Any]], str]:
    if isinstance(raw_refs, str) and raw_refs.strip():
        ents, _ = _parse_bibliography_blob(raw_refs)
        if not ents:
            ents = parse_numbered_refs(raw_refs)
        return ents, raw_refs
    if isinstance(raw_refs, list) and raw_refs:
        if all(isinstance(x, dict) for x in raw_refs):
            ents: list[dict[str, Any]] = []
            for idx, item in enumerate(raw_refs, start=1):
                ents.append({
                    "key": str(item.get("key") or item.get("id") or f"ref_{idx}"),
                    "entry_type": str(item.get("entry_type") or item.get("type") or "article").lower(),
                    "author": str(item.get("author", "")),
                    "corporate_authors": list(item.get("corporate_authors") or []),
                    "title": str(item.get("title", "")),
                    "year": str(item.get("year", "")),
                    "venue": str(item.get("venue") or item.get("journal") or item.get("booktitle") or ""),
                    "doi": clean_doi(str(item.get("doi", ""))),
                    "url": str(item.get("url", "")),
                    "raw_fields": dict(item.get("raw_fields") or {}),
                })
            return ents, json.dumps(raw_refs, ensure_ascii=False)
        if all(isinstance(x, str) for x in raw_refs):
            joined = "\n".join(raw_refs)
            ents, _ = _parse_bibliography_blob(joined)
            if not ents:
                ents = parse_numbered_refs(joined)
            return ents, joined
    return [], ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage citations, deduplication, renumbering, and verification.")
    parser.add_argument("--mode", choices=("manage", "sync"), default="manage")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--manuscript", type=Path, default=None)
    parser.add_argument("--bib", type=Path, action="append", default=None)
    parser.add_argument("--renumber", action="store_true")
    parser.add_argument("--finalize", action="store_true", help="Mark status completed/partial instead of in_progress.")
    parser.add_argument("--style", choices=("preserve", "gbt7714", "apa", "ieee", "bibtex", "ris", "csljson"), default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--result", type=Path, default=None)
    parser.add_argument("--draft", type=Path, default=None, help="Optional JSON mapping custom output_contract fields.")
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    base_dir = args.case_json.parent if args.case_json else Path(".")
    style = _detect_style(args.style, case_data, base_dir)
    do_renumber = args.renumber or bool(case_data.get("renumber"))

    if args.mode == "sync":
        res_path = args.result or (args.output_dir / "result.json")
        if not res_path.is_file():
            print(json.dumps({"ok": False, "error": f"Missing result.json: {res_path}"}))
            return 1
        prev = json.loads(res_path.read_text(encoding="utf-8"))
        if args.manuscript and args.manuscript.is_file():
            ms_text, _ = read_text_robust(args.manuscript)
        else:
            ms_text = str(prev.get("synced_manuscript", ""))
        entries = prev.get("synced_bibliography", [])
        src_paths = [str(s.get("path", "")) for s in prev.get("sources", []) if isinstance(s, dict) and s.get("path")]
        result = _run_pipeline(
            case_data, ms_text, entries, ms_text, style, do_renumber, src_paths,
            [], args.work_dir, prior_sha256=prev.get("bib_snapshot_sha256"),
            prior_records=prev.get("change_records"), step_name="sync_citations",
            finalize=True,
        )
        # Preserve any user-populated custom output_contract keys from prev or --draft
        if args.draft and args.draft.is_file():
            draft_obj = json.loads(args.draft.read_text(encoding="utf-8"))
            if isinstance(draft_obj, dict):
                for dk, dv in draft_obj.items():
                    if dv not in ("", None):
                        result[dk] = dv
        if isinstance(case_data.get("output_contract"), dict):
            for ck in case_data["output_contract"]:
                if ck in prev and prev[ck] not in ("", [], {}, None) and result.get(ck) in ("", [], {}, None):
                    result[ck] = prev[ck]
        res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        _export_editable_deliverables(
            args.output_dir, result.get("synced_manuscript", ""), result.get("synced_bibliography", []),
            result.get("formatted_bibliography", []), src_paths, style,
        )
        print(f"Synced {len(result['synced_bibliography'])} refs -> {res_path}")
        return 0

    ms_text = str(case_data.get("manuscript") or case_data.get("text") or "")
    bib_text = str(case_data.get("bibliography") or "")
    sources: list[str] = []
    io_anomalies: list[dict[str, str]] = []

    ms_path: Path | None = args.manuscript
    bib_paths: list[Path] = list(args.bib) if args.bib else []

    if ms_path is None:
        for k in (
            "manuscript_path", "manuscript_file", "input_path", "text_path",
            "file_path", "source_file", "paper_path", "tex_path", "document_path", "draft_path",
        ):
            v = case_data.get(k)
            if isinstance(v, str) and v.strip():
                cand = Path(v.strip())
                cand = cand if cand.is_absolute() else (base_dir / cand)
                if cand.is_file():
                    ms_path = cand
                    break

    if not bib_paths:
        for k in ("bib_path", "bib_file", "references_path", "bibliography_path"):
            v = case_data.get(k)
            if isinstance(v, str) and v.strip():
                cand = Path(v.strip())
                bib_paths.append(cand if cand.is_absolute() else (base_dir / cand))
        for lk in ("bib_paths", "references_files"):
            raw_list = case_data.get(lk)
            if isinstance(raw_list, list):
                for item in raw_list:
                    cand = Path(str(item).strip())
                    bib_paths.append(cand if cand.is_absolute() else (base_dir / cand))

    # Auto-classify generic files / inputs / materials list
    for gk in ("files", "inputs", "materials"):
        gval = case_data.get(gk)
        if isinstance(gval, list):
            for item in gval:
                cand = Path(str(item).strip())
                cand = cand if cand.is_absolute() else (base_dir / cand)
                if not cand.is_file():
                    continue
                ext = cand.suffix.lower()
                if ext in (".bib", ".ris", ".enw"):
                    if cand not in bib_paths:
                        bib_paths.append(cand)
                elif ext == ".json" and cand.name.lower() not in {"case.json", "result.json"}:
                    ctxt, _ = read_text_robust(cand)
                    if _looks_like_csl_json(ctxt) and cand not in bib_paths:
                        bib_paths.append(cand)
                elif ext == ".txt":
                    ttxt, _ = read_text_robust(cand)
                    if _looks_like_bib_export(ttxt):
                        if cand not in bib_paths:
                            bib_paths.append(cand)
                    elif ms_path is None:
                        ms_path = cand
                elif ext in (".md", ".tex", ".docx") and ms_path is None:
                    ms_path = cand

    if ms_path and ms_path.is_file():
        ms_text, anom = read_text_robust(ms_path)
        io_anomalies.extend(anom)
        sources.append(str(ms_path))
    elif not ms_text and base_dir.is_dir():
        for ext in ("*.md", "*.txt", "*.tex", "*.docx"):
            for p in sorted(base_dir.glob(ext)):
                if p.name.lower() in {"task.md", "case.json", "result.json"}:
                    continue
                txt, anom = read_text_robust(p)
                if p.suffix.lower() == ".txt" and _looks_like_bib_export(txt):
                    continue
                ms_text = txt
                io_anomalies.extend(anom)
                sources.append(str(p))
                break
            if ms_text:
                break

    bib_chunks: list[str] = []
    if bib_paths:
        for bpath in bib_paths:
            if not bpath.is_file():
                io_anomalies.append({"issue": "missing_bib_file", "detail": f"Bibliography file not found: {bpath}"})
                continue
            if bpath.suffix.lower() not in SUPPORTED_BIB_EXTS:
                io_anomalies.append({"issue": "unsupported_bib_format", "detail": f"Unsupported bibliography extension: {bpath.name}"})
                continue
            btxt, anom = read_text_robust(bpath)
            io_anomalies.extend(anom)
            bib_chunks.append(btxt)
            sources.append(str(bpath))
    elif not bib_text and not case_data.get("references") and base_dir.is_dir():
        for ext in ("*.bib", "*.ris", "*.enw"):
            for p in sorted(base_dir.glob(ext)):
                btxt, anom = read_text_robust(p)
                io_anomalies.extend(anom)
                bib_chunks.append(btxt)
                sources.append(str(p))
        for p in sorted(base_dir.glob("*.json")):
            if p.name.lower() in {"case.json", "result.json"}:
                continue
            btxt, anom = read_text_robust(p)
            if _looks_like_csl_json(btxt):
                io_anomalies.extend(anom)
                bib_chunks.append(btxt)
                sources.append(str(p))
        for p in sorted(base_dir.glob("*.txt")):
            if str(p) in sources:
                continue
            btxt, anom = read_text_robust(p)
            if _looks_like_bib_export(btxt):
                io_anomalies.extend(anom)
                bib_chunks.append(btxt)
                sources.append(str(p))

    if bib_chunks:
        all_entries: list[dict[str, Any]] = []
        for chunk in bib_chunks:
            ents, pdiags = _parse_bibliography_blob(chunk)
            all_entries.extend(ents)
            io_anomalies.extend(pdiags)
        bib_text = "\n".join(bib_chunks)
    elif bib_text:
        all_entries, pdiags = _parse_bibliography_blob(bib_text)
        io_anomalies.extend(pdiags)
    elif case_data.get("references"):
        all_entries, bib_text = _parse_inline_references_field(case_data["references"])
    else:
        all_entries = []

    if not ms_text and not bib_text:
        res: dict[str, Any] = {}
        contract = case_data.get("output_contract")
        if isinstance(contract, dict):
            for k, v in contract.items():
                res[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
        res["case_id"] = case_data.get("case_id", "")
        res["status"] = "failed"
        res["sources"] = []
        res["uncertainty"] = io_anomalies + [{"issue": "missing_inputs", "detail": "Neither manuscript nor bibliography found."}]
        res["change_records"] = [{"step": "citation_manager", "summary": "No input files found."}]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    _, _, ref_block, _ = split_manuscript_and_refs(ms_text)
    snapshot_src = bib_text or ref_block or ms_text
    result = _run_pipeline(
        case_data, ms_text, all_entries, snapshot_src, style, do_renumber,
        sources, io_anomalies, args.work_dir, finalize=args.finalize,
    )
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _export_editable_deliverables(
        args.output_dir, result.get("synced_manuscript", ""), result.get("synced_bibliography", []),
        result.get("formatted_bibliography", []), sources, style,
    )
    print(f"Processed {len(result['synced_bibliography'])} refs -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
