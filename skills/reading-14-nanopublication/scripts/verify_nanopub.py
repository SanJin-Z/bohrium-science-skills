#!/usr/bin/env python3
"""Audit Nanopublication atomicity, attribution separation, provenance grounding, JSON-LD, and TriG sync."""

from __future__ import annotations

import argparse
import json
import re
import sys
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
WEAK_SUBJECTS = {
    "we", "our", "it", "they", "this", "these", "that", "those",
    "here", "here we", "we also", "we further", "doing so", "to further",
    "subject_needs_refinement", "experimental_system_under_study",
    "我们", "本文", "本研究", "该研究", "其", "它",
}
BAD_SECONDARY_OWNERS = {
    "paper_authors", "authors", "unknown", "unknown_verify_header",
    "showed that", "reported that", "argued that", "argues that",
    "demonstrated that", "found that", "et al.", "et al",
}
POS_VS_NEG_QUOTE_RE = re.compile(
    r"(?:\b(?:do\s+not|does\s+not|did\s+not|don't|doesn't|didn't|cannot|can't|never|"
    r"no\s+(?:effect|inhibition|significant|improvement|increase|decrease|difference|gain|change|evidence)|"
    r"fail(?:s|ed)?\s+to)\b|并未|未能|并不|不显著|没有显著|无明显|无法|未发现|未观察到)",
    re.I,
)
ANY_NEG_CUE_RE = re.compile(
    r"(?:\b(?:not|no|never|neither|nor|without|cannot|can't|don't|doesn't|didn't|won't|wouldn't|"
    r"couldn't|shouldn't|fail(?:s|ed)?|lack(?:s|ed)?|absent|absence|unable|null|zero|none|"
    r"rarely|hardly|seldom|avoid(?:s|ed)?|prevent(?:s|ed)?|impossible|unlikely|insufficient|ineffective)\b|"
    r"不|未|无|非|否|没|零|缺|免)",
    re.I,
)
THIRD_PARTY_OWNER_RE = re.compile(
    r"(?:\bet\s+al\.|\([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?\))",
)


def _norm(s: str) -> str:
    for k, v in LIGATURES.items():
        if k in s:
            s = s.replace(k, v)
    return re.sub(r"\s+", " ", s).strip().lower()


def _norm_dehyphen(s: str) -> str:
    return _norm(re.sub(r"-\s*\n\s*", "", s))


def _safe_trig_id(raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", str(raw_id or "NP_000"))
    return cleaned if cleaned and cleaned[0].isalnum() else f"np_{cleaned}"


DOMAIN_REL_RE = re.compile(r"^domain:[a-z][a-z0-9_]{1,40}$")


def _load_relation_ontology() -> tuple[set[str], dict[str, str]]:
    vp = Path(__file__).resolve().parent.parent / "references" / "relation_vocabulary.json"
    if vp.is_file():
        try:
            data = json.loads(vp.read_text(encoding="utf-8"))
            onto = data.get("canonical_ontology", {})
            rels = set(onto.keys()) | set(data.get("verb_to_canonical", {}).values())
            opposites = {
                k: v["opposite"]
                for k, v in onto.items()
                if isinstance(v, dict) and v.get("opposite")
            }
            return rels, opposites
        except Exception:
            pass
    return set(), {}


def _check_trig(trig_path: Path, nanopubs: list[dict[str, Any]]) -> list[str]:
    errs: list[str] = []
    if not trig_path.is_file():
        return [f"Missing TriG file: {trig_path}"]
    txt = trig_path.read_text(encoding="utf-8", errors="replace")
    if len(txt.strip()) < 30:
        return [f"Empty or truncated TriG file: {trig_path}"]
    if "@prefix np:" not in txt:
        errs.append("nanopubs.trig missing @prefix np: declaration.")
    # Check balanced braces outside quoted strings
    stripped_quotes = re.sub(r'"(?:\\.|[^"\\])*"', '""', txt)
    if stripped_quotes.count("{") != stripped_quotes.count("}"):
        errs.append("nanopubs.trig has unbalanced graph braces '{' / '}'.")
    for u in nanopubs:
        uid = _safe_trig_id(u.get("id", ""))
        for suffix in ("_head", "_assertion", "_prov", "_pubinfo"):
            if f"ex:{uid}{suffix}" not in txt:
                errs.append(f"nanopubs.trig missing graph block ex:{uid}{suffix}.")
                break
    return errs


def verify_nanopub(
    case_path: Path,
    pages_path: Path,
    jsonld_path: Path | None,
    result_path: Path,
    trig_path: Path | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    res = json.loads(result_path.read_text(encoding="utf-8"))
    case_data: dict[str, Any] = {}
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8"))
        if case_data.get("case_id") and res.get("case_id") != case_data["case_id"]:
            errors.append("case_id mismatch.")
        if isinstance(case_data.get("output_contract"), dict):
            miss = [k for k in case_data["output_contract"] if k not in res]
            if miss:
                errors.append(f"Missing output_contract keys: {miss}")
            elif strict and res.get("status") == "completed":
                for k in case_data["output_contract"]:
                    if k in ("uncertainty", "change_records"):
                        continue
                    v = res.get(k)
                    if v == "" or v == {}:
                        errors.append(f"Strict mode: output_contract key {k!r} is empty.")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    nanopubs = res.get("nanopubs", [])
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
                elif len(ld["@graph"]) != len(nanopubs):
                    errors.append(
                        f"nanopubs.jsonld @graph count ({len(ld['@graph'])}) != result.json nanopubs count ({len(nanopubs)})."
                    )
            except Exception as exc:
                errors.append(f"Invalid JSON-LD: {exc}")

    # TriG verification when explicitly passed OR declared via trig_path
    resolved_trig: Path | None = trig_path
    if resolved_trig is None and isinstance(res.get("trig_path"), str) and res["trig_path"].strip():
        resolved_trig = result_path.parent / res["trig_path"].strip()
    if resolved_trig is not None:
        errors.extend(_check_trig(resolved_trig, nanopubs))

    pages_by_num: dict[int, str] = {}
    pages_by_src: dict[tuple[str, int], str] = {}
    pages_dehy_num: dict[int, str] = {}
    pages_dehy_src: dict[tuple[str, int], str] = {}
    if pages_path.is_file():
        for p in json.loads(pages_path.read_text(encoding="utf-8")).get("pages", []):
            pno = int(p["page"])
            raw_t = p.get("text", "")
            nt = _norm(raw_t)
            nd = _norm_dehyphen(raw_t)
            pages_by_num[pno] = (pages_by_num.get(pno, "") + " " + nt).strip()
            pages_dehy_num[pno] = (pages_dehy_num.get(pno, "") + " " + nd).strip()
            if p.get("source"):
                pages_by_src[(str(p["source"]), pno)] = nt
                pages_dehy_src[(str(p["source"]), pno)] = nd

    canonical_relations, opposite_map = _load_relation_ontology()
    checked = 0
    matched = 0
    atomicity_flags: list[str] = []
    seen_sigs: set[tuple[str, str, str, str]] = set()
    seen_pair_rels: dict[tuple[str, str, str, str], set[str]] = {}
    duplicate_count = 0

    for np_item in nanopubs:
        nid = np_item.get("id", "?")
        assertion = np_item.get("assertion", {})
        prov = np_item.get("provenance", {})
        pub = np_item.get("pubinfo", {})

        subj = str(assertion.get("subject", "")).strip()
        pred = str(assertion.get("predicate", "")).strip()
        obj = str(assertion.get("object", "")).strip()
        pol = str(assertion.get("polarity", "")).strip().lower()

        if not subj or not pred or not obj:
            errors.append(f"{nid}: assertion missing subject/predicate/object.")
        subj_clean = re.sub(r"^[•▪●\-–—\s]+", "", subj).strip().lower()
        if subj_clean in WEAK_SUBJECTS:
            errors.append(f"{nid}: generic or ungrounded pronoun subject {subj!r}.")
        if len(obj) > 220:
            atomicity_flags.append(f"{nid}: object overly long (>220 chars), consider splitting.")

        crel = str(assertion.get("canonical_relation", "")).strip()
        if canonical_relations:
            if not crel or (crel not in canonical_relations and not DOMAIN_REL_RE.match(crel)):
                warnings.append(
                    f"{nid}: canonical_relation {crel!r} not in relation_vocabulary.json core ontology and not formatted as 'domain:<snake_case>'."
                )

        # Attribution integrity
        owner = str(prov.get("owner", "")).strip()
        rep_by = str(prov.get("reported_by", "")).strip()
        trans = str(prov.get("transmission", "")).strip().lower()
        if not owner or not rep_by:
            errors.append(f"{nid}: provenance missing owner or reported_by.")
        if trans == "secondary" and owner.lower() in BAD_SECONDARY_OWNERS:
            errors.append(f"{nid}: transmission='secondary' requires specific cited owner, got {owner!r}.")
        if trans == "direct" and owner and owner != "paper_authors" and THIRD_PARTY_OWNER_RE.search(owner):
            errors.append(f"{nid}: transmission='direct' conflicts with third-party owner {owner!r}.")

        sec_val = str(prov.get("section", "")).strip()
        if not sec_val or sec_val == "see_page_context":
            msg = f"{nid}: provenance missing real section anchor ({sec_val!r})."
            if strict:
                errors.append(msg)
            else:
                warnings.append(msg)

        # Pubinfo checks
        ptitle = str(pub.get("paper_title", "")).strip()
        pauth = str(pub.get("authors", "")).strip()
        pid = str(pub.get("identifier", "")).strip()
        if not ptitle or not pid:
            errors.append(f"{nid}: pubinfo missing paper_title or identifier.")
        if pauth == "unknown_verify_header" or (len(pauth) >= 8 and ptitle and pauth.lower() in ptitle.lower()):
            msg = f"{nid}: pubinfo.authors looks invalid or overlaps paper_title ({pauth!r})."
            if strict:
                errors.append(msg)
            else:
                warnings.append(msg)

        # Deduplication & opposite-relation conflict check
        sig = (_norm(subj), crel, _norm(obj)[:60], pol)
        if sig in seen_sigs:
            duplicate_count += 1
            msg = f"{nid}: duplicate nanopublication assertion ({subj[:30]!r} / {sig[1]})."
            if strict:
                errors.append(msg)
            else:
                warnings.append(msg)
        else:
            seen_sigs.add(sig)

        cond_norm = _norm(str(assertion.get("conditions", "")))
        pair_key = (_norm(subj), _norm(obj)[:40], cond_norm, pol)
        opp_rel = opposite_map.get(crel)
        if opp_rel and opp_rel in seen_pair_rels.get(pair_key, set()):
            warnings.append(
                f"{nid}: potential_opposite_relation_conflict ({crel} vs {opp_rel}) on ({subj[:25]!r}, {obj[:25]!r})."
            )
        seen_pair_rels.setdefault(pair_key, set()).add(crel)

        # Bidirectional polarity check (clause-scoped for positive vs negated quote)
        quote = str(prov.get("evidence_quote", ""))
        if pol == "positive" and quote and POS_VS_NEG_QUOTE_RE.search(quote):
            subclauses = [sc.strip() for sc in re.split(r"[,;]|(?:\b(?:if|as|when|where|whereas|while|however|because|since|although|though|until|unless)\b|但是|然而|因为|由于)", quote, flags=re.I) if sc.strip()]
            pred_stem = pred[:5].lower() if len(pred) >= 4 else pred.lower()
            conflict_neg = any(
                POS_VS_NEG_QUOTE_RE.search(sc)
                and (len(subclauses) == 1 or (pred_stem and pred_stem in sc.lower()))
                for sc in subclauses
            )
            if conflict_neg and not re.search(r"\b(?:whereas|while|however)\b|但是|然而", quote, re.I):
                errors.append(f"{nid}: assertion polarity='positive' contradicts explicit negation in evidence_quote.")
        elif pol == "negative" and quote:
            q_clean = re.sub(r"(?:不断|不同|不仅|不可避免|无线|无损|未来|未知|无比|无数)", "", quote)
            if not ANY_NEG_CUE_RE.search(q_clean):
                errors.append(f"{nid}: assertion polarity='negative' lacks negation evidence in evidence_quote.")

        # Dual-end verbatim provenance grounding
        pno = prov.get("page")
        if pages_by_num and quote:
            if not isinstance(pno, int) or pno not in pages_by_num:
                errors.append(f"{nid}: invalid provenance page {pno!r}.")
            else:
                checked += 1
                src_file = str(pub.get("source_file", ""))
                pt = pages_by_src.get((src_file, pno), pages_by_num[pno])
                pt_dehy = pages_dehy_src.get((src_file, pno), pages_dehy_num[pno])
                nq = _norm(quote)
                full_hit = (nq in pt) or (nq in pt_dehy)
                if full_hit:
                    matched += 1
                elif len(nq) >= 60:
                    head_hit = (nq[:45] in pt) or (nq[:45] in pt_dehy)
                    tail_hit = (nq[-45:] in pt) or (nq[-45:] in pt_dehy)
                    mid_chunk = nq[len(nq) // 2 - 20 : len(nq) // 2 + 20]
                    mid_hit = len(nq) < 120 or (mid_chunk in pt) or (mid_chunk in pt_dehy)
                    if head_hit and tail_hit and mid_hit:
                        matched += 1
                    elif head_hit:
                        errors.append(
                            f"{nid}: evidence_quote prefix matches page {pno} but tail/body does not (possible hallucinated or truncated quote)."
                        )
                    elif len(nanopubs) <= 3 or strict:
                        errors.append(f"{nid}: evidence_quote not grounded verbatim on page {pno}.")
                elif len(nanopubs) <= 3 or strict:
                    errors.append(f"{nid}: short evidence_quote not grounded verbatim on page {pno}.")

    hit_rate = round(matched / checked, 4) if checked else 1.0
    if checked > 0 and hit_rate < 0.85:
        errors.append(f"Provenance evidence quote match rate too low: {hit_rate} ({matched}/{checked}).")
    if atomicity_flags:
        warnings.extend(atomicity_flags[:10])

    return {
        "ok": len(errors) == 0,
        "nanopub_count": len(nanopubs),
        "anchors_checked": checked,
        "anchors_matched": matched,
        "anchor_hit_rate": hit_rate,
        "duplicate_count": duplicate_count,
        "trig_checked": resolved_trig is not None,
        "canonical_vocab_checked": bool(canonical_relations),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Nanopublication quality, attribution, and provenance.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--pages-json", type=Path, default=Path("/app/work/source_pages.json"))
    parser.add_argument("--jsonld", type=Path, default=Path("/app/output/nanopubs.jsonld"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--trig", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Enforce strict section, pubinfo, dedup, and output_contract completion checks.")
    args = parser.parse_args()

    rep = verify_nanopub(args.case_json, args.pages_json, args.jsonld, args.result, trig_path=args.trig, strict=args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
