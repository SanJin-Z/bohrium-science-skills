#!/usr/bin/env python3
"""Audit Nanopublication atomicity, attribution separation, provenance grounding, and JSON-LD."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def _norm(s: str) -> str:
    s = re.sub(r"-\s*\n\s*", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _load_canonical_relations() -> set[str]:
    vp = Path(__file__).resolve().parent.parent / "references" / "relation_vocabulary.json"
    if vp.is_file():
        try:
            data = json.loads(vp.read_text(encoding="utf-8"))
            return set(data.get("verb_to_canonical", {}).values())
        except Exception:
            pass
    return set()


def verify_nanopub(case_path: Path, pages_path: Path, jsonld_path: Path | None, result_path: Path) -> dict[str, Any]:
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

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    if jsonld_path is not None:
        if not jsonld_path.is_file():
            errors.append(f"Missing JSON-LD file: {jsonld_path}")
        else:
            try:
                ld = json.loads(jsonld_path.read_text(encoding="utf-8"))
                if "@graph" not in ld or "@context" not in ld:
                    errors.append("nanopubs.jsonld missing @context or @graph.")
                elif not isinstance(ld["@graph"], list):
                    errors.append("nanopubs.jsonld @graph must be a list.")
                elif len(ld["@graph"]) != len(res.get("nanopubs", [])):
                    errors.append(
                        f"nanopubs.jsonld @graph count ({len(ld['@graph'])}) != result.json nanopubs count ({len(res.get('nanopubs', []))})."
                    )
            except Exception as exc:
                errors.append(f"Invalid JSON-LD: {exc}")

    pages_map: dict[int, str] = {}
    if pages_path.is_file():
        for p in json.loads(pages_path.read_text(encoding="utf-8")).get("pages", []):
            pages_map[int(p["page"])] = _norm(p.get("text", ""))

    canonical_relations = _load_canonical_relations()
    nanopubs = res.get("nanopubs", [])
    checked = 0
    matched = 0
    atomicity_flags: list[str] = []

    for np_item in nanopubs:
        nid = np_item.get("id", "?")
        assertion = np_item.get("assertion", {})
        prov = np_item.get("provenance", {})
        pub = np_item.get("pubinfo", {})
        if not assertion.get("subject") or not assertion.get("predicate") or not assertion.get("object"):
            errors.append(f"{nid}: assertion missing subject/predicate/object.")
        if len(str(assertion.get("object", ""))) > 220:
            atomicity_flags.append(f"{nid}: object overly long (>220 chars), consider splitting.")
        if canonical_relations:
            crel = assertion.get("canonical_relation", "")
            if not crel or crel not in canonical_relations:
                warnings.append(f"{nid}: canonical_relation {crel!r} not in controlled relation_vocabulary.json.")
        if not prov.get("owner") or not prov.get("reported_by"):
            errors.append(f"{nid}: provenance missing owner or reported_by.")
        if not pub.get("paper_title") or not pub.get("identifier"):
            errors.append(f"{nid}: pubinfo missing paper_title or identifier.")

        quote = prov.get("evidence_quote", "")
        pol = assertion.get("polarity", "")
        if (
            pol == "positive"
            and quote
            and re.search(
                r"\b(?:do\s+not|does\s+not|did\s+not|don't|doesn't|didn't|cannot|can't|never|no\s+(?:effect|inhibition|significant|improvement|increase|decrease|difference)|fail(?:s|ed)?\s+to)\b|并未|未能|不显著|没有显著|无明显|无法",
                quote,
                re.I,
            )
        ):
            if not re.search(r"\b(?:whereas|while|however)\b|但是|然而", quote, re.I):
                errors.append(f"{nid}: assertion polarity='positive' contradicts explicit negation in evidence_quote.")
        pno = prov.get("page")
        if pages_map and quote:
            if not isinstance(pno, int) or pno not in pages_map:
                errors.append(f"{nid}: invalid provenance page {pno!r}.")
            else:
                checked += 1
                if _norm(quote)[:45] in pages_map[pno]:
                    matched += 1

    hit_rate = round(matched / checked, 4) if checked else 1.0
    if checked > 0 and hit_rate < 0.85:
        errors.append(f"Provenance evidence quote match rate too low: {hit_rate} ({matched}/{checked}).")
    if atomicity_flags:
        warnings.extend(atomicity_flags[:10])

    return {
        "ok": len(errors) == 0,
        "nanopub_count": len(nanopubs),
        "anchors_checked": checked,
        "anchor_hit_rate": hit_rate,
        "canonical_vocab_checked": bool(canonical_relations),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Nanopublication quality and provenance.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/source_pages.json"))
    parser.add_argument("--jsonld", type=Path, default=Path("/app/output/nanopubs.jsonld"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    args = parser.parse_args()

    rep = verify_nanopub(args.case_json, args.pages_json, args.jsonld, args.result)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
