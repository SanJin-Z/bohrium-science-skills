#!/usr/bin/env python3
"""Ingest multi-format literature/manuscript inputs, build synthesis matrix, and export Intro/Related Work."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _intro_common import (  # noqa: E402
    CONTRACT_ALIASES,
    UNALIGNED_ANCHORS,
    audit_reference_metadata,
    build_author_year_variants,
    compute_bib_snapshot_sha256,
    discover_and_load_inputs,
    extract_first_surname,
    mirror_contract_aliases,
)


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _prose_sha(intro: str, rw: str) -> str:
    blob = (intro.strip() + "\n" + rw.strip()).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _init_contract_skeleton(case_data: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
    return result


def _format_citation_label(entry: dict[str, Any], style: str) -> str:
    explicit = str(entry.get("citation_label") or "").strip()
    if explicit and not re.fullmatch(rf"\[{re.escape(str(entry.get('ref_id') or ''))}\]", explicit):
        return explicit
    cid = str(entry.get("ref_id") or "")
    if style == "latex":
        return f"\\cite{{{cid}}}"
    if style == "author_year" and entry.get("authors") and entry.get("year"):
        variants = sorted(
            v for v in build_author_year_variants(entry) if v.startswith("(") and ("et al." in v or "等" in v or "&" in v)
        )
        if variants:
            return variants[0]
        return f"({entry['authors']}, {entry['year']})"
    if style == "superscript" and re.fullmatch(r"\d+", cid):
        return f"^{{{cid}}}"
    return explicit or f"[{cid}]"


def _build_comparison_table_md(groups: dict[str, list[dict[str, Any]]], lang: str) -> str:
    if not groups:
        return ""
    if lang == "zh":
        lines = [
            "| 技术路线 | 文献 | 问题设定 | 数据与评价 | 适用条件 | 核心局限 |",
            "|---|---|---|---|---|---|",
        ]
    else:
        lines = [
            "| Method Family | Ref | Problem Setting | Data & Eval | Applicability | Limitation |",
            "|---|---|---|---|---|---|",
        ]
    for grp, items in groups.items():
        for it in items:
            if not isinstance(it, dict):
                continue
            row = [
                grp,
                str(it.get("citation_label") or it.get("ref_id") or ""),
                str(it.get("problem_setting") or "").replace("|", "/"),
                str(it.get("data_and_eval") or "").replace("|", "/"),
                str(it.get("applicability") or "see_source").replace("|", "/"),
                str(it.get("limitation") or "").replace("|", "/"),
            ]
            lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _build_gap_to_contribution_map(
    gaps: list[dict[str, Any]], contributions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    mapping: list[dict[str, Any]] = []
    contrib_ids = [str(c.get("contrib_id") or "") for c in contributions if isinstance(c, dict) and c.get("contrib_id")]
    for idx, g in enumerate(gaps):
        if not isinstance(g, dict):
            continue
        gid = str(g.get("gap_id") or f"GAP_{idx + 1:02d}")
        explicit_c = g.get("addressed_by_contrib")
        if isinstance(explicit_c, list) and explicit_c:
            linked = [str(x) for x in explicit_c if str(x).strip()]
        elif isinstance(explicit_c, str) and explicit_c.strip():
            linked = [explicit_c.strip()]
        else:
            g_words = set(re.findall(r"[a-z]{4,}|[\u4e00-\u9fff]{2,}", str(g.get("description") or "").lower()))
            linked = []
            for c in contributions:
                if not isinstance(c, dict):
                    continue
                c_words = set(re.findall(r"[a-z]{4,}|[\u4e00-\u9fff]{2,}", str(c.get("claim") or "").lower()))
                if g_words & c_words:
                    linked.append(str(c.get("contrib_id") or ""))
            if not linked and contrib_ids:
                linked = [contrib_ids[min(idx, len(contrib_ids) - 1)]]
        refs = g.get("derived_from_refs")
        if not isinstance(refs, list) or not refs:
            refs = [g["derived_from_ref"]] if g.get("derived_from_ref") else []
        mapping.append(
            {
                "gap_id": gid,
                "derived_from_refs": refs,
                "addressed_by_contrib": linked,
                "status": "linked" if linked else "unaddressed",
            }
        )
    return mapping


def _compact_groups_for_result(groups: dict[str, list[dict[str, Any]]], ref_count: int) -> dict[str, list[dict[str, Any]]]:
    """Strip abstract/candidate_keywords from result.json when corpus is large (>40 refs) to respect 16k token cap."""
    if ref_count <= 40:
        return groups
    compacted: dict[str, list[dict[str, Any]]] = {}
    for grp, items in groups.items():
        compacted[grp] = [
            {k: v for k, v in it.items() if k not in ("abstract", "candidate_keywords")}
            for it in items
            if isinstance(it, dict)
        ]
    return compacted


def _compact_citation_map_for_result(cmap: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Strip abstract/candidate_keywords from result.json citation_map when >40 refs to fit 16k output limit."""
    if len(cmap) <= 40:
        return cmap
    return {
        k: {fk: fv for fk, fv in v.items() if fk not in ("abstract", "candidate_keywords")}
        for k, v in cmap.items()
        if isinstance(v, dict)
    }


def build_matrix(
    refs: list[dict[str, Any]],
    our_work: dict[str, Any],
    detected_style: str = "key_bracket",
    detected_lang: str = "en",
    duplicate_ref_ids_pre: list[str] | None = None,
) -> dict[str, Any]:
    """Compile normalized synthesis matrix, research gaps, contributions, and citation map."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    gaps: list[dict[str, Any]] = []
    citation_map: dict[str, dict[str, Any]] = {}
    seen_ids: set[str] = set()
    duplicate_ref_ids: list[str] = list(duplicate_ref_ids_pre or [])

    for idx, r in enumerate(refs, start=1):
        raw_cid = str(r.get("id") or r.get("key") or r.get("ref_id") or f"REF_{idx:03d}").strip()
        cid = raw_cid
        if cid in seen_ids:
            duplicate_ref_ids.append(raw_cid)
            cid = f"{raw_cid}__dup{idx}"
        seen_ids.add(cid)

        group = str(r.get("method_family") or r.get("group") or "unclassified_needs_grouping").strip()
        lim = str(r.get("limitation") or r.get("limitations") or "limitation_not_reported").strip()
        app = str(r.get("applicability") or r.get("applicable_conditions") or "see_source_paper").strip()
        explicit_label = str(r.get("citation_label") or "").strip()

        entry: dict[str, Any] = {
            "ref_id": cid,
            "citation_label": explicit_label or f"[{cid}]",
            "title": str(r.get("title") or "").strip(),
            "problem_setting": str(r.get("problem_setting") or "not_reported").strip(),
            "method_family": group,
            "data_and_eval": str(r.get("data_and_eval") or "not_reported").strip(),
            "applicability": app,
            "limitation": lim,
        }
        if not explicit_label:
            entry["citation_label"] = _format_citation_label(entry, detected_style)
        for opt_key in ("authors", "year", "venue", "doi", "url", "conclusion", "abstract", "candidate_keywords"):
            val = r.get(opt_key)
            has_val = (isinstance(val, list) and bool(val)) or (not isinstance(val, list) and val is not None and bool(str(val).strip()))
            if has_val:
                entry[opt_key] = val
        if r.get("_source_file"):
            entry["source_file"] = r["_source_file"]
        if explicit_label == "" and detected_style == "author_year" and entry.get("authors") and entry.get("year"):
            entry["citation_label"] = _format_citation_label(entry, detected_style)

        groups[group].append(entry)
        citation_map[cid] = entry

    for grp, items in groups.items():
        reported = [it for it in items if it.get("limitation") and it["limitation"] != "limitation_not_reported"]
        if len(reported) >= 2:
            combined_desc = f"[{grp}] Shared family limitations: " + "; ".join(
                f"{it['limitation']} ({it['citation_label']})" for it in reported[:4]
            )
            gaps.append(
                {
                    "gap_id": f"GAP_{len(gaps) + 1:02d}",
                    "gap_type": "group_limitation",
                    "derived_from_ref": reported[0]["ref_id"],
                    "derived_from_refs": [it["ref_id"] for it in reported],
                    "description": combined_desc,
                }
            )
        else:
            for it in reported:
                gaps.append(
                    {
                        "gap_id": f"GAP_{len(gaps) + 1:02d}",
                        "gap_type": "method_limitation",
                        "derived_from_ref": it["ref_id"],
                        "derived_from_refs": [it["ref_id"]],
                        "description": it["limitation"],
                    }
                )

    contributions: list[dict[str, Any]] = []
    raw_contribs = our_work.get("contributions", [])
    if isinstance(raw_contribs, str):
        raw_contribs = [raw_contribs]
    elif not isinstance(raw_contribs, list):
        raw_contribs = []
    for idx, c in enumerate(raw_contribs, start=1):
        if isinstance(c, str):
            claim = c.strip()
            anchor = "supplied_our_work"
            cid_c = f"C{idx}"
        elif isinstance(c, dict):
            claim = str(c.get("claim") or c.get("description") or "").strip()
            raw_anchor = c.get("evidence_anchor")
            anchor = str(raw_anchor).strip() if raw_anchor is not None and str(raw_anchor).strip() else "pending"
            cid_c = str(c.get("contrib_id") or f"C{idx}").strip()
        else:
            continue
        if claim:
            contributions.append({"contrib_id": cid_c, "claim": claim, "evidence_anchor": anchor})

    gap_to_contrib = _build_gap_to_contribution_map(gaps, contributions)
    comp_md = _build_comparison_table_md(dict(groups), detected_lang)
    bib_sha = compute_bib_snapshot_sha256(citation_map)

    return {
        "groups": dict(groups),
        "research_gaps": gaps,
        "contributions": contributions,
        "citation_map": citation_map,
        "gap_to_contribution_map": gap_to_contrib,
        "comparison_table_md": comp_md,
        "bib_snapshot_sha256": bib_sha,
        "duplicate_ref_ids": sorted(set(duplicate_ref_ids)),
    }


def _format_our_work_background(our_work: dict[str, Any], topic: str, lang: str) -> str:
    parts: list[str] = []
    bg = our_work.get("background") or our_work.get("problem_statement")
    if isinstance(bg, str) and bg.strip():
        parts.append(bg.strip())
    constraints = our_work.get("constraints")
    if isinstance(constraints, list) and constraints:
        c_str = "; ".join(str(x).strip() for x in constraints if str(x).strip())
        parts.append(f"关键技术约束：{c_str}。" if lang == "zh" else f"Key technical constraints: {c_str}.")
    elif isinstance(constraints, str) and constraints.strip():
        parts.append(f"关键技术约束：{constraints.strip()}" if lang == "zh" else f"Key technical constraints: {constraints.strip()}")
    if not parts:
        if lang == "zh":
            parts.append(f"围绕“{topic}”的核心问题设定，现有研究仍受限于结构解析精度、跨场景泛化与可验证约束。")
        else:
            parts.append(f"Within the concrete problem setting of {topic}, existing methods face domain-specific structural and verifiability constraints.")
    return " ".join(parts)


def _draft_sections(matrix: dict[str, Any], our_work: dict[str, Any], lang: str, existing_draft: str = "") -> tuple[str, str]:
    topic = str(our_work.get("topic") or ("该研究问题" if lang == "zh" else "this research problem")).strip()
    bg_text = _format_our_work_background(our_work, topic, lang)
    cmap = matrix["citation_map"]
    gap_lines = []
    for g in matrix["research_gaps"][:4]:
        refs = g.get("derived_from_refs") or ([g["derived_from_ref"]] if g.get("derived_from_ref") else [])
        lbls = ", ".join(cmap[r]["citation_label"] for r in refs if r in cmap)
        gap_lines.append(f"{g['description']} ({lbls})" if lbls else g["description"])
    contrib_lines = [
        f"- ({c['contrib_id']}) {c['claim']} [evidence: {c['evidence_anchor']}]"
        for c in matrix["contributions"]
    ]

    if existing_draft.strip():
        rw_split = re.split(r"(?im)^#{1,3}\s*(?:\d+\.?\s*)?(?:Related Work|相关工作)\b", existing_draft, maxsplit=1)
        if len(rw_split) == 2:
            return rw_split[0].strip(), "## Related Work\n\n" + rw_split[1].strip()

    if lang == "zh":
        intro = (
            f"## 1. 引言\n\n"
            f"**研究背景与约束**：{bg_text}\n\n"
            f"**研究空白**：综合现有文献，仍存在以下未解决缺口：{'；'.join(gap_lines) if gap_lines else '待补充文献局限证据'}。\n\n"
            f"**本文主要贡献**：\n"
            + ("\n".join(contrib_lines) if contrib_lines else "- 待补充可核验的方法与实验锚点。")
        )
        rw_parts = ["## 2. 相关工作\n"]
        for grp, items in matrix["groups"].items():
            cites = "、".join(it["citation_label"] for it in items)
            details = []
            for it in items:
                meta = [str(it[k]).strip() for k in ("authors", "year") if it.get(k)]
                msuf = f"（{'，'.join(meta)}）" if meta else ""
                details.append(
                    f"{it['citation_label']}{msuf} 在“{it['problem_setting']}”设定下采用{grp}路线（评价：{it['data_and_eval']}；适用条件：{it['applicability']}；局限：{it['limitation']}）"
                )
            rw_parts.append(f"### {grp}\n该路线代表工作（{cites}）在评价范围与适用条件上存在差异：{'；'.join(details)}。\n")
        if matrix["groups"]:
            gnames = "、".join(matrix["groups"].keys())
            rw_parts.append(
                f"### 综合比较与空白定位\n"
                f"对比上述 {len(matrix['groups'])} 类技术路线（{gnames}），现有方案在共享评价维度上仍存在互补性取舍与未覆盖场景，直接引出本文针对“{topic}”的设计。\n"
            )
        rw = "\n".join(rw_parts)
    else:
        intro = (
            f"## 1. Introduction\n\n"
            f"Background and Technical Constraints: {bg_text}\n\n"
            f"Research Gap: Synthesizing prior literature reveals concrete unresolved limitations: "
            f"{'; '.join(gap_lines) if gap_lines else 'limitations pending literature extraction'}.\n\n"
            f"Contributions:\n" + ("\n".join(contrib_lines) if contrib_lines else "- Pending verified method/experiment inputs.")
        )

        rw_parts = ["## 2. Related Work\n"]
        for grp, items in matrix["groups"].items():
            cites = ", ".join(it["citation_label"] for it in items)
            detail_strs = []
            for it in items:
                meta_bits = [str(it[k]).strip() for k in ("authors", "year") if it.get(k)]
                meta_suffix = f" ({', '.join(meta_bits)})" if meta_bits else ""
                detail_strs.append(
                    f"{it['citation_label']}{meta_suffix} ({it['problem_setting']}; eval: {it['data_and_eval']}; "
                    f"applicability: {it['applicability']}; limit: {it['limitation']})"
                )
            rw_parts.append(
                f"### {grp}\n"
                f"Works in this group ({cites}) share methodological assumptions while differing in applicability and evaluation scope: "
                f"{'; '.join(detail_strs)}.\n"
            )

        if matrix["groups"]:
            group_names = ", ".join(matrix["groups"].keys())
            if matrix["research_gaps"]:
                rw_parts.append(
                    f"### Comparative Synthesis & Gap Alignment\n"
                    f"Across the {len(matrix['groups'])} methodological families ({group_names}), "
                    f"unresolved constraints and trade-offs across prior evaluations motivate our work on {topic}.\n"
                )
            else:
                rw_parts.append(
                    f"### Comparative Synthesis & Gap Alignment\n"
                    f"Prior works span {len(matrix['groups'])} methodological families ({group_names}); "
                    f"explicit limitation annotations remain pending before finalizing gap alignment for {topic}.\n"
                )
        rw = "\n".join(rw_parts)

    if existing_draft.strip():
        intro = existing_draft.strip()
    return intro, rw


def _write_writing_plan_md(
    path: Path,
    case_data: dict[str, Any],
    loaded: dict[str, Any],
    matrix: dict[str, Any],
) -> None:
    contract = case_data.get("output_contract")
    contract_keys = list(contract.keys()) if isinstance(contract, dict) else []
    unclassified = [
        cid for cid, ent in matrix["citation_map"].items() if ent.get("method_family") == "unclassified_needs_grouping"
    ]
    ref_index = [
        f"  - `{cid}` ({ent.get('citation_label')}): {str(ent.get('title') or '')[:70]}"
        for cid, ent in list(matrix["citation_map"].items())[:40]
    ]
    lines = [
        "# Writing Plan — Intro & Related Work",
        f"- **Detected Language**: `{loaded['detected_language']}` | **Citation Style**: `{loaded['detected_citation_style']}`",
        f"- **References Loaded**: `{len(matrix['citation_map'])}` across `{len(matrix['groups'])}` groups",
        f"- **Declared `output_contract` Keys**: `{contract_keys}`",
        f"- **Discovered Manuscript Anchors**: `{loaded['discovered_anchors'][:15]}`",
        f"- **Needs Semantic Grouping (`unclassified_needs_grouping`)**: `{unclassified[:15]}`",
        "",
        "## Compact Reference Index (first 40)",
        *ref_index,
        "",
        "## Swales CARS 4-Move Checklist",
        "1. **Domain Problem & Constraints**: Ground opening in specific constraints (avoid generic 'in recent years...' clichés).",
        "2. **Grouped Comparative Related Work**: Compare works across shared axes (`problem_setting`, `data_and_eval`, `applicability`, `limitation`), not chronological abstracts.",
        "3. **Literature-Derived Research Gap**: Derive each `GAP_##` explicitly from cited work limitations (`derived_from_ref`/`derived_from_refs`).",
        "4. **Verifiable Contributions**: Link each contribution to an explicit `evidence_anchor` without overclaiming.",
        "",
        "## Next Commands",
        "1. Draft/refine `/app/work/draft_intro_related.json` (or edit `/app/output/result.json` directly).",
        "2. Run `plan_intro_related.py export --draft /app/work/draft_intro_related.json --matrix /app/work/synthesis_matrix.json --case-json /input/case.json --output-dir /app/output --status completed`.",
        "3. Run `verify_intro_related.py --case-json /input/case.json --matrix /app/work/synthesis_matrix.json --result /app/output/result.json --strict`.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _compute_citation_coverage(text: str, matrix: dict[str, Any]) -> dict[str, Any]:
    cmap = matrix.get("citation_map") or {}
    expanded_tokens: set[str] = set()
    # Expand bracket ranges [1-3] and lists [1, 2] and superscripts ^{1-3}
    for m in re.finditer(r"\[([^\[\]\n]{1,100})\](?!\()", text):
        inner = m.group(1).strip()
        expanded_tokens.add(f"[{inner}]")
        for tok in re.split(r"[,;]", inner):
            tok = tok.strip()
            rm = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", tok)
            if rm and 1 <= int(rm.group(1)) < int(rm.group(2)) <= 200:
                for k in range(int(rm.group(1)), int(rm.group(2)) + 1):
                    expanded_tokens.add(f"[{k}]")
            elif tok:
                expanded_tokens.add(f"[{tok}]")
    for m in re.finditer(r"(?:\^\{([0-9,\s\-–]+)\}|<sup>([0-9,\s\-–]+)</sup>)", text):
        span = m.group(1) or m.group(2) or ""
        for tok in re.split(r"[,;\s]+", span):
            tok = tok.strip()
            rm = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", tok)
            if rm and 1 <= int(rm.group(1)) < int(rm.group(2)) <= 200:
                for k in range(int(rm.group(1)), int(rm.group(2)) + 1):
                    expanded_tokens.add(f"[{k}]")
            elif tok:
                expanded_tokens.add(f"[{tok}]")
    for m in re.finditer(r"\\cite[a-z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}", text):
        for tok in m.group(1).split(","):
            if tok.strip():
                expanded_tokens.add(f"[{tok.strip()}]")

    cited: list[str] = []
    for cid, entry in cmap.items():
        if not isinstance(entry, dict):
            continue
        lbl = str(entry.get("citation_label") or f"[{cid}]")
        if lbl in text or lbl in expanded_tokens or f"[{cid}]" in expanded_tokens:
            cited.append(cid)
            continue
        if any(var in text for var in build_author_year_variants(entry)):
            cited.append(cid)
            continue
        if entry.get("authors") and entry.get("year"):
            sur = extract_first_surname(str(entry["authors"]))
            yr = str(entry["year"])
            if sur and yr and re.search(
                rf"\b{re.escape(sur)}(?:\s+et\s+al\.|\s*(?:&|and)\s*[A-Za-z-]+|等)?\s*[\(（]\s*{re.escape(yr)}\s*[\)）]",
                text,
            ):
                cited.append(cid)

    uncited = [cid for cid in cmap if cid not in cited]
    uncovered_groups = []
    for grp, items in (matrix.get("groups") or {}).items():
        grp_ids = [it.get("ref_id") for it in items if isinstance(it, dict)]
        if grp_ids and not any(gid in cited for gid in grp_ids):
            uncovered_groups.append(grp)
    ratio = round(len(cited) / len(cmap), 4) if cmap else 1.0
    return {
        "cited_count": len(cited),
        "total_references": len(cmap),
        "coverage_ratio": ratio,
        "cited_refs": cited,
        "uncited_refs": uncited,
        "uncovered_groups": uncovered_groups,
    }


def _write_report_md(path: Path, res: dict[str, Any]) -> None:
    parts = [
        f"# Intro & Related Work Deliverable (`{res.get('case_id', '')}`)",
        f"- **Status**: `{res.get('status')}`",
        "",
        str(res.get("introduction_text") or "").strip(),
        "",
        str(res.get("related_work_text") or "").strip(),
        "",
        "## Comparative Synthesis Matrix",
        str(res.get("comparison_table_md") or "").strip(),
        "",
        "## Research Gaps & Contribution Alignment",
    ]
    for g in res.get("research_gaps") or []:
        if isinstance(g, dict):
            parts.append(f"- **{g.get('gap_id')}** (`{g.get('derived_from_ref')}`): {g.get('description')}")
    for c in res.get("contributions") or []:
        if isinstance(c, dict):
            parts.append(f"- **{c.get('contrib_id')}** (`{c.get('evidence_anchor')}`): {c.get('claim')}")
    cov = res.get("citation_coverage") or {}
    if cov:
        parts.append("")
        parts.append(f"## Citation Coverage: {cov.get('cited_count', 0)}/{cov.get('total_references', 0)} ({cov.get('coverage_ratio', 0)})")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def run_ingest(args: argparse.Namespace) -> int:
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8-sig"))

    base_dir = args.case_json.parent if args.case_json else Path(".")
    loaded = discover_and_load_inputs(case_data, base_dir, explicit_input=args.input, explicit_draft=args.draft)
    now_utc = _now_utc()

    contract = case_data.get("output_contract")
    contract_dict = contract if isinstance(contract, dict) else {}

    if not loaded["has_any_material"]:
        res = _init_contract_skeleton(case_data)
        res["case_id"] = case_data.get("case_id", res.get("case_id", ""))
        res["status"] = "failed"
        res["sources"] = []
        missing = [
            {
                "issue": "missing_inputs",
                "detail": "No reference list, our_work metadata, manuscript, PDF, or task instructions supplied; refusing to fabricate literature.",
            }
        ]
        res["uncertainty"] = missing
        if "parse_status" in contract_dict:
            res["parse_status"] = "failed"
        if "case_status" in contract_dict:
            res["case_status"] = "failed"
        if "document_structure" in contract_dict:
            res["document_structure"] = loaded["document_structure"]
        if "missing_information" in contract_dict:
            res["missing_information"] = missing
        res["change_records"] = [
            {
                "step": "ingest_intro_related",
                "timestamp_utc": now_utc,
                "summary": "Aborted without fabricating references due to empty inputs.",
            }
        ]
        mirror_contract_aliases(res, contract_dict)
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Missing inputs; recorded honest failure -> {args.output_dir / 'result.json'}", file=sys.stderr)
        return 1

    matrix = build_matrix(
        loaded["refs"],
        loaded["our_work"],
        detected_style=loaded["detected_citation_style"],
        detected_lang=loaded["detected_language"],
        duplicate_ref_ids_pre=loaded["duplicate_ref_ids"],
    )
    meta_audit = audit_reference_metadata(list(matrix["citation_map"].values()))
    intro, rw = _draft_sections(matrix, loaded["our_work"], loaded["detected_language"], existing_draft=loaded["existing_draft"])
    scaffold_sha = _prose_sha(intro, rw) if not loaded["existing_draft"].strip() else ""

    matrix_full = {
        **matrix,
        "detected_language": loaded["detected_language"],
        "detected_citation_style": loaded["detected_citation_style"],
        "discovered_anchors": loaded["discovered_anchors"],
        "corpus_numbers": loaded["corpus_numbers"],
        "document_structure": loaded["document_structure"],
        "metadata_audit": meta_audit,
        "field_conflicts": loaded["field_conflicts"],
        "parse_warnings": loaded["parse_warnings"],
        "unparsed_files": loaded["unparsed_pdfs"],
        "parse_status": loaded["parse_status"],
        "scaffold_prose_sha256": scaffold_sha,
        "existing_draft_excerpt": loaded["existing_draft"][:4000] if loaded["existing_draft"] else "",
    }
    (args.work_dir / "synthesis_matrix.json").write_text(
        json.dumps(matrix_full, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _write_writing_plan_md(args.work_dir / "writing_plan.md", case_data, loaded, matrix_full)

    unaligned_contribs = [
        c["contrib_id"]
        for c in matrix_full["contributions"]
        if str(c.get("evidence_anchor", "")).strip().lower() in UNALIGNED_ANCHORS
    ]
    unclassified_refs = [
        cid for cid, ent in matrix_full["citation_map"].items() if ent.get("method_family") == "unclassified_needs_grouping"
    ]

    uncertainty: list[dict[str, Any]] = []
    if not loaded["refs"]:
        uncertainty.append({"issue": "missing_references", "detail": "No literature references were supplied."})
    if not matrix_full["research_gaps"]:
        uncertainty.append({"issue": "missing_limitations", "detail": "Supplied references lacked explicit limitation notes."})
    if not matrix_full["contributions"]:
        uncertainty.append({"issue": "missing_contributions", "detail": "No contributions supplied in our_work."})
    if unaligned_contribs:
        uncertainty.append({"issue": "unaligned_contributions", "detail": f"Contributions missing concrete evidence_anchor: {unaligned_contribs}"})
    if matrix_full["duplicate_ref_ids"]:
        uncertainty.append({"issue": "duplicate_ref_ids", "detail": f"Deduplicated/disambiguated reference IDs: {matrix_full['duplicate_ref_ids']}"})
    if unclassified_refs:
        uncertainty.append({"issue": "grouping_uncertain", "detail": f"References awaiting thematic grouping: {unclassified_refs}"})
    if loaded["unparsed_pdfs"]:
        uncertainty.append({"issue": "unparsed_pdfs", "detail": f"PDF files could not be text-extracted locally: {loaded['unparsed_pdfs']}"})
    if loaded["field_conflicts"]:
        uncertainty.append({"issue": "multi_source_field_conflicts", "detail": loaded["field_conflicts"]})

    result = _init_contract_skeleton(case_data)
    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "in_progress"
    result["sources"] = [{"path": s} for s in loaded["sources"]]
    result["introduction_text"] = intro
    result["related_work_text"] = rw
    result["synthesis_matrix"] = _compact_groups_for_result(matrix_full["groups"], len(matrix_full["citation_map"]))
    result["research_gaps"] = matrix_full["research_gaps"]
    result["contributions"] = matrix_full["contributions"]
    result["citation_map"] = _compact_citation_map_for_result(matrix_full["citation_map"])
    result["comparison_table_md"] = matrix_full["comparison_table_md"]
    result["gap_to_contribution_map"] = matrix_full["gap_to_contribution_map"]
    result["citation_coverage"] = _compute_citation_coverage(intro + "\n" + rw, matrix_full)
    result["uncertainty"] = uncertainty
    if "parse_status" in contract_dict:
        result["parse_status"] = loaded["parse_status"]
    if "case_status" in contract_dict:
        result["case_status"] = "incomplete"
    if "document_structure" in contract_dict:
        result["document_structure"] = loaded["document_structure"]
    if "missing_information" in contract_dict:
        result["missing_information"] = list(uncertainty)
    if "bib_snapshot_sha256" in contract_dict:
        result["bib_snapshot_sha256"] = matrix_full["bib_snapshot_sha256"]
    result["change_records"] = [
        {
            "step": "ingest_intro_related",
            "timestamp_utc": now_utc,
            "summary": f"Ingested {len(loaded['refs'])} references into {len(matrix_full['groups'])} families ({loaded['detected_language']}/{loaded['detected_citation_style']}); awaiting Step 2-3 refinement & export.",
        }
    ]
    mirror_contract_aliases(result, case_data.get("output_contract"))
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_report_md(args.output_dir / "intro_related_report.md", result)
    print(f"Ingested synthesis matrix & draft scaffold -> {args.output_dir / 'result.json'}")
    return 0


def run_export(args: argparse.Namespace) -> int:
    args.output_dir.mkdir(parents=True, exist_ok=True)
    case_data: dict[str, Any] = {}
    if args.case_json and args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8-sig"))
    contract = case_data.get("output_contract")
    contract_dict = contract if isinstance(contract, dict) else {}

    matrix_path = args.matrix or (args.work_dir / "synthesis_matrix.json")
    matrix: dict[str, Any] = {}
    if matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))

    base_res_path = args.result or (args.output_dir / "result.json")
    result: dict[str, Any] = _init_contract_skeleton(case_data)
    if base_res_path.is_file():
        loaded_res = json.loads(base_res_path.read_text(encoding="utf-8"))
        if isinstance(loaded_res, dict):
            result.update(loaded_res)

    draft: dict[str, Any] = {}
    if args.draft and args.draft.is_file():
        loaded_draft = json.loads(args.draft.read_text(encoding="utf-8"))
        if isinstance(loaded_draft, dict):
            draft = loaded_draft

    if draft:
        all_known_alias_keys = [al for aliases in CONTRACT_ALIASES.values() for al in aliases] + ["draft_text", "manuscript_text", "revised_manuscript"]
        for k in (
            "introduction_text",
            "related_work_text",
            "research_gaps",
            "contributions",
            "synthesis_matrix",
            "missing_information",
            "uncertainty",
            "status",
            *all_known_alias_keys,
        ):
            if k in draft and draft[k] not in (None, ""):
                result[k] = draft[k]
        # Sync canonical <-> alias cleanly using draft as source of truth (never overwrite draft with stale ingest aliases!)
        for canonical, aliases in CONTRACT_ALIASES.items():
            if canonical in draft and draft[canonical] not in (None, ""):
                for al in aliases:
                    if al in contract_dict and al not in draft:
                        result[al] = result[canonical]
            else:
                for al in aliases:
                    if al in draft and draft[al] not in (None, ""):
                        result[canonical] = draft[al]
                        break
        if isinstance(draft.get("output_contract_answers"), dict):
            for ck, cv in draft["output_contract_answers"].items():
                result[ck] = cv
        mirror_contract_aliases(result, contract_dict, prefer_aliases=False)

        if matrix.get("citation_map"):
            base_cmap = json.loads(json.dumps(matrix["citation_map"]))
            if isinstance(draft.get("groups_override"), dict):
                for grp, id_list in draft["groups_override"].items():
                    if isinstance(id_list, list):
                        for rid in id_list:
                            if rid in base_cmap:
                                base_cmap[rid]["method_family"] = grp
            if isinstance(draft.get("synthesis_matrix"), dict):
                for grp, items in draft["synthesis_matrix"].items():
                    if isinstance(items, list):
                        for it in items:
                            if isinstance(it, dict) and it.get("ref_id") in base_cmap:
                                rid = it["ref_id"]
                                base_cmap[rid]["method_family"] = str(it.get("method_family") or grp)
                                for tf in ("limitation", "problem_setting", "data_and_eval", "applicability", "conclusion"):
                                    if it.get(tf):
                                        base_cmap[rid][tf] = it[tf]
            result["citation_map"] = _compact_citation_map_for_result(base_cmap)
    else:
        # Direct result.json edit path: honor declared contract alias keys if edited
        mirror_contract_aliases(result, contract_dict, prefer_aliases=bool(contract_dict))
        if not result.get("citation_map") and matrix.get("citation_map"):
            result["citation_map"] = _compact_citation_map_for_result(matrix["citation_map"])

    if not result.get("synthesis_matrix") and matrix.get("groups"):
        result["synthesis_matrix"] = _compact_groups_for_result(matrix["groups"], len(matrix.get("citation_map") or {}))
    elif draft.get("groups_override") and isinstance(result.get("citation_map"), dict):
        rebuilt: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for ent in result["citation_map"].values():
            if isinstance(ent, dict):
                rebuilt[str(ent.get("method_family") or "unclassified_needs_grouping")].append(ent)
        result["synthesis_matrix"] = _compact_groups_for_result(dict(rebuilt), len(result["citation_map"]))

    lang = str(matrix.get("detected_language") or "en")
    groups_for_tbl = result.get("synthesis_matrix") if isinstance(result.get("synthesis_matrix"), dict) else matrix.get("groups", {})
    result["comparison_table_md"] = _build_comparison_table_md(groups_for_tbl, lang)
    result["gap_to_contribution_map"] = _build_gap_to_contribution_map(
        result.get("research_gaps") if isinstance(result.get("research_gaps"), list) else [],
        result.get("contributions") if isinstance(result.get("contributions"), list) else [],
    )
    if "bib_snapshot_sha256" in contract_dict and matrix.get("citation_map"):
        result["bib_snapshot_sha256"] = compute_bib_snapshot_sha256(matrix["citation_map"])

    if "document_structure" in contract_dict and not result.get("document_structure") and matrix.get("document_structure"):
        result["document_structure"] = matrix["document_structure"]
    parse_status = str(result.get("parse_status") or matrix.get("parse_status") or "ok")
    if "parse_status" in contract_dict:
        result["parse_status"] = parse_status

    mirror_contract_aliases(result, contract_dict, prefer_aliases=False)

    prose_parts = [str(result.get("introduction_text") or ""), str(result.get("related_work_text") or "")]
    for ck in ("draft_text", "manuscript_text", "revised_manuscript"):
        if result.get(ck):
            prose_parts.append(str(result[ck]))
    cov_matrix = {"citation_map": matrix.get("citation_map") or result.get("citation_map") or {}, "groups": groups_for_tbl}
    result["citation_coverage"] = _compute_citation_coverage("\n".join(prose_parts), cov_matrix)

    # Anti-early-stop check: if prose (including combined draft_text/manuscript_text) is untouched ingest scaffold, keep in_progress
    scaffold_sha = str(matrix.get("scaffold_prose_sha256") or "")
    cur_sha = _prose_sha(str(result.get("introduction_text") or ""), str(result.get("related_work_text") or ""))
    combined_edited = any(
        ck in contract_dict and str(result.get(ck) or "").strip() and str(result.get(ck) or "").strip() != "\n\n".join(
            p for p in (str(result.get("introduction_text") or "").strip(), str(result.get("related_work_text") or "").strip()) if p
        )
        for ck in ("draft_text", "manuscript_text", "revised_manuscript")
    )
    untouched_scaffold = bool(scaffold_sha and cur_sha == scaffold_sha and not draft and not combined_edited)

    if args.status:
        result["status"] = "in_progress" if (untouched_scaffold and args.status == "completed") else args.status
    elif result.get("status") in (None, "", "in_progress"):
        result["status"] = "in_progress" if untouched_scaffold else ("partial" if parse_status == "partial" else "completed")

    if not isinstance(result.get("uncertainty"), list):
        result["uncertainty"] = []
    if "missing_information" in contract_dict and not isinstance(result.get("missing_information"), list):
        result["missing_information"] = list(result["uncertainty"])

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    if "case_status" in contract_dict:
        result["case_status"] = "incomplete" if result["status"] in ("in_progress", "partial") else "complete"

    cr = result.get("change_records")
    if not isinstance(cr, list):
        cr = []
    cr.append(
        {
            "step": "export_intro_related",
            "timestamp_utc": _now_utc(),
            "summary": f"Exported status={result['status']!r}, coverage={result['citation_coverage'].get('coverage_ratio', 0)}.",
        }
    )
    result["change_records"] = cr

    out_path = args.output_dir / "result.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_report_md(args.output_dir / "intro_related_report.md", result)
    print(f"Exported Intro & Related Work ({result['status']}) -> {out_path}")
    return 0


def main() -> int:
    argv = sys.argv[1:]
    subcmd = None
    if argv and argv[0] in ("ingest", "export", "sync"):
        subcmd = argv[0]
        argv = argv[1:]

    parser = argparse.ArgumentParser(description="Build synthesis matrix and export Intro/Related Work.")
    parser.add_argument("--mode", choices=["ingest", "export", "sync"], default="ingest")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--matrix", type=Path, default=None)
    parser.add_argument("--result", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--status", choices=["in_progress", "partial", "completed"], default=None)
    args = parser.parse_args(argv)

    mode = subcmd or args.mode
    if mode in ("export", "sync"):
        return run_export(args)
    return run_ingest(args)


if __name__ == "__main__":
    sys.exit(main())
