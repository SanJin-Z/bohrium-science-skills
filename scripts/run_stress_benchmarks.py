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
            abs_qp = res.get("document", {}).get("abstract", "")
            fn_qp = res.get("footnotes", [])
            extra_ok = (
                len(res.get("sections", [])) >= 4
                and "phase transition. Here we identify" in abs_qp
                and len(res.get("references", [])) >= 20
                and not any("[1] Christian" in str(f.get("text", "")) for f in fn_qp)
            )
        elif tag == "r01_mat_bi2te3":
            affs_b = " ".join(res.get("document", {}).get("authors_affiliations", []))
            fig7 = [f for f in res.get("figures", []) if f.get("id") == "FIG_007"]
            fn_b = res.get("footnotes", [])
            extra_ok = (
                "Leonarde N. Rodrigues" in affs_b
                and "Bi_{2}Te_{3}" in title
                and bool(fig7) and len(fig7[0].get("caption", "")) >= 40
                and not any("Sample Description" in str(f.get("text", "")) for f in fn_b)
                and len(res.get("annotation_links", [])) >= 10
            )
        elif tag == "r01_zh_twocol":
            abs_zh = res.get("document", {}).get("abstract", "")
            aff_zh = res.get("document", {}).get("authors_affiliations", [])
            sec_h_zh = [s.get("heading", "") for s in res.get("sections", [])]
            extra_ok = (
                len(abs_zh) >= 80 and "神性世界观" in abs_zh
                and any("韩彩英" in a for a in aff_zh)
                and not any("第32" in a or "Vol" in a for a in aff_zh)
                and any("一" in h for h in sec_h_zh)
                and not any("2015 年12 月" in h or "13 世纪" in h for h in sec_h_zh)
            )
        elif tag == "r01_ocr_2up":
            abs_o = res.get("document", {}).get("abstract", "")
            pg0_o = json.loads((wrk / "pages.json").read_text(encoding="utf-8")).get("pages", [{}])[0].get("text", "")
            extra_ok = len(abs_o) >= 400 and "VICTOR CASTON" in pg0_o
        elif tag == "r01_bio_rna":
            extra_ok = len(res.get("document", {}).get("abstract", "")) >= 400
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
    for tag, pdf in [
        ("r03_quant_phys", BM / "arxiv_2611_34916" / "paper.pdf"),
        ("r03_mat_bi2te3", BM / "arxiv_2611_34847" / "paper.pdf"),
        ("r03_zh_twocol", BM / "local_zh_twocol.pdf"),
    ]:
        inp, wrk, out = prep(tag)
        wjson(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf)})
        rc1, _ = run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, _ = run_py(sk / "verify_translation.py", ["--case-json", str(inp / "case.json"), "--segments-json", str(wrk / "segments.json"), "--glossary", str(wrk / "glossary_draft.json"), "--result", str(out / "result.json")])
        segs = json.loads((wrk / "segments.json").read_text(encoding="utf-8"))
        gloss = json.loads((wrk / "glossary_draft.json").read_text(encoding="utf-8"))
        extra_ok = True
        if tag == "r03_mat_bi2te3":
            extra_ok = (
                len(gloss) >= 5
                and any("PARAMETRIZATION" in s["source_text"] for s in segs if s.get("is_heading"))
                and any(s.get("is_reference") for s in segs)
                and any(s["invariants"]["citations"] for s in segs)
            )
        elif tag == "r03_quant_phys":
            g_terms = {g["term"] for g in gloss} | {g["acronym"] for g in gloss if g["acronym"]}
            extra_ok = (
                "CRSS" in g_terms
                and not ({"Klaus Molmer", "Anjun Chu", "New Journal", "Science Advances"} & g_terms)
                and any("^{−2/3}" in s["source_text"] for s in segs)
                and any("CRSS and physical realizations" in s["section"] for s in segs)
            )
        elif tag == "r03_zh_twocol":
            zh_hdgs = " ".join(s["source_text"] for s in segs if s.get("is_heading"))
            g_terms = {g["term"] for g in gloss}
            extra_ok = (
                12 <= len(segs) <= 100
                and len(gloss) >= 4
                and "理性世界观" in g_terms
                and "一" in zh_hdgs and "二" in zh_hdgs
                and "2015 年12 月" not in zh_hdgs and "13 世纪" not in zh_hdgs
            )
        out_cases.append({"case": tag, "ok": rc1 == 0 and rc2 == 0 and len(segs) >= 10 and extra_ok, "detail": {"segs": len(segs), "gloss": len(gloss), "refs": sum(1 for s in segs if s.get("is_reference")), "extra_ok": extra_ok}})

    # Clean EN sub/sup equivalence (Bi_{2}Te_{3} -> Bi₂Te₃, ^{1,2} -> [1,2]) + ZH glossary strict enforcement
    inp_s, wrk_s, out_s = prep("r03_subsup_and_zh_strict_verify")
    wjson(inp_s / "case.json", {"case_id": "r03_sz"})
    segs_sz = [
        {"seg_id": "SEG_1", "page": 1, "section": "Intro", "source_text": "We measure Bi_{2}Te_{3} thin films at 300 K^{1,2}."},
        {"seg_id": "SEG_2", "page": 1, "section": "Abstract", "source_text": "理性世界观促进了近代科学兴起。"},
    ]
    gloss_sz = [
        {"term": "Bi2Te3", "acronym": "", "target_term": "Bi₂Te₃", "locked": True},
        {"term": "理性世界观", "acronym": "", "target_term": "rational worldview", "locked": True},
    ]
    wjson(wrk_s / "segs.json", segs_sz)
    wjson(wrk_s / "gloss.json", gloss_sz)
    wjson(out_s / "good.json", {
        "case_id": "r03_sz", "status": "completed", "sources": [{"path": "demo"}], "uncertainty": [], "change_records": [{"step": "tr"}],
        "glossary": gloss_sz,
        "bilingual_pairs": [
            {"seg_id": "SEG_1", "page": 1, "section": "Intro", "source_text": segs_sz[0]["source_text"], "target_text": "我们在 300 K 下测量了 Bi₂Te₃ 薄膜[1,2]。"},
            {"seg_id": "SEG_2", "page": 1, "section": "Abstract", "source_text": segs_sz[1]["source_text"], "target_text": "The rational worldview promoted the rise of modern science."},
        ],
    })
    rc_good, out_good = run_py(sk / "verify_translation.py", ["--case-json", str(inp_s / "case.json"), "--segments-json", str(wrk_s / "segs.json"), "--glossary", str(wrk_s / "gloss.json"), "--result", str(out_s / "good.json"), "--strict"])
    bad_zh = json.loads((out_s / "good.json").read_text(encoding="utf-8"))
    bad_zh["bilingual_pairs"][1]["target_text"] = "The rationalist outlook promoted the rise of modern science."
    wjson(out_s / "bad_zh.json", bad_zh)
    rc_bad_zh, out_bad_zh = run_py(sk / "verify_translation.py", ["--case-json", str(inp_s / "case.json"), "--segments-json", str(wrk_s / "segs.json"), "--glossary", str(wrk_s / "gloss.json"), "--result", str(out_s / "bad_zh.json"), "--strict"])
    out_cases.append({"case": "r03_subsup_and_zh_strict_verify", "ok": rc_good == 0 and rc_bad_zh != 0, "detail": {"rc_good": rc_good, "rc_bad_zh": rc_bad_zh}})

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

    # Single fabricated KP quote must fail verify_notes.py even if hit rate >= 0.85
    inp_f, wrk_f, out_f = prep("r10_single_fake_kp")
    (inp_f / "note_src.txt").write_text(
        "Section 1. We demonstrate that Bi2Te3 film improves thermoelectric conductivity by 42%.\n"
        "We also observe that annealing achieves stable carrier density across samples.\n"
        "Results indicate that thin films yield consistent ohmic behavior.\n",
        encoding="utf-8",
    )
    wjson(inp_f / "case.json", {"case_id": "r10_fk", "text_path": "note_src.txt"})
    run_py(sk / "structure_paper.py", ["--case-json", str(inp_f / "case.json"), "--work-dir", str(wrk_f), "--output-dir", str(out_f)])
    res_fk = json.loads((out_f / "result.json").read_text(encoding="utf-8"))
    while len(res_fk.get("knowledge_points", [])) < 7:
        res_fk.setdefault("knowledge_points", []).append({
            "kp_id": f"KP_X_{len(res_fk.get('knowledge_points', []))}",
            "concept_or_claim": "Annealing achieves stable carrier density",
            "section": "Opening",
            "page": 1,
            "evidence_quote": "We also observe that annealing achieves stable carrier density across samples.",
            "evidence_grade": "E1_explicit",
            "verification_mode": "machine_verifiable",
        })
    res_fk["knowledge_points"][0]["evidence_quote"] = "Totally fabricated sentence absent from every page."
    wjson(out_f / "bad_single.json", res_fk)
    rc_fk, out_fk = run_py(sk / "verify_notes.py", ["--case-json", str(inp_f / "case.json"), "--pages-json", str(wrk_f / "pages.json"), "--result", str(out_f / "bad_single.json")])
    out_cases.append({"case": "r10_single_fabricated_quote_blocked", "ok": rc_fk != 0 and "Ungrounded knowledge_point quote" in out_fk, "detail": {"rc": rc_fk}})
    return out_cases


def stress_r14() -> list[dict[str, Any]]:
    import time

    sk = SKILLS / "reading-14-nanopublication" / "scripts"
    tool = sk / "nanopub_tool.py"
    ver = sk / "verify_nanopub.py"
    out_cases: list[dict[str, Any]] = []

    # 1. Multi-discipline PDFs + Torture PDFs (ingest speed, A/B/C/X triage, negative gate)
    for tag, pdf, max_s, exp_status, exp_issue in [
        ("r14_quant_phys", BM / "arxiv_2611_34916" / "paper.pdf", 15.0, "in_progress", None),
        ("r14_bio_rna", BM / "arxiv_2611_33812" / "paper.pdf", 15.0, "in_progress", None),
        ("r14_mat_bi2te3", BM / "arxiv_2611_34847" / "paper.pdf", 15.0, "in_progress", None),
        ("r14_zh_twocol", BM / "local_zh_twocol.pdf", 15.0, "in_progress", None),
        ("r14_ocr_2up", BM / "local_ocr_2up.pdf", 15.0, "in_progress", None),
        ("r14_torture_encrypted", BM / "torture" / "encrypted_locked.pdf", 15.0, "partial", "encrypted_pdf"),
        ("r14_torture_garbled", BM / "torture" / "garbled_mojibake.pdf", 15.0, "partial", "garbled_or_mojibake_text"),
        ("r14_torture_image", BM / "torture" / "true_image_only_scan.pdf", 60.0, None, "low_text_or_scanned_page"),
    ]:
        inp, wrk, out = prep(tag)
        wjson(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf)})
        t0 = time.monotonic()
        rc_ing, msg_ing = run_py(tool, ["ingest", "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        dt = time.monotonic() - t0
        res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        rc_neg, _ = run_py(ver, ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--result", str(out / "result.json"), "--strict"])
        issues = {u.get("issue") for u in res.get("uncertainty", [])}
        status_ok = (res.get("status") == ("in_progress" if "ocr_derived" in issues else "partial")) if exp_status is None else (res.get("status") == exp_status)
        ok = (
            rc_ing == 0
            and dt <= max_s
            and "Traceback" not in msg_ing
            and status_ok
            and (rc_neg != 0 if res.get("status") == "in_progress" else True)
            and (exp_issue is None or exp_issue in issues or "ocr_derived" in issues)
        )
        out_cases.append({"case": tag, "ok": ok, "detail": {"sec": round(dt, 2), "status": res.get("status"), "neg_blocked": rc_neg != 0, "issues": sorted(issues)}})

    # 2. End-to-end Mock-LLM contrast split + JATS paragraph_id + Mode B custom contract
    inp, wrk, out = prep("r14_e2e_contrast_jats")
    (inp / "manifest.json").write_text(json.dumps({
        "papers": [{"source_id": "S_chem", "doi": "10.1000/chem1", "title": "Kinetic Assay", "authors": "A. Chemist", "file": "chem.json"}]
    }), encoding="utf-8")
    (inp / "chem.json").write_text(json.dumps({
        "paragraphs": [{"paragraph_id": "sec3_p2", "section": "3.2 Kinetic Assays", "text": "Under 300 K and pH 7.4, Compound A inhibits Enzyme B by 64%, whereas Smith et al. (2019) showed that Analog C does not inhibit Enzyme B."}]
    }), encoding="utf-8")
    wjson(inp / "case.json", {"case_id": "r14_cc", "manifest_path": "manifest.json", "output_contract": {"case_id": "", "nanopubs": [], "pubinfo": {}, "conflicts": [], "summary": "", "status": "", "sources": [], "uncertainty": [], "change_records": []}})
    rc1, _ = run_py(tool, ["ingest", "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    wjson(wrk / "draft_nanopubs.json", {
        "case_id": "r14_cc",
        "nanopubs": [
            {"id": "NP_001", "unit_id": "U001", "quote_hint": "Under 300 K and pH 7.4, Compound A inhibits Enzyme B by 64%", "assertion": {"subject": "Compound A", "predicate": "inhibits", "canonical_relation": "inhibits", "object": "Enzyme B activity by 64%", "conditions": "300 K, pH 7.4", "polarity": "positive"}, "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit"},
            {"id": "NP_002", "unit_id": "U001", "quote_hint": "Smith et al. (2019) showed that Analog C does not inhibit Enzyme B.", "assertion": {"subject": "Analog C", "predicate": "inhibit", "canonical_relation": "inhibits", "object": "Enzyme B activity", "conditions": "300 K, pH 7.4", "polarity": "negative"}, "owner": "Smith et al. (2019)", "reported_by": "paper_authors", "transmission": "secondary", "evidence_level": "E3_secondary_reported"},
        ],
        "output_contract_answers": {"conflicts": [], "summary": "Split direct inhibition from secondary null result under 300 K, pH 7.4."},
    })
    rc2, _ = run_py(tool, ["export", "--draft", str(wrk / "draft_nanopubs.json"), "--index", str(wrk / "corpus_index.json"), "--case-json", str(inp / "case.json"), "--output-dir", str(out), "--status", "completed"])
    rc3, _ = run_py(ver, ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--jsonld", str(out / "nanopubs.jsonld"), "--trig", str(out / "nanopubs.trig"), "--result", str(out / "result.json"), "--strict"])
    res_cc = json.loads((out / "result.json").read_text(encoding="utf-8"))
    no_fake_pg = all("page" not in n.get("provenance", {}) and n.get("provenance", {}).get("paragraph_id") == "sec3_p2" for n in res_cc.get("nanopubs", []))
    out_cases.append({"case": "r14_jats_contrast_empty_conflicts_ok", "ok": rc1 == 0 and rc2 == 0 and rc3 == 0 and no_fake_pg and len(res_cc.get("nanopubs", [])) == 2, "detail": {"rc": [rc1, rc2, rc3], "no_fake_page": no_fake_pg}})

    # 3. Red-Blue Verifier Matrix (Bad MUST FAIL + Boundary Good MUST PASS)
    inp_v, wrk_v, out_v = prep("r14_red_blue")
    wjson(inp_v / "case.json", {"case_id": "r14_rb"})
    wjson(wrk_v / "idx.json", {
        "paper_meta": {"S1": {"location_type": "pdf_page"}, "S2": {"location_type": "paragraph_id"}},
        "units": [
            {"unit_id": "U001", "source_id": "S1", "location_type": "pdf_page", "page": 1, "section": "Results", "text": "Unlike Method X which fails to converge, Bi2Te3 achieves 1.25×10−3 S/m and 94.2% efficiency under argon."},
            {"unit_id": "U002", "source_id": "S2", "location_type": "paragraph_id", "paragraph_id": "p_9", "section": "Results", "text": "Catalyst Y converts 80% CO2 at 400 K."},
        ],
    })
    good_np = {
        "id": "NP_1",
        "assertion": {"subject": "Bi2Te3", "predicate": "achieves", "canonical_relation": "achieves", "object": "94.2% efficiency", "conditions": "under argon", "polarity": "positive"},
        "provenance": {"unit_id": "U001", "source_id": "S1", "location_type": "pdf_page", "page": 1, "section": "Results", "evidence_quote": "Unlike Method X which fails to converge, Bi₂Te₃ achieves 1.25×10−3 S/m ... 94.2% efficiency under argon.", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit", "confidence": 0.92, "confidence_basis": "Verbatim result."},
        "pubinfo": {"paper_title": "Demo", "authors": "A. Author", "year": "2026", "version": "v1", "identifier": "doi:10.1/d", "source_file": "d.pdf", "source_id": "S1"},
    }
    good_res = {"case_id": "r14_rb", "status": "completed", "sources": [{"source_id": "S1"}], "uncertainty": [], "change_records": [{"step": "x"}], "nanopubs": [good_np]}
    wjson(out_v / "good_r.json", good_res)
    wjson(out_v / "good_ld.json", {"@context": {}, "@graph": [good_np]})
    rc_good_edge, out_ge = run_py(ver, ["--case-json", str(inp_v / "case.json"), "--index", str(wrk_v / "idx.json"), "--jsonld", str(out_v / "good_ld.json"), "--result", str(out_v / "good_r.json"), "--strict"])

    bad_checks = []
    # Bad 1: numeric hallucination (99.8% not in U001)
    b1 = json.loads(json.dumps(good_res))
    b1["nanopubs"][0]["assertion"]["object"] = "99.8% efficiency"
    wjson(out_v / "b1.json", b1); wjson(out_v / "b1_ld.json", {"@context": {}, "@graph": b1["nanopubs"]})
    rc_b1, _ = run_py(ver, ["--case-json", str(inp_v / "case.json"), "--index", str(wrk_v / "idx.json"), "--jsonld", str(out_v / "b1_ld.json"), "--result", str(out_v / "b1.json"), "--strict"])
    bad_checks.append(("numeric_hallucination", rc_b1 != 0))
    # Bad 2: JATS fabricated page=1
    b2 = json.loads(json.dumps(good_res))
    b2["nanopubs"][0]["provenance"].update({"unit_id": "U002", "source_id": "S2", "location_type": "paragraph_id", "paragraph_id": "p_9", "page": 1, "evidence_quote": "Catalyst Y converts 80% CO2 at 400 K."})
    b2["nanopubs"][0]["assertion"]["object"] = "80% CO2 conversion"
    wjson(out_v / "b2.json", b2); wjson(out_v / "b2_ld.json", {"@context": {}, "@graph": b2["nanopubs"]})
    rc_b2, _ = run_py(ver, ["--case-json", str(inp_v / "case.json"), "--index", str(wrk_v / "idx.json"), "--jsonld", str(out_v / "b2_ld.json"), "--result", str(out_v / "b2.json"), "--strict"])
    bad_checks.append(("jats_fake_page", rc_b2 != 0))
    # Bad 3: secondary with paper_authors
    b3 = json.loads(json.dumps(good_res))
    b3["nanopubs"][0]["provenance"]["transmission"] = "secondary"
    wjson(out_v / "b3.json", b3); wjson(out_v / "b3_ld.json", {"@context": {}, "@graph": b3["nanopubs"]})
    rc_b3, _ = run_py(ver, ["--case-json", str(inp_v / "case.json"), "--index", str(wrk_v / "idx.json"), "--jsonld", str(out_v / "b3_ld.json"), "--result", str(out_v / "b3.json"), "--strict"])
    bad_checks.append(("secondary_bad_owner", rc_b3 != 0))
    # Bad 4: E4_speculative with high confidence 0.95
    b4 = json.loads(json.dumps(good_res))
    b4["nanopubs"][0]["provenance"]["evidence_level"] = "E4_speculative"
    b4["nanopubs"][0]["provenance"]["confidence"] = 0.95
    wjson(out_v / "b4.json", b4); wjson(out_v / "b4_ld.json", {"@context": {}, "@graph": b4["nanopubs"]})
    rc_b4, _ = run_py(ver, ["--case-json", str(inp_v / "case.json"), "--index", str(wrk_v / "idx.json"), "--jsonld", str(out_v / "b4_ld.json"), "--result", str(out_v / "b4.json"), "--strict"])
    bad_checks.append(("speculative_high_conf", rc_b4 != 0))

    out_cases.append({
        "case": "r14_red_blue_verifier_matrix",
        "ok": rc_good_edge == 0 and all(ok for _, ok in bad_checks),
        "detail": {"good_boundary_rc": rc_good_edge, "good_tail": out_ge[-120:], "bad_blocked": bad_checks},
    })
    return out_cases


def stress_r15() -> list[dict[str, Any]]:
    import time
    import xml.etree.ElementTree as ET

    sk = SKILLS / "reading-15-knowledge-graph" / "scripts"
    tool = sk / "kg_tool.py"
    ver = sk / "verify_kg.py"
    out_cases: list[dict[str, Any]] = []

    # 1. Dual-Paper JATS + corpus-manifest.json + material.json dedup + secondary-publisher.xml formula diff + Radar + Non-Merge + 3 Real Queries + GraphML + Incremental Merge
    inp, wrk, out = prep("r15_jats_xml_dual")
    wjson(inp / "corpus-manifest.json", {
        "papers": [
            {"source_id": "paper_primary", "doi": "10.1000/p1", "title": "Inductive Graph Representations", "authors": "W. Hamilton", "file": "primary-material.json"},
            {"source_id": "paper_secondary", "doi": "10.1000/p2", "title": "Low-Label Graph Regimes & BERT Signal Testing", "authors": "J. Doe", "file": "secondary-material.json", "xml_path": "secondary-publisher.xml"},
        ]
    })
    wjson(inp / "primary-material.json", {
        "paragraphs": [
            {"paragraph_id": "p1_s1", "section": "Experiments", "text": "GraphSAGE outperforms GCN on PPI benchmarks. Bit Error Rate Tester (BERT) measures signal noise at 300 K."}
        ]
    })
    wjson(inp / "secondary-material.json", {
        "paragraphs": [
            {"paragraph_id": "p2_s4", "section": "Results", "text": "GCN outperforms GraphSAGE on Cora under low-label regimes at 103 samples. Bidirectional Encoder Representations from Transformers (BERT) improves GLUE."}
        ]
    })
    (inp / "secondary-publisher.xml").write_text(
        '<article><body><sec><title>Results</title><p id="p2_s4">GCN outperforms GraphSAGE on Cora under low-label regimes at 10<sup>3</sup> samples. Bidirectional Encoder Representations from Transformers (BERT) improves GLUE.</p></sec></body></article>',
        encoding="utf-8",
    )
    # Duplicate combined file that MUST NOT be double-counted
    wjson(inp / "material.json", {"paragraphs": [{"paragraph_id": "dup", "text": "Should never be ingested alongside primary/secondary"}]})
    wjson(inp / "case.json", {"case_id": "r15_jats", "output_contract": {"case_id": "", "nodes": [], "edges": [], "queries": [], "merge_records": [], "non_merge_records": [], "homonym_conflicts": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})

    rc_i, msg_i = run_py(tool, ["ingest", "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc_neg, _ = run_py(ver, ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--kg", str(out / "result.json"), "--result", str(out / "result.json"), "--strict"])
    pack_txt = (wrk / "reading_pack.md").read_text(encoding="utf-8") if (wrk / "reading_pack.md").is_file() else ""
    idx_data = json.loads((wrk / "corpus_index.json").read_text(encoding="utf-8")) if (wrk / "corpus_index.json").is_file() else {}
    xml_note_ok = "[XML_FORMULA_NOTE:" in pack_txt and "10^{3}" in pack_txt
    dedup_ok = len(idx_data.get("sources", [])) == 2

    # Mock-LLM per-paper compact drafts (S1 & S2)
    wjson(wrk / "kg_S1.json", {
        "source_id": "paper_primary",
        "nodes": [
            {"id": "P1_N1", "label": "GraphSAGE", "entity_type": "method", "aliases": ["GraphSAGE"], "unit_id": "U001"},
            {"id": "P1_N2", "label": "GCN", "entity_type": "method", "aliases": ["GCN"], "unit_id": "U001"},
            {"id": "P1_N3", "label": "Bit Error Rate Tester (BERT)", "entity_type": "method", "aliases": ["BERT"], "unit_id": "U001"},
        ],
        "edges": [
            {"source": "P1_N1", "target": "P1_N2", "relation": "outperforms", "conditions": "on PPI benchmarks", "attribution": "author_claim", "unit_id": "U001", "quote_hint": "GraphSAGE outperforms GCN on PPI benchmarks"},
            {"source": "P1_N3", "target": "P1_N1", "relation": "compares", "conditions": "300 K", "attribution": "author_claim", "unit_id": "U001", "quote_hint": "Bit Error Rate Tester (BERT) measures signal noise at 300 K."},
        ],
    })
    wjson(wrk / "kg_S2.json", {
        "source_id": "paper_secondary",
        "nodes": [
            {"id": "P2_N1", "label": "GraphSAGE", "entity_type": "method", "aliases": ["GraphSAGE"], "unit_id": "U002"},
            {"id": "P2_N2", "label": "GCN", "entity_type": "method", "aliases": ["GCN"], "unit_id": "U002"},
            {"id": "P2_N3", "label": "Bidirectional Encoder Representations from Transformers (BERT)", "entity_type": "method", "aliases": ["BERT"], "unit_id": "U002"},
        ],
        "edges": [
            {"source": "P2_N2", "target": "P2_N1", "relation": "outperforms", "conditions": "on Cora under low-label regimes at 103 samples", "attribution": "author_claim", "unit_id": "U002", "quote_hint": "GCN outperforms GraphSAGE on Cora under low-label regimes at 103 samples."},
        ],
        "homonym_conflicts": [{"acronym": "BERT", "nodes": ["Bit Error Rate Tester (BERT)", "Bidirectional Encoder Representations from Transformers (BERT)"], "rationale": "Signal tester vs language model."}],
    })
    rc_aud, m_aud = run_py(tool, ["merge", "--base", str(wrk / "kg_S1.json"), "--incoming", str(wrk / "kg_S2.json"), "--index", str(wrk / "corpus_index.json"), "--audit"])
    aud_obj = json.loads(m_aud) if m_aud.strip().startswith("{") else {}
    radar_ok = bool(aud_obj.get("homonym_candidates")) and bool(aud_obj.get("conflict_candidates"))

    wjson(wrk / "merge_decisions.json", {
        "merge_records": [
            {"labels_or_ids": ["P1_N1", "P2_N1"], "canonical_label": "GraphSAGE", "entity_type": "method", "rationale": "Same GNN architecture.", "evidence_units": ["U001", "U002"]},
            {"labels_or_ids": ["P1_N2", "P2_N2"], "canonical_label": "GCN", "entity_type": "method", "rationale": "Same GNN baseline.", "evidence_units": ["U001", "U002"]},
        ],
        "non_merge_records": [
            {"labels_or_ids": ["P1_N3", "P2_N3"], "shared_term": "BERT", "reason": "homonym_conflict", "rationale": "Bit Error Rate Tester vs Transformer LM."},
        ],
    })
    rc_mrg, _ = run_py(tool, ["merge", "--base", str(wrk / "kg_S1.json"), "--incoming", str(wrk / "kg_S2.json"), "--decisions", str(wrk / "merge_decisions.json"), "--index", str(wrk / "corpus_index.json"), "--out", str(out / "knowledge_graph.json")])
    wjson(wrk / "qspec.json", [
        {"query_id": "Q1", "question": "GraphSAGE neighborhood?", "op": "neighbors", "node": "GraphSAGE", "hops": 1},
        {"query_id": "Q2", "question": "Cross-paper bridges & non-merges?", "op": "cross-paper-bridge"},
        {"query_id": "Q3", "question": "Conflicts and homonyms?", "op": "conflicts"},
    ])
    rc_q, _ = run_py(tool, ["query", "--kg", str(out / "knowledge_graph.json"), "--spec", str(wrk / "qspec.json"), "--update-kg"])
    rc_e, _ = run_py(tool, ["export", "--kg", str(out / "knowledge_graph.json"), "--case-json", str(inp / "case.json"), "--output-dir", str(out), "--status", "completed"])
    rc_v, msg_v = run_py(ver, ["--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--kg", str(out / "knowledge_graph.json"), "--result", str(out / "result.json"), "--graphml", str(out / "knowledge_graph.graphml"), "--strict"])
    gml_valid = (out / "knowledge_graph.graphml").is_file() and ET.parse(str(out / "knowledge_graph.graphml")).getroot() is not None

    # Incremental ID preservation merge check on top of knowledge_graph.json
    kg_before = json.loads((out / "knowledge_graph.json").read_text(encoding="utf-8"))
    orig_ids = {n["label"]: n["id"] for n in kg_before.get("nodes", [])}
    wjson(wrk / "kg_S3.json", {
        "source_id": "paper_primary",
        "nodes": [{"id": "P3_N1", "label": "PPI", "entity_type": "dataset_or_benchmark", "unit_id": "U001"}],
        "edges": [{"source": "GraphSAGE", "target": "PPI", "relation": "evaluated_on", "conditions": "PPI", "unit_id": "U001", "quote_hint": "GraphSAGE outperforms GCN on PPI benchmarks."}],
    })
    rc_inc, _ = run_py(tool, ["merge", "--base", str(out / "knowledge_graph.json"), "--incoming", str(wrk / "kg_S3.json"), "--index", str(wrk / "corpus_index.json"), "--out", str(out / "kg_inc.json")])
    kg_after = json.loads((out / "kg_inc.json").read_text(encoding="utf-8")) if (out / "kg_inc.json").is_file() else {}
    ids_after = {n["label"]: n["id"] for n in kg_after.get("nodes", [])}
    id_preserved = all(ids_after.get(k) == v for k, v in orig_ids.items())

    out_cases.append({
        "case": "r15_dual_jats_xml_radar_queries_inc_merge",
        "ok": rc_i == 0 and rc_neg != 0 and xml_note_ok and dedup_ok and rc_aud == 0 and radar_ok and rc_mrg == 0 and rc_q == 0 and rc_e == 0 and rc_v == 0 and gml_valid and rc_inc == 0 and id_preserved,
        "detail": {"xml_note_ok": xml_note_ok, "dedup_ok": dedup_ok, "radar_ok": radar_ok, "verify_rc": rc_v, "id_preserved": id_preserved, "verify_tail": msg_v[-180:]},
    })

    # 2. Real PDFs + Torture PDFs ingest check
    for tag, pdf, exp_status in [
        ("r15_cs_attn", BM / "arxiv_1706_03762" / "paper.pdf", "in_progress"),
        ("r15_zh_twocol", BM / "local_zh_twocol.pdf", "in_progress"),
        ("r15_torture_encrypted", BM / "torture" / "encrypted_locked.pdf", "partial"),
        ("r15_torture_garbled", BM / "torture" / "garbled_mojibake.pdf", "partial"),
    ]:
        in_p, w_p, o_p = prep(tag)
        wjson(in_p / "case.json", {"case_id": tag, "pdf_path": str(pdf)})
        t0 = time.monotonic()
        rc_p, msg_p = run_py(tool, ["ingest", "--case-json", str(in_p / "case.json"), "--work-dir", str(w_p), "--output-dir", str(o_p)])
        dt = time.monotonic() - t0
        res_p = json.loads((o_p / "result.json").read_text(encoding="utf-8"))
        out_cases.append({"case": tag, "ok": rc_p == 0 and dt <= 15.0 and "Traceback" not in msg_p and res_p.get("status") == exp_status, "detail": {"sec": round(dt, 2), "status": res_p.get("status")}})

    # Missing source check
    in_m, w_m, o_m = prep("r15_missing")
    wjson(in_m / "case.json", {"case_id": "r15_miss", "pdf_path": "does_not_exist.pdf"})
    rc_ms, _ = run_py(tool, ["ingest", "--case-json", str(in_m / "case.json"), "--work-dir", str(w_m), "--output-dir", str(o_m)])
    res_ms = json.loads((o_m / "result.json").read_text(encoding="utf-8"))
    out_cases.append({"case": "r15_missing_source", "ok": rc_ms == 1 and res_ms.get("status") == "failed", "detail": {"rc": rc_ms, "status": res_ms.get("status")}})

    # 3. Red-Blue Verifier Matrix (#5)
    inp_rb, wrk_rb, out_rb = prep("r15_red_blue")
    wjson(inp_rb / "case.json", {"case_id": "r15_rb"})
    wjson(wrk_rb / "idx.json", {
        "paper_meta": {"S1": {"location_type": "paragraph_id"}, "S2": {"location_type": "paragraph_id"}},
        "units": [
            {"unit_id": "U001", "source_id": "S1", "location_type": "paragraph_id", "paragraph_id": "p1", "section": "S1", "text": "SC achieves 92.4% yield at 300 K."},
            {"unit_id": "U002", "source_id": "S2", "location_type": "paragraph_id", "paragraph_id": "p2", "section": "S2", "text": "SC achieves 41.0% yield at 500 K."},
        ],
    })
    good_kg_rb = {
        "case_id": "r15_rb", "status": "completed",
        "sources": [{"source_id": "S1", "doi": "10.1/a", "title": "Paper One"}, {"source_id": "S2", "doi": "10.1/b", "title": "Paper Two"}],
        "uncertainty": [], "change_records": [{"step": "rb"}],
        "nodes": [
            {"id": "N_001", "label": "SC", "entity_type": "material", "provenance": [{"unit_id": "U001", "source_id": "S1", "location_type": "paragraph_id", "paragraph_id": "p1", "evidence_snippet": "SC achieves 92.4% yield at 300 K."}]},
            {"id": "N_002", "label": "SC", "entity_type": "material", "provenance": [{"unit_id": "U002", "source_id": "S2", "location_type": "paragraph_id", "paragraph_id": "p2", "evidence_snippet": "SC achieves 41.0% yield at 500 K."}]},
        ],
        "edges": [
            {"id": "E_001", "source": "N_001", "target": "N_002", "relation": "compares", "conditions": "300 K vs 500 K", "provenance": {"unit_id": "U001", "source_id": "S1", "location_type": "paragraph_id", "paragraph_id": "p1", "evidence_snippet": "SC achieves 92.4% yield at 300 K."}},
            {"id": "E_002", "source": "N_002", "target": "N_001", "relation": "compares", "conditions": "500 K vs 300 K", "provenance": {"unit_id": "U002", "source_id": "S2", "location_type": "paragraph_id", "paragraph_id": "p2", "evidence_snippet": "SC achieves 41.0% yield at 500 K."}},
        ],
        "non_merge_records": [{"labels_or_ids": ["N_001", "N_002"], "shared_term": "SC", "reason": "different_sample", "rationale": "Distinct thermal conditions 300 K vs 500 K."}],
        "queries": [
            {"query_id": "Q1", "question": "N_001?", "op": "neighbors", "status": "answered", "matched_node_ids": ["N_001"], "matched_edges": [{"id": "E_001", "source": "N_001", "target": "N_002"}]},
            {"query_id": "Q2", "question": "Bridge?", "op": "cross-paper-bridge", "status": "answered", "matched_node_ids": ["N_001", "N_002"], "matched_edges": [{"id": "E_002", "source": "N_002", "target": "N_001"}]},
            {"query_id": "Q3", "question": "Empty?", "op": "conflicts", "status": "no_matching_relations_reported", "matched_node_ids": [], "matched_edges": []},
        ],
    }
    wjson(out_rb / "gk.json", good_kg_rb)
    rc_g_nonmerge, msg_gnm = run_py(ver, ["--case-json", str(inp_rb / "case.json"), "--index", str(wrk_rb / "idx.json"), "--kg", str(out_rb / "gk.json"), "--result", str(out_rb / "gk.json"), "--strict"])

    bad5 = []
    # Bad A: undocumented duplicate label
    bA = json.loads(json.dumps(good_kg_rb)); bA["non_merge_records"] = []; bA["merge_records"] = [{"kept_id": "N_X"}]
    wjson(out_rb / "bA.json", bA)
    bad5.append(("undoc_dup_label", run_py(ver, ["--case-json", str(inp_rb / "case.json"), "--index", str(wrk_rb / "idx.json"), "--kg", str(out_rb / "bA.json"), "--result", str(out_rb / "bA.json"), "--strict"])[0] != 0))
    # Bad B: duplicated DOI across S1 & S2
    bB = json.loads(json.dumps(good_kg_rb)); bB["sources"][1]["doi"] = "10.1/a"
    wjson(out_rb / "bB.json", bB)
    bad5.append(("dup_doi_contam", run_py(ver, ["--case-json", str(inp_rb / "case.json"), "--index", str(wrk_rb / "idx.json"), "--kg", str(out_rb / "bB.json"), "--result", str(out_rb / "bB.json"), "--strict"])[0] != 0))
    # Bad C: Paper 2 missing from edges
    bC = json.loads(json.dumps(good_kg_rb)); bC["edges"] = [bC["edges"][0]]; bC["queries"][1]["matched_edges"] = []
    wjson(out_rb / "bC.json", bC)
    bad5.append(("missing_paper2_edges", run_py(ver, ["--case-json", str(inp_rb / "case.json"), "--index", str(wrk_rb / "idx.json"), "--kg", str(out_rb / "bC.json"), "--result", str(out_rb / "bC.json"), "--strict"])[0] != 0))
    # Bad D: JATS fake page=1 + numeric hallucination
    bD = json.loads(json.dumps(good_kg_rb)); bD["edges"][0]["conditions"] = "at 999 K"; bD["edges"][0]["provenance"]["page"] = 1
    wjson(out_rb / "bD.json", bD)
    bad5.append(("jats_page_and_num_halluc", run_py(ver, ["--case-json", str(inp_rb / "case.json"), "--index", str(wrk_rb / "idx.json"), "--kg", str(out_rb / "bD.json"), "--result", str(out_rb / "bD.json"), "--strict"])[0] != 0))
    # Bad E: empty shell queries (only 1 non-empty)
    bE = json.loads(json.dumps(good_kg_rb)); bE["queries"][1]["matched_node_ids"] = []; bE["queries"][1]["matched_edges"] = []
    wjson(out_rb / "bE.json", bE)
    bad5.append(("shell_queries_blocked", run_py(ver, ["--case-json", str(inp_rb / "case.json"), "--index", str(wrk_rb / "idx.json"), "--kg", str(out_rb / "bE.json"), "--result", str(out_rb / "bE.json"), "--strict"])[0] != 0))

    out_cases.append({
        "case": "r15_red_blue_verifier_matrix",
        "ok": rc_g_nonmerge == 0 and all(ok for _, ok in bad5),
        "detail": {"documented_non_merge_rc": rc_g_nonmerge, "good_tail": msg_gnm[-120:], "bad_blocked": bad5},
    })
    return out_cases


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
    ok_mis = rc_mis != 0 and any(m.get("parameter") == "batch_size" and (m.get("table_value") == "32" or "32" in m.get("table_values", [])) and m.get("prose_value") == "64" for m in mismatches)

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
    # Nested sections/intro.tex project build verification
    inp_n, wrk_n, out_n = prep("w13_nested_sections")
    (inp_n / "sections").mkdir(parents=True, exist_ok=True)
    (inp_n / "sections" / "intro.tex").write_text("\\section{Nested Intro}\\label{sec:n_intro}\nCompiled from nested subdirectory.\n", encoding="utf-8")
    (inp_n / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\input{sections/intro}\nSee Section~\\ref{sec:n_intro}.\n\\end{document}\n", encoding="utf-8")
    wjson(inp_n / "case.json", {"case_id": "w13_nested"})
    rc_nl, _ = run_py(sk / "latex_build_audit.py", ["--case-json", str(inp_n / "case.json"), "--input-dir", str(inp_n), "--work-dir", str(wrk_n), "--output-dir", str(out_n)])
    rc_nv, _ = run_py(sk / "verify_latex.py", ["--case-json", str(inp_n / "case.json"), "--audit", str(wrk_n / "latex_audit.json"), "--result", str(out_n / "result.json")])
    res_n = json.loads((out_n / "result.json").read_text(encoding="utf-8"))
    ok_nested = rc_nl == 0 and rc_nv == 0 and res_n.get("build_result", {}).get("compiled") is True
    out_cases.append({"case": "w13_nested_sections_build", "ok": ok_nested, "detail": {"compiled": res_n.get("build_result", {}).get("compiled")}})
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
