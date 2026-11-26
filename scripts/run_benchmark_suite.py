#!/usr/bin/env python3
"""Dual-track (positive real-world + negative adversarial) benchmark suite for all 10 Skills."""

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
RUN_DIR = BM / "_runs"


def run_py(script: Path, args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "-B", str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def prep_case_dir(name: str) -> tuple[Path, Path, Path]:
    d = RUN_DIR / name
    if d.exists():
        shutil.rmtree(d)
    inp, wrk, out = d / "input", d / "work", d / "output"
    inp.mkdir(parents=True)
    wrk.mkdir(parents=True)
    out.mkdir(parents=True)
    return inp, wrk, out


def write_json(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def test_r01() -> list[dict[str, Any]]:
    results = []
    sk = SKILLS / "reading-01-doc-parsing" / "scripts"
    for tag, pdf in [
        ("r01_arxiv_bert", BM / "arxiv_1810_04805" / "paper.pdf"),
        ("r01_arxiv_attn", BM / "arxiv_1706_03762" / "paper.pdf"),
        ("r01_zh_twocol", BM / "local_zh_twocol.pdf"),
        ("r01_ocr_2up", BM / "local_ocr_2up.pdf"),
    ]:
        inp, wrk, out = prep_case_dir(tag)
        write_json(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf), "output_contract": {"case_id": "", "document": {}, "sections": [], "tables": [], "equations": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        rc1, _ = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
        rc2, _ = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc3, out3 = run_py(sk / "verify_result.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "result.json")])
        res_obj = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
        results.append({
            "case": tag,
            "ok": rc1 == 0 and rc2 == 0 and rc3 == 0,
            "detail": {
                "title": res_obj.get("document", {}).get("title", "")[:70],
                "layout": res_obj.get("document", {}).get("layout_type"),
                "pages": res_obj.get("document", {}).get("page_count"),
                "sections": len(res_obj.get("sections", [])),
                "tables": len(res_obj.get("tables", [])),
                "equations": len(res_obj.get("equations", [])),
                "verify": out3[-180:],
            },
        })

    # Negative: 0-byte corrupted PDF must fail cleanly (not traceback)
    inp, wrk, out = prep_case_dir("r01_neg_corrupt")
    (inp / "bad.pdf").write_bytes(b"")
    write_json(inp / "case.json", {"case_id": "r01_neg_corrupt", "pdf_path": "bad.pdf"})
    rc1, msg1 = run_py(sk / "inspect_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk)])
    rc2, msg2 = run_py(sk / "extract_pdf.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    res_obj = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
    ok_corrupt = (rc1 == 0) and (rc2 != 0) and (res_obj.get("status") == "failed") and ("Traceback" not in msg1 + msg2)
    results.append({"case": "r01_neg_corrupt_graceful", "ok": ok_corrupt, "detail": {"status": res_obj.get("status"), "rc1": rc1, "rc2": rc2}})
    return results


def test_r03() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-03-translation" / "scripts"
    inp, wrk, out = prep_case_dir("r03_arxiv_attn")
    write_json(inp / "case.json", {"case_id": "r03_attn", "pdf_path": str(BM / "arxiv_1706_03762" / "paper.pdf")})
    rc1, _ = run_py(sk / "segment_and_glossary.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, _ = run_py(sk / "verify_translation.py", ["--case-json", str(inp / "case.json"), "--segments-json", str(wrk / "segments.json"), "--glossary", str(wrk / "glossary_draft.json"), "--result", str(out / "result.json")])

    # Adversarial: dropped 28.4, dropped [1], flipped negation, violated glossary under --strict
    adv_res = {
        "case_id": "r03_adv",
        "status": "completed",
        "sources": [{"path": "demo"}],
        "uncertainty": [],
        "change_records": [{"step": "adv"}],
        "glossary": [{"term": "Multi-Head Attention", "acronym": "MHA", "target_term": "多头注意力", "locked": True}],
        "bilingual_pairs": [
            {
                "seg_id": "SEG_001",
                "page": 1,
                "section": "Results",
                "source_text": "Multi-Head Attention achieves 28.4 BLEU and does not require recurrence [1].",
                "target_text": "注意机制达到了较高的BLEU分数并且需要循环结构。",
            }
        ],
    }
    adv_path = out / "adv_result.json"
    write_json(adv_path, adv_res)
    write_json(inp / "adv_case.json", {"case_id": "r03_adv"})
    write_json(wrk / "adv_segs.json", [{"seg_id": "SEG_001"}])
    write_json(wrk / "adv_gloss.json", adv_res["glossary"])
    rc_adv, out_adv = run_py(sk / "verify_translation.py", ["--case-json", str(inp / "adv_case.json"), "--segments-json", str(wrk / "adv_segs.json"), "--glossary", str(wrk / "adv_gloss.json"), "--result", str(adv_path), "--strict"])
    adv_rep = json.loads(out_adv) if out_adv.startswith("{") else {}
    adv_caught = (rc_adv != 0) and bool(adv_rep.get("invariant_issues")) and bool(adv_rep.get("glossary_issues"))
    return [
        {"case": "r03_arxiv_attn_pos", "ok": rc1 == 0 and rc2 == 0, "detail": {"segs": len(json.loads((wrk / "segments.json").read_text()))}},
        {"case": "r03_adv_strict_catch", "ok": adv_caught, "detail": {"rc": rc_adv, "invariants": len(adv_rep.get("invariant_issues", [])), "glossary": len(adv_rep.get("glossary_issues", []))}},
    ]


def test_r10() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-10-structured-notes" / "scripts"
    out_list = []
    for tag, pdf in [("r10_arxiv_bert", BM / "arxiv_1810_04805" / "paper.pdf"), ("r10_zh_twocol", BM / "local_zh_twocol.pdf")]:
        inp, wrk, out = prep_case_dir(tag)
        write_json(inp / "case.json", {"case_id": tag, "pdf_path": str(pdf)})
        rc1, _ = run_py(sk / "structure_paper.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        rc2, out2 = run_py(sk / "verify_notes.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "result.json")])
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        out_list.append({
            "case": tag,
            "ok": rc1 == 0 and rc2 == 0,
            "detail": {"sections": len(res.get("section_notes", [])), "kps": len(res.get("knowledge_points", [])), "data_slot": res.get("paper_card", {}).get("data_and_materials", "")[:70]},
        })
    return out_list


def test_r14() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-14-nanopublication" / "scripts"
    inp, wrk, out = prep_case_dir("r14_arxiv_bert")
    write_json(inp / "case.json", {"case_id": "r14_bert", "pdf_path": str(BM / "arxiv_1810_04805" / "paper.pdf")})
    rc1, _ = run_py(sk / "build_nanopub.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, out2 = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "source_pages.json"), "--jsonld", str(out / "nanopubs.jsonld"), "--result", str(out / "result.json")])

    # Adversarial: fabricated evidence quote
    adv = json.loads((out / "result.json").read_text(encoding="utf-8"))
    for np_u in adv.get("nanopubs", []):
        np_u["provenance"]["evidence_quote"] = "Totally fabricated sentence that never appeared anywhere on page one of BERT."
        np_u["provenance"]["page"] = 1
    write_json(out / "adv.json", adv)
    rc_adv, _ = run_py(sk / "verify_nanopub.py", ["--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "source_pages.json"), "--jsonld", str(out / "nanopubs.jsonld"), "--result", str(out / "adv.json")])
    return [
        {"case": "r14_arxiv_bert_pos", "ok": rc1 == 0 and rc2 == 0, "detail": out2[-180:]},
        {"case": "r14_adv_fabricated_quote", "ok": rc_adv != 0, "detail": {"rc": rc_adv}},
    ]


def test_r15() -> list[dict[str, Any]]:
    sk = SKILLS / "reading-15-knowledge-graph" / "scripts"
    inp, wrk, out = prep_case_dir("r15_multi_merge")
    write_json(inp / "c1.json", {"case_id": "r15_attn", "pdf_path": str(BM / "arxiv_1706_03762" / "paper.pdf")})
    rc1, _ = run_py(sk / "kg_engine.py", ["--mode", "build", "--case-json", str(inp / "c1.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    write_json(inp / "c2.json", {"case_id": "r15_lora", "pdf_path": str(BM / "arxiv_2106_09685" / "paper.pdf")})
    rc2, _ = run_py(sk / "kg_engine.py", ["--mode", "merge", "--existing-kg", str(out / "knowledge_graph.json"), "--case-json", str(inp / "c2.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    kg = json.loads((out / "knowledge_graph.json").read_text(encoding="utf-8"))

    # Note: after merge, provenance spans two papers; verify structural integrity + 0 dangling edges + >=3 queries
    rc3, out3 = run_py(sk / "verify_kg.py", ["--case-json", str(inp / "c2.json"), "--pages-json", str(wrk / "none.json"), "--kg", str(out / "knowledge_graph.json"), "--result", str(out / "result.json")])

    # Adversarial: dangling edge
    adv_kg = json.loads((out / "knowledge_graph.json").read_text(encoding="utf-8"))
    adv_kg["edges"].append({"id": "E_999", "source": "N_001", "target": "N_99999", "relation": "uses", "provenance": {"evidence_snippet": "x"}})
    write_json(out / "adv_kg.json", adv_kg)
    rc_adv, _ = run_py(sk / "verify_kg.py", ["--case-json", str(inp / "c2.json"), "--pages-json", str(wrk / "none.json"), "--kg", str(out / "adv_kg.json"), "--result", str(out / "result.json")])

    return [
        {"case": "r15_multi_paper_merge_pos", "ok": rc1 == 0 and rc2 == 0 and rc3 == 0, "detail": {"nodes": len(kg.get("nodes", [])), "edges": len(kg.get("edges", [])), "merge_log": kg.get("merge_log")}},
        {"case": "r15_adv_dangling_edge", "ok": rc_adv != 0, "detail": {"rc": rc_adv}},
    ]


def test_w02() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-02-polishing" / "scripts"
    inp, wrk, out = prep_case_dir("w02_adv")
    (inp / "draft.md").write_text("The Transformer may achieve 28.4 BLEU on WMT14 [1]. It does not use recurrence.\n", encoding="utf-8")
    write_json(inp / "case.json", {"case_id": "w02_t", "manuscript_path": "draft.md"})
    rc1, _ = run_py(sk / "prepare_polish.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, _ = run_py(sk / "verify_polish.py", ["--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "result.json")])

    # Adversarial: escalated hedge + changed number + dropped citation + flipped negation
    adv = json.loads((out / "result.json").read_text(encoding="utf-8"))
    adv["edits"][0]["revised"] = "The Transformer proves it achieves 29.4 BLEU on WMT14."
    adv["edits"][1]["revised"] = "It uses recurrence."
    adv["polished_text"] = adv["edits"][0]["revised"] + " " + adv["edits"][1]["revised"]
    write_json(out / "adv.json", adv)
    rc_adv, out_adv = run_py(sk / "verify_polish.py", ["--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "adv.json")])
    rep = json.loads(out_adv) if out_adv.startswith("{") else {}
    issues = {v["issue"] for v in rep.get("semantic_violations", [])}
    return [
        {"case": "w02_pos", "ok": rc1 == 0 and rc2 == 0, "detail": {}},
        {"case": "w02_adv_semantic_guard", "ok": rc_adv != 0 and len(issues) >= 3, "detail": {"violations": sorted(issues)}},
    ]


def test_w04() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-04-citations" / "scripts"
    inp, wrk, out = prep_case_dir("w04_real_bib")
    # Real arXiv LoRA bibs (LORA.bib + LoRA1.bib) + synthetic duplicate + same-author-different-title test
    lora_bib = (BM / "arxiv_2106_09685" / "src" / "LORA.bib").read_text(encoding="utf-8", errors="replace")
    lora1_bib = (BM / "arxiv_2106_09685" / "src" / "LoRA1.bib").read_text(encoding="utf-8", errors="replace")
    (inp / "refs.bib").write_text(
        lora_bib + "\n" + lora1_bib + "\n@article{dup_test,\n author={Edward Hu},\n title={LoRA: Low-Rank Adaptation},\n year={2021},\n doi={10.48550/arXiv.2106.09685}\n}\n"
        "@article{same_author_diff,\n author={Edward Hu},\n title={Completely Different Paper},\n year={2021}\n}\n",
        encoding="utf-8",
    )
    (inp / "paper.tex").write_text("We use LoRA \\cite{yang_feature_2021} and compare \\cite{vaswani2017attention,same_author_diff}.", encoding="utf-8")
    write_json(inp / "case.json", {"case_id": "w04_lora"})
    rc1, _ = run_py(sk / "citation_manager.py", ["--case-json", str(inp / "case.json"), "--manuscript", str(inp / "paper.tex"), "--bib", str(inp / "refs.bib"), "--work-dir", str(wrk), "--output-dir", str(out)])
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    rc2, _ = run_py(sk / "verify_citations.py", ["--case-json", str(inp / "case.json"), "--result", str(out / "result.json")])

    # Adversarial: orphan citation
    adv = dict(res)
    adv["synced_manuscript"] = "Missing ref \\cite{ghost_key_2099}."
    write_json(out / "adv.json", adv)
    rc_adv, _ = run_py(sk / "verify_citations.py", ["--case-json", str(inp / "case.json"), "--result", str(out / "adv.json")])
    return [
        {"case": "w04_lora_real_bib_pos", "ok": rc1 == 0 and rc2 == 0, "detail": {"bib_entries": len(res.get("synced_bibliography", [])), "orphans": res.get("orphan_citations")}},
        {"case": "w04_adv_orphan_cite", "ok": rc_adv != 0, "detail": {"rc": rc_adv}},
    ]


def test_w08() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-08-intro-related" / "scripts"
    inp, wrk, out = prep_case_dir("w08_bib_ingest")
    # Test real .bib ingestion without pre-structured case.json references
    shutil.copy2(BM / "arxiv_2106_09685" / "src" / "LORA.bib", inp / "refs.bib")
    write_json(inp / "case.json", {"case_id": "w08_real", "our_work": {"topic": "parameter-efficient adaptation", "contributions": ["Low-rank adapter updates"]}})
    rc1, _ = run_py(sk / "plan_intro_related.py", ["--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, _ = run_py(sk / "verify_intro_related.py", ["--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "result.json")])

    # Adversarial: hallucinated citation [FAKE_999]
    adv = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
    adv["introduction_text"] = adv.get("introduction_text", "") + " Prior study [FAKE_999] failed."
    write_json(out / "adv.json", adv)
    rc_adv, _ = run_py(sk / "verify_intro_related.py", ["--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "adv.json")])
    return [
        {"case": "w08_real_bib_ingest_pos", "ok": rc1 == 0 and rc2 == 0, "detail": {"rc1": rc1, "rc2": rc2}},
        {"case": "w08_adv_hallucinated_cite", "ok": rc_adv != 0, "detail": {"rc": rc_adv}},
    ]


def test_w09() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-09-methods-exp" / "scripts"
    inp, wrk, out = prep_case_dir("w09_nested_cfg")
    # Nested YAML + Python kwargs (tests nested extraction!)
    (inp / "config.yaml").write_text("training:\n  optimizer:\n    learning_rate: 3e-4\n    weight_decay: 0.01\n  batch_size: 32\n", encoding="utf-8")
    (inp / "train.py").write_text("def build():\n    return AdamW(lr=3e-4, dropout=0.1)\n", encoding="utf-8")
    (inp / "train.log").write_text("train split: 8000\nval split: 1000\nf1: 88.6%\n", encoding="utf-8")
    write_json(inp / "case.json", {"case_id": "w09_nested"})
    rc1, _ = run_py(sk / "extract_exp_facts.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)])
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))

    # Adversarial: drafted prose with fabricated parameter 9.9e-2 under --strict
    adv = dict(res)
    adv["methods_text"] = "We train with learning_rate = 9.9e-2 and batch_size = 512 on 16 A100 GPUs."
    write_json(out / "adv.json", adv)
    rc_adv, out_adv = run_py(sk / "verify_methods_exp.py", ["--case-json", str(inp / "case.json"), "--facts", str(wrk / "exp_facts.json"), "--result", str(out / "adv.json"), "--strict"])
    return [
        {"case": "w09_nested_yaml_py_pos", "ok": rc1 == 0 and len(res.get("parameter_table", [])) >= 3, "detail": {"params": [p["name"] for p in res.get("parameter_table", [])]}},
        {"case": "w09_adv_fabricated_num_strict", "ok": rc_adv != 0, "detail": {"rc": rc_adv, "tail": out_adv[-160:]}},
    ]


def test_w13() -> list[dict[str, Any]]:
    sk = SKILLS / "writing-13-latex" / "scripts"
    # Positive: real arXiv BERT multi-file .tex source (20 files via \input!)
    inp, wrk, out = prep_case_dir("w13_arxiv_bert")
    bert_src = BM / "arxiv_1810_04805" / "src"
    write_json(inp / "case.json", {"case_id": "w13_bert"})
    rc1, _ = run_py(sk / "latex_build_audit.py", ["--case-json", str(inp / "case.json"), "--input-dir", str(bert_src), "--work-dir", str(wrk), "--output-dir", str(out)])
    rc2, out2 = run_py(sk / "verify_latex.py", ["--case-json", str(inp / "case.json"), "--audit", str(wrk / "latex_audit.json"), "--result", str(out / "result.json")])

    # Adversarial: unbalanced env + undefined ref + undefined cite
    inp_a, wrk_a, out_a = prep_case_dir("w13_adv")
    (inp_a / "main.tex").write_text("\\documentclass{article}\n\\usepackage{hyperref}\n\\usepackage{amsmath}\n\\begin{document}\n\\begin{table}\nSee \\ref{eq:missing} and \\cite{ghost2025}.\n\\end{document}\n", encoding="utf-8")
    (inp_a / "refs.bib").write_text("@article{real2024, title={Real}, year={2024}}\n", encoding="utf-8")
    write_json(inp_a / "case.json", {"case_id": "w13_adv"})
    run_py(sk / "latex_build_audit.py", ["--case-json", str(inp_a / "case.json"), "--input-dir", str(inp_a), "--work-dir", str(wrk_a), "--output-dir", str(out_a)])
    rc_adv, out_adv = run_py(sk / "verify_latex.py", ["--case-json", str(inp_a / "case.json"), "--audit", str(wrk_a / "latex_audit.json"), "--result", str(out_a / "result.json")])
    return [
        {"case": "w13_arxiv_bert_tex_pos", "ok": rc1 == 0 and rc2 == 0, "detail": out2[-180:]},
        {"case": "w13_adv_broken_tex", "ok": rc_adv != 0, "detail": out_adv[-220:]},
    ]


def main() -> int:
    all_cases: list[dict[str, Any]] = []
    for fn in (test_r01, test_r03, test_r10, test_r14, test_r15, test_w02, test_w04, test_w08, test_w09, test_w13):
        all_cases.extend(fn())

    passed = sum(1 for c in all_cases if c["ok"])
    failed = [c for c in all_cases if not c["ok"]]
    print(f"Benchmark Suite: {passed}/{len(all_cases)} PASSED")
    for c in all_cases:
        mark = "PASS" if c["ok"] else "FAIL"
        print(f"  [{mark}] {c['case']} -> {json.dumps(c['detail'], ensure_ascii=False)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
