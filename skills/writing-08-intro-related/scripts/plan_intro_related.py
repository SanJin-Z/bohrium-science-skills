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


def _parse_bib_refs(bib_text: str) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", bib_text):
        etype, key = m.group(1).lower(), m.group(2).strip()
        if etype in ("string", "preamble", "comment"):
            continue
        snippet = bib_text[m.end() : m.end() + 1800]
        tm = re.search(r"title\s*=\s*\{([^{}]+(?:\{[^{}]*\}[^{}]*)*)\}", snippet, re.I)
        ym = re.search(r"year\s*=\s*[\{\"]?(\d{4})", snippet, re.I)
        title = re.sub(r"\s+", " ", tm.group(1).replace("{", "").replace("}", "")).strip() if tm else key
        refs.append(
            {
                "id": key,
                "citation_label": f"[{key}]",
                "title": title,
                "problem_setting": f"BibTeX entry ({ym.group(1) if ym else 'n.d.'})",
                "method_family": etype,
                "data_and_eval": "see_source_paper",
                "limitation": "limitation_not_reported",
            }
        )
    return refs


def _load_inputs(case_data: dict[str, Any], base_dir: Path, explicit: Path | None) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    refs: list[dict[str, Any]] = []
    our_work: dict[str, Any] = {}
    sources: list[str] = []

    if isinstance(case_data.get("references"), list):
        refs.extend(case_data["references"])
        sources.append("case.json:references")
    if isinstance(case_data.get("our_work"), dict):
        our_work = case_data["our_work"]
        sources.append("case.json:our_work")

    if explicit and explicit.is_file():
        if explicit.suffix.lower() == ".bib":
            refs.extend(_parse_bib_refs(explicit.read_text(encoding="utf-8", errors="replace")))
        else:
            data = json.loads(explicit.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                refs.extend(data.get("references", []))
                our_work = data.get("our_work", our_work)
        sources.append(str(explicit))

    if not refs and base_dir.is_dir():
        for p in sorted(base_dir.glob("*.json")):
            if p.name in ("case.json",):
                continue
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(obj, dict) and "references" in obj:
                    refs.extend(obj["references"])
                    our_work = obj.get("our_work", our_work)
                    sources.append(str(p))
            except Exception:
                pass
        if not refs:
            for p in sorted(base_dir.glob("*.bib")):
                refs.extend(_parse_bib_refs(p.read_text(encoding="utf-8", errors="replace")))
                sources.append(str(p))
        if not refs:
            for p in sorted(base_dir.glob("*.md")):
                if p.name == "task.md":
                    continue
                for idx, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
                    m = re.match(r"^[-*]\s*\[([^\]]+)\]\s*(.+)$", ln.strip())
                    if m:
                        cid, body = m.group(1).strip(), m.group(2).strip()
                        lim_m = re.search(r"limit(?:ation)?s?\s*[:：]\s*([^;|]+)", body, re.I)
                        grp_m = re.search(r"group\s*[:：]\s*([^;|]+)", body, re.I)
                        refs.append({
                            "id": cid,
                            "citation_label": f"[{cid}]",
                            "title": body.split("|")[0].strip()[:120],
                            "problem_setting": "from_markdown_notes",
                            "method_family": grp_m.group(1).strip() if grp_m else "general_approaches",
                            "data_and_eval": "see_notes",
                            "limitation": lim_m.group(1).strip() if lim_m else "limitation_not_reported",
                        })
                sources.append(str(p))
    return refs, our_work, sources


def build_matrix(refs: list[dict[str, Any]], our_work: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    gaps: list[dict[str, Any]] = []
    citation_map: dict[str, dict[str, Any]] = {}

    for idx, r in enumerate(refs, start=1):
        cid = str(r.get("id") or r.get("key") or f"REF_{idx:03d}")
        group = str(r.get("method_family") or r.get("group") or "general_approaches")
        lim = str(r.get("limitation") or r.get("limitations") or "limitation_not_reported")
        entry = {
            "ref_id": cid,
            "citation_label": r.get("citation_label") or f"[{cid}]",
            "title": r.get("title", ""),
            "problem_setting": r.get("problem_setting", "not_reported"),
            "method_family": group,
            "data_and_eval": r.get("data_and_eval", "not_reported"),
            "limitation": lim,
        }
        groups[group].append(entry)
        citation_map[cid] = entry
        if lim != "limitation_not_reported":
            gaps.append({"gap_id": f"GAP_{len(gaps) + 1:02d}", "derived_from_ref": cid, "description": lim})

    contributions = []
    for idx, c in enumerate(our_work.get("contributions", []), start=1):
        contributions.append(
            {
                "contrib_id": f"C{idx}",
                "claim": c if isinstance(c, str) else c.get("claim", ""),
                "evidence_anchor": "supplied_our_work" if isinstance(c, str) else c.get("evidence_anchor", "supplied_our_work"),
            }
        )

    return {
        "groups": dict(groups),
        "research_gaps": gaps,
        "contributions": contributions,
        "citation_map": citation_map,
    }


def _draft_sections(matrix: dict[str, Any], our_work: dict[str, Any]) -> tuple[str, str]:
    topic = our_work.get("topic") or "this research problem"
    gap_lines = [f"{g['description']} ({matrix['citation_map'][g['derived_from_ref']]['citation_label']})" for g in matrix["research_gaps"][:3]]
    contrib_lines = [f"- ({c['contrib_id']}) {c['claim']} [evidence: {c['evidence_anchor']}]" for c in matrix["contributions"]]

    intro = (
        f"## 1. Introduction\n\n"
        f"Background and Technical Constraints: Addressing {topic} requires balancing accuracy, data efficiency, and verifiable constraints.\n\n"
        f"Research Gap: Existing lines of work exhibit concrete limitations: {'; '.join(gap_lines) if gap_lines else 'limitations pending literature extraction'}.\n\n"
        f"Contributions:\n" + ("\n".join(contrib_lines) if contrib_lines else "- Pending verified method/experiment inputs.")
    )

    rw_parts = ["## 2. Related Work\n"]
    for grp, items in matrix["groups"].items():
        cites = ", ".join(it["citation_label"] for it in items)
        settings = "; ".join(f"{it['citation_label']} ({it['problem_setting']}; eval: {it['data_and_eval']}; limit: {it['limitation']})" for it in items)
        rw_parts.append(f"### {grp}\nWorks in this group ({cites}) share methodological assumptions while differing in evaluation scope: {settings}.\n")

    return intro, "\n".join(rw_parts)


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

    refs, our_work, sources = _load_inputs(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not refs and not our_work:
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "uncertainty": [{"issue": "missing_inputs", "detail": "No reference list or our_work metadata supplied."}],
            "change_records": [{"step": "plan_intro_related", "summary": "Missing input literature."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    matrix = build_matrix(refs, our_work)
    (args.work_dir / "synthesis_matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8")

    intro, rw = _draft_sections(matrix, our_work)

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if not matrix["contributions"] or not matrix["research_gaps"] else "completed"
    result["sources"] = [{"path": s} for s in sources]
    result["introduction_text"] = intro
    result["related_work_text"] = rw
    result["synthesis_matrix"] = matrix["groups"]
    result["research_gaps"] = matrix["research_gaps"]
    result["contributions"] = matrix["contributions"]
    result["citation_map"] = matrix["citation_map"]
    result["uncertainty"] = []
    if not matrix["research_gaps"]:
        result["uncertainty"].append({"issue": "missing_limitations", "detail": "Supplied references lacked explicit limitation notes."})
    result["change_records"] = [
        {
            "step": "plan_intro_related",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Grouped {len(refs)} references into {len(matrix['groups'])} families and drafted Intro & Related Work.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Drafted Intro & Related Work -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
