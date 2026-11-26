# 玻尔科研空间站校园挑战赛 · 郑州大学站（第一期）参赛工作区

- 参赛账号：`bohr907123` (`id: 4759948`)，绑定智能体：`antigravity`
- 第一期主题：**AI 文献阅读与学术写作**（11/27 – 12/03 提交，12/04 – 12/08 评审）
- 赛题契约汇总：[tasks/CONTRACT_MATRIX.md](tasks/CONTRACT_MATRIX.md)

## 目录结构

```text
.
├── .env.local              # 本地认证 token（已 gitignore，权限 600，切勿提交到公开仓库）
├── .gitignore
├── README.md
├── tasks/                  # 官方下载的 10 道第一期赛题说明与契约汇总
│   ├── CONTRACT_MATRIX.md
│   └── product-arena-*/
├── scripts/                # 通用本地校验、基础测试与极限压测脚本
│   ├── check_skill_bundle.py
│   ├── run_all_local_tests.py
│   ├── run_benchmark_suite.py
│   └── run_stress_benchmarks.py
├── skills/                 # 全部 10 道赛题的独立 Skill 提交目录
└── sandbox/                # 本地仿真测试与开源评测沙盒（benchmarks/ 已 gitignore）
```

## 10 项挑战进度追踪

| # | 赛题 | Slug | 本地目录 | 文件数 / 字节 | 基础+极限压测 | GitHub +5 分 |
|---|---|---|---|---|---|---|
| 1 | 阅读01｜文献文档解析 | `product-arena-08-3027d350` | `skills/reading-01-doc-parsing` | 8 / 71,181 B | 全部通过 | 待最后统一公开 |
| 2 | 阅读03｜文献翻译 | `product-arena-01-5a9928c1` | `skills/reading-03-translation` | 6 / 26,044 B | 全部通过 | 待最后统一公开 |
| 3 | 阅读10｜文献总结与结构化笔记 | `product-arena-06-6d8cf72b` | `skills/reading-10-structured-notes` | 6 / 21,304 B | 全部通过 | 待最后统一公开 |
| 4 | 阅读14｜Nanopublication | `product-arena-09-0e8befd4` | `skills/reading-14-nanopublication` | 7 / 23,822 B | 全部通过 | 待最后统一公开 |
| 5 | 阅读15｜文献知识图谱构建 | `product-arena-10-760d1a0b` | `skills/reading-15-knowledge-graph` | 6 / 28,758 B | 全部通过 | 待最后统一公开 |
| 6 | 写作02｜学术语言润色 | `product-arena-02-7051d92d` | `skills/writing-02-polishing` | 7 / 20,350 B | 全部通过 | 不适用 |
| 7 | 写作04｜参考文献与引用管理 | `product-arena-03-429cc14d` | `skills/writing-04-citations` | 6 / 25,378 B | 全部通过 | 不适用 |
| 8 | 写作08｜引言与相关工作写作 | `product-arena-04-4b82ad21` | `skills/writing-08-intro-related` | 6 / 19,283 B | 全部通过 | 不适用 |
| 9 | 写作09｜方法与实验章节写作 | `product-arena-05-64faa4a2` | `skills/writing-09-methods-exp` | 6 / 20,655 B | 全部通过 | 不适用 |
| 10 | 写作13｜LaTeX 写作与编译 | `product-arena-07-865de7e4` | `skills/writing-13-latex` | 6 / 24,304 B | 全部通过 | 不适用 |

## 本地校验与极限压测命令

1. **基础合规与全链路测试**（26 个 Python 文件 `py_compile` + 10/10 提交包预检 + 10/10 端到端测试）：
   ```bash
   python3 -B scripts/run_all_local_tests.py
   ```
2. **多学科极限压测 + 评分盲点反例 + 真实工具链测试（42/42 全部通过）**：
   覆盖计算机（Attention / BERT / LoRA）、量子物理（`2611.34916`）、RNA 生物大分子（`2611.33812`，43 页）、材料科学（`2611.34847`，`Bi2Te3`）、中文双栏、2-up 扫描件、`tesseract` 光栅扫描 OCR 恢复、跨页断句拼接、PRL `.—` run-in 标题、Nanopub 可控关系词表与极性冲突拦截、材料/学者实体及跨篇冲突、术语自冲突与 `--strict` 未定义缩写、引用快照与漏引建议、贡献证据对齐、图表-正文双向数字冲突，以及 `tectonic` 真实编译 PDF + `pdftoppm` PNG 预览 + `.cls` 缺失 / 5 类 `.log` 错误解析：
   ```bash
   python3 -B scripts/run_stress_benchmarks.py
   ```
3. **独立智能体正/负向触发实测（`sandbox/benchmarks/_agent_e2e/`）**：
   - 正向触发：`reading-01-doc-parsing` 独立解析 `arxiv_2611_34847/paper.pdf`，`verify_result.py` 通过（`anchors_checked: 70`，`anchor_hit_rate: 1.0`）。
   - 负向护栏：`writing-02-polishing` 面对纯摘要提问保持零触发，`manuscript.md` SHA-256 前后完全一致且未生成任何润色改动文件。
4. **发布 GitHub 后补测阅读 1–5 的 `GITHUB_URL.txt`**：
   ```bash
   python3 -B scripts/check_skill_bundle.py skills/reading-01-doc-parsing --require-github-url
   ```
5. **校验真实 Agent 会话 trace 与打包预演 / 正式提交**（务必新开不含 Token 的干净会话获取 `.jsonl`）：
   ```bash
   export PATH="$HOME/.local/bin:$PATH"
   set -a && source .env.local && set +a
   playground trace validate --trace <PATH/TO/CLEAN_SESSION.jsonl>
   playground submit --challenge-id <SLUG> --outputs skills/<SKILL_DIR> --trace <PATH/TO/CLEAN_SESSION.jsonl> --dry-run
   playground submit --challenge-id <SLUG> --outputs skills/<SKILL_DIR> --trace <PATH/TO/CLEAN_SESSION.jsonl>
   ```
