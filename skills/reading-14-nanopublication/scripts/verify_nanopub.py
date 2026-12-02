#!/usr/bin/env python3
"""Zero-tolerance verifier for Nanopublication structure, verbatim/numeric grounding, attribution, and TriG sync."""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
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
WEAK_ENTITIES = {
    "we", "our", "it", "they", "this", "these", "that", "those",
    "this paper", "this study", "this work", "the authors",
    "here", "here we", "we also", "we further", "doing so", "to further",
    "subject_needs_refinement", "experimental_system_under_study",
    "我们", "本文", "本研究", "该研究", "其", "它",
}
PLACEHOLDER_STRINGS = {"todo", "tbd", "placeholder", "in_progress", "n/a_todo"}
VALID_EVIDENCE_LEVELS = {
    "E1_direct_explicit",
    "E2_table_or_derived",
    "E3_secondary_reported",
    "E4_speculative",
}
BAD_SECONDARY_OWNERS = {
    "", "paper_authors", "authors", "unknown", "unknown_verify_header",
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
    r"rarely|hardly|seldom|avoid(?:s|ed)?|prevent(?:s|ed)?|impossible|unlikely|insufficient|ineffective|negligible|inert|independent|abolished)\b|"
    r"不|未|无|非|否|没|零|缺|免)",
    re.I,
)
THIRD_PARTY_OWNER_RE = re.compile(
    r"(?:\bet\s+al\.|\([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?\))",
)
DOMAIN_REL_RE = re.compile(r"^domain:[a-z][a-z0-9_]{1,48}$")
SALIENT_NUM_RE = re.compile(
    r"(?:\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|fold|x|×|K|mK|eV|meV|THz|GHz|MHz|kHz|Hz|nm|um|μm|mm|cm|mg|kg|mM|μM|nM|ms|hrs|dB|°C)\b|"
    r"\bp\s*[<>=≤≥]\s*0?\.\d+(?:e[+-]?\d+)?|"
    r"(?<![A-Za-z0-9_.])\d+\.\d+(?![A-Za-z0-9_.]))",
    re.I,
)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    for k, v in LIGATURES.items():
        if k in s:
            s = s.replace(k, v)
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\^_]\{([^}]*)\}", r"\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _norm_dehyphen(s: str) -> str:
    return _norm(re.sub(r"-\s*\n\s*", "", s))


def _norm_num_token(tok: str) -> str:
    t = unicodedata.normalize("NFKC", tok).replace("\u2212", "-").replace(",", "").strip().lower()
    return re.sub(r"\s+", "", t)


def _extract_salient_numbers(text: str) -> list[str]:
    found: list[str] = []
    for m in SALIENT_NUM_RE.finditer(text):
        raw = m.group(0).strip()
        # Extract the numeric core as well as unit-attached form
        core_m = re.search(r"\d+(?:,\d{3})*(?:\.\d+)?(?:e[+-]?\d+)?", raw, re.I)
        if core_m:
            found.append(core_m.group(0))
    return list(dict.fromkeys(found))


def _number_in_source(num_tok: str, source_text: str) -> bool:
    nn = _norm_num_token(num_tok)
    ns = _norm_num_token(source_text)
    if nn in ns:
        return True
    # Strip trailing zeros after decimal if needed (e.g. 94.20 -> 94.2)
    if "." in nn:
        trimmed = nn.rstrip("0").rstrip(".")
        if trimmed and trimmed in ns:
            return True
    return False


def _safe_trig_id(raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", str(raw_id or "NP_000"))
    return cleaned if cleaned and cleaned[0].isalnum() else f"np_{cleaned}"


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


def _match_quote_in_targets(quote: str, targets: list[tuple[str, str]]) -> tuple[bool, str]:
    """Match quote against candidate (norm, dehy) texts, supporting '...' ellipsis segments and dual-end grounding."""
    nq = _norm(quote)
    if not nq:
        return False, "empty_quote"
    for nt, nd in targets:
        if (nq in nt) or (nq in nd):
            return True, "exact"

    # Ordered segment match when quote uses '...' / '…' ellipsis
    if "..." in quote or "…" in quote:
        segs = [s for s in (_norm(part) for part in re.split(r"\.\.\.|…", quote)) if len(s) >= 12]
        if segs:
            for nt, nd in targets:
                pos = 0
                ok_all = True
                for seg in segs:
                    idx = nt.find(seg, pos)
                    if idx < 0:
                        idx = nd.find(seg, pos)
                        if idx < 0:
                            ok_all = False
                            break
                    pos = idx + len(seg)
                if ok_all:
                    return True, "ellipsis_segments"

    if len(nq) >= 60:
        head = nq[:45]
        tail = nq[-45:]
        mid = nq[len(nq) // 2 - 20 : len(nq) // 2 + 20]
        for nt, nd in targets:
            head_hit = (head in nt) or (head in nd)
            tail_hit = (tail in nt) or (tail in nd)
            mid_hit = len(nq) < 120 or (mid in nt) or (mid in nd)
            if head_hit and tail_hit and mid_hit:
                return True, "dual_end"
            if head_hit:
                return False, "tail_mismatch"
    return False, "not_found"


def verify_nanopub(
    case_path: Path,
    index_path: Path,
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
    status = str(res.get("status", "")).strip().lower()
    if status == "in_progress":
        errors.append("Result status is still 'in_progress'; run extraction and nanopub_tool.py export before verification.")

    case_data: dict[str, Any] = {}
    contract_keys: dict[str, Any] = {}
    if case_path.is_file():
        case_data = json.loads(case_path.read_text(encoding="utf-8"))
        if case_data.get("case_id") and res.get("case_id") != case_data["case_id"]:
            errors.append("case_id mismatch.")
        if isinstance(case_data.get("output_contract"), dict):
            contract_keys = case_data["output_contract"]
            miss = [k for k in contract_keys if k not in res]
            if miss:
                errors.append(f"Missing output_contract keys: {miss}")
            elif strict and status == "completed":
                skip_empty = {"uncertainty", "change_records", "candidate_conflicts"}
                for k in contract_keys:
                    if k in skip_empty:
                        continue
                    v = res.get(k)
                    if v is None or v == {} or (isinstance(v, str) and (not v.strip() or v.strip().lower() in PLACEHOLDER_STRINGS)):
                        errors.append(f"Strict mode: output_contract key {k!r} is missing/placeholder ({v!r}).")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    # Load corpus index (supports both new corpus_index.json and legacy pages.json shape)
    pages_by_num: dict[int, list[tuple[str, str]]] = {}
    pages_by_src: dict[tuple[str, int], tuple[str, str]] = {}
    paras_by_src: dict[tuple[str, str], tuple[str, str]] = {}
    units_by_id: dict[str, dict[str, Any]] = {}
    paper_meta: dict[str, dict[str, Any]] = {}
    non_ref_sections: set[str] = set()
    active_unit_count = 0

    if index_path.is_file():
        idx_data = json.loads(index_path.read_text(encoding="utf-8"))
        if isinstance(idx_data.get("paper_meta"), dict):
            paper_meta = idx_data["paper_meta"]
        for u in idx_data.get("units", []):
            uid = str(u.get("unit_id", ""))
            if not uid:
                continue
            units_by_id[uid] = u
            if not u.get("is_reference"):
                active_unit_count += 1
                if u.get("section"):
                    non_ref_sections.add(str(u["section"]))
            sid = str(u.get("source_id") or "")
            raw_u = str(u.get("text", ""))
            bridge = str(u.get("cross_page_bridge", ""))
            comb = f"{raw_u} {bridge}".strip()
            nt, nd = _norm(comb), _norm_dehyphen(comb)
            if sid and u.get("paragraph_id"):
                paras_by_src[(sid, str(u["paragraph_id"]))] = (nt, nd)
        for p in idx_data.get("pages", []):
            raw_t = str(p.get("text", ""))
            nt, nd = _norm(raw_t), _norm_dehyphen(raw_t)
            sid = str(p.get("source_id") or p.get("source") or "")
            pno = p.get("page")
            if isinstance(pno, int):
                pages_by_num.setdefault(pno, []).append((nt, nd))
                if sid:
                    pages_by_src[(sid, pno)] = (nt, nd)
                if p.get("source"):
                    pages_by_src[(str(p["source"]), pno)] = (nt, nd)
            if p.get("paragraph_id") and sid and (sid, str(p["paragraph_id"])) not in paras_by_src:
                paras_by_src[(sid, str(p["paragraph_id"]))] = (nt, nd)

    # Cross-page adjacent pairs in pages_by_num / pages_by_src
    nanopubs = res.get("nanopubs", [])
    expects_nanopubs = (not contract_keys) or ("nanopubs" in contract_keys)
    if status == "completed" and active_unit_count > 0 and expects_nanopubs and not nanopubs:
        errors.append("Completed status with readable corpus requires non-empty 'nanopubs'.")

    if jsonld_path is not None and (nanopubs or jsonld_path.is_file()):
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
                    errors.append(f"nanopubs.jsonld @graph count ({len(ld['@graph'])}) != result.json nanopubs count ({len(nanopubs)}).")
            except Exception as exc:
                errors.append(f"Invalid JSON-LD: {exc}")

    resolved_trig: Path | None = trig_path
    if resolved_trig is None and isinstance(res.get("trig_path"), str) and res["trig_path"].strip():
        resolved_trig = result_path.parent / res["trig_path"].strip()
    if resolved_trig is not None and (nanopubs or resolved_trig.is_file()):
        errors.extend(_check_trig(resolved_trig, nanopubs))

    canonical_relations, opposite_map = _load_relation_ontology()
    checked = 0
    matched = 0
    duplicate_count = 0
    seen_sigs: set[tuple[str, str, str, str]] = set()
    seen_pair_rels: dict[tuple[str, str, str, str], set[str]] = {}
    covered_sections: set[str] = set()
    covered_pages: set[int] = set()

    for np_item in nanopubs:
        nid = str(np_item.get("id", "?"))
        assertion = np_item.get("assertion", {})
        prov = np_item.get("provenance", {})
        pub = np_item.get("pubinfo", {})

        subj = str(assertion.get("subject", "")).strip()
        pred = str(assertion.get("predicate", "")).strip()
        obj = str(assertion.get("object", "")).strip()
        cond = str(assertion.get("conditions", "")).strip()
        scope = str(assertion.get("scope", "")).strip()
        pol = str(assertion.get("polarity", "")).strip().lower()
        crel = str(assertion.get("canonical_relation", "")).strip()

        if not subj or not pred or not obj:
            errors.append(f"{nid}: assertion missing subject/predicate/object.")
        subj_clean = re.sub(r"^[•▪●\-–—\s]+", "", subj).strip().lower()
        obj_clean = re.sub(r"^[•▪●\-–—\s]+", "", obj).strip().lower()
        if subj_clean in WEAK_ENTITIES:
            errors.append(f"{nid}: generic or ungrounded pronoun subject {subj!r}.")
        if obj_clean in WEAK_ENTITIES:
            errors.append(f"{nid}: generic pronoun object {obj!r}.")

        if canonical_relations:
            if not crel or (crel not in canonical_relations and not DOMAIN_REL_RE.match(crel)):
                errors.append(
                    f"{nid}: invalid canonical_relation {crel!r}; must be in core ontology or 'domain:<snake_case>'."
                )

        # Two orthogonal axes: attribution (owner/reported_by/transmission) + evidence_level (E1-E4)
        owner = str(prov.get("owner", "")).strip()
        rep_by = str(prov.get("reported_by", "")).strip()
        trans = str(prov.get("transmission", "")).strip().lower()
        if not owner or not rep_by:
            errors.append(f"{nid}: provenance missing owner or reported_by.")
        if trans == "secondary" and owner.lower() in BAD_SECONDARY_OWNERS:
            errors.append(f"{nid}: transmission='secondary' requires specific cited owner, got {owner!r}.")
        if trans == "direct" and owner and owner != "paper_authors" and THIRD_PARTY_OWNER_RE.search(owner):
            errors.append(f"{nid}: transmission='direct' conflicts with third-party owner {owner!r}.")

        ev_level = str(prov.get("evidence_level", "")).strip()
        conf = prov.get("confidence")
        conf_basis = str(prov.get("confidence_basis", "")).strip()
        if ev_level:
            if ev_level not in VALID_EVIDENCE_LEVELS:
                errors.append(f"{nid}: invalid evidence_level {ev_level!r}; expected one of {sorted(VALID_EVIDENCE_LEVELS)}.")
            if ev_level == "E4_speculative" and isinstance(conf, (int, float)) and conf >= 0.8:
                errors.append(f"{nid}: E4_speculative claim cannot carry high confidence ({conf}).")
        elif strict:
            errors.append(f"{nid}: missing evidence_level (E1_direct_explicit | E2_table_or_derived | E3_secondary_reported | E4_speculative).")

        sec_val = str(prov.get("section", "")).strip()
        if not sec_val or sec_val == "see_page_context":
            errors.append(f"{nid}: provenance missing real section anchor ({sec_val!r}).")
        else:
            covered_sections.add(sec_val)

        # Soft warnings for atomicity & copy-paste (NEVER fail --strict!)
        stmt_len = len(subj) + len(pred) + len(obj)
        if stmt_len > 260 or obj.count(". ") >= 2 or obj.count("。") >= 2:
            warnings.append(f"{nid}: compound or long assertion ({stmt_len} chars); check atomicity in Step 4.")

        quote = str(prov.get("evidence_quote", "")).strip()
        if quote:
            w_stmt = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", _norm(f"{subj} {pred} {obj}")))
            w_q = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", _norm(quote)))
            if w_stmt and w_q and len(quote) > 150:
                jac = len(w_stmt & w_q) / max(len(w_stmt | w_q), 1)
                if jac > 0.90:
                    warnings.append(f"{nid}: assertion closely mirrors full quote (Jaccard={jac:.2f}); verify atomic decomposition.")

        # Pubinfo checks
        ptitle = str(pub.get("paper_title", "")).strip()
        pauth = str(pub.get("authors", "")).strip()
        pid_val = str(pub.get("identifier", "")).strip()
        if not ptitle or not pid_val:
            errors.append(f"{nid}: pubinfo missing paper_title or identifier.")
        if pauth == "unknown_verify_header" or (len(pauth) >= 8 and ptitle and pauth.lower() in ptitle.lower()):
            errors.append(f"{nid}: pubinfo.authors looks invalid or overlaps paper_title ({pauth!r}).")

        # Dedup & opposite relation scan
        sig = (_norm(subj), crel, _norm(obj)[:60], pol)
        if sig in seen_sigs:
            duplicate_count += 1
            if strict:
                errors.append(f"{nid}: duplicate nanopublication assertion ({subj[:30]!r} / {crel}).")
            else:
                warnings.append(f"{nid}: duplicate nanopublication assertion ({subj[:30]!r} / {crel}).")
        else:
            seen_sigs.add(sig)

        cond_norm = _norm(cond)
        pair_key = (_norm(subj), _norm(obj)[:40], cond_norm, pol)
        opp_rel = opposite_map.get(crel)
        if opp_rel and opp_rel in seen_pair_rels.get(pair_key, set()):
            warnings.append(
                f"{nid}: potential_opposite_relation_conflict ({crel} vs {opp_rel}) on ({subj[:25]!r}, {obj[:25]!r})."
            )
        seen_pair_rels.setdefault(pair_key, set()).add(crel)

        # Heuristic polarity check -> WARNING ONLY (to prevent false positives on contrast clauses)
        if pol == "positive" and quote and POS_VS_NEG_QUOTE_RE.search(quote):
            warnings.append(f"{nid}: polarity_review_hint: positive assertion cites quote containing negation phrase.")
        elif pol == "negative" and quote:
            q_clean = re.sub(r"(?:不断|不同|不仅|不可避免|无线|无损|未来|未知|无比|无数)", "", quote)
            if not ANY_NEG_CUE_RE.search(q_clean):
                warnings.append(f"{nid}: polarity_review_hint: negative assertion lacks obvious negation cue in quote.")

        # Location type & verbatim grounding
        sid = str(prov.get("source_id") or pub.get("source_id") or "").strip()
        src_file = str(pub.get("source_file", "")).strip()
        meta_for_src = paper_meta.get(sid, {})
        loc_type = str(prov.get("location_type") or meta_for_src.get("location_type") or "").strip()
        pno = prov.get("page")
        para_id = prov.get("paragraph_id")
        uid_ref = prov.get("unit_id")

        if meta_for_src.get("location_type") == "paragraph_id" or loc_type == "paragraph_id":
            if isinstance(pno, int) or (isinstance(pno, list) and pno):
                errors.append(f"{nid}: JATS/paragraph_id source {sid!r} must NOT fabricate PDF page={pno!r}.")
            if not para_id:
                errors.append(f"{nid}: paragraph_id source {sid!r} requires 'paragraph_id'.")

        if isinstance(pno, int):
            covered_pages.add(pno)
        elif isinstance(pno, list):
            covered_pages.update(int(x) for x in pno if isinstance(x, int))

        # Collect candidate indexed texts for this provenance location
        targets: list[tuple[str, str]] = []
        raw_unit_texts: list[str] = []
        if isinstance(uid_ref, str) and uid_ref in units_by_id:
            u = units_by_id[uid_ref]
            raw_comb = f"{u.get('text', '')} {u.get('cross_page_bridge', '')}".strip()
            raw_unit_texts.append(raw_comb)
            targets.append((_norm(raw_comb), _norm_dehyphen(raw_comb)))
        elif isinstance(uid_ref, list):
            part_texts = [units_by_id[x].get("text", "") for x in uid_ref if x in units_by_id]
            if part_texts:
                joined = " ".join(part_texts)
                raw_unit_texts.append(joined)
                targets.append((_norm(joined), _norm_dehyphen(joined)))

        if sid and para_id and (sid, str(para_id)) in paras_by_src:
            t_pair = paras_by_src[(sid, str(para_id))]
            if t_pair not in targets:
                targets.append(t_pair)
        elif isinstance(pno, int):
            if sid and (sid, pno) in pages_by_src:
                targets.append(pages_by_src[(sid, pno)])
            elif src_file and (src_file, pno) in pages_by_src:
                targets.append(pages_by_src[(src_file, pno)])
            elif pno in pages_by_num:
                targets.extend(pages_by_num[pno])
            else:
                if pages_by_num:
                    errors.append(f"{nid}: invalid provenance page {pno!r}.")
            # Cross-page window support
            if (pno + 1) in pages_by_num:
                for cur_nt, cur_nd in list(targets):
                    for nxt_nt, nxt_nd in pages_by_num[pno + 1]:
                        targets.append((f"{cur_nt} {nxt_nt[:400]}", f"{cur_nd} {nxt_nd[:400]}"))
        elif isinstance(pno, list) and len(pno) >= 2:
            p_a, p_b = int(pno[0]), int(pno[1])
            for pa_nt, pa_nd in pages_by_num.get(p_a, []):
                for pb_nt, pb_nd in pages_by_num.get(p_b, []):
                    targets.append((f"{pa_nt} {pb_nt}", f"{pa_nd} {pb_nd}"))

        has_corpus = bool(units_by_id or pages_by_num or paras_by_src)
        if has_corpus and quote:
            if not targets:
                errors.append(f"{nid}: cannot resolve source unit/page/paragraph for provenance check.")
            else:
                checked += 1
                ok_q, reason = _match_quote_in_targets(quote, targets)
                if ok_q:
                    matched += 1
                elif reason == "tail_mismatch":
                    errors.append(f"{nid}: evidence_quote prefix matches source but body/tail diverges (possible truncation or hallucination).")
                else:
                    errors.append(f"{nid}: evidence_quote not grounded verbatim at declared location.")

        # Numeric Grounding Audit (Anti-Hallucination)
        if quote:
            claim_text = " ".join([subj, pred, obj, cond, scope])
            salient_nums = _extract_salient_numbers(claim_text)
            if salient_nums:
                backing_text = quote + " " + " ".join(raw_unit_texts)
                missing_nums = [n for n in salient_nums if not _number_in_source(n, backing_text)]
                if missing_nums:
                    is_derived_ok = (ev_level == "E2_table_or_derived" and len(conf_basis) >= 12)
                    if not is_derived_ok:
                        errors.append(
                            f"{nid}: numeric grounding failure — assertion number(s) {missing_nums} not found in cited quote/unit (use exact source numbers or document E2_table_or_derived)."
                        )

    if len(non_ref_sections) >= 3 and nanopubs and len(covered_sections) == 1:
        only_sec = next(iter(covered_sections))
        if "abstract" in only_sec.lower() or covered_pages == {1}:
            warnings.append("Coverage skew: corpus has >=3 sections, but all assertions come solely from Page 1 / Abstract.")

    hit_rate = round(matched / checked, 4) if checked else 1.0
    if checked > 0 and hit_rate < 0.85:
        errors.append(f"Provenance evidence quote match rate too low: {hit_rate} ({matched}/{checked}).")

    return {
        "ok": len(errors) == 0,
        "status": status,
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
    parser = argparse.ArgumentParser(description="Verify Nanopublication quality, attribution, and numeric/verbatim grounding.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--index", "--pages-json", dest="index", type=Path, default=Path("/app/work/corpus_index.json"))
    parser.add_argument("--jsonld", type=Path, default=Path("/app/output/nanopubs.jsonld"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    parser.add_argument("--trig", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Enforce strict output_contract, deduplication, and completion checks.")
    args = parser.parse_args()

    rep = verify_nanopub(args.case_json, args.index, args.jsonld, args.result, trig_path=args.trig, strict=args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
