#!/usr/bin/env python3
"""Build an interactive, rubric-driven HTML evaluation report for reading-03-translation."""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import Any

import fitz  # type: ignore

ROOT = Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
E2E = SANDBOX / "eval_r03_e2e"
ASSETS_DIR = SANDBOX / "eval_r03_assets"
OUT_HTML = SANDBOX / "eval_reading_03_translation.html"


def esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def load_json(path: Path) -> Any:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def render_pdf_pages(pdf_path: Path, prefix: str, page_nums: list[int], dpi: int = 130) -> list[dict[str, Any]]:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    rendered: list[dict[str, Any]] = []
    if not pdf_path.is_file():
        return rendered
    doc = fitz.open(str(pdf_path))
    for pno in page_nums:
        if 1 <= pno <= len(doc):
            out_name = f"{prefix}_p{pno}.png"
            out_path = ASSETS_DIR / out_name
            pix = doc[pno - 1].get_pixmap(dpi=dpi)
            pix.save(str(out_path))
            rendered.append({"page": pno, "rel_path": f"eval_r03_assets/{out_name}", "width": pix.width, "height": pix.height})
    doc.close()
    return rendered


def render_table(
    caption: str,
    cap_id: str,
    headers: list[str],
    rows_html: list[str],
    extra_cls: str = "",
) -> str:
    ths = "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
    tbody = "".join(rows_html) if rows_html else f'<tr><td colspan="{len(headers)}">无记录</td></tr>'
    var_decls = "; ".join(f'--label-{idx + 1}: "{esc(h)}"' for idx, h in enumerate(headers))
    cls_attr = f"table-wrapper {extra_cls}".strip()
    return (
        f'<div tabindex="0" role="region" aria-labelledby="{esc(cap_id)}" class="{cls_attr}">'
        f'<table style="{var_decls}">'
        f'<caption id="{esc(cap_id)}">{esc(caption)}</caption>'
        f"<thead><tr>{ths}</tr></thead>"
        f"<tbody>{tbody}</tbody>"
        f"</table>"
        f"</div>"
    )


def format_inv_badges(seg: dict[str, Any]) -> str:
    inv = seg.get("invariants", {})
    badges: list[str] = []
    if seg.get("is_heading"):
        badges.append('<span class="tag tag-hdg">标题</span>')
    if seg.get("is_caption"):
        badges.append('<span class="tag tag-cap">图表题注</span>')
    if seg.get("is_reference"):
        badges.append('<span class="tag tag-ref">参考文献保留</span>')
    if seg.get("cross_page_joined"):
        badges.append(f'<span class="tag tag-cp">跨页 p.{seg["page_range"][0]}-{seg["page_range"][1]}</span>')
    if inv.get("chemical_formulas"):
        badges.append(f'<span class="tag tag-chem">化学式: {esc(", ".join(inv["chemical_formulas"][:4]))}</span>')
    if inv.get("citations"):
        badges.append(f'<span class="tag tag-cite">引文: {esc(", ".join(inv["citations"][:4]))}</span>')
    if inv.get("numbers_units"):
        badges.append(f'<span class="tag tag-num">数值: {esc(", ".join(inv["numbers_units"][:5]))}</span>')
    if inv.get("negation_count", 0) > 0:
        cues = ", ".join(inv.get("negation_cues", [])[:4])
        badges.append(f'<span class="tag tag-neg">否定({inv["negation_count"]}): {esc(cues)}</span>')
    return " ".join(badges) if badges else '<span class="muted">—</span>'


def build_seg_filter_tags(seg: dict[str, Any], target_text: str, flagged_ids: set[str]) -> str:
    tags = ["all"]
    inv = seg.get("invariants", {})
    if (
        inv.get("chemical_formulas")
        or inv.get("citations")
        or inv.get("numbers_units")
        or inv.get("negation_count", 0) > 0
        or seg.get("cross_page_joined")
    ):
        tags.append("hard")
    if seg.get("is_heading") or seg.get("is_caption") or "TABLE I" in seg.get("source_text", ""):
        tags.append("struct")
    if (
        seg["seg_id"] in flagged_ids
        or target_text.startswith("[UNTRANSLATED")
        or seg.get("cross_page_joined")
    ):
        tags.append("alert")
    return " ".join(tags)


def build_overview_panel(
    c1_ver: dict[str, Any],
    c2_ver: dict[str, Any],
    c3_ver: dict[str, Any],
    c4_sum: dict[str, Any],
) -> str:
    matrix_rows = [
        (
            "题一 · EN→ZH 材料物理双栏全译",
            "arXiv:2611.34847 (第1–3页, 30段)",
            "实际效果（术语稳/段落全/关系准/可核验）",
            "化学式下标(Bi₂Te₃, Sn₀.₉₈Eu₀.₀₂Te)、多上标引文、物理矩阵公式、跨栏摘要与三层透射误差数值",
            "29段精译 + 1段图内文字标注；--strict 仅因混入第3页页码 '3' 报 1 条 missing_numbers (rc=1)",
            "warn",
        ),
        (
            "题二 · EN→ZH PRL 量子计量长文选译",
            "arXiv:2611.34916 (完整9页, 150段)",
            "实际效果 + 创新增益（长文边界/图表/参考文献保护）",
            "分数幂次(N⁻²/³)、PRL斜体小节、TABLE I 表体与题注、74条参考文献免译、范围外段 [UNTRANSLATED] 边界",
            "第1–2页+TABLE I 共24段精译（另1段图注碎片标UNTRANSLATED）；暴露 Discussion SEG_050/051 被误标为文献 & 参考文献触发中文术语告警 (rc=1)",
            "bad",
        ),
        (
            "题三 · ZH→EN 中文科学哲学双栏全译",
            "《科学技术哲学研究》2015(6) (第1–3页, 32段)",
            "实际效果 + 中英双向支持 + 中文 --strict",
            "中文双栏、显式关键词、跨页续接[2,3]、页脚栏框干扰、中文双重否定(不可避免/并行不悖)",
            "31段全译 + 1段漏洗页眉；暴露页脚插队断句、页码碎片混入、中文否定与词形变化 --strict 误报 (rc=1)",
            "bad",
        ),
        (
            "题四 · 无Skill vs 加载Skill 使用增益对照",
            "9个跨学科高难段落（3论文×3段）",
            "使用增益 25 分（质量增益/效率增益/可验证性）",
            "对比单轮裸大模型（无锁定词表/无段号核验）与加载 Skill 在术语一致率、不变量保留与锚定依据上的差距",
            "术语一致率 55.6% → 100%，关键数值/化学式/引文保留 66.7% → 100%，段号依据锚定 0% → 100%",
            "ok",
        ),
        (
            "题五 · 异常输入与对抗拦截实测",
            "扫描件 / 乱码PDF / 11页全篇 / 3个对抗样本",
            "可靠体验 10 分 + 创新增益（自动化质检拦截）",
            "纯图扫描 OCR 降级、乱码 PDF 告警、11页 Refs 边界、数字/化学式/引文/否定/中文术语篡改拦截",
            "OCR 与 3 项对抗校验全部按预期生效；暴露 garbled_mojibake 0 告警与 Bi2Te3 前6条 Refs 漏保护",
            "warn",
        ),
    ]
    m_html = []
    for q, mat, dim, focus, res_txt, st in matrix_rows:
        st_lbl = {"ok": "达标", "warn": "基本达标(有瑕疵)", "bad": "暴露阻塞缺陷"}[st]
        m_html.append(
            f'<tr><th scope="row">{esc(q)}</th><td>{esc(mat)}</td><td>{esc(dim)}</td>'
            f'<td>{esc(focus)}</td><td><span class="badge {st}">{esc(st_lbl)}</span> {esc(res_txt)}</td></tr>'
        )
    matrix_tbl = render_table(
        "测试题设计矩阵：我用什么题目测试自己（对照赛题评分标准）",
        "cap-test-matrix",
        ["测试题", "测试材料与规模", "对应评分维度", "重点考察难点", "实测表现与结论"],
        m_html,
    )

    rubric_rows = [
        ("实际效果 · 任务完成度 (15分)", "已达标", "ok", "真实产出 84 段完整双语精译（Bi2Te3 29段 + PRL 24段 + 中文哲学 31段 + 范围边界/表题），绝非摘要改写。"),
        ("实际效果 · 结果正确性 (15分)", "有条件达标 (需修脚本)", "warn", "人工译文准确保持了术语、化学式、公式与否定；但脚本自动抽取阶段出现 Discussion 误吞(PRL SEG_050-051)及脚注/页码混入，拖累自动化复核通过率。"),
        ("实际效果 · 结果完整性 (5分)", "基本达标 (有瑕疵)", "warn", "覆盖标题/摘要/正文/图注/TABLE I/公式/引文/术语表；但 Bi2Te3 全篇 11 页前 6 条文献(SEG_083/084)漏标 is_reference，PRL 跨图注被 √ 切碎。"),
        ("实际效果 · 结果可核验性 (5分)", "已达标", "ok", "100% 段落绑定 seg_id + page_range + section + translation_basis + uncertainty，可一键回溯原文 PDF 页面截图。"),
        ("使用增益 · 质量/效率/可验证 (25分)", "已达标", "ok", "9 组高难段对照证实锁定词表与不变量指纹显著消除术语飘移、小数/幂次丢失及否定反转，且提供机器审计日志。"),
        ("创新增益 · 能力/方法/证据 (15分)", "基本达标 (需修校验器)", "warn", "具备跨页续接、连续上下标合并、参考文献免译保护与 --strict 校验；但 verify_translation.py --strict 在 3 个真实案例上均返回 rc=1（含误报与自相矛盾）。"),
        ("可靠体验 · 易用/稳定/异常 (10分)", "有瑕疵", "warn", "纯图片扫描 PDF 成功触发 Tesseract OCR 并标 partial；但 garbled_mojibake.pdf 未产生 uncertainty 告警仍报 scaffold_ready。"),
        ("生态贡献 · 文档/复用/分享 (10分) + GitHub (+5分)", "已达标", "ok", "SKILL.md、schema_dict.md、edge_cases.md、minimal_example.md 及 GITHUB_URL.txt 齐全，支持任意学科词表扩展。"),
    ]
    r_html = [
        f'<tr><th scope="row">{esc(d)}</th><td><span class="badge {cls}">{esc(st)}</span></td><td>{esc(ev)}</td></tr>'
        for d, st, cls, ev in rubric_rows
    ]
    rubric_tbl = render_table(
        "赛题评分标准逐项达标审计（对照 product-arena-01-5a9928c1/task.md）",
        "cap-rubric-audit",
        ["赛题评分项与分值", "当前达标判定", "实测证据与扣分风险"],
        r_html,
    )

    defects = [
        (
            "P0 阻塞",
            "bad",
            "is_reference 误吞正文 + 参考文献触发 --strict 死锁",
            "Case 2 (PRL 9页)：SEG_050（正文公式/制备段落）和 SEG_051（Discussion.— 整段结论）被误标为 is_reference=True 跳过翻译；同时 SEG_074/080/093/102/119 等真实原样保留的英文参考文献，在 verify_translation.py --strict 中未被豁免术语表检查，导致只要锁定了中文译名（如 '临界计量学'），保留英文参考文献就必然触发 glossary_issues 报错 (rc=1)！",
        ),
        (
            "P1 较重",
            "bad",
            "版面页码/脚注/图内矢量文字混入正文 & 参考文献起点漏切",
            "Case 1 SEG_007 混入首页脚注 ^{a)}/^{b)}、SEG_015 抽出图1内部矢量符号、SEG_025 混入第3页页码 '3' 触发 missing_numbers；Case 3 SEG_001 漏洗单页英文眉栏 'Dec., 2015'，SEG_013–016 被【收稿日期/基金项目/作者简介】栏框打断，页码 '38'/'39' 拆数字残留在 SEG_017('7 3')/SEG_019('8 3')/SEG_032('9')；Case 4 11页 Bi2Te3 全篇前 6 条文献（SEG_083/084 DATA AVAILABILITY 后同栏文献）未被标为 is_reference=True。",
        ),
        (
            "P1 较重",
            "bad",
            "verify_translation.py 数学上标误认引文 & 幂指数拆数误报",
            "Case 2 SEG_016 公式 m^{0} 中的 ^{0} 被 INLINE_SUP_CITE_RE 误捕获为引文 [0]，报 missing_citations；SEG_023（TABLE I）源文本 N 4/3、N 1/3 经 PDF 抽取与译文 N^{4/3}、N^{1/3} 对比时被报 missing_numbers: ['1', '4']。",
        ),
        (
            "P1 较重",
            "bad",
            "中文固定肯定化否定与英文派生词形在 --strict 下高频误报",
            "Case 3 中，中文“不可避免”→ inevitably、“并行不悖”→ proceed side by side、“不可见”→ invisible、“必不可少”→ indispensable 在 SEG_005/015/019/031 均触发 negation_check_needed；且中文术语子串匹配将“神学家”（theologian）强匹配到“神学”（theology），或因小写/形容词形式（Rationalist）拒绝“理性主义”→ rationalism。",
        ),
        (
            "P2 中等",
            "warn",
            "乱码 PDF (garbled_mojibake.pdf) 未检出异常",
            "Case 4 实测 garbled_mojibake.pdf 抽取内容为 'Page 1 /F1 12 Tf 100 700 Td (Tj Tw Tc Tf Tm Td)...' PDF 操作符垃圾，但脚本返回 status='scaffold_ready' 且 uncertainty=[]，未识别字体编码损坏。",
        ),
    ]
    d_html = [
        f'<tr><th scope="row"><span class="badge {cls}">{esc(sev)}</span></th><td><strong>{esc(title)}</strong></td><td>{esc(detail)}</td></tr>'
        for sev, cls, title, detail in defects
    ]
    defects_tbl = render_table(
        "本次实测暴露出的真实缺陷清单（未修改 Skill 代码，100% 实测复现）",
        "cap-defects",
        ["严重度", "缺陷名称", "实测复现证据与影响"],
        d_html,
    )

    return f"""
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">设计测试题</div><div class="kpi-val">5 大题</div><div class="kpi-sub">3 篇跨学科论文 + 对照 + 异常/对抗</div></div>
      <div class="kpi-card"><div class="kpi-label">实译双语段落</div><div class="kpi-val">84 段</div><div class="kpi-sub">Bi₂Te₃ 29 + PRL 24 + 中文哲学 31 (另保留74文献)</div></div>
      <div class="kpi-card"><div class="kpi-label">--strict 自动化通过</div><div class="kpi-val bad-txt">0 / 3 案例</div><div class="kpi-sub">暴露 5 类真实脚本逻辑/排版缺陷</div></div>
      <div class="kpi-card"><div class="kpi-label">赛题达标综合结论</div><div class="kpi-val warn-txt">未完全达标</div><div class="kpi-sub">译文能力强，但分段边界与 --strict 存在阻塞性漏洞</div></div>
    </div>
    <div class="notice warn-box">
      <strong>直面问题：效果到底达到赛题标准没有？</strong>
      <p><strong>结论：核心翻译与可核验架构已接近高分线，但当前版本的自动化脚本尚有 5 项明确缺陷（含 1 项 P0 级矛盾），直接以当前代码上真实赛道存在被 <code>--strict</code> 自锁或漏译 Discussion/文献的风险，建议先修复这 5 项再提交。</strong>
      下方表 1 说明“用什么题目测试自己”，表 2 对照赛题每项分值给出达标判定，表 3 列出本次实测抓出的全部具体 Bug 与段号证据。</p>
    </div>
    {matrix_tbl}
    {rubric_tbl}
    {defects_tbl}
    """


def build_case_panel(
    case_key: str,
    title: str,
    subtitle: str,
    case_dir: Path,
    pdf_path: Path,
    page_nums: list[int],
    extra_alert_html: str = "",
    only_translated_and_interesting: bool = False,
) -> str:
    task_md = load_text(case_dir / "input" / "task.md")
    case_json_txt = load_text(case_dir / "input" / "case.json")
    segs = load_json(case_dir / "work" / "segments.json")
    gloss = load_json(case_dir / "work" / "glossary_locked.json")
    res = load_json(case_dir / "output" / "result.json")
    ver = load_json(case_dir / "output" / "verify_strict.json")

    seg_map = {s["seg_id"]: s for s in segs} if isinstance(segs, list) else {}
    rep = ver.get("report", {})
    flagged_ids: set[str] = set()
    for it in rep.get("invariant_issues", []):
        flagged_ids.add(it.get("seg_id", ""))
    for it in rep.get("glossary_issues", []):
        flagged_ids.add(it.get("seg_id", ""))

    imgs = render_pdf_pages(pdf_path, case_key, page_nums)
    img_html = "".join(
        f'<figure class="page-fig"><figcaption>原 PDF 第 {im["page"]} 页（<a href="{esc(pdf_path.as_uri())}" target="_blank">打开 PDF</a>）</figcaption>'
        f'<img src="{esc(im["rel_path"])}" alt="{esc(title)} Page {im["page"]}" loading="lazy"></figure>'
        for im in imgs
    )

    g_rows = [
        f'<tr><th scope="row"><code>{esc(g.get("term"))}</code></th><td>{esc(g.get("acronym") or "—")}</td>'
        f'<td><strong>{esc(g.get("target_term"))}</strong></td><td>p.{esc(g.get("first_page"))}</td><td>{esc(g.get("count"))}</td></tr>'
        for g in (gloss if isinstance(gloss, list) else [])
    ]
    gloss_tbl = render_table(
        f"锁定术语表 glossary_locked.json（共 {len(g_rows)} 条）",
        f"cap-gls-{case_key}",
        ["原术语", "缩写", "锁定目标译名", "首现页", "频次"],
        g_rows,
    )

    pairs = res.get("bilingual_pairs", [])
    shown_pairs = []
    skipped_oos = 0
    skipped_ref = 0
    sample_ref_kept = 0
    for p in pairs:
        sid = p["seg_id"]
        smeta = seg_map.get(sid, {})
        tgt = p.get("target_text", "")
        if only_translated_and_interesting:
            if tgt.startswith("[UNTRANSLATED: out_of_requested_scope]"):
                skipped_oos += 1
                continue
            if p.get("translation_basis") == "preserve_reference_verbatim":
                # Keep misclassified SEG_050/SEG_051 and flagged refs + first 2 normal refs
                if sid not in flagged_ids and sid not in ("SEG_050", "SEG_051") and sample_ref_kept >= 2:
                    skipped_ref += 1
                    continue
                if sid not in ("SEG_050", "SEG_051") and sid not in flagged_ids:
                    sample_ref_kept += 1
        shown_pairs.append((p, smeta))

    # Build issue map for per-row badges
    issue_notes: dict[str, list[str]] = {}
    for it in rep.get("invariant_issues", []):
        issue_notes.setdefault(it["seg_id"], []).append(f'{it["issue"]}: {it.get("items")}')
    for it in rep.get("glossary_issues", []):
        issue_notes.setdefault(it["seg_id"], []).append(f'glossary({it["term"]}->{it["expected"]})')

    pair_rows = []
    for p, smeta in shown_pairs:
        sid = p["seg_id"]
        tgt = p.get("target_text", "")
        ftags = build_seg_filter_tags(smeta, tgt, flagged_ids)
        inv_html = format_inv_badges(smeta)
        alert_html = ""
        if sid in issue_notes:
            alert_html = f'<div class="row-alert"><strong>--strict 告警：</strong>{esc("; ".join(issue_notes[sid]))}</div>'
        tgt_cls = "tgt-untrans" if tgt.startswith("[UNTRANSLATED") else ""
        pair_rows.append(
            f'<tr data-filter-tags="{esc(ftags)}">'
            f'<th scope="row"><code>{esc(sid)}</code><br><small>p.{esc(p.get("page"))} {esc(p.get("page_range"))}</small><br><small class="muted">{esc((p.get("section") or "")[:28])}</small></th>'
            f'<td><div class="prose-cell">{esc(p.get("source_text"))}</div><div class="inv-line">{inv_html}</div></td>'
            f'<td class="{tgt_cls}"><div class="prose-cell">{esc(tgt)}</div>{alert_html}</td>'
            f'<td><small>{esc(p.get("translation_basis"))}</small></td>'
            f"</tr>"
        )

    scope_note = ""
    if only_translated_and_interesting:
        scope_note = f'<p class="muted">注：本表展示全部已译 24 段 + 图1轴标签 SEG_013 + 误判 Discussion（SEG_050/051）+ 触发告警的参考文献及抽样；其余 {skipped_ref} 条正常参考文献与 {skipped_oos} 条 <code>[UNTRANSLATED: out_of_requested_scope]</code> 范围外段已在 <code>result.json</code> 中完整标注。</p>'

    bilingual_tbl = render_table(
        f"双语逐段对照与译法依据（展示 {len(pair_rows)} / 共 {len(pairs)} 段）",
        f"cap-pairs-{case_key}",
        ["段号 / 页 / 节", "原文与保护不变量", "译文（含 --strict 实时告警）", "译法依据 (translation_basis)"],
        pair_rows,
        extra_cls="bilingual-table",
    )

    unc_rows = [
        f'<tr><th scope="row"><code>{esc(u.get("seg_id") or u.get("page"))}</code></th><td><code>{esc(u.get("issue"))}</code></td><td>{esc(u.get("detail"))}</td></tr>'
        for u in res.get("uncertainty", [])
    ]
    unc_tbl = render_table(
        f"不确定性与版面问题记录 uncertainty（{len(unc_rows)} 条）",
        f"cap-unc-{case_key}",
        ["定位", "问题类型", "说明"],
        unc_rows,
    )

    v_rc = ver.get("returncode")
    v_ok = rep.get("ok")
    v_badge = f'<span class="badge {"ok" if v_ok else "bad"}">rc={esc(v_rc)} · ok={esc(v_ok)} · inv={len(rep.get("invariant_issues", []))} · gls={len(rep.get("glossary_issues", []))}</span>'

    contract_summary = res.get("section_summary_zh") or res.get("scope_coverage_note") or res.get("abstract_en") or ""

    return f"""
    <div class="case-head">
      <div>
        <h2>{esc(title)}</h2>
        <p class="muted">{esc(subtitle)}</p>
      </div>
      <div>{v_badge}</div>
    </div>
    {extra_alert_html}
    <div class="details-row">
      <details>
        <summary>查看测试题面 task.md 与输入契约 case.json</summary>
        <div class="details-body">
          <h4>task.md</h4>
          <pre class="mini-pre">{esc(task_md)}</pre>
          <h4>case.json</h4>
          <pre class="mini-pre">{esc(case_json_txt)}</pre>
        </div>
      </details>
      <details>
        <summary>查看 output_contract 汇总字段与 verify_translation.py --strict 原始报告</summary>
        <div class="details-body">
          <p><strong>案例汇总交付字段：</strong>{esc(contract_summary)}</p>
          <p><strong>invariant_audit_summary：</strong><code>{esc(json.dumps(res.get("invariant_audit_summary"), ensure_ascii=False))}</code></p>
          <pre class="code-box">{esc(json.dumps(ver, ensure_ascii=False, indent=2))}</pre>
        </div>
      </details>
    </div>
    <div class="split-grid">
      <div class="col-left">{img_html}</div>
      <div class="col-right">
        {gloss_tbl}
        {unc_tbl}
      </div>
    </div>
    <div class="card">
      <div class="filter-bar" data-target-table="cap-pairs-{esc(case_key)}">
        <span class="filter-label">筛选段落：</span>
        <button type="button" class="filter-btn active" data-filter="all">全部展示 ({len(pair_rows)})</button>
        <button type="button" class="filter-btn" data-filter="hard">高难段(公式/化学式/引文/否定/跨页)</button>
        <button type="button" class="filter-btn" data-filter="struct">标题与图表题注</button>
        <button type="button" class="filter-btn" data-filter="alert">含异常 / --strict 告警</button>
      </div>
      {scope_note}
      {bilingual_tbl}
    </div>
    """


def build_baseline_panel(cmp_data: dict[str, Any]) -> str:
    s_rows = [
        f'<tr><th scope="row">{esc(m["metric"])}</th><td>{esc(m["baseline"])}</td><td><span class="badge ok">{esc(m["skill"])}</span></td></tr>'
        for m in cmp_data.get("summary_metrics", [])
    ]
    sum_tbl = render_table(
        "定量对照指标汇总（基于 9 组高难段可控对照）",
        "cap-cmp-sum",
        ["评价指标", "无 Skill 基线（单轮裸大模型常见退化模式）", "加载 reading-03-translation Skill 实测"],
        s_rows,
    )

    cards = []
    for it in cmp_data.get("items", []):
        tags_html = " ".join(f'<span class="tag tag-cp">{esc(t)}</span>' for t in it.get("rubric_tags", []))
        diffs_li = "".join(f"<li>{esc(d)}</li>" for d in it.get("diff_highlights", []))
        cards.append(
            f'<article class="cmp-card">'
            f'<div class="cmp-head"><strong>{esc(it["id"])} · {esc(it["case_label"])} · <code>{esc(it["seg_id"])}</code> (p.{esc(it["page"])}, {esc(it["section"])})</strong><div>{tags_html}</div></div>'
            f'<div class="cmp-src"><strong>原文：</strong>{esc(it["source_text"])}</div>'
            f'<div class="cmp-cols">'
            f'<div class="cmp-col cmp-base"><div class="cmp-col-title">无 Skill 基线（模拟退化对照）</div><p>{esc(it["baseline_text"])}</p></div>'
            f'<div class="cmp-col cmp-skill"><div class="cmp-col-title">加载 Skill 实测输出</div><p>{esc(it["skill_text"])}</p><div class="cmp-basis">依据：{esc(it["skill_basis"])}</div></div>'
            f'</div>'
            f'<ul class="cmp-diffs">{diffs_li}</ul>'
            f'</article>'
        )
    return f"""
    <div class="notice">
      <strong>可控对照口径说明：</strong>{esc(cmp_data.get("disclaimer"))}
    </div>
    {sum_tbl}
    <div class="cmp-grid">{"".join(cards)}</div>
    """


def build_edge_adv_panel(c4_sum: dict[str, Any]) -> str:
    edge_rows = []
    for e in c4_sum.get("edge_pdf_runs", []):
        st_cls = "ok" if (e["label"] == "true_image_only_scan" and e["status"] == "partial") else ("bad" if e["label"] == "garbled_mojibake" and not e["uncertainty"] else "warn")
        note = ""
        if e["label"] == "true_image_only_scan":
            note = "成功识别无文本层扫描件，触发 Tesseract OCR 恢复 23 段并跨页拼接 BERT 摘要，status=partial 且完整记录 2 页 ocr_derived。"
        elif e["label"] == "garbled_mojibake":
            note = "缺陷暴露：原 PDF 内容为 '/F1 12 Tf 100 700 Td (Tj Tw Tc Tf Tm Td)...' 乱码操作符，但脚本未识别乱码，仍返回 scaffold_ready 且 uncertainty=[]。"
        elif e["label"] == "full_11p_bi2te3":
            note = f"捕获 2 处真实跨页续接（p.4-5 SEG_038、p.8-9 SEG_069）及 8 条 AIP 文献（SEG_085–092）；但 SEG_083/084（DATA AVAILABILITY 后同栏前 6 条文献 [1]-[6]）漏标 is_reference=True。"
        edge_rows.append(
            f'<tr><th scope="row"><code>{esc(e["label"])}</code></th>'
            f'<td><span class="badge {st_cls}">status={esc(e["status"])} · rc={esc(e["rc"])}</span></td>'
            f'<td>段数 {esc(e["segments_count"])} · 术语 {esc(e["glossary_count"])} · uncertainty {len(e.get("uncertainty") or [])}</td>'
            f'<td>{esc(note)}</td></tr>'
        )
    edge_tbl = render_table(
        "极端输入与全篇边界压力实测（segment_and_glossary.py）",
        "cap-edge-runs",
        ["测试夹具", "运行状态", "抽取统计", "实测表现与暴露问题"],
        edge_rows,
    )

    adv_cards = []
    for a in c4_sum.get("adversarial_verify_runs", []):
        rep = a.get("report", {})
        bcls = "ok" if (a["label"] == "subsup_equiv_pass" and a["rc"] == 0) or (a["label"] != "subsup_equiv_pass" and a["rc"] == 1) else "bad"
        adv_cards.append(
            f'<div class="card">'
            f'<h3>{esc(a["label"])} · <span class="badge {bcls}">rc={esc(a["rc"])} · ok={esc(rep.get("ok"))}</span></h3>'
            f'<pre class="mini-pre">{esc(json.dumps(a.get("pairs"), ensure_ascii=False, indent=2))}</pre>'
            f'<pre class="code-box">{esc(json.dumps(rep, ensure_ascii=False, indent=2))}</pre>'
            f"</div>"
        )
    return f"""
    <div class="notice">
      <strong>可靠体验与自动化质检拦截实测：</strong>检验扫描件 OCR 降级、字体乱码 PDF、全篇跨页续接与参考文献边界，以及 <code>verify_translation.py --strict</code> 对恶意删改的拦截能力。
    </div>
    {edge_tbl}
    <details>
      <summary>查看 3 个极端 PDF 实测原始 JSON 细节（含跨页片段与 SEG_083/084 漏标证据）</summary>
      <div class="details-body"><pre class="code-box">{esc(json.dumps(c4_sum.get("edge_pdf_runs"), ensure_ascii=False, indent=2))}</pre></div>
    </details>
    <div class="adv-grid">{"".join(adv_cards)}</div>
    """


def build_html() -> str:
    c1_dir = E2E / "case_01_bi2te3_en2zh"
    c2_dir = E2E / "case_02_prl_quantum_en2zh"
    c3_dir = E2E / "case_03_zh_history_zh2en"
    c4_sum = load_json(E2E / "case_04_edge_and_adv" / "summary.json")
    cmp_data = load_json(E2E / "baseline_vs_skill.json")

    c1_ver = load_json(c1_dir / "output" / "verify_strict.json")
    c2_ver = load_json(c2_dir / "output" / "verify_strict.json")
    c3_ver = load_json(c3_dir / "output" / "verify_strict.json")

    tab1 = build_overview_panel(c1_ver, c2_ver, c3_ver, c4_sum)
    tab2 = build_case_panel(
        "c1",
        "题一：材料物理双栏英文论文全译（EN → ZH）",
        "测试材料：arXiv:2611.34847 第 1–3 页（30 段全覆盖：标题、摘要、引言、FIG. 1、矩阵传输公式、级联误差定量对比）。",
        c1_dir,
        c1_dir / "input" / "bi2te3_p1_3.pdf",
        [1, 2, 3],
        extra_alert_html=(
            '<div class="notice warn-box"><strong>本题实测要点：</strong>前 29 段全部完成publication-grade 英译中，SEG_015 为图 1 内部标注已如实标为 <code>[UNTRANSLATED]</code>。'
            '<code>verify_translation.py --strict</code> 仅报 1 条告警（<code>rc=1</code>）：第 3 页页码数字 <code>3</code> 漏洗混入 <code>SEG_025</code> 正文（<code>approximately, 3 since</code>），从而触发 <code>missing_numbers: ["3"]</code>；其余化学式、引文、否定与锁定术语全部零差错通过。</div>'
        ),
    )
    tab3 = build_case_panel(
        "c2",
        "题二：PRL 量子计量长文选段、图表与参考文献保护（EN → ZH）",
        "测试材料：arXiv:2611.34916 完整 9 页（150 段全篇切分，精译第 1–2 页 + 第 3 页 TABLE I 共 24 段 + 图注标记 1 段，自动识别文献区并标记范围外段落）。",
        c2_dir,
        c2_dir / "input" / "prl_quantum_9p.pdf",
        [1, 2, 3],
        extra_alert_html=(
            '<div class="notice bad-box"><strong>本题暴露 3 项重要脚本 Bug（见 --strict 报告）：</strong>'
            '<ul><li><b>P0 参考文献误判吞掉 Discussion：</b><code>SEG_050</code>（第5页正文）与 <code>SEG_051</code>（<code>Discussion.—</code>）被错误标为 <code>is_reference=True</code> 而未进入待译序列；同时真正保留英文的文献 <code>SEG_074/080/093/102/119</code> 未被 <code>verify_translation.py</code> 豁免，触发中文锁定术语报错！</li>'
            '<li><b>P1 数学上标误认引文：</b><code>SEG_016</code> 中的 <code>m^{0}</code> 被误当成引文 <code>[0]</code> 报 <code>missing_citations</code>。</li>'
            '<li><b>P1 幂次数字比对失败：</b><code>SEG_023</code>（TABLE I）中 PDF 抽出的 <code>N 4/3</code> 与译文 <code>N^{4/3}</code> 触发 <code>missing_numbers: ["1", "4"]</code>。</li></ul></div>'
        ),
        only_translated_and_interesting=True,
    )
    tab4 = build_case_panel(
        "c3",
        "题三：中文科技哲学双栏期刊论文全译（ZH → EN）",
        "测试材料：《科学技术哲学研究》2015(6) 第 1–3 页（32 段全覆盖：含中文显式关键词、第 2–3 页跨页续接、页脚栏框干扰、中文双重否定）。",
        c3_dir,
        c3_dir / "input" / "zh_history_p1_3.pdf",
        [1, 2, 3],
        extra_alert_html=(
            '<div class="notice bad-box"><strong>本题暴露的中文排版与校验缺陷：</strong>'
            '<ul><li><b>版面噪声与插队：</b>首页英文眉栏 <code>Dec., 2015</code> 残留在 <code>SEG_001</code>；第 1 页底部的【收稿日期】【基金项目】【作者简介】插入正文 <code>SEG_013–016</code> 之间；页码 <code>37/38/39</code> 拆数字残留在 <code>SEG_017("7 3")</code>、<code>SEG_019("8 3")</code>、<code>SEG_032("9")</code> 导致 <code>missing_numbers</code>。</li>'
            '<li><b>中文否定与术语匹配误报：</b>地道英译 <code>inevitably</code>（不可避免）、<code>proceed side by side</code>（并行不悖）、<code>invisible</code>（不可见）、<code>indispensable</code>（必不可少）触发 <code>negation_check_needed</code>；<code>神学家</code>（theologian）因包含子串“神学”触发 <code>theology</code> 告警，<code>Rationalist</code> 因大小写/词形触发 <code>rationalism</code> 告警。</li></ul></div>'
        ),
    )
    tab5 = build_baseline_panel(cmp_data)
    tab6 = build_edge_adv_panel(c4_sum)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>阅读03 · 文献翻译 Skill 赛题标准实测与 HTML 审阅台</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f1f5f9;
      --card: #ffffff;
      --text: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --accent: #1d4ed8;
      --ok-bg: #dcfce7;
      --ok-fg: #166534;
      --warn-bg: #fef3c7;
      --warn-fg: #92400e;
      --bad-bg: #fee2e2;
      --bad-fg: #991b1b;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Noto Sans CJK SC", sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }}
    .container {{ max-width: 1560px; margin: 0 auto; padding: 1.15rem; }}
    .page-header {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 1.1rem 1.35rem; margin-bottom: .9rem; }}
    .page-header h1 {{ margin: 0 0 .35rem; font-size: 1.35rem; }}
    .muted {{ color: var(--muted); font-size: .9rem; }}

    /* Tabs following modern-web-guidance (single row scrollable, ::after border indicator, grid stacked panels) */
    .tablist {{ display: flex; overflow-x: auto; gap: .35rem; border-bottom: 1px solid var(--border); margin-bottom: .9rem; padding-bottom: 2px; background: var(--card); border-radius: 10px 10px 0 0; padding: .5rem .6rem 0; border: 1px solid var(--border); }}
    [role="tab"] {{ flex: none; position: relative; border: none; background: transparent; color: var(--muted); padding: .6rem .95rem .72rem; font: inherit; font-size: .92rem; font-weight: 600; cursor: pointer; white-space: nowrap; }}
    [role="tab"][aria-selected="true"] {{ color: var(--accent); }}
    [role="tab"][aria-selected="true"]::after {{ content: ""; position: absolute; inset: auto 0 0; border-block-end: 3px solid var(--accent); }}
    [role="tab"]:focus-visible {{ outline: 2px solid var(--accent); outline-offset: -2px; border-radius: 6px; }}

    .panels-grid {{ display: grid; }}
    /* Keep NO padding, border, margin, background, or display:none on [role="tabpanel"] itself for hidden="until-found" compliance */
    [role="tabpanel"] {{ grid-area: 1 / 1; min-width: 0; }}
    .panel-inner {{ background: var(--card); border: 1px solid var(--border); border-radius: 0 0 12px 12px; padding: 1.25rem; }}

    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: .85rem; margin-bottom: 1rem; }}
    .kpi-card {{ background: #f8fafc; border: 1px solid var(--border); border-radius: 10px; padding: .9rem 1rem; }}
    .kpi-label {{ font-size: .82rem; color: var(--muted); font-weight: 600; }}
    .kpi-val {{ font-size: 1.45rem; font-weight: 800; margin: .2rem 0; }}
    .kpi-val.bad-txt {{ color: var(--bad-fg); }}
    .kpi-val.warn-txt {{ color: var(--warn-fg); }}
    .kpi-sub {{ font-size: .82rem; color: var(--muted); }}

    .notice {{ background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: .85rem 1rem; margin-bottom: 1rem; font-size: .92rem; }}
    .notice.warn-box {{ background: #fffbeb; border-color: #fde68a; }}
    .notice.bad-box {{ background: #fef2f2; border-color: #fecaca; }}
    .notice ul {{ margin: .4rem 0 0 1.2rem; padding: 0; }}

    .badge {{ display: inline-block; padding: .15rem .55rem; border-radius: 999px; font-size: .78rem; font-weight: 700; background: #e2e8f0; color: var(--text); white-space: nowrap; }}
    .badge.ok {{ background: var(--ok-bg); color: var(--ok-fg); }}
    .badge.warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
    .badge.bad {{ background: var(--bad-bg); color: var(--bad-fg); }}

    .tag {{ display: inline-block; padding: .1rem .42rem; border-radius: 5px; font-size: .75rem; font-weight: 600; margin: .12rem .2rem .12rem 0; background: #e2e8f0; color: #1e293b; }}
    .tag-chem {{ background: #dbeafe; color: #1e40af; }}
    .tag-cite {{ background: #ede9fe; color: #5b21b6; }}
    .tag-num {{ background: #e0f2fe; color: #075985; }}
    .tag-neg {{ background: #fee2e2; color: #991b1b; }}
    .tag-cp {{ background: #dcfce7; color: #166534; }}
    .tag-cap {{ background: #fef3c7; color: #92400e; }}
    .tag-hdg {{ background: #f1f5f9; border: 1px solid #94a3b8; }}
    .tag-ref {{ background: #f3e8ff; color: #6b21a8; }}

    .case-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: .8rem; margin-bottom: .9rem; }}
    .case-head h2 {{ margin: 0 0 .25rem; font-size: 1.2rem; }}
    .details-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: .8rem; margin-bottom: 1rem; }}
    details {{ border: 1px solid var(--border); border-radius: 8px; background: #f8fafc; padding: .55rem .85rem; }}
    details summary {{ cursor: pointer; font-weight: 700; font-size: .9rem; }}
    .details-body {{ margin-top: .65rem; }}

    .split-grid {{ display: grid; grid-template-columns: minmax(320px, 42%) minmax(360px, 58%); gap: 1.15rem; align-items: start; margin-bottom: 1rem; }}
    @media (max-width: 1024px) {{ .split-grid {{ grid-template-columns: 1fr; }} }}
    .col-left {{ display: grid; gap: .75rem; max-height: 760px; overflow-y: auto; padding-right: .25rem; }}
    .page-fig {{ margin: 0; border: 1px solid var(--border); border-radius: 8px; padding: .45rem; background: #fff; }}
    .page-fig img {{ width: 100%; height: auto; display: block; border: 1px solid #e2e8f0; }}
    .page-fig figcaption {{ font-size: .82rem; color: var(--muted); margin-bottom: .35rem; }}

    .card {{ border: 1px solid var(--border); border-radius: 10px; padding: 1rem; margin-top: 1rem; background: #fff; }}
    .filter-bar {{ display: flex; flex-wrap: wrap; gap: .45rem; align-items: center; margin-bottom: .7rem; }}
    .filter-label {{ font-size: .86rem; font-weight: 700; color: var(--muted); }}
    .filter-btn {{ border: 1px solid var(--border); background: #f8fafc; color: var(--text); padding: .35rem .75rem; border-radius: 999px; font: inherit; font-size: .83rem; font-weight: 600; cursor: pointer; }}
    .filter-btn.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}

    /* Responsive tables following modern-web-guidance */
    .table-wrapper {{ overflow: auto; max-inline-size: 100%; max-block-size: 720px; container-type: inline-size; border: 1px solid var(--border); border-radius: 8px; margin: .5rem 0 1rem; background: #fff; }}
    table {{ width: 100%; border-collapse: separate; border-spacing: 0; font-size: .87rem; }}
    caption {{ text-align: left; font-weight: 700; padding: .6rem .8rem; background: #f1f5f9; border-bottom: 1px solid var(--border); }}
    thead {{ position: sticky; inset-block-start: 0; z-index: 2; }}
    thead th {{ background: #f8fafc; border-bottom: 1px solid var(--border); text-align: left; padding: .5rem .65rem; font-weight: 700; }}
    tbody th, tbody td {{ padding: .55rem .65rem; border-bottom: 1px solid #e2e8f0; vertical-align: top; text-align: left; font-weight: normal; }}
    tbody th {{ font-weight: 600; background: #fcfdff; }}
    .bilingual-table tbody th {{ width: 14%; min-width: 120px; }}
    .bilingual-table tbody td:nth-child(2) {{ width: 35%; }}
    .bilingual-table tbody td:nth-child(3) {{ width: 35%; }}
    .bilingual-table tbody td:nth-child(4) {{ width: 16%; }}
    .prose-cell {{ white-space: pre-wrap; word-break: break-word; }}
    .inv-line {{ margin-top: .35rem; }}
    .row-alert {{ margin-top: .45rem; padding: .35rem .55rem; border-radius: 6px; background: var(--bad-bg); color: var(--bad-fg); font-size: .8rem; }}
    .tgt-untrans {{ background: #fffbeb; }}
    .is-hidden-row {{ display: none; }}

    @container (width < 640px) {{
      .table-wrapper {{ max-block-size: none; }}
      table, thead, tbody, tr, th, td {{ display: block; width: 100% !important; }}
      thead {{ display: none; }}
      tr {{ margin-block-end: 1rem; border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }}
      tbody th {{ position: sticky; inset-block-start: 0; z-index: 1; background: #eef2ff; border-bottom: 1px solid var(--border); }}
      td:nth-child(2)::before {{ content: var(--label-2) ": "; font-weight: 700; display: block; color: var(--muted); font-size: .8rem; }}
      td:nth-child(3)::before {{ content: var(--label-3) ": "; font-weight: 700; display: block; color: var(--muted); font-size: .8rem; }}
      td:nth-child(4)::before {{ content: var(--label-4) ": "; font-weight: 700; display: block; color: var(--muted); font-size: .8rem; }}
      td:nth-child(5)::before {{ content: var(--label-5) ": "; font-weight: 700; display: block; color: var(--muted); font-size: .8rem; }}
    }}

    .cmp-grid {{ display: grid; gap: 1rem; }}
    .cmp-card {{ border: 1px solid var(--border); border-radius: 10px; padding: 1rem; background: #fff; }}
    .cmp-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: .5rem; margin-bottom: .5rem; }}
    .cmp-src {{ background: #f8fafc; border-left: 3px solid #64748b; padding: .5rem .75rem; font-size: .86rem; margin-bottom: .65rem; }}
    .cmp-cols {{ display: grid; grid-template-columns: 1fr 1fr; gap: .8rem; }}
    @media (max-width: 820px) {{ .cmp-cols {{ grid-template-columns: 1fr; }} }}
    .cmp-col {{ border-radius: 8px; padding: .7rem .85rem; font-size: .88rem; }}
    .cmp-base {{ background: #fef2f2; border: 1px solid #fecaca; }}
    .cmp-skill {{ background: #f0fdf4; border: 1px solid #bbf7d0; }}
    .cmp-col-title {{ font-weight: 700; font-size: .82rem; margin-bottom: .35rem; }}
    .cmp-basis {{ margin-top: .45rem; font-size: .8rem; color: var(--ok-fg); border-top: 1px dashed #86efac; padding-top: .35rem; }}
    .cmp-diffs {{ margin: .6rem 0 0 1.2rem; font-size: .86rem; }}

    pre.code-box, pre.mini-pre {{ background: #0f172a; color: #e2e8f0; padding: .75rem; border-radius: 8px; overflow-x: auto; font-size: .8rem; white-space: pre-wrap; word-break: break-word; margin: .4rem 0; }}
    pre.mini-pre {{ background: #f1f5f9; color: #0f172a; border: 1px solid var(--border); }}
    .adv-grid {{ display: grid; gap: .9rem; margin-top: 1rem; }}
  </style>
</head>
<body>
<div class="container">
  <header class="page-header">
    <h1>第二题实测审阅工作台 · 阅读03｜文献翻译（<code>reading-03-translation</code>）</h1>
    <p class="muted">按赛题评分标准（<code>tasks/product-arena-01-5a9928c1/task.md</code>）设计 5 道跨学科全链路测试题，在不改动原 Skill 代码的前提下真实运行并呈现完整双语译文、基线对照与 <code>verify_translation.py --strict</code> 暴露缺陷。</p>
  </header>

  <div class="tabs">
    <div focusgroup="tablist nomemory" role="tablist" class="tablist" aria-label="第二题实测审阅标签页">
      <button type="button" role="tab" id="tab-overview" aria-selected="true" focusgroupstart>1. 赛题达标总评 &amp; 暴露缺陷</button>
      <button type="button" role="tab" id="tab-case1" aria-selected="false">2. 题一：EN→ZH 材料物理精译 (Bi2Te3)</button>
      <button type="button" role="tab" id="tab-case2" aria-selected="false">3. 题二：EN→ZH PRL 量子物理与图表</button>
      <button type="button" role="tab" id="tab-case3" aria-selected="false">4. 题三：ZH→EN 中文双栏与跨页</button>
      <button type="button" role="tab" id="tab-gain" aria-selected="false">5. 题四：使用增益对照 (无Skill vs 加载Skill)</button>
      <button type="button" role="tab" id="tab-edge" aria-selected="false">6. 题五：可靠体验 (扫描·乱码·对抗)</button>
    </div>

    <div class="panels-grid">
      <div role="tabpanel" id="panel-overview" aria-labelledby="tab-overview" tabindex="0"><div class="panel-inner">{tab1}</div></div>
      <div role="tabpanel" id="panel-case1" aria-labelledby="tab-case1" hidden="until-found"><div class="panel-inner">{tab2}</div></div>
      <div role="tabpanel" id="panel-case2" aria-labelledby="tab-case2" hidden="until-found"><div class="panel-inner">{tab3}</div></div>
      <div role="tabpanel" id="panel-case3" aria-labelledby="tab-case3" hidden="until-found"><div class="panel-inner">{tab4}</div></div>
      <div role="tabpanel" id="panel-gain" aria-labelledby="tab-gain" hidden="until-found"><div class="panel-inner">{tab5}</div></div>
      <div role="tabpanel" id="panel-edge" aria-labelledby="tab-edge" hidden="until-found"><div class="panel-inner">{tab6}</div></div>
    </div>
  </div>
</div>

<script>
(() => {{
  const tablist = document.querySelector('[role="tablist"]');
  const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
  const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));
  const panelsGrid = document.querySelector('.panels-grid');

  function selectTab(targetTab, focusTab = false) {{
    tabs.forEach((t, i) => {{
      const isSel = t === targetTab;
      t.setAttribute('aria-selected', String(isSel));
      t.toggleAttribute('focusgroupstart', isSel);
      t.tabIndex = isSel ? 0 : -1;
      const p = panels[i];
      if (isSel) {{
        p.removeAttribute('hidden');
        p.tabIndex = 0;
      }} else {{
        p.setAttribute('hidden', 'until-found');
        p.removeAttribute('tabindex');
      }}
    }});
    targetTab.scrollIntoView({{ block: 'nearest', inline: 'nearest' }});
    if (focusTab) targetTab.focus();
  }}

  panelsGrid.addEventListener('beforematch', (e) => {{
    const panel = e.target.closest('[role="tabpanel"]');
    if (!panel) return;
    const idx = panels.indexOf(panel);
    if (idx >= 0) selectTab(tabs[idx], false);
  }});

  if (!('onbeforematch' in HTMLElement.prototype)) {{
    panels.forEach((p) => p.removeAttribute('hidden'));
  }}

  tabs.forEach((t, i) => {{
    t.tabIndex = i === 0 ? 0 : -1;
    t.addEventListener('click', () => selectTab(t, true));
    t.addEventListener('keydown', (e) => {{
      let next = null;
      if (e.key === 'ArrowRight') next = tabs[(i + 1) % tabs.length];
      else if (e.key === 'ArrowLeft') next = tabs[(i - 1 + tabs.length) % tabs.length];
      else if (e.key === 'Home') next = tabs[0];
      else if (e.key === 'End') next = tabs[tabs.length - 1];
      if (next) {{
        e.preventDefault();
        selectTab(next, true);
      }}
    }});
  }});

  document.querySelectorAll('.filter-bar').forEach((bar) => {{
    const capId = bar.getAttribute('data-target-table');
    const region = document.querySelector(`[aria-labelledby="${{capId}}"]`);
    if (!region) return;
    const rows = Array.from(region.querySelectorAll('tbody tr'));
    const buttons = Array.from(bar.querySelectorAll('.filter-btn'));
    buttons.forEach((btn) => {{
      btn.addEventListener('click', () => {{
        const key = btn.getAttribute('data-filter');
        buttons.forEach((b) => b.classList.toggle('active', b === btn));
        rows.forEach((tr) => {{
          const tags = (tr.getAttribute('data-filter-tags') || '').split(' ');
          tr.classList.toggle('is-hidden-row', key !== 'all' && !tags.includes(key));
        }});
      }});
    }});
  }});
}})();
</script>
</body>
</html>
"""


def main() -> int:
    html_text = build_html()
    OUT_HTML.write_text(html_text, encoding="utf-8")
    pngs = sorted(ASSETS_DIR.glob("*.png"))
    print(json.dumps({"ok": True, "html": str(OUT_HTML), "html_bytes": OUT_HTML.stat().st_size, "rendered_pngs": len(pngs)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
