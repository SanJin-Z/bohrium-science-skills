#!/usr/bin/env python3
"""Run py_compile, check_skill_bundle, and end-to-end sandbox tests across all 10 Period 1 skills."""

from __future__ import annotations

import json
import py_compile
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
SANDBOX_DIR = ROOT / "sandbox"

ALL_SKILLS = [
    "reading-01-doc-parsing",
    "reading-03-translation",
    "reading-10-structured-notes",
    "reading-14-nanopublication",
    "reading-15-knowledge-graph",
    "writing-02-polishing",
    "writing-04-citations",
    "writing-08-intro-related",
    "writing-09-methods-exp",
    "writing-13-latex",
]


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, "-B", *cmd] if cmd[0].endswith(".py") else cmd, capture_output=True, text=True, check=False)
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def setup_and_test_skill(name: str) -> dict[str, Any]:
    skill_dir = SKILLS_DIR / name
    sb = SANDBOX_DIR / f"test_{name.replace('-', '_')}"
    inp = sb / "input"
    wrk = sb / "work"
    out = sb / "output"
    inp.mkdir(parents=True, exist_ok=True)
    wrk.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    sample_pdf = SANDBOX_DIR / "test_reading_01" / "input" / "sample.pdf"

    if name == "reading-01-doc-parsing":
        cmds = [
            [str(skill_dir / "scripts/inspect_pdf.py"), "--case-json", str(SANDBOX_DIR / "test_reading_01/input/case.json"), "--work-dir", str(SANDBOX_DIR / "test_reading_01/work")],
            [str(skill_dir / "scripts/extract_pdf.py"), "--case-json", str(SANDBOX_DIR / "test_reading_01/input/case.json"), "--work-dir", str(SANDBOX_DIR / "test_reading_01/work"), "--output-dir", str(SANDBOX_DIR / "test_reading_01/output")],
            [str(skill_dir / "scripts/verify_result.py"), "--case-json", str(SANDBOX_DIR / "test_reading_01/input/case.json"), "--pages-json", str(SANDBOX_DIR / "test_reading_01/work/pages.json"), "--result", str(SANDBOX_DIR / "test_reading_01/output/result.json")],
        ]
    elif name == "reading-03-translation":
        write_json(inp / "case.json", {"case_id": "test-r03", "pdf_path": str(sample_pdf), "output_contract": {"case_id": "", "bilingual_pairs": [], "glossary": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        cmds = [
            [str(skill_dir / "scripts/segment_and_glossary.py"), "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)],
            [str(skill_dir / "scripts/verify_translation.py"), "--case-json", str(inp / "case.json"), "--segments-json", str(wrk / "segments.json"), "--glossary", str(wrk / "glossary_draft.json"), "--result", str(out / "result.json")],
        ]
    elif name == "reading-10-structured-notes":
        write_json(inp / "case.json", {"case_id": "test-r10", "pdf_path": str(sample_pdf), "output_contract": {"case_id": "", "reading_coverage": {}, "section_notes": [], "paper_card": {}, "knowledge_points": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        cmds = [
            [str(skill_dir / "scripts/structure_paper.py"), "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)],
            [str(skill_dir / "scripts/verify_notes.py"), "--case-json", str(inp / "case.json"), "--pages-json", str(wrk / "pages.json"), "--result", str(out / "result.json")],
        ]
    elif name == "reading-14-nanopublication":
        write_json(inp / "case.json", {"case_id": "test-r14", "pdf_path": str(sample_pdf), "output_contract": {"case_id": "", "nanopubs": [], "pubinfo": {}, "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        tool_py = skill_dir / "scripts/nanopub_tool.py"
        ver_py = skill_dir / "scripts/verify_nanopub.py"
        step_results = []
        rc1, m1 = run_cmd([str(tool_py), "ingest", "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        step_results.append({"cmd": "ingest", "rc": rc1, "tail": m1[-200:]})
        # Negative gate: ingest skeleton status='in_progress' MUST fail verify --strict
        rc_neg, m_neg = run_cmd([str(ver_py), "--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--result", str(out / "result.json"), "--strict"])
        step_results.append({"cmd": "verify_negative_in_progress", "rc": rc_neg, "must_fail_ok": rc_neg != 0})
        if rc1 != 0 or rc_neg == 0:
            return {"skill": name, "ok": False, "steps": step_results}
        # Mock-LLM locate + compact draft using real unit_ids
        rc_loc, m_loc = run_cmd([str(tool_py), "locate", "--index", str(wrk / "corpus_index.json"), "--query", "responsibility gap"])
        loc_data = json.loads(m_loc) if m_loc.strip().startswith("{") else {}
        hits = loc_data.get("hits", [])
        uid_1 = hits[0]["unit_id"] if hits else "U001"
        idx_units = [u for u in json.loads((wrk / "corpus_index.json").read_text(encoding="utf-8")).get("units", []) if not u.get("is_reference")]
        uid_2 = idx_units[min(2, len(idx_units) - 1)]["unit_id"] if idx_units else uid_1
        write_json(wrk / "draft_nanopubs.json", {
            "case_id": "test-r14",
            "nanopubs": [
                {
                    "id": "NP_001", "unit_id": uid_1,
                    "assertion": {"subject": "Autonomous learning automata", "predicate": "create", "canonical_relation": "causes", "object": "responsibility gap for machine actions", "polarity": "positive"},
                    "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit",
                    "confidence_basis": "Core thesis explicitly grounded in located unit.",
                },
                {
                    "id": "NP_002", "unit_id": uid_2,
                    "assertion": {"subject": "Traditional responsibility ascription", "predicate": "depends_on", "canonical_relation": "depends_on", "object": "manufacturer or operator control over machine behavior", "polarity": "positive"},
                    "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct", "evidence_level": "E1_direct_explicit",
                    "confidence_basis": "Directly stated control precondition grounded in indexed unit.",
                },
            ],
        })
        rc_exp, m_exp = run_cmd([str(tool_py), "export", "--draft", str(wrk / "draft_nanopubs.json"), "--index", str(wrk / "corpus_index.json"), "--case-json", str(inp / "case.json"), "--output-dir", str(out), "--status", "completed"])
        rc_ver, m_ver = run_cmd([str(ver_py), "--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--jsonld", str(out / "nanopubs.jsonld"), "--trig", str(out / "nanopubs.trig"), "--result", str(out / "result.json"), "--strict"])
        step_results.extend([{"cmd": "locate", "rc": rc_loc}, {"cmd": "export", "rc": rc_exp, "tail": m_exp[-200:]}, {"cmd": "verify_strict", "rc": rc_ver, "tail": m_ver[-200:]}])
        return {"skill": name, "ok": rc_loc == 0 and rc_exp == 0 and rc_ver == 0, "steps": step_results}
    elif name == "reading-15-knowledge-graph":
        write_json(inp / "case.json", {"case_id": "test-r15", "pdf_path": str(sample_pdf), "output_contract": {"case_id": "", "nodes": [], "edges": [], "queries": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        tool_py = skill_dir / "scripts/kg_tool.py"
        ver_py = skill_dir / "scripts/verify_kg.py"
        step_results = []
        rc1, m1 = run_cmd([str(tool_py), "ingest", "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)])
        step_results.append({"cmd": "ingest", "rc": rc1, "tail": m1[-200:]})
        # Negative gate: ingest skeleton status='in_progress' MUST fail verify_kg --strict
        rc_neg, m_neg = run_cmd([str(ver_py), "--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--kg", str(out / "result.json"), "--result", str(out / "result.json"), "--strict"])
        step_results.append({"cmd": "verify_negative_in_progress", "rc": rc_neg, "must_fail_ok": rc_neg != 0})
        if rc1 != 0 or rc_neg == 0:
            return {"skill": name, "ok": False, "steps": step_results}
        idx_units = [u for u in json.loads((wrk / "corpus_index.json").read_text(encoding="utf-8")).get("units", []) if not u.get("is_reference")]
        u1 = idx_units[0]["unit_id"] if idx_units else "U001"
        u2 = idx_units[min(2, len(idx_units) - 1)]["unit_id"] if idx_units else u1
        write_json(wrk / "kg_S1.json", {
            "source_id": "S1",
            "nodes": [
                {"id": "S1_N1", "label": "Learning Automata", "entity_type": "method", "aliases": ["learning automata", "neural networks"], "unit_id": u1},
                {"id": "S1_N2", "label": "Responsibility Gap", "entity_type": "finding_or_claim", "aliases": ["responsibility gap"], "unit_id": u1},
                {"id": "S1_N3", "label": "Operator Control", "entity_type": "experimental_condition", "aliases": ["reduced control"], "unit_id": u2},
            ],
            "edges": [
                {"source": "S1_N1", "target": "S1_N2", "relation": "domain:creates_gap", "conditions": "when machine behavior cannot be predicted", "attribution": "author_claim", "unit_id": u1},
                {"source": "S1_N2", "target": "S1_N3", "relation": "derived_from", "conditions": "reduced operator control", "attribution": "author_claim", "unit_id": u2},
            ],
        })
        rc_m, m_m = run_cmd([str(tool_py), "merge", "--base", str(wrk / "kg_S1.json"), "--index", str(wrk / "corpus_index.json"), "--out", str(out / "knowledge_graph.json"), "--audit"])
        rc_q, m_q = run_cmd([str(tool_py), "query", "--kg", str(out / "knowledge_graph.json"), "--preset", "all", "--update-kg"])
        rc_e, m_e = run_cmd([str(tool_py), "export", "--kg", str(out / "knowledge_graph.json"), "--case-json", str(inp / "case.json"), "--output-dir", str(out), "--status", "completed"])
        rc_v, m_v = run_cmd([str(ver_py), "--case-json", str(inp / "case.json"), "--index", str(wrk / "corpus_index.json"), "--kg", str(out / "knowledge_graph.json"), "--result", str(out / "result.json"), "--graphml", str(out / "knowledge_graph.graphml"), "--strict"])
        step_results.extend([{"cmd": "merge", "rc": rc_m}, {"cmd": "query", "rc": rc_q}, {"cmd": "export", "rc": rc_e}, {"cmd": "verify_strict", "rc": rc_v, "tail": m_v[-200:]}])
        return {"skill": name, "ok": rc_m == 0 and rc_q == 0 and rc_e == 0 and rc_v == 0, "steps": step_results}
    elif name == "writing-02-polishing":
        (inp / "draft.md").write_text("# Introduction\n\nOur method may improve Graph Neural Network (GNN) accuracy by 12.5% on Benchmark-A [1]. However, it does not guarantee speedup on graphs > 10000 nodes.\n", encoding="utf-8")
        write_json(inp / "case.json", {"case_id": "test-w02", "manuscript_path": "draft.md", "output_contract": {"case_id": "", "polished_text": "", "edits": [], "glossary": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        cmds = [
            [str(skill_dir / "scripts/prepare_polish.py"), "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)],
            [str(skill_dir / "scripts/verify_polish.py"), "--case-json", str(inp / "case.json"), "--sentences-json", str(wrk / "sentences.json"), "--result", str(out / "result.json")],
        ]
    elif name == "writing-04-citations":
        (inp / "paper.md").write_text("Recent work [3] extends earlier models [1,2]. Duplicate refs are merged.\n", encoding="utf-8")
        (inp / "refs.bib").write_text(
            "@article{1,\n  author={Alice Smith},\n  title={Alpha Model},\n  journal={J. Sci},\n  year={2022},\n  doi={10.1000/alpha}\n}\n\n"
            "@article{2,\n  author={Alice Smith},\n  title={Alpha Model},\n  journal={J. Sci},\n  year={2022},\n  doi={10.1000/alpha}\n}\n\n"
            "@article{3,\n  author={Bob Lee},\n  title={Beta Model},\n  journal={Conf. AI},\n  year={2024},\n  doi={10.1000/beta}\n}\n",
            encoding="utf-8",
        )
        write_json(inp / "case.json", {"case_id": "test-w04", "output_contract": {"case_id": "", "synced_manuscript": "", "synced_bibliography": [], "deduplication_merges": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        cmds = [
            [str(skill_dir / "scripts/citation_manager.py"), "--case-json", str(inp / "case.json"), "--manuscript", str(inp / "paper.md"), "--bib", str(inp / "refs.bib"), "--renumber", "--work-dir", str(wrk), "--output-dir", str(out)],
            [str(skill_dir / "scripts/verify_citations.py"), "--case-json", str(inp / "case.json"), "--result", str(out / "result.json")],
        ]
    elif name == "writing-08-intro-related":
        write_json(
            inp / "case.json",
            {
                "case_id": "test-w08",
                "references": [
                    {"id": "R1", "citation_label": "[1]", "title": "Paper A", "problem_setting": "PDF parsing", "method_family": "Rule-based", "data_and_eval": "100 papers", "limitation": "Fails on two-column layouts."},
                    {"id": "R2", "citation_label": "[2]", "title": "Paper B", "problem_setting": "PDF parsing", "method_family": "Vision-OCR", "data_and_eval": "200 scans", "limitation": "High latency without text layer triage."},
                ],
                "our_work": {"topic": "layout-aware PDF parsing", "contributions": ["Geometry-aware two-column sorting", "Text-layer triage with OCR fallback"]},
                "output_contract": {"case_id": "", "introduction_text": "", "related_work_text": "", "research_gaps": [], "contributions": [], "status": "", "sources": [], "uncertainty": [], "change_records": []},
            },
        )
        cmds = [
            [str(skill_dir / "scripts/plan_intro_related.py"), "--case-json", str(inp / "case.json"), "--work-dir", str(wrk), "--output-dir", str(out)],
            [str(skill_dir / "scripts/verify_intro_related.py"), "--case-json", str(inp / "case.json"), "--matrix", str(wrk / "synthesis_matrix.json"), "--result", str(out / "result.json")],
        ]
    elif name == "writing-09-methods-exp":
        (inp / "config.yaml").write_text("learning_rate: 3e-4\nbatch_size: 32\nepochs: 50\nseed: 1234\nbaseline: ResNet50\n", encoding="utf-8")
        (inp / "train.log").write_text("train split: 8000\nval split: 1000\ntest split: 1000\nacc: 91.4%\n", encoding="utf-8")
        write_json(inp / "case.json", {"case_id": "test-w09", "output_contract": {"case_id": "", "methods_text": "", "experiments_text": "", "parameter_table": [], "missing_for_author_confirmation": [], "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        cmds = [
            [str(skill_dir / "scripts/extract_exp_facts.py"), "--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)],
            [str(skill_dir / "scripts/verify_methods_exp.py"), "--case-json", str(inp / "case.json"), "--facts", str(wrk / "exp_facts.json"), "--result", str(out / "result.json")],
        ]
    elif name == "writing-13-latex":
        (inp / "main.tex").write_text(
            "\\documentclass{article}\n\\usepackage{amsmath}\n\\usepackage{booktabs}\n\\usepackage{hyperref}\n"
            "\\begin{document}\n\\section{Intro}\\label{sec:intro}\nAs shown in Section~\\ref{sec:intro} and \\cite{smith2024}.\n"
            "\\begin{equation}\\label{eq:one}\nE = mc^2\n\\end{equation}\n"
            "\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n",
            encoding="utf-8",
        )
        (inp / "refs.bib").write_text("@article{smith2024,\n  author={Smith, A.},\n  title={Demo},\n  journal={J. Demo},\n  year={2024}\n}\n", encoding="utf-8")
        write_json(inp / "case.json", {"case_id": "test-w13", "output_contract": {"case_id": "", "static_audit": {}, "build_result": {}, "build_instructions": {}, "status": "", "sources": [], "uncertainty": [], "change_records": []}})
        cmds = [
            [str(skill_dir / "scripts/latex_build_audit.py"), "--case-json", str(inp / "case.json"), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)],
            [str(skill_dir / "scripts/verify_latex.py"), "--case-json", str(inp / "case.json"), "--audit", str(wrk / "latex_audit.json"), "--result", str(out / "result.json")],
        ]
    else:
        raise ValueError(name)

    step_results = []
    ok = True
    for c in cmds:
        rc, msg = run_cmd(c)
        step_results.append({"cmd": Path(c[0]).name, "rc": rc, "tail": msg[-280:]})
        if rc != 0:
            ok = False
    return {"skill": name, "ok": ok, "steps": step_results}


def main() -> int:
    # 1. py_compile every .py file
    py_files = sorted(ROOT.glob("scripts/*.py")) + sorted(SKILLS_DIR.glob("*/scripts/*.py"))
    for pf in py_files:
        py_compile.compile(str(pf), doraise=True)
    print(f"[1/3] py_compile OK ({len(py_files)} Python files)")

    # 2. Bundle preflight on all 10 skills
    bundle_reports = []
    for name in ALL_SKILLS:
        rc, out = run_cmd([str(ROOT / "scripts/check_skill_bundle.py"), str(SKILLS_DIR / name)])
        rep = json.loads(out)
        bundle_reports.append({"skill": name, "ok": rep["ok"], "files": rep["file_count"], "bytes": rep["total_bytes"], "errors": rep["errors"]})
        if rc != 0:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
            return 1
    print("[2/3] check_skill_bundle OK (10/10 skills):")
    for br in bundle_reports:
        print(f"  - {br['skill']}: files={br['files']}, bytes={br['bytes']}, ok={br['ok']}")

    # 3. End-to-end sandbox tests across all 10 skills
    print("[3/3] End-to-end sandbox tests:")
    all_ok = True
    for name in ALL_SKILLS:
        res = setup_and_test_skill(name)
        status = "PASS" if res["ok"] else "FAIL"
        print(f"  - {name}: {status}")
        if not res["ok"]:
            all_ok = False
            print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
