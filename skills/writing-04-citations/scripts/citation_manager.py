#!/usr/bin/env python3
"""Parse citations & bibliography (.bib/.ris/numbered), deduplicate safely, renumber, and format."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BIB_HEADER_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")
BIB_FIELD_RE = re.compile(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", re.S)
NUM_CITE_BRACKET_RE = re.compile(r"\[(\d+(?:\s*[-,]\s*\d+)*)\]")
LATEX_CITE_RE = re.compile(r"\\cite[pt]?\*?(?:\[[^\]]*\])*\{([^}]+)\}")
AUTHOR_YEAR_RE = re.compile(r"\(([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?)*)\)")
REF_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s+(.+)$", re.M)


def _norm_title(title: str) -> str:
    cleaned = title.replace("{", "").replace("}", "")
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", cleaned.lower())


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    """Brace-balanced BibTeX parser handling nested braces and single-line closures."""
    entries: list[dict[str, Any]] = []
    pos = 0
    n = len(text)
    while pos < n:
        m = BIB_HEADER_RE.search(text, pos)
        if not m:
            break
        etype = m.group(1).lower()
        key = m.group(2).strip()
        if etype in ("string", "preamble", "comment"):
            pos = m.end()
            continue
        # Walk from opening '{' of entry
        brace_open = text.find("{", m.start())
        depth = 0
        i = brace_open
        while i < n:
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        body = text[m.end() : i]
        pos = i + 1

        fields: dict[str, str] = {}
        # Parse field = value with brace/quote awareness
        f_idx = 0
        blen = len(body)
        while f_idx < blen:
            fm = re.search(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*", body[f_idx:])
            if not fm:
                break
            fname = fm.group(1).lower()
            v_start = f_idx + fm.end()
            if v_start >= blen:
                break
            ch = body[v_start]
            if ch == "{":
                d = 0
                j = v_start
                while j < blen:
                    if body[j] == "{":
                        d += 1
                    elif body[j] == "}":
                        d -= 1
                        if d == 0:
                            break
                    j += 1
                val = body[v_start + 1 : j]
                f_idx = j + 1
            elif ch == '"':
                j = v_start + 1
                while j < blen and not (body[j] == '"' and body[j - 1] != "\\"):
                    j += 1
                val = body[v_start + 1 : j]
                f_idx = j + 1
            else:
                jm = re.match(r"([^,\n}]+)", body[v_start:])
                val = jm.group(1) if jm else ""
                f_idx = v_start + len(val)
            fields[fname] = re.sub(r"\s+", " ", val.replace("{", "").replace("}", "")).strip()

        entries.append(
            {
                "key": key,
                "entry_type": etype,
                "author": fields.get("author", ""),
                "title": fields.get("title", ""),
                "year": fields.get("year", ""),
                "venue": fields.get("journal") or fields.get("booktitle") or "",
                "doi": fields.get("doi", ""),
                "raw_fields": fields,
            }
        )
    return entries


def parse_ris(text: str) -> list[dict[str, Any]]:
    """Minimal RIS parser (TY / AU / TI / T1 / PY / JO / DO / ER)."""
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] = {"authors": []}
    for ln in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", ln)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"authors": [], "entry_type": val.lower()}
        elif tag in ("AU", "A1"):
            cur["authors"].append(val)
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag in ("PY", "Y1"):
            ym = re.search(r"\d{4}", val)
            cur["year"] = ym.group(0) if ym else val
        elif tag in ("JO", "JF", "T2"):
            cur["venue"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "ID":
            cur["key"] = val
        elif tag == "ER":
            idx = len(entries) + 1
            entries.append(
                {
                    "key": cur.get("key") or f"ris_{idx}",
                    "entry_type": cur.get("entry_type", "misc"),
                    "author": "; ".join(cur["authors"]),
                    "title": cur.get("title", ""),
                    "year": cur.get("year", ""),
                    "venue": cur.get("venue", ""),
                    "doi": cur.get("doi", ""),
                }
            )
            cur = {"authors": []}
    return entries


def parse_numbered_refs(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for num, body in REF_LINE_RE.findall(text):
        year_m = re.search(r"\b(19\d{2}|20[0-3]\d)\b", body)
        doi_m = re.search(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b", body)
        entries.append(
            {
                "key": num,
                "entry_type": "misc",
                "author": body.split(".", 1)[0].strip() if "." in body else "",
                "title": body.strip(),
                "year": year_m.group(1) if year_m else "",
                "venue": "",
                "doi": doi_m.group(1) if doi_m else "",
                "raw": body.strip(),
            }
        )
    return entries


def _is_preprint(ent: dict[str, Any]) -> bool:
    doi = ent.get("doi", "").lower()
    venue = ent.get("venue", "").lower()
    return ("arxiv" in venue) or ("biorxiv" in venue) or ("10.48550/arxiv" in doi)


def deduplicate_entries(entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """Merge exact DOI or normalized title (+ preprint/published), preferring published over preprints."""
    ordered_entries = sorted(entries, key=lambda e: 1 if _is_preprint(e) else 0)
    kept: list[dict[str, Any]] = []
    merges: list[dict[str, Any]] = []
    key_remap: dict[str, str] = {}
    by_doi: dict[str, dict[str, Any]] = {}
    by_ty: dict[tuple[str, str], dict[str, Any]] = {}
    by_title_preprint: dict[str, dict[str, Any]] = {}

    for ent in ordered_entries:
        doi = ent.get("doi", "").lower().strip()
        nt = _norm_title(ent.get("title", ""))
        yr = ent.get("year", "").strip()
        is_preprint = _is_preprint(ent)
        target = None
        basis = ""
        if doi and doi in by_doi:
            target = by_doi[doi]
            basis = f"exact_doi:{doi}"
        elif nt and yr and (nt, yr) in by_ty:
            target = by_ty[(nt, yr)]
            basis = f"normalized_title_and_year:{yr}"
        elif nt and nt in by_title_preprint:
            cand = by_title_preprint[nt]
            cand_is_preprint = ("arxiv" in cand.get("venue", "").lower()) or ("10.48550/arxiv" in cand.get("doi", "").lower())
            try:
                yr_diff = abs(int(yr) - int(cand.get("year", ""))) if (yr.isdigit() and cand.get("year", "").isdigit()) else 99
            except ValueError:
                yr_diff = 99
            if (is_preprint or cand_is_preprint) and yr_diff <= 1:
                target = cand
                basis = "normalized_title_preprint_vs_published"

        if target is not None:
            key_remap[ent["key"]] = target["key"]
            merges.append({"dropped_key": ent["key"], "kept_key": target["key"], "basis": basis})
            for fk in ("doi", "venue", "year", "author"):
                if not target.get(fk) and ent.get(fk):
                    target[fk] = ent[fk]
        else:
            key_remap[ent["key"]] = ent["key"]
            kept.append(ent)
            if doi:
                by_doi[doi] = ent
            if nt and yr:
                by_ty[(nt, yr)] = ent
            if nt:
                by_title_preprint[nt] = ent
    return kept, merges, key_remap


def expand_num_spec(spec: str) -> list[str]:
    out: list[str] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            if a.strip().isdigit() and b.strip().isdigit():
                for n in range(int(a), int(b) + 1):
                    out.append(str(n))
        elif part.isdigit():
            out.append(part)
    return out


def format_gbt7714(ent: dict[str, Any], idx: int | None = None) -> str:
    prefix = f"[{idx}] " if idx is not None else ""
    author = ent.get("author") or "[Author Unknown]"
    title = ent.get("title") or "[Title Unknown]"
    venue = ent.get("venue") or ""
    year = ent.get("year") or "n.d."
    doi = f". DOI:{ent['doi']}" if ent.get("doi") else ""
    type_tag = "[J]" if venue else "[Z]"
    return f"{prefix}{author}. {title}{type_tag}. {venue + ', ' if venue else ''}{year}{doi}."


def format_apa(ent: dict[str, Any]) -> str:
    author = ent.get("author") or "Author Unknown"
    year = ent.get("year") or "n.d."
    title = ent.get("title") or "Untitled"
    venue = ent.get("venue") or ""
    doi = f" https://doi.org/{ent['doi']}" if ent.get("doi") else ""
    return f"{author} ({year}). {title}." + (f" {venue}." if venue else "") + doi


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage citations, deduplication, renumbering, and verification.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--manuscript", type=Path, default=None)
    parser.add_argument("--bib", type=Path, default=None)
    parser.add_argument("--renumber", action="store_true")
    parser.add_argument("--style", choices=("preserve", "gbt7714", "apa", "bibtex"), default="gbt7714")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    base_dir = args.case_json.parent if args.case_json else Path(".")
    ms_text = case_data.get("manuscript", "")
    bib_text = case_data.get("bibliography", "")
    sources: list[str] = []

    if args.manuscript and args.manuscript.is_file():
        ms_text = args.manuscript.read_text(encoding="utf-8", errors="replace")
        sources.append(str(args.manuscript))
    elif not ms_text and base_dir.is_dir():
        for ext in ("*.md", "*.txt", "*.tex"):
            for p in sorted(base_dir.glob(ext)):
                if p.name != "task.md":
                    ms_text = p.read_text(encoding="utf-8", errors="replace")
                    sources.append(str(p))
                    break
            if ms_text:
                break

    if args.bib and args.bib.is_file():
        bib_text = args.bib.read_text(encoding="utf-8", errors="replace")
        sources.append(str(args.bib))
    elif not bib_text and base_dir.is_dir():
        chunks = []
        for ext in ("*.bib", "*.ris"):
            for p in sorted(base_dir.glob(ext)):
                chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                sources.append(str(p))
        bib_text = "\n".join(chunks)

    if not ms_text and not bib_text:
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "uncertainty": [{"issue": "missing_inputs", "detail": "Neither manuscript nor bibliography found."}],
            "change_records": [{"step": "citation_manager", "summary": "No input files found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    entries: list[dict[str, Any]] = []
    if "@" in bib_text:
        entries.extend(parse_bibtex(bib_text))
    if "TY  -" in bib_text:
        entries.extend(parse_ris(bib_text))
    if not entries:
        entries = parse_numbered_refs(bib_text or ms_text)

    deduped, merges, remap = deduplicate_entries(entries)

    in_text_keys: list[str] = []
    for spec in NUM_CITE_BRACKET_RE.findall(ms_text):
        for k in expand_num_spec(spec):
            in_text_keys.append(remap.get(k, k))
    for grp in LATEX_CITE_RE.findall(ms_text):
        for k in grp.split(","):
            kk = k.strip()
            in_text_keys.append(remap.get(kk, kk))

    appearance_order: list[str] = []
    for k in in_text_keys:
        if k not in appearance_order:
            appearance_order.append(k)

    entry_map = {e["key"]: e for e in deduped}
    orphan_citations = [k for k in appearance_order if k not in entry_map]
    uncited_refs = [e["key"] for e in deduped if e["key"] not in appearance_order]

    synced_ms = ms_text
    if any(k != v for k, v in remap.items()):
        def _repl_latex(m: re.Match[str]) -> str:
            full = m.group(0)
            inner = m.group(1)
            mapped = ",".join(remap.get(k.strip(), k.strip()) for k in inner.split(","))
            return full[:-len(inner) - 1] + mapped + "}"
        synced_ms = LATEX_CITE_RE.sub(_repl_latex, synced_ms)
    num_remap: dict[str, str] = {}
    if args.renumber and appearance_order and all(k.isdigit() for k in appearance_order if k in entry_map):
        valid_order = [k for k in appearance_order if k in entry_map]
        for new_i, old_k in enumerate(valid_order, start=1):
            num_remap[old_k] = str(new_i)

        def _repl_bracket(m: re.Match[str]) -> str:
            ks = expand_num_spec(m.group(1))
            mapped = [num_remap.get(remap.get(k, k), remap.get(k, k)) for k in ks]
            return "[" + ",".join(mapped) + "]"

        synced_ms = NUM_CITE_BRACKET_RE.sub(_repl_bracket, ms_text)
        deduped = [entry_map[k] for k in valid_order] + [e for e in deduped if e["key"] not in valid_order]
        for idx, e in enumerate(deduped, start=1):
            e["key"] = str(idx)

    if args.style == "apa":
        formatted_bib = [format_apa(e) for e in deduped]
    else:
        formatted_bib = [format_gbt7714(e, i) for i, e in enumerate(deduped, start=1)]

    # Detect empirical/prior-work sentences lacking citations & suggest candidate keys
    bib_snapshot_sha256 = hashlib.sha256(bib_text.encode("utf-8", errors="replace")).hexdigest()
    suggested_insertions: list[dict[str, Any]] = []
    CLAIM_NEED_CITE_RE = re.compile(r"\b(?:prior\s+work|previous\s+stud(?:y|ies)|has\s+been\s+shown|et\s+al\.|outperforms?|achieves?)\b|\d+(?:\.\d+)?%", re.I)
    for sent in re.split(r"(?<=[.!?。！？])\s+", re.sub(r"\s+", " ", synced_ms)):
        s_clean = sent.strip()
        if len(s_clean) < 25:
            continue
        if CLAIM_NEED_CITE_RE.search(s_clean) and not (NUM_CITE_BRACKET_RE.search(s_clean) or LATEX_CITE_RE.search(s_clean) or AUTHOR_YEAR_RE.search(s_clean)):
            words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", s_clean)}
            scored: list[tuple[int, str]] = []
            for e in deduped:
                ew = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", f"{e.get('title','')} {e.get('author','')}")}
                overlap = len(words & ew)
                if overlap > 0:
                    scored.append((overlap, e["key"]))
            scored.sort(reverse=True)
            suggested_insertions.append({
                "sentence": s_clean[:200],
                "reason": "empirical_or_prior_work_claim_without_citation",
                "candidate_keys": [k for _, k in scored[:3]],
            })

    uncertainty: list[dict[str, Any]] = []
    for k in orphan_citations:
        uncertainty.append({"issue": "orphan_in_text_citation", "key": k, "detail": f"Citation {k} missing from bibliography."})
    for e in deduped:
        missing_meta = [f for f in ("author", "title", "year", "doi") if not e.get(f)]
        if missing_meta:
            uncertainty.append({"issue": "incomplete_bib_metadata", "key": e["key"], "missing": missing_meta})

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if orphan_citations else "completed"
    result["sources"] = [{"path": s} for s in sources] if sources else [{"path": "case.json"}]
    result["synced_manuscript"] = synced_ms
    result["synced_bibliography"] = deduped
    result["formatted_bibliography"] = formatted_bib
    result["bib_snapshot_sha256"] = bib_snapshot_sha256
    result["suggested_insertions"] = suggested_insertions[:15]
    result["deduplication_merges"] = merges
    result["orphan_citations"] = orphan_citations
    result["uncited_references"] = uncited_refs
    result["edit_log"] = {"renumbered": num_remap, "merges": merges}
    result["uncertainty"] = uncertainty
    result["change_records"] = [
        {
            "step": "citation_manager",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Processed {len(deduped)} refs, {len(merges)} merges, {len(orphan_citations)} orphans.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Processed {len(deduped)} refs -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
