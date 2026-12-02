#!/usr/bin/env python3
"""Build grouped comparative synthesis matrix, gaps, and draft scaffold for Intro & Related Work."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

UNALIGNED_ANCHORS = {"", "pending", "tbd", "todo", "unverified", "none", "n/a"}


def _extract_bib_field(snippet: str, field_names: tuple[str, ...]) -> str:
    pattern = (
        r"(?i)\b(?:"
        + "|".join(field_names)
        + r")\s*=\s*(?:\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}|\"([^\"]*)\"|(\d{4}))"
    )
    m = re.search(pattern, snippet)
    if not m:
        return ""
    raw = next((g for g in m.groups() if g is not None), "")
    cleaned = raw.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_bib_refs(bib_text: str) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", bib_text):
        etype, key = m.group(1).lower(), m.group(2).strip()
        if etype in ("string", "preamble", "comment"):
            continue
        snippet = bib_text[m.end() : m.end() + 2000]
        title = _extract_bib_field(snippet, ("title",)) or key
        year = _extract_bib_field(snippet, ("year",))
        authors = _extract_bib_field(snippet, ("author",))
        venue = _extract_bib_field(snippet, ("journal", "booktitle"))

        entry: dict[str, Any] = {
            "id": key,
            "citation_label": f"[{key}]",
            "title": title,
            "problem_setting": f"BibTeX entry ({year if year else 'n.d.'})",
            "method_family": etype,
            "data_and_eval": "see_source_paper",
            "limitation": "limitation_not_reported",
        }
        if authors:
            entry["authors"] = authors
        if year:
            entry["year"] = year
        if venue:
            entry["venue"] = venue
        refs.append(entry)
    return refs


def _parse_md_notes(md_text: str) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    tag_re = re.compile(
        r"^(group|method_family|limit|limitation|limitations|setting|problem_setting|"
        r"eval|data_and_eval|authors|author|year|venue|source|conclusion)\s*[:：]\s*(.+)$",
        re.I,
    )
    for ln in md_text.splitlines():
        m = re.match(r"^[-*]\s*\[([^\]]+)\]\s*(.+)$", ln.strip())
        if not m:
            continue
        cid, body = m.group(1).strip(), m.group(2).strip()
        parts = [p.strip() for p in re.split(r"\s*[|;]\s*", body) if p.strip()]
        title_parts: list[str] = []
        parsed: dict[str, str] = {}
        saw_tag = False
        for part in parts:
            tm = tag_re.match(part)
            if tm:
                saw_tag = True
                k = tm.group(1).lower()
                v = tm.group(2).strip()
                if k in ("group", "method_family"):
                    parsed["method_family"] = v
                elif k in ("limit", "limitation", "limitations"):
                    parsed["limitation"] = v
                elif k in ("setting", "problem_setting"):
                    parsed["problem_setting"] = v
                elif k in ("eval", "data_and_eval"):
                    parsed["data_and_eval"] = v
                elif k in ("authors", "author"):
                    parsed["authors"] = v
                elif k == "year":
                    parsed["year"] = v
                elif k in ("venue", "source"):
                    parsed["venue"] = v
                elif k == "conclusion":
                    parsed["conclusion"] = v
            elif not saw_tag:
                title_parts.append(part)

        title = " | ".join(title_parts) if title_parts else (parts[0] if parts else cid)
        entry: dict[str, Any] = {
            "id": cid,
            "citation_label": f"[{cid}]",
            "title": title[:160],
            "problem_setting": parsed.get("problem_setting", "from_markdown_notes"),
            "method_family": parsed.get("method_family", "general_approaches"),
            "data_and_eval": parsed.get("data_and_eval", "see_notes"),
            "limitation": parsed.get("limitation", "limitation_not_reported"),
        }
        for opt_key in ("authors", "year", "venue", "conclusion"):
            if opt_key in parsed and parsed[opt_key]:
                entry[opt_key] = parsed[opt_key]
        refs.append(entry)
    return refs


def _load_inputs(
    case_data: dict[str, Any], base_dir: Path, explicit: Path | None
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    refs: list[dict[str, Any]] = []
    our_work: dict[str, Any] = {}
    sources: list[str] = []

    if isinstance(case_data.get("references"), list) and case_data["references"]:
        refs.extend(case_data["references"])
        sources.append("case.json:references")
    if isinstance(case_data.get("our_work"), dict) and any(bool(v) for v in case_data["our_work"].values()):
        our_work = case_data["our_work"]
        sources.append("case.json:our_work")

    if explicit and explicit.is_file():
        before_refs = len(refs)
        before_work = bool(our_work)
        suffix = explicit.suffix.lower()
        if suffix == ".bib":
            refs.extend(_parse_bib_refs(explicit.read_text(encoding="utf-8", errors="replace")))
        elif suffix in (".md", ".markdown", ".txt"):
            refs.extend(_parse_md_notes(explicit.read_text(encoding="utf-8", errors="replace")))
        else:
            data = json.loads(explicit.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if isinstance(data.get("references"), list):
                    refs.extend(data["references"])
                if isinstance(data.get("our_work"), dict) and any(bool(v) for v in data["our_work"].values()):
                    our_work = data["our_work"]
        if len(refs) > before_refs or (bool(our_work) and not before_work):
            sources.append(str(explicit))

    if not refs and base_dir.is_dir():
        for p in sorted(base_dir.glob("*.json")):
            if p.name == "case.json":
                continue
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    contributed = False
                    if isinstance(obj.get("references"), list) and obj["references"]:
                        refs.extend(obj["references"])
                        contributed = True
                    if isinstance(obj.get("our_work"), dict) and any(bool(v) for v in obj["our_work"].values()):
                        our_work = obj["our_work"]
                        contributed = True
                    if contributed:
                        sources.append(str(p))
            except Exception:
                pass
        if not refs:
            for p in sorted(base_dir.glob("*.bib")):
                before = len(refs)
                refs.extend(_parse_bib_refs(p.read_text(encoding="utf-8", errors="replace")))
                if len(refs) > before:
                    sources.append(str(p))
        if not refs:
            for p in sorted(base_dir.glob("*.md")):
                if p.name == "task.md":
                    continue
                before = len(refs)
                refs.extend(_parse_md_notes(p.read_text(encoding="utf-8", errors="replace")))
                if len(refs) > before:
                    sources.append(str(p))
    return refs, our_work, sources


def build_matrix(refs: list[dict[str, Any]], our_work: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    gaps: list[dict[str, Any]] = []
    citation_map: dict[str, dict[str, Any]] = {}
    seen_ids: set[str] = set()
    duplicate_ref_ids: list[str] = []

    for idx, r in enumerate(refs, start=1):
        raw_cid = str(r.get("id") or r.get("key") or f"REF_{idx:03d}")
        cid = raw_cid
        if cid in seen_ids:
            duplicate_ref_ids.append(raw_cid)
            cid = f"{raw_cid}__dup{idx}"
        seen_ids.add(cid)

        group = str(r.get("method_family") or r.get("group") or "general_approaches")
        lim = str(r.get("limitation") or r.get("limitations") or "limitation_not_reported")
        label = r.get("citation_label") or f"[{cid}]"
        if cid != raw_cid and label == f"[{raw_cid}]":
            label = f"[{cid}]"

        entry: dict[str, Any] = {
            "ref_id": cid,
            "citation_label": label,
            "title": r.get("title", ""),
            "problem_setting": r.get("problem_setting", "not_reported"),
            "method_family": group,
            "data_and_eval": r.get("data_and_eval", "not_reported"),
            "limitation": lim,
        }
        for opt_key in ("authors", "year", "venue", "conclusion"):
            val = r.get(opt_key)
            if val is not None and str(val).strip():
                entry[opt_key] = val

        groups[group].append(entry)
        citation_map[cid] = entry
        if lim != "limitation_not_reported":
            gaps.append({"gap_id": f"GAP_{len(gaps) + 1:02d}", "derived_from_ref": cid, "description": lim})

    contributions = []
    for idx, c in enumerate(our_work.get("contributions", []), start=1):
        if isinstance(c, str):
            claim = c
            anchor = "supplied_our_work"
        else:
            claim = str(c.get("claim", ""))
            raw_anchor = c.get("evidence_anchor")
            anchor = str(raw_anchor).strip() if raw_anchor is not None and str(raw_anchor).strip() else "pending"
        contributions.append(
            {
                "contrib_id": f"C{idx}",
                "claim": claim,
                "evidence_anchor": anchor,
            }
        )

    return {
        "groups": dict(groups),
        "research_gaps": gaps,
        "contributions": contributions,
        "citation_map": citation_map,
        "duplicate_ref_ids": duplicate_ref_ids,
    }


def _format_our_work_background(our_work: dict[str, Any], topic: str) -> str:
    parts: list[str] = []
    bg = our_work.get("background") or our_work.get("problem_statement")
    if isinstance(bg, str) and bg.strip():
        parts.append(bg.strip())
    constraints = our_work.get("constraints")
    if isinstance(constraints, list) and constraints:
        parts.append("Key technical constraints: " + "; ".join(str(x).strip() for x in constraints if str(x).strip()) + ".")
    elif isinstance(constraints, str) and constraints.strip():
        parts.append("Key technical constraints: " + constraints.strip())
    if not parts:
        parts.append(f"Addressing {topic} requires balancing accuracy, data efficiency, and verifiable constraints.")
    return " ".join(parts)


def _draft_sections(matrix: dict[str, Any], our_work: dict[str, Any]) -> tuple[str, str]:
    topic = our_work.get("topic") or "this research problem"
    bg_text = _format_our_work_background(our_work, topic)
    gap_lines = [
        f"{g['description']} ({matrix['citation_map'][g['derived_from_ref']]['citation_label']})"
        for g in matrix["research_gaps"][:3]
    ]
    contrib_lines = [f"- ({c['contrib_id']}) {c['claim']} [evidence: {c['evidence_anchor']}]" for c in matrix["contributions"]]

    intro = (
        f"## 1. Introduction\n\n"
        f"Background and Technical Constraints: {bg_text}\n\n"
        f"Research Gap: Existing lines of work exhibit concrete limitations: {'; '.join(gap_lines) if gap_lines else 'limitations pending literature extraction'}.\n\n"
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
                f"{it['citation_label']}{meta_suffix} ({it['problem_setting']}; eval: {it['data_and_eval']}; limit: {it['limitation']})"
            )
        rw_parts.append(
            f"### {grp}\n"
            f"Works in this group ({cites}) share methodological assumptions while differing in evaluation scope: "
            f"{'; '.join(detail_strs)}.\n"
        )

    if matrix["groups"]:
        group_names = ", ".join(matrix["groups"].keys())
        if matrix["research_gaps"]:
            rw_parts.append(
                f"### Comparative Synthesis & Gap Alignment\n"
                f"Across the {len(matrix['groups'])} methodological families ({group_names}), "
                f"unresolved constraints in prior evaluations motivate our focus on {topic}.\n"
            )
        else:
            rw_parts.append(
                f"### Comparative Synthesis & Gap Alignment\n"
                f"Prior works span {len(matrix['groups'])} methodological families ({group_names}); "
                f"explicit limitation annotations remain pending before finalizing gap alignment for {topic}.\n"
            )

    return intro, "\n".join(rw_parts)


def _init_contract_skeleton(case_data: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Build synthesis matrix and Intro/Related Work draft.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    refs, our_work, sources = _load_inputs(
        case_data, args.case_json.parent if args.case_json else Path("."), args.input
    )
    has_our_work = bool(our_work) and any(bool(v) for v in our_work.values())
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if not refs and not has_our_work:
        res = _init_contract_skeleton(case_data)
        res["case_id"] = case_data.get("case_id", res.get("case_id", ""))
        res["status"] = "failed"
        res["sources"] = []
        res["uncertainty"] = [
            {
                "issue": "missing_inputs",
                "detail": "No reference list or our_work metadata supplied; refusing to fabricate literature.",
            }
        ]
        res["change_records"] = [
            {
                "step": "plan_intro_related",
                "timestamp_utc": now_utc,
                "summary": "Aborted without fabricating references due to empty inputs.",
            }
        ]
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Missing inputs; recorded honest failure -> {args.output_dir / 'result.json'}", file=sys.stderr)
        return 1

    matrix = build_matrix(refs, our_work)
    (args.work_dir / "synthesis_matrix.json").write_text(
        json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    intro, rw = _draft_sections(matrix, our_work)

    result = _init_contract_skeleton(case_data)
    unaligned_contribs = [
        c["contrib_id"]
        for c in matrix["contributions"]
        if str(c.get("evidence_anchor", "")).strip().lower() in UNALIGNED_ANCHORS
    ]

    uncertainty: list[dict[str, Any]] = []
    if not refs:
        uncertainty.append({"issue": "missing_references", "detail": "No literature references were supplied."})
    if not matrix["research_gaps"]:
        uncertainty.append({"issue": "missing_limitations", "detail": "Supplied references lacked explicit limitation notes."})
    if not matrix["contributions"]:
        uncertainty.append({"issue": "missing_contributions", "detail": "No contributions supplied in our_work."})
    if unaligned_contribs:
        uncertainty.append(
            {
                "issue": "unaligned_contributions",
                "detail": f"Contributions missing concrete evidence_anchor: {unaligned_contribs}",
            }
        )
    if matrix["duplicate_ref_ids"]:
        uncertainty.append(
            {
                "issue": "duplicate_ref_ids",
                "detail": f"Disambiguated duplicate reference IDs: {matrix['duplicate_ref_ids']}",
            }
        )

    is_partial = not refs or not matrix["research_gaps"] or not matrix["contributions"] or bool(unaligned_contribs)
    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if is_partial else "completed"
    result["sources"] = [{"path": s} for s in sources]
    result["introduction_text"] = intro
    result["related_work_text"] = rw
    result["synthesis_matrix"] = matrix["groups"]
    result["research_gaps"] = matrix["research_gaps"]
    result["contributions"] = matrix["contributions"]
    result["citation_map"] = matrix["citation_map"]
    result["uncertainty"] = uncertainty
    result["change_records"] = [
        {
            "step": "plan_intro_related",
            "timestamp_utc": now_utc,
            "summary": f"Grouped {len(refs)} references into {len(matrix['groups'])} families and drafted Intro & Related Work.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Drafted Intro & Related Work -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
