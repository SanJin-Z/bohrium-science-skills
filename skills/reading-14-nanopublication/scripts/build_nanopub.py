#!/usr/bin/env python3
"""Extract pubinfo, claim-bearing sentences, and scaffold Nanopublication JSON-LD + result.json."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.I)
YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
CITE_CUE_RE = re.compile(
    r"(\[\d+\]|\([A-Z][A-Za-z-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?(?:;\s*[^)]{3,80})?\)|[A-Z][A-Za-z-]+\s+et\s+al\.(?:\s*\(\d{4}[a-z]?\))?|et\s+al\.|argues?\s+that|showed\s+that)"
)
CLAIM_VERB_RE = re.compile(
    r"(\b(?:increases?|decreases?|reduces?|improves?|outperforms?|causes?|inhibits?|correlates?\s+with|demonstrates?|shows?|indicates?|achieves?|requires?)\b|增加|降低|提高|优于|表明|证明|导致)",
    re.I,
)
SPLIT_CLAUSE_RE = re.compile(r"\s+(?:whereas|while|however|and\s+(?=[A-Z][a-z]+\s+(?:increases|decreases|reduces|improves|outperforms|reported|showed)))")
COND_RE = re.compile(r"\b((?:[Uu]nder|[Aa]t|[Ww]hen|[Oo]n|[Ww]ith|[Dd]uring)\s+[^,;]{4,55})")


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


def _extract_pubinfo(pages: list[dict[str, Any]], src: Path) -> dict[str, Any]:
    head_text = pages[0]["text"] if pages else ""
    lines = [ln.strip() for ln in head_text.splitlines() if ln.strip()]
    title = next((ln for ln in lines if len(ln) >= 12 and not re.match(r"^(doi:|http|vol\.)", ln, re.I)), src.stem)[:200]
    doi_m = DOI_RE.search(head_text)
    arxiv_m = ARXIV_RE.search(head_text)
    year_m = YEAR_RE.search(head_text)
    if doi_m:
        identifier = f"doi:{doi_m.group(1)}"
    elif arxiv_m:
        identifier = f"arXiv:{arxiv_m.group(1)}"
    else:
        identifier = f"file:{src.name}"
    return {
        "paper_title": title,
        "authors": "unknown_verify_header",
        "year": year_m.group(1) if year_m else "unknown",
        "identifier": identifier,
    }


def _load_vocab() -> dict[str, str]:
    vp = Path(__file__).resolve().parent.parent / "references" / "relation_vocabulary.json"
    if vp.is_file():
        try:
            return json.loads(vp.read_text(encoding="utf-8")).get("verb_to_canonical", {})
        except Exception:
            pass
    return {}


def _extract_atomic_candidates(pages: list[dict[str, Any]], pubinfo: dict[str, Any], limit: int = 30) -> list[dict[str, Any]]:
    vocab = _load_vocab()
    units: list[dict[str, Any]] = []
    for p in pages:
        pno = p["page"]
        dehyphenated = re.sub(r"-\s*\n\s*", "", p["text"])
        flat = re.sub(r"\s+", " ", dehyphenated)
        sentences = re.split(r"(?<=[.!?。！？])\s+", flat)
        for sent in sentences:
            sent = sent.strip()
            if len(sent) < 35 or len(sent) > 380:
                continue
            m = CLAIM_VERB_RE.search(sent)
            if not m:
                continue
            # Split simple compound sentences heuristically
            clauses = SPLIT_CLAUSE_RE.split(sent)
            for clause in clauses[:2]:
                clause = clause.strip()
                vm = CLAIM_VERB_RE.search(clause)
                if not vm or len(clause) < 25:
                    continue
                subj = clause[: vm.start()].strip(" ,;:")[:120] or "subject_needs_refinement"
                pred = vm.group(1).strip().lower()
                obj = clause[vm.end() :].strip(" .,;:")[:160] or "object_needs_refinement"
                cite_m = CITE_CUE_RE.search(clause) or CITE_CUE_RE.search(sent if len(clauses) == 1 else "")
                is_secondary = bool(cite_m)
                owner_val = cite_m.group(1) if cite_m else ("cited_source_unspecified" if is_secondary else "paper_authors")
                cond_m = COND_RE.findall(clause)
                cond_val = "; ".join(c.strip() for c in cond_m[:2]) if cond_m else "none_detected_check_context"
                pred_base = pred.split()[0]
                canonical_rel = vocab.get(pred, vocab.get(pred_base, pred))
                conf_basis = (
                    "secondary_citation"
                    if is_secondary
                    else ("conditional_empirical_quote" if cond_m else "direct_empirical_quote")
                )
                np_id = f"NP_{len(units) + 1:03d}"
                units.append(
                    {
                        "@id": f"urn:nanopub:{np_id}",
                        "id": np_id,
                        "assertion": {
                            "subject": subj,
                            "predicate": pred,
                            "canonical_relation": canonical_rel,
                            "object": obj,
                            "conditions": cond_val,
                            "scope": "reported_in_source_sentence",
                            "polarity": "negative" if re.search(r"\b(not|no|never|without)\b|不|未|无", clause, re.I) else "positive",
                        },
                        "provenance": {
                            "evidence_quote": sent[:260],
                            "page": pno,
                            "section": "see_page_context",
                            "evidence_type": "reported_literature" if is_secondary else "direct_empirical_or_author_claim",
                            "confidence_basis": conf_basis,
                            "owner": owner_val,
                            "reported_by": "paper_authors",
                            "transmission": "secondary" if is_secondary else "direct",
                        },
                        "pubinfo": pubinfo,
                    }
                )
                if len(units) >= limit:
                    return units
    return units


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Nanopublication units and JSON-LD export.")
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

    sources = _find_sources(case_data, args.case_json.parent if args.case_json else Path("."), args.input)
    if not sources:
        res = {
            "case_id": case_data.get("case_id", ""),
            "status": "failed",
            "sources": [],
            "nanopubs": [],
            "uncertainty": [{"page": None, "issue": "missing_source", "detail": "No source file found."}],
            "change_records": [{"step": "build_nanopub", "summary": "No source found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    pages, backend, uncertainty = _load_pages(sources[0])
    (args.work_dir / "source_pages.json").write_text(json.dumps({"pages": pages}, ensure_ascii=False, indent=2), encoding="utf-8")

    pubinfo = _extract_pubinfo(pages, sources[0])
    nanopubs = _extract_atomic_candidates(pages, pubinfo)

    jsonld = {
        "@context": {
            "np": "http://www.nanopub.org/nschema#",
            "prov": "http://www.w3.org/ns/prov#",
            "dce": "http://purl.org/dc/elements/1.1/",
        },
        "@graph": nanopubs,
    }
    (args.output_dir / "nanopubs.jsonld").write_text(json.dumps(jsonld, ensure_ascii=False, indent=2), encoding="utf-8")

    # Also export 3-part Nanopublication TriG representation (_head, _assertion, _prov, _pubinfo)
    trig_lines = [
        "@prefix np: <http://www.nanopub.org/nschema#> .",
        "@prefix prov: <http://www.w3.org/ns/prov#> .",
        "@prefix dce: <http://purl.org/dc/elements/1.1/> .",
        "@prefix ex: <urn:nanopub:> .",
        "",
    ]
    for u in nanopubs:
        uid = u["id"]
        a = u["assertion"]
        p = u["provenance"]
        pub = u["pubinfo"]
        trig_lines.append(
            f"ex:{uid}_head {{ ex:{uid} a np:Nanopublication ; "
            f"np:hasAssertion ex:{uid}_assertion ; "
            f"np:hasProvenance ex:{uid}_prov ; "
            f"np:hasPublicationInfo ex:{uid}_pubinfo . }}"
        )
        trig_lines.append(
            f"ex:{uid}_assertion {{ ex:{uid} ex:subject {json.dumps(a['subject'], ensure_ascii=False)} ; "
            f"ex:predicate {json.dumps(a['predicate'], ensure_ascii=False)} ; "
            f"ex:canonical_relation {json.dumps(a['canonical_relation'], ensure_ascii=False)} ; "
            f"ex:object {json.dumps(a['object'], ensure_ascii=False)} ; "
            f"ex:conditions {json.dumps(a['conditions'], ensure_ascii=False)} ; "
            f"ex:polarity {json.dumps(a['polarity'], ensure_ascii=False)} . }}"
        )
        trig_lines.append(
            f"ex:{uid}_prov {{ ex:{uid} prov:value {json.dumps(p['evidence_quote'], ensure_ascii=False)} ; "
            f"ex:page {int(p['page'])} ; "
            f"ex:owner {json.dumps(p['owner'], ensure_ascii=False)} ; "
            f"ex:reported_by {json.dumps(p['reported_by'], ensure_ascii=False)} ; "
            f"ex:transmission {json.dumps(p['transmission'], ensure_ascii=False)} . }}"
        )
        trig_lines.append(
            f"ex:{uid}_pubinfo {{ ex:{uid} dce:title {json.dumps(pub['paper_title'], ensure_ascii=False)} ; "
            f"dce:identifier {json.dumps(pub['identifier'], ensure_ascii=False)} ; "
            f"dce:date {json.dumps(pub['year'], ensure_ascii=False)} . }}"
        )
    (args.output_dir / "nanopubs.trig").write_text("\n".join(trig_lines) + "\n", encoding="utf-8")

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")
    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if uncertainty or not nanopubs else "completed"
    result["sources"] = [{"path": str(s), "backend": backend, "pages": len(pages)} for s in sources]
    result["pubinfo"] = pubinfo
    result["nanopubs"] = nanopubs
    result["jsonld_path"] = "nanopubs.jsonld"
    result["trig_path"] = "nanopubs.trig"
    result["uncertainty"] = uncertainty
    result["change_records"] = [
        {
            "step": "build_nanopub",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": f"Generated {len(nanopubs)} atomic Nanopublication candidate(s) and nanopubs.jsonld.",
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(nanopubs)} nanopubs -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
