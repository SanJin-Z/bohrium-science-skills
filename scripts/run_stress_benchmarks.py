#!/usr/bin/env python3
"""Comprehensive 40+ case multi-discipline + extreme torture benchmark suite across all 10 Skills."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
BM = ROOT / "sandbox" / "benchmarks"
RUN_DIR = BM / "_stress_runs"


def run_py(script: Path, args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "-B", str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def prep(name: str) -> tuple[Path, Path, Path]:
    d = RUN_DIR / name
    if d.exists():
        shutil.rmtree(d)
    inp, wrk, out = d / "input", d / "work", d / "output"
    inp.mkdir(parents=True)
    wrk.mkdir(parents=True)
    out.mkdir(parents=True)
    return inp, wrk, out


def wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def stress_r01() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-01-doc-parsing" / "scripts"
    cases = []
    # 6 arXiv STEM PDFs + 2 local humanities/OCR PDFs
    pdfs = [
        ("r01_cs_attn", BM / "arxiv_1706_03762" / "paper.pdf", "attention"),
        ("r01_cs_bert", BM / "arxiv_1810_04805" / "paper.pdf", "bert"),
        ("r01_cs_lora", BM / "arxiv_2106_09685" / "paper.pdf", "lora"),
        ("r01_quant_phys", BM / "arxiv_2611_34916" / "paper.pdf", "quantum"),
        ("r01_bio_rna", BM / "arxiv_2611_33812" / "paper.pdf", "knitnet"),
        ("r01_mat_bi2te3", BM / "arxiv_2611_34847" / "paper.pdf", "buried"),
        ("r01_zh_twocol", BM / "local_zh_twocol.pdf", "论近代科学"),
        ("r01_ocr_2up", BM / "local_ocr_2up.pdf", "aristotle"),
    ]
    for tag, pdf, title_sub in pdfs:
        inp, wrk, out = prep(tag)
        wjson(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf), "output_contract": {"case_id": "", "document": {}, "sections": [], "tables": [], "equations": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        rc1, _ = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
        rc2, _ = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc3, _ = run_py(sk / "verify_result.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        title = res.get("document", {}).get("title", "")
        title_ok = title_sub.lower() in title.lower()
        extra_ok = True
        if tag == "r01_quant_phys":
            extra_ok = len(res.get("sections", [])) >= 4
        elif tag == "r01_mat_bi2te3":
            extra_ok = bool(res.get("document", {}).get("authors_affiliations"))
        cases.append({"case": tag, "ok": rc1 == 0 and rc2 == 0 and rc3 == 0 and title_ok and extra_ok, "detail": {"title": title[:65], "title_ok": title_ok, "pages": res.get("document", {}).get("page_count"), "sections": len(res.get("sections", [])), "tables": len(res.get("tables", [])), "eqs": len(res.get("equations", [])), "affils": len(res.get("document", {}).get("authors_affiliations", [])), "footnotes": len(res.get("footnotes", []))}})

    # Torture 1: true_image_only_scan.pdf (0 embedded chars)
    inp, wrk, out = prep("r01_torture_image_only")
    wjson(inp / "case.json", {"case_id": "t_img", "pdf_path": str(BM / "torture" / "true_image_only_scan.pdf")})
    rc1, _ = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
    rc2, _ = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    triage = json.loads((wrk / "triage.json").read_text(encoding="utf-8"))
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    img_cls = [p["class"] for p in triage["pdfs"][0]["pages"]]
    ok_img = rc1 == 0 and rc2 == 0 and all(c == "image_only" for c in img_cls) and res.get("status") == "partial" and bool(res.get("uncertainty"))
    cases.append({"case": "r01_torture_image_only", "ok": ok_img, "detail": {"classes": img_cls, "status": res.get("status"), "uncertainty": len(res.get("uncertainty", []))}})

    # Torture 1b: live tesseract OCR recovery on rasterized scan PDF (0 embedded chars)
    inp, wrk, out = prep("r01_tesseract_ocr_scan")
    scan_pdf = inp / "raster_scan.pdf"
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import fitz\n"
            "d1 = fitz.open(); p1 = d1.new_page(width=612, height=792)\n"
            "p1.insert_text((72, 100), 'Scanned Laboratory Report on Bi2Te3 Conductivity', fontsize=18)\n"
            "p1.insert_text((72, 150), 'Measured resistivity is 1.25 ohm cm at 300 K under argon.', fontsize=14)\n"
            "pix = p1.get_pixmap(dpi=150)\n"
            "d2 = fitz.open(); p2 = d2.new_page(width=612, height=792)\n"
            f"p2.insert_image(p2.rect, pixmap=pix); d2.save({str(scan_pdf)!r})\n",
        ],
        check=True,
    )
    wjson(inp / "case.json", {"case_id": "t_ocr", "pdf_path": str(scan_pdf)})
    rc1, _ = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
    rc2, _ = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    res_ocr = json.loads((out / "result.json").read_text(encoding="utf-8"))
    pages_ocr = json.loads((wrk / "pages.json").read_text(encoding="utf-8")).get("pages", [])
    ocr_txt = pages_ocr[0].get("text", "") if pages_ocr else ""
    ok_ocr = rc1 == 0 and rc2 == 0 and "tesseract_ocr" in (pages_ocr[0].get("extraction_source", "") if pages_ocr else "") and ("Laboratory" in ocr_txt or "Conductivity" in ocr_txt)
    cases.append({"case": "r01_tesseract_ocr_scan", "ok": ok_ocr, "detail": {"extraction_source": pages_ocr[0].get("extraction_source") if pages_ocr else None, "chars": len(ocr_txt), "issues": [u.get("issue") for u in res_ocr.get("uncertainty", [])]}})

    # Torture 2: encrypted_locked.pdf (AES-256)
    inp, wrk, out = prep("r01_torture_encrypted")
    wjson(inp / "case.json", {"case_id": "t_enc", "pdf_path": str(BM / "torture" / "encrypted_locked.pdf")})
    rc1, m1 = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
    rc2, m2 = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok_enc = rc1 == 0 and rc2 != 0 and res.get("status") == "failed" and any(u.get("issue") == "encrypted_pdf" for u in res.get("uncertainty", [])) and "Traceback" not in m1 + m2
    cases.append({"case": "r01_torture_encrypted", "ok": ok_enc, "detail": {"status": res.get("status"), "issues": [u.get("issue") for u in res.get("uncertainty", [])]}})

    # Torture 3: garbled_mojibake.pdf
    inp, wrk, out = prep("r01_torture_garbled")
    wjson(inp / "case.json", {"case_id": "t_garb", "pdf_path": str(BM / "torture" / "garbled_mojibake.pdf")})
    rc1, _ = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
    rc2, _ = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    triage = json.loads((wrk / "triage.json").read_text(encoding="utf-8"))
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    g_cls = [p["class"] for p in triage["pdfs"][0]["pages"]]
    ok_garb = rc1 == 0 and rc2 == 0 and all(c == "garbled_text" for c in g_cls) and res.get("status") == "partial"
    cases.append({"case": "r01_torture_garbled", "ok": ok_garb, "detail": {"classes": g_cls, "status": res.get("status")}})
    return cases


def stress_r03() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-03-translation" / "scripts"
    out_cases = []
    for tag, pdf in [("r03_quant_phys", BM / "arxiv_2611_34916" / "paper.pdf"), ("r03_mat_bi2te3", BM / "arxiv_2611_34847" / "paper.pdf")]:
        inp, wrk, out = prep(tag)
        wjson(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf)})
        rc1, _ = run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_translation.py", ["--case-json", str(inp / "case.json"), "--segments-json", str(wrk / "segments.json"), "--glossary", str(wrk / "glossary_draft.json"), "--result", str(out / "result.json")])
        segs = json.loads((wrk / "segments.json").read_text(encoding="utf-8"))
        out_cases.append({"case": tag, "ok": rc1 == 0 and rc2 == 0 and len(segs) >= 10, "detail": {"segs": len(segs)}})

    # Adversarial: dropped scientific notation 1.2e-5, dropped Bi2Te3, dropped multi-cite, flipped negation, glossary drift
    inp, wrk, out = prep("r03_adv_hard")
    wjson(inp / "case.json", {"case_id": "r03_adv"})
    wjson(wrk / "segs.json", [{"seg_id": "SEG_001"}])
    gloss = [{"term": "Quantum Fisher Information", "acronym": "QFI", "target_term": "量子费希尔信息", "locked": True}]
    wjson(wrk / "gloss.json", gloss)
    wjson(out / "res.json", {
        "case_id": "r03_adv",
        "status": "completed",
        "sources": [{"path": "demo"}],
        "uncertainty": [],
        "change_records": [{"step": "adv"}],
        "glossary": gloss,
        "bilingual_pairs": [{
            "seg_id": "SEG_001",
            "page": 1,
            "section": "Methods",
            "source_text": "Quantum Fisher Information on Bi2Te3 reaches 1.2e-5 and does not decay (Vaswani et al., 2017; Devlin et al., 2019).",
            "target_text": "量子信息达到了很高水平并且发生了衰减。",
        }],
    })
    rc_adv, out_adv = run_py(sk / "verify_translation.py", ["--case-json", str(inp / "case.json"), "--segments-json", str(wrk / "segs.json"), "--glossary", str(wrk / "gloss.json"), "--result", str(out / "res.json"), "--strict"])
    rep = json.loads(out_adv) if out_adv.startswith("{") else {}
    issues = {i["issue"] for i in rep.get("invariant_issues", [])}
    ok_adv = rc_adv != 0 and {"missing_numbers", "missing_chemical_or_formula_tokens", "missing_citations", "negation_check_needed"} <= issues and bool(rep.get("glossary_issues"))
    out_cases.append({"case": "r03_adv_formula_scinot", "ok": ok_adv, "detail": {"issues": sorted(issues), "glossary_errs": len(rep.get("glossary_issues", []))}})

    # Cross-page split sentence continuation test (p.1 -> p.2)
    inp, wrk, out = prep("r03_cross_page_join")
    cp_pdf = inp / "cross_page.pdf"
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import fitz\n"
            "d = fitz.open()\n"
            "p1 = d.new_page(); p1.insert_text((72, 100), '1 Introduction')\n"
            "p1.insert_text((72, 140), 'Quantum Metrology measures subtle phase shifts under cryogenic')\n"
            "p2 = d.new_page(); p2.insert_text((72, 100), 'conditions below 4.2 K with unprecedented stability.')\n"
            f"d.save({str(cp_pdf)!r})\n",
        ],
        check=True,
    )
    wjson(inp / "case.json", {"case_id": "r03_cp", "pdf_path": str(cp_pdf)})
    rc_cp, _ = run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    segs_cp = json.loads((wrk / "segments.json").read_text(encoding="utf-8"))
    joined = [s for s in segs_cp if s.get("cross_page_joined") and s.get("page_range") == [1, 2]]
    out_cases.append({"case": "r03_cross_page_join", "ok": rc_cp == 0 and bool(joined), "detail": {"joined_segs": joined}})
    return out_cases


def stress_r10() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-10-structured-notes" / "scripts"
    out_cases = []
    for tag, pdf in [
        ("r10_quant_phys", BM / "arxiv_2611_34916" / "paper.pdf"),
        ("r10_bio_rna", BM / "arxiv_2611_33812" / "paper.pdf"),
        ("r10_mat_bi2te3", BM / "arxiv_2611_34847" / "paper.pdf"),
        ("r10_zh_twocol", BM / "local_zh_twocol.pdf"),
    ]:
        inp, wrk, out = prep(tag)
        wjson(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf)})
        rc1, _ = run_py(sk / "structure_paper.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, out2 = run_py(sk / "verify_notes.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        sec_n = len(res.get("section_notes", []))
        kp_n = len(res.get("knowledge_points", []))
        has_trans = any("transition_to_next" in s for s in res.get("section_notes", []))
        extra_ok = True
        if tag == "r10_quant_phys":
            extra_ok = sec_n >= 4
        elif tag == "r10_mat_bi2te3":
            extra_ok = kp_n >= 3 and has_trans
        out_cases.append({"case": tag, "ok": rc1 == 0 and rc2 == 0 and extra_ok, "detail": {"sections": sec_n, "kps": kp_n, "has_transition": has_trans, "verify_tail": out2[-100:]}})
    return out_cases


def stress_r14() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-14-nanopublication" / "scripts"
    out_cases = []
    for tag, pdf in [("r14_quant_phys", BM / "arxiv_2611_34916" / "paper.pdf"), ("r14_bio_rna", BM / "arxiv_2611_33812" / "paper.pdf")]:
        inp, wrk, out = prep(tag)
        wjson(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf)})
        rc1, _ = run_py(sk / "build_nanopub.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "source_pages.json"), "--jsonld", str(out / "nanopubs.jsonld"), "--result", str(out / "result.json")])
        trig_ok = (out / "nanopubs.trig").is_file() and (out / "nanopubs.trig").stat().st_size > 50
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        out_cases.append({"case": tag, "ok": rc1 == 0 and rc2 == 0 and trig_ok and len(res.get("nanopubs", [])) >= 5, "detail": {"nanopubs": len(res.get("nanopubs", [])), "trig": trig_ok}})

    # Contrast split + condition extraction + secondary attribution
    inp, wrk, out = prep("r14_contrast_cond")
    (inp / "sample.txt").write_text("Under 300 K and pH 7.4, Compound A inhibits Enzyme B by 64%, whereas Smith et al. (2019) showed that Analog C does not inhibit Enzyme B.\n", encoding="utf-8")
    wjson(inp / "case.json", {"case_id": "r14_cc", "text_path": "sample.txt"})
    rc1, _ = run_py(sk / "build_nanopub.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, _ = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "source_pages.json"), "--jsonld", str(out / "nanopubs.jsonld"), "--result", str(out / "result.json")])
    nps = json.loads((out / "result.json").read_text(encoding="utf-8")).get("nanopubs", [])
    has_cond = any("300 K" in n["assertion"]["conditions"] for n in nps)
    has_sec = any(n["provenance"]["transmission"] == "secondary" for n in nps)
    has_canon = all(bool(n["assertion"].get("canonical_relation")) and bool(n["provenance"].get("confidence_basis")) for n in nps)
    out_cases.append({"case": "r14_contrast_condition_split", "ok": rc1 == 0 and rc2 == 0 and len(nps) >= 2 and has_cond and has_sec and has_canon, "detail": {"count": len(nps), "has_cond": has_cond, "has_sec": has_sec, "has_canon": has_canon}})

    # Adversarial polarity contradiction (positive assertion vs negative quote)
    inp_p, wrk_p, out_p = prep("r14_adv_polarity")
    wjson(inp_p / "case.json", {"case_id": "r14_pol"})
    wjson(wrk_p / "pages.json", {"pages": [{"page": 1, "text": "The catalyst does not improve conversion yield."}]})
    bad_np = {
        "case_id": "r14_pol",
        "status": "completed",
        "sources": [{"path": "demo.txt"}],
        "uncertainty": [],
        "change_records": [{"step": "adv"}],
        "nanopubs": [{
            "id": "NP_BAD",
            "assertion": {"subject": "Catalyst", "predicate": "improves", "canonical_relation": "improves", "object": "conversion yield", "conditions": "", "polarity": "positive"},
            "provenance": {"owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "page": 1, "evidence_quote": "The catalyst does not improve conversion yield.", "evidence_strength": "E1_explicit", "confidence_basis": "explicit_quote"},
            "pubinfo": {"paper_title": "Demo", "identifier": "demo.txt"},
        }],
    }
    wjson(out_p / "res.json", bad_np)
    wjson(out_p / "np.jsonld", {"@graph": bad_np["nanopubs"]})
    rc_pol, out_pol = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp_p / "case.json"), "--pages-json", str(wrk_p / "pages.json"), "--jsonld", str(out_p / "np.jsonld"), "--result", str(out_p / "res.json")])
    out_cases.append({"case": "r14_adv_polarity_conflict", "ok": rc_pol != 0 and "polarity" in out_pol, "detail": {"rc": rc_pol}})
    return out_cases


def stress_r15() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-15-knowledge-graph" / "scripts"
    # 3-paper incremental merge: Attention -> BERT -> LoRA
    inp, wrk, out = prep("r15_3paper_merge")
    wjson(inp / "c1.json", {"case_id": "p1", "pdf_path": str(BM / "arxiv_1706_03762" / "paper.pdf")})
    rc1, _ = run_py(sk / "kg_engine.py", ["--mode", "build", "--case-json", str(inp / "c1.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    wjson(inp / "c2.json", {"case_id": "p2", "pdf_path": str(BM / "arxiv_1810_04805" / "paper.pdf")})
    rc2, _ = run_py(sk / "kg_engine.py", ["--mode", "merge", "--existing-kg", str(out / "knowledge_graph.json"), "--case-json", str(inp / "c2.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    wjson(inp / "c3.json", {"case_id": "p3", "pdf_path": str(BM / "arxiv_2106_09685" / "paper.pdf")})
    rc3, _ = run_py(sk / "kg_engine.py", ["--mode", "merge", "--existing-kg", str(out / "knowledge_graph.json"), "--case-json", str(inp / "c3.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc_v, _ = run_py(sk / "verify_kg.py", ["--case-json", str(inp / "c3.json"), "--pages-json", str(wrk / "none.json"), "--kg", str(out / "knowledge_graph.json"), "--result", str(out / "result.json")])
    kg = json.loads((out / "knowledge_graph.json").read_text(encoding="utf-8"))
    ok_3 = rc1 == 0 and rc2 == 0 and rc3 == 0 and rc_v == 0 and len(kg["edges"]) >= 8

    # Homonym protection test
    inp_h, wrk_h, out_h = prep("r15_homonym")
    (inp_h / "hom.txt").write_text(
        "Bidirectional Encoder Representations from Transformers (BERT) uses self-attention. Bidirectional Encoder Representations from Transformers (BERT) improves GLUE.\n"
        "Bit Error Rate Tester (BERT) measures signal noise. Bit Error Rate Tester (BERT) uses coaxial probes.\n",
        encoding="utf-8",
    )
    wjson(inp_h / "case.json", {"case_id": "r15_hom", "text_path": "hom.txt"})
    run_py(sk / "kg_engine.py", ["--mode", "build", "--case-json", str(inp_h / "case.json"), "--work-dir", str(wrk_h), "--output-dir", str(out_h)])
    res_h = json.loads((out_h / "result.json").read_text(encoding="utf-8"))
    has_conflict = any(u.get("issue") == "homonym_acronym_conflict" for u in res_h.get("uncertainty", []))

    # Materials/researcher entity typing + cross-paper supports vs contradicts conflict + empty query honest status
    inp_m, wrk_m, out_m = prep("r15_mat_conflict")
    (inp_m / "pa.txt").write_text(
        "Bi2Te3 film supports high thermoelectric Seebeck Voltage reported by Smith et al. (2020). "
        "Bi2Te3 film improves Seebeck Voltage across Smith et al. (2020) benchmarks.\n",
        encoding="utf-8",
    )
    (inp_m / "pb.txt").write_text(
        "Bi2Te3 film contradicts claimed Seebeck Voltage enhancements. "
        "Bi2Te3 film contradicts Smith et al. (2020) Seebeck Voltage gains.\n",
        encoding="utf-8",
    )
    wjson(inp_m / "ca.json", {"case_id": "r15_a", "text_path": "pa.txt"})
    wjson(inp_m / "cb.json", {"case_id": "r15_b", "text_path": "pb.txt"})
    run_py(sk / "kg_engine.py", ["--mode", "build", "--case-json", str(inp_m / "ca.json"), "--work-dir", str(wrk_m), "--output-dir", str(out_m)])
    run_py(sk / "kg_engine.py", ["--mode", "merge", "--existing-kg", str(out_m / "knowledge_graph.json"), "--case-json", str(inp_m / "cb.json"), "--work-dir", str(wrk_m), "--output-dir", str(out_m)])
    kg_m = json.loads((out_m / "knowledge_graph.json").read_text(encoding="utf-8"))
    res_m = json.loads((out_m / "result.json").read_text(encoding="utf-8"))
    etypes = {n.get("entity_type") for n in kg_m.get("nodes", [])}
    merge_conflicts = kg_m.get("merge_log", {}).get("conflicts", [])

    # Empty query check on minimal text with no comparison edges
    inp_q, wrk_q, out_q = prep("r15_empty_query")
    (inp_q / "q.txt").write_text("Bi2Te3 samples sit inside the cryostat chamber.\n", encoding="utf-8")
    wjson(inp_q / "cq.json", {"case_id": "r15_eq", "text_path": "q.txt"})
    run_py(sk / "kg_engine.py", ["--mode", "build", "--case-json", str(inp_q / "cq.json"), "--work-dir", str(wrk_q), "--output-dir", str(out_q)])
    res_q = json.loads((out_q / "result.json").read_text(encoding="utf-8"))
    q2_empty = any(q.get("query_id") == "Q2" and q.get("status") == "no_matching_relations_reported" for q in res_q.get("queries", []))
    ok_mat = ("material" in etypes) and ("researcher" in etypes) and bool(merge_conflicts) and q2_empty

    return [
        {"case": "r15_3paper_merge_alias_edges", "ok": ok_3, "detail": {"nodes": len(kg["nodes"]), "edges": len(kg["edges"]), "merge_log": kg.get("merge_log")}},
        {"case": "r15_homonym_protection", "ok": has_conflict, "detail": {"uncertainty": res_h.get("uncertainty")}},
        {"case": "r15_mat_researcher_conflict_empty_q", "ok": ok_mat, "detail": {"entity_types": sorted(etypes), "conflicts": merge_conflicts, "q2_empty": q2_empty}},
    ]


def stress_w02() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-02-polishing" / "scripts"
    inp, wrk, out = prep("w02_bilingual_adv")
    (inp / "draft.md").write_text(
        "This feature is associated with lower error (p = 0.003) [1].\n"
        "实验数据可能表明该催化剂提高了转化率。\n",
        encoding="utf-8",
    )
    wjson(inp / "case.json", {"case_id": "w02_h", "manuscript_path": "draft.md"})
    rc1, _ = run_py(sk / "prepare_polish.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, _ = run_py(sk / "verify_polish.py", ["--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "result.json")])

    adv = json.loads((out / "result.json").read_text(encoding="utf-8"))
    adv["edits"][0]["revised"] = "This feature causes lower error (p = 0.03)."
    adv["edits"][1]["revised"] = "实验数据充分证明了该催化剂绝对提高了转化率。"
    adv["polished_text"] = adv["edits"][0]["revised"] + "\n" + adv["edits"][1]["revised"]
    wjson(out / "adv.json", adv)
    rc_adv, out_adv = run_py(sk / "verify_polish.py", ["--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "adv.json")])
    rep = json.loads(out_adv) if out_adv.startswith("{") else {}
    viols = {v["issue"] for v in rep.get("semantic_violations", [])}
    ok_adv = rc_adv != 0 and {"correlation_to_causation_shift", "p_value_altered", "dropped_citations", "hedging_strength_escalated"} <= viols

    # Glossary internal conflict + undefined acronym (--strict) + idempotent re-run
    gconf = json.loads((out / "result.json").read_text(encoding="utf-8"))
    gconf["glossary"] = [{"canonical": "Transformer", "target_term": "变换器"}, {"canonical": "Transformer", "target_term": "变压器"}]
    gconf["polished_text"] = gconf["polished_text"] + " XYZQ module helps."
    wjson(out / "gconf.json", gconf)
    rc_gc, out_gc = run_py(sk / "verify_polish.py", ["--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "gconf.json"), "--strict"])
    rep_gc = json.loads(out_gc) if out_gc.startswith("{") else {}
    errs_gc = " | ".join(rep_gc.get("errors", []))
    # Idempotence: second run produces identical edits/polished_text
    rc_idemp, _ = run_py(sk / "prepare_polish.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out / "rerun")])
    res_1 = json.loads((out / "result.json").read_text(encoding="utf-8"))
    res_2 = json.loads((out / "rerun" / "result.json").read_text(encoding="utf-8"))
    ok_gc = rc_gc != 0 and ("Glossary internal conflict" in errs_gc) and ("XYZQ" in rep_gc.get("undefined_acronyms", [])) and rc_idemp == 0 and res_1.get("edits") == res_2.get("edits")

    return [
        {"case": "w02_bilingual_pos", "ok": rc1 == 0 and rc2 == 0, "detail": {}},
        {"case": "w02_adv_causation_zh_pval", "ok": ok_adv, "detail": {"violations": sorted(viols)}},
        {"case": "w02_glossary_conflict_acronym_idemp", "ok": ok_gc, "detail": {"errors": rep_gc.get("errors"), "undefined_acrs": rep_gc.get("undefined_acronyms")}},
    ]


def stress_w04() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-04-citations" / "scripts"
    inp, wrk, out = prep("w04_ris_preprint")
    (inp / "refs.bib").write_text(
        "@article{devlin2018arxiv,\n author={Devlin, Jacob},\n title={{BERT}: Pre-training of Deep Bidirectional Transformers},\n journal={arXiv preprint arXiv:1810.04805},\n year={2018}\n}\n"
        "@inproceedings{devlin2019naacl,\n author={Devlin, Jacob},\n title={BERT: Pre-training of Deep Bidirectional Transformers},\n booktitle={NAACL},\n year={2019}\n}\n"
        "@article{devlin2019other,\n author={Devlin, Jacob},\n title={Unrelated Study on Syntax},\n journal={ACL},\n year={2019}\n}\n",
        encoding="utf-8",
    )
    (inp / "extra.ris").write_text("TY  - JOUR\nID  - ris_smith_2023\nAU  - Smith, Jane\nTI  - Chemical Graph Scaling\nPY  - 2023\nJO  - J. Chem\nDO  - 10.1000/jchem\nER  -\n", encoding="utf-8")
    (inp / "paper.tex").write_text(
        "See \\citep[e.g.][p.4]{devlin2019naacl,devlin2019other,ris_smith_2023}.\n"
        "Prior studies showed BERT achieves 94.2% accuracy in prior benchmarks.\n",
        encoding="utf-8",
    )
    wjson(inp / "case.json", {"case_id": "w04_hard"})
    rc1, _ = run_py(sk / "citation_manager.py", ["--case-json", str(inp / "case.json"), "--style", "apa", "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, _ = run_py(sk / "verify_citations.py", ["--case-json", str(inp / "case.json"), "--result", str(out / "result.json")])
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    merges = res.get("deduplication_merges", [])
    bib_keys = {e["key"] for e in res.get("synced_bibliography", [])}
    has_snap = isinstance(res.get("bib_snapshot_sha256"), str) and len(res.get("bib_snapshot_sha256", "")) == 64
    has_sugg = bool(res.get("suggested_insertions"))
    ok_m = rc1 == 0 and rc2 == 0 and len(merges) == 1 and "devlin2019other" in bib_keys and "ris_smith_2023" in bib_keys and has_snap and has_sugg
    return [{"case": "w04_ris_preprint_dedup_apa", "ok": ok_m, "detail": {"merges": merges, "keys": sorted(bib_keys), "has_snap": has_snap, "suggested": res.get("suggested_insertions")}}]


def stress_w08() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-08-intro-related" / "scripts"
    inp, wrk, out = prep("w08_md_notes")
    (inp / "notes.md").write_text(
        "- [R1] Method A on tabular PDFs | group: Rule-based | limitation: Fails on merged cells.\n"
        "- [R2] Method B on scanned PDFs | group: Vision-OCR | limitation: High GPU cost and hallucinated equations.\n",
        encoding="utf-8",
    )
    wjson(inp / "case.json", {"case_id": "w08_md", "our_work": {"topic": "hybrid PDF parsing", "contributions": ["Geometry sorting + OCR triage"]}})
    rc1, _ = run_py(sk / "plan_intro_related.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, _ = run_py(sk / "verify_intro_related.py", ["--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "result.json")])

    # Strict overclaim check
    adv = json.loads((out / "result.json").read_text(encoding="utf-8"))
    adv["introduction_text"] += " Our system is the first ever solution that outperforms all prior methods."
    wjson(out / "adv.json", adv)
    rc_adv, _ = run_py(sk / "verify_intro_related.py", ["--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "adv.json"), "--strict"])

    # Unaligned contribution (missing concrete evidence_anchor) fails --strict + empty refs graceful degradation
    unalign = json.loads((out / "result.json").read_text(encoding="utf-8"))
    unalign["contributions"] = [{"contrib_id": "C_UNALIGN", "claim": "Unbacked improvement", "evidence_anchor": "pending"}]
    wjson(out / "unalign.json", unalign)
    rc_un, out_un = run_py(sk / "verify_intro_related.py", ["--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "unalign.json"), "--strict"])
    rep_un = json.loads(out_un) if out_un.startswith("{") else {}

    inp_e, wrk_e, out_e = prep("w08_empty_refs")
    wjson(inp_e / "case.json", {"case_id": "w08_empty"})
    rc_emp, _ = run_py(sk / "plan_intro_related.py", ["--case-json", str(inp_e / "case.json"), "--work-dir", str(wrk_e), "--output-dir", str(out_e)])
    res_emp = json.loads((out_e / "result.json").read_text(encoding="utf-8"))
    ok_un = rc_un != 0 and "C_UNALIGN" in rep_un.get("unaligned_contributions", []) and rc_emp != 0 and res_emp.get("status") == "failed"

    return [
        {"case": "w08_markdown_notes_pos", "ok": rc1 == 0 and rc2 == 0, "detail": {}},
        {"case": "w08_adv_strict_overclaim", "ok": rc_adv != 0, "detail": {"rc": rc_adv}},
        {"case": "w08_contrib_align_and_empty_refs", "ok": ok_un, "detail": {"unaligned": rep_un.get("unaligned_contributions"), "empty_status": res_emp.get("status")}},
    ]


def stress_w09() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-09-methods-exp" / "scripts"
    inp, wrk, out = prep("w09_conflict_repo")
    (inp / "config.yaml").write_text("learning_rate: 3e-4\nbatch_size: 32\nepochs: 10\n", encoding="utf-8")
    (inp / "run.sh").write_text("python3 train.py --lr 1e-4 --batch_size 32\n", encoding="utf-8")
    (inp / "train.py").write_text("torch.manual_seed(42)\nopt = AdamW(dropout=0.1, weight_decay=0.01)\n", encoding="utf-8")
    wjson(inp / "case.json", {"case_id": "w09_conf"})
    rc1, _ = run_py(sk / "extract_exp_facts.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)])
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    has_conflict = any(u.get("issue") == "parameter_conflict" and u.get("parameter") == "learning_rate" for u in res.get("uncertainty", []))
    has_questions = bool(res.get("author_follow_up_questions"))

    # Bi-directional table-vs-prose mismatch detection
    mis = json.loads((out / "result.json").read_text(encoding="utf-8"))
    mis["methods_text"] = mis.get("methods_text", "") + "\nWe train with batch_size = 64 on a single run."
    wjson(out / "mis.json", mis)
    rc_mis, out_mis = run_py(sk / "verify_methods_exp.py", ["--case-json", str(inp / "case.json"), "--facts", str(wrk / "exp_facts.json"), "--result", str(out / "mis.json")])
    rep_mis = json.loads(out_mis) if out_mis.startswith("{") else {}
    mismatches = rep_mis.get("table_prose_mismatches", [])
    ok_mis = rc_mis != 0 and any(m.get("parameter") == "batch_size" and m.get("table_value") == "32" and m.get("prose_value") == "64" for m in mismatches)

    return [
        {"case": "w09_cross_file_param_conflict", "ok": rc1 == 0 and has_conflict and has_questions, "detail": {"uncertainty": res.get("uncertainty"), "questions": len(res.get("author_follow_up_questions", []))}},
        {"case": "w09_table_prose_mismatch", "ok": ok_mis, "detail": {"mismatches": mismatches}},
    ]


def stress_w13() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-13-latex" / "scripts"
    out_cases = []
    for tag, src in [
        ("w13_arxiv_attn", BM / "arxiv_1706_03762" / "src"),
        ("w13_arxiv_bert", BM / "arxiv_1810_04805" / "src"),
        ("w13_arxiv_lora", BM / "arxiv_2106_09685" / "src"),
    ]:
        inp, wrk, out = prep(tag)
        wjson(inp / "case.json", {"case_id": tag})
        rc1, _ = run_py(sk / "latex_build_audit.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(src), "--work-dir", str(wrk), "--output-dir", str(out), "--skip-compile"])
        audit = json.loads((wrk / "latex_audit.json").read_text(encoding="utf-8"))
        st = audit["static_audit"]
        out_cases.append({"case": tag, "ok": rc1 == 0 and st["labels_count"] >= 5, "detail": {"tex": len(st["tex_files"]), "bib": len(st["bib_files"]), "labels": st["labels_count"], "missing_inputs": st["missing_inputs"], "dup_labels": st["duplicate_labels"]}})

    # Brutal adversarial .tex: missing \input, dup \label, unbalanced \[, missing \usepackage{multirow,booktabs}, \resizebox, hyperref before amsmath
    inp, wrk, out = prep("w13_brutal_adv")
    (inp / "main.tex").write_text(
        "\\documentclass{article}\n\\usepackage{hyperref}\n\\usepackage{amsmath}\n\\begin{document}\n"
        "\\input{missing_chapter}\n"
        "\\section{A}\\label{sec:dup}\\section{B}\\label{sec:dup}\n"
        "\\[\nE=mc^2\n"
        "\\begin{table}\\resizebox{\\linewidth}{!}{\\begin{tabular}{cc}\\toprule a & \\multirow{2}{*}{b}\\\\ \\end{tabular}}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    wjson(inp / "case.json", {"case_id": "w13_brut"})
    run_py(sk / "latex_build_audit.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc_v, out_v = run_py(sk / "verify_latex.py", ["--case-json", str(inp / "case.json"), "--audit", str(wrk / "latex_audit.json"), "--result", str(out / "result.json")])
    rep = json.loads(out_v) if out_v.startswith("{") else {}
    errs_joined = " | ".join(rep.get("errors", []))
    ok_brut = rc_v != 0 and ("Missing" in errs_joined) and ("Duplicate" in errs_joined) and ("Unbalanced math" in errs_joined) and ("Unbalanced LaTeX" in errs_joined)
    out_cases.append({"case": "w13_adv_brutal_tex", "ok": ok_brut, "detail": {"errors": rep.get("errors"), "warnings": rep.get("warnings")}})

    # Live tectonic compilation + pdftoppm PNG preview rendering
    inp, wrk, out = prep("w13_live_tectonic_ok")
    (inp / "refs.bib").write_text("@article{einstein1905,\n  author={Albert Einstein},\n  title={On the Electrodynamics of Moving Bodies},\n  journal={Annalen der Physik},\n  year={1905}\n}\n", encoding="utf-8")
    (inp / "main.tex").write_text(
        "\\documentclass{article}\n\\usepackage{amsmath}\n\\begin{document}\n"
        "\\section{Introduction}\\label{sec:intro}\n"
        "See Section~\\ref{sec:intro} and Einstein~\\cite{einstein1905}.\n"
        "\\begin{equation}\nE = mc^2\n\\end{equation}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    wjson(inp / "case.json", {"case_id": "w13_live_ok"})
    rc_live, _ = run_py(sk / "latex_build_audit.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc_lv, _ = run_py(sk / "verify_latex.py", ["--case-json", str(inp / "case.json"), "--audit", str(wrk / "latex_audit.json"), "--result", str(out / "result.json")])
    res_live = json.loads((out / "result.json").read_text(encoding="utf-8"))
    br = res_live.get("build_result", {})
    pngs = br.get("preview_pngs", [])
    pdf_ok = bool(br.get("pdf_path")) and (out / br["pdf_path"]).is_file() and (out / br["pdf_path"]).stat().st_size > 1000
    png_ok = bool(pngs) and all((out / p).is_file() for p in pngs)
    out_cases.append({"case": "w13_live_tectonic_compile_and_png", "ok": rc_live == 0 and rc_lv == 0 and br.get("compiled") is True and pdf_ok and png_ok, "detail": {"engine": br.get("engine"), "compiled": br.get("compiled"), "pdf_ok": pdf_ok, "preview_pngs": pngs}})

    # Live broken tectonic build + missing .cls check + structured parse_tex_log fixture verification
    inp_b, wrk_b, out_b = prep("w13_live_broken")
    (inp_b / "broken.tex").write_text("\\documentclass{missing_conf_2026}\n\\begin{document}\n\\undefinedmacro\n\\end{document}\n", encoding="utf-8")
    wjson(inp_b / "case.json", {"case_id": "w13_broken"})
    run_py(sk / "latex_build_audit.py", ["--case-json", str(inp_b / "case.json"), "--input-dir", str(inp_b), "--work-dir", str(wrk_b), "--output-dir", str(out_b)])
    res_b = json.loads((out_b / "result.json").read_text(encoding="utf-8"))
    miss_cls = res_b.get("static_audit", {}).get("missing_class_files", [])
    br_b = res_b.get("build_result", {})

    sys.path.insert(0, str(sk))
    from latex_build_audit import parse_tex_log  # type: ignore
    parsed = parse_tex_log(
        "! LaTeX Error: File `nonexistent_pkg.sty' not found.\n"
        "Font \\OT1/cmr/m/n/10=badfont at 10.0pt not loadable: Metric (TFM) file not found.\n"
        "! Undefined control sequence.\n"
        "LaTeX Warning: Reference `fig:missing' on page 1 undefined on input line 12.\n"
        "Overfull \\hbox (14.2pt too wide) in paragraph at lines 20--22\n"
    )
    ok_log = (
        bool(parsed["missing_files"])
        and bool(parsed["missing_fonts"])
        and bool(parsed["undefined_refs_or_cites"])
        and bool(parsed["overfull_hboxes"])
        and len(parsed["root_cause_errors"]) >= 3
        and "missing_conf_2026.cls" in miss_cls
        and br_b.get("compiled") is False
    )
    out_cases.append({"case": "w13_live_broken_cls_and_log_parser", "ok": ok_log, "detail": {"missing_cls": miss_cls, "compiled": br_b.get("compiled"), "root_errors": br_b.get("root_cause_errors", [])[:3], "parsed_counts": {k: len(v) for k, v in parsed.items()}}})
    return out_cases


def main() -> int:
    all_cases: list[dict[str, Any]] = []
    for fn in (stress_r01, stress_r03, stress_r10, stress_r14, stress_r15, stress_w02, stress_w04, stress_w08, stress_w09, stress_w13):
        all_cases.extend(fn())

    passed = sum(1 for c in all_cases if c["ok"])
    failed = [c for c in all_cases if not c["ok"]]
    print(f"Stress Benchmark Suite: {passed}/{len(all_cases)} PASSED")
    for c in all_cases:
        mark = "PASS" if c["ok"] else "FAIL"
        print(f"  [{mark}] {c['case']} -> {json.dumps(c['detail'], ensure_ascii=False)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
