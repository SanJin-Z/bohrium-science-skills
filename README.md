# Bohrium Science Space Challenge · Period 1 (AI Literature Reading & Academic Writing)

Local workspace and skill implementations for the 10 Period 1 challenges of the Bohrium Science Space Challenge.

## Directory Structure

```text
.
├── .gitignore
├── README.md
├── tasks/                  # Official task specs & CONTRACT_MATRIX.md
├── scripts/                # Bundle validation & local/stress test suites
└── skills/                 # 10 independent skill submissions
```

## Challenge Skill Mapping

| # | Challenge | Slug | Skill Directory | GitHub +5 |
|---|---|---|---|---|
| 1 | 阅读01｜文献文档解析 | `product-arena-08-3027d350` | `skills/reading-01-doc-parsing` | Yes |
| 2 | 阅读03｜文献翻译 | `product-arena-01-5a9928c1` | `skills/reading-03-translation` | Yes |
| 3 | 阅读10｜文献总结与结构化笔记 | `product-arena-06-6d8cf72b` | `skills/reading-10-structured-notes` | Yes |
| 4 | 阅读14｜Nanopublication | `product-arena-09-0e8befd4` | `skills/reading-14-nanopublication` | Yes |
| 5 | 阅读15｜文献知识图谱构建 | `product-arena-10-760d1a0b` | `skills/reading-15-knowledge-graph` | Yes |
| 6 | 写作02｜学术语言润色 | `product-arena-02-7051d92d` | `skills/writing-02-polishing` | No |
| 7 | 写作04｜参考文献与引用管理 | `product-arena-03-429cc14d` | `skills/writing-04-citations` | No |
| 8 | 写作08｜引言与相关工作写作 | `product-arena-04-4b82ad21` | `skills/writing-08-intro-related` | No |
| 9 | 写作09｜方法与实验章节写作 | `product-arena-05-64faa4a2` | `skills/writing-09-methods-exp` | No |
| 10 | 写作13｜LaTeX 写作与编译 | `product-arena-07-865de7e4` | `skills/writing-13-latex` | No |

## Verification Commands

1. Syntax, bundle compliance, and 10/10 E2E smoke tests:
   ```bash
   python3 -B scripts/run_all_local_tests.py
   ```
2. Multi-discipline & adversarial stress benchmark suite:
   ```bash
   python3 -B scripts/run_stress_benchmarks.py
   ```
3. Single-skill bundle validation (add `--require-github-url` for reading 1–5):
   ```bash
   python3 -B scripts/check_skill_bundle.py skills/reading-01-doc-parsing --require-github-url
   ```
