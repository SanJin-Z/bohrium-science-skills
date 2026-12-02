#!/usr/bin/env python3
"""Scan code, configs, logs, and notes to extract grounded experimental facts and draft Methods/Experiments."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

KEY_VAL_RE = re.compile(
    r"""^\s*["']?([A-Za-z_][A-Za-z0-9_.-]{1,40})["']?\s*[:=]\s*([^\n#;]{1,80})"""
)
ARG_DEFAULT_RE = re.compile(r"--([A-Za-z0-9_-]+).*?default\s*=\s*([^,)\s]+)")
PY_KWARG_RE = re.compile(
    r"\b(lr|learning_rate|batch_size|epochs|epoch|dropout|weight_decay|warmup_steps|max_length|temperature|top_p|seed|rank|lora_r|lora_alpha)\s*=\s*(['\"]?-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?['\"]?)(?![A-Za-z0-9_.])",
    re.I,
)
CMD_START_RE = re.compile(r"^(?:[A-Z_][A-Z0-9_]*=\S+\s+)*(?:python3?|bash|sh|torchrun|accelerate)\s+")
CLI_FLAG_RE = re.compile(r"--([A-Za-z0-9_-]+)(?:\s+|=)([^\s\\]+)")
SEED_RE = re.compile(r"\b(?:seed|random_state)\s*[:=]\s*(\d+)\b", re.I)
SPLIT_RE = re.compile(r"\b(train|val(?:idation)?|test|dev)\s*(?:split|size|samples?|set)?\s*[:=]?\s*(\d+(?:\.\d+)?%?)", re.I)
METRIC_LOG_RE = re.compile(r"\b(loss|acc(?:uracy)?|f1|rmse|mae|bleu|rouge|auc)\s*[:=]\s*(-?\d+(?:\.\d+)?%?)", re.I)

TRACKED_PARAMS = {
    "lr",
    "learning_rate",
    "batch_size",
    "epochs",
    "epoch",
    "optimizer",
    "model",
    "dropout",
    "weight_decay",
    "warmup_steps",
    "max_length",
    "temperature",
    "top_p",
    "seed",
    "rank",
    "lora_r",
    "lora_alpha",
    "dataset",
    "device",
    "gpu",
    "gpus",
}
CLI_HYPERPARAMS = {
    "lr",
    "learning_rate",
    "batch_size",
    "epochs",
    "epoch",
    "seed",
    "dropout",
    "weight_decay",
    "warmup_steps",
    "max_length",
    "temperature",
    "top_p",
    "rank",
    "lora_r",
    "lora_alpha",
}
REPRO_REQUIRED = ("seed", "hardware", "software_versions", "dataset_splits", "baselines", "evaluation_metric")


def _norm_param_name(name: str) -> str:
    nk = name.strip().lower().replace("-", "_")
    if nk == "lr":
        return "learning_rate"
    if nk == "epoch":
        return "epochs"
    return nk


def _canonical_value(val: str) -> str:
    s = val.strip().strip("\"'")
    try:
        return f"{float(s):.12g}"
    except ValueError:
        return s.lower()


def _is_literal_default(raw_val: str) -> bool:
    v = raw_val.strip()
    if not v or v in ("None", "True", "False"):
        return False
    if (v.startswith("'") and v.endswith("'")) or (v.startswith('"') and v.endswith('"')):
        return True
    try:
        float(v)
        return True
    except ValueError:
        return False


def _scan_files(input_dir: Path, case_path: Path | None) -> list[Path]:
    exts = {".py", ".yaml", ".yml", ".json", ".toml", ".ini", ".cfg", ".log", ".txt", ".md", ".sh", ".csv"}
    files: list[Path] = []
    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in exts:
                continue
            if case_path and p.resolve() == case_path.resolve():
                continue
            if p.name == "task.md":
                continue
            files.append(p)
    return files


def _rel_path(path: Path, base_dir: Path | None) -> str:
    if base_dir is not None:
        try:
            return path.resolve().relative_to(base_dir.resolve()).as_posix()
        except ValueError:
            pass
    return path.name


def extract_facts(files: list[Path], base_dir: Path | None = None) -> dict[str, Any]:
    params: list[dict[str, Any]] = []
    seeds: list[dict[str, Any]] = []
    splits: list[dict[str, Any]] = []
    metrics: list[dict[str, Any]] = []
    commands: list[dict[str, Any]] = []
    baselines: list[str] = []
    seen_params: set[tuple[str, str, str]] = set()
    seen_seeds: set[tuple[str, str]] = set()

    def _add_param(name: str, value: str, applies_to: str, source: str) -> None:
        key = (name.lower(), value, source)
        if key not in seen_params:
            seen_params.add(key)
            params.append({"name": name, "value": value, "unit": "see_source", "applies_to": applies_to, "source": source})

    def _add_seed(seed_val: str, source: str) -> None:
        key = (seed_val, source)
        if key not in seen_seeds:
            seen_seeds.add(key)
            seeds.append({"seed": seed_val, "source": source})

    for f in files:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        rel = _rel_path(f, base_dir)
        in_cmd_continuation = False
        cmd_parts: list[str] = []
        cmd_start_lno = 0

        for lno, raw in enumerate(lines, start=1):
            ln = raw.strip()
            if not ln or ln.startswith("#"):
                if in_cmd_continuation and not ln.endswith("\\"):
                    commands.append({"command": " ".join(cmd_parts)[:240], "source": f"{rel}:{cmd_start_lno}"})
                    in_cmd_continuation = False
                    cmd_parts = []
                continue

            is_cmd_line = bool(CMD_START_RE.match(ln)) or in_cmd_continuation
            if CMD_START_RE.match(ln) and not in_cmd_continuation:
                cmd_start_lno = lno
                cmd_parts = [ln.rstrip("\\").strip()]
                in_cmd_continuation = ln.endswith("\\")
                if not in_cmd_continuation:
                    commands.append({"command": " ".join(cmd_parts)[:240], "source": f"{rel}:{cmd_start_lno}"})
                    cmd_parts = []
            elif in_cmd_continuation:
                cmd_parts.append(ln.rstrip("\\").strip())
                if not ln.endswith("\\"):
                    commands.append({"command": " ".join(cmd_parts)[:240], "source": f"{rel}:{cmd_start_lno}"})
                    in_cmd_continuation = False
                    cmd_parts = []

            if is_cmd_line:
                for ck, cv in CLI_FLAG_RE.findall(ln):
                    ck_norm = ck.lower().replace("-", "_")
                    cv_clean = cv.strip("\"'")
                    if ck_norm in CLI_HYPERPARAMS and not cv_clean.startswith("$"):
                        _add_param(ck_norm, cv_clean, "cli_override", f"{rel}:{lno}")
                        if ck_norm == "seed" and cv_clean.isdigit():
                            _add_seed(cv_clean, f"{rel}:{lno}")

            sm = SEED_RE.search(ln) or re.search(r"(?:manual_seed|seed)\((\d+)\)", ln)
            if sm:
                _add_seed(sm.group(1), f"{rel}:{lno}")

            for sp_k, sp_v in SPLIT_RE.findall(ln):
                splits.append({"split": sp_k.lower(), "value": sp_v, "source": f"{rel}:{lno}"})

            for mk, mv in METRIC_LOG_RE.findall(ln):
                metrics.append({"metric": mk.lower(), "value": mv, "source": f"{rel}:{lno}"})

            for ak, av in ARG_DEFAULT_RE.findall(ln):
                if not _is_literal_default(av):
                    continue
                ak_norm = ak.lower().replace("-", "_")
                av_clean = av.strip("'\"")
                if ak_norm in CLI_HYPERPARAMS:
                    _add_param(ak_norm, av_clean, "cli_arg", f"{rel}:{lno}")
                    if ak_norm == "seed" and av_clean.isdigit():
                        _add_seed(av_clean, f"{rel}:{lno}")

            if f.suffix.lower() == ".py":
                for pk, pv in PY_KWARG_RE.findall(ln):
                    pv_clean = pv.strip("'\"")
                    _add_param(pk, pv_clean, "python_kwarg", f"{rel}:{lno}")
                    if pk.lower() == "seed" and pv_clean.isdigit():
                        _add_seed(pv_clean, f"{rel}:{lno}")

            if f.suffix.lower() in (".yaml", ".yml", ".ini", ".cfg", ".toml", ".log", ".txt", ".json"):
                km = KEY_VAL_RE.match(ln.strip(", "))
                if km:
                    k = km.group(1).strip("\"' ")
                    v = km.group(2).strip("\"', ")
                    k_norm = k.lower().replace("-", "_")
                    if k_norm in TRACKED_PARAMS:
                        _add_param(k, v, "config_or_log", f"{rel}:{lno}")
                    if "baseline" in k.lower() and v:
                        baselines.append(f"{v} ({rel}:{lno})")

        if in_cmd_continuation and cmd_parts:
            commands.append({"command": " ".join(cmd_parts)[:240], "source": f"{rel}:{cmd_start_lno}"})

    missing: list[str] = []
    if not seeds:
        missing.append("seed / random_state not reported in supplied artifacts")
    if not splits:
        missing.append("dataset_splits (train/val/test counts or ratios) not reported")
    if not baselines:
        missing.append("baseline versions & equal-budget settings not explicitly listed")
    missing.append("hardware & exact software/package versions (verify with author if not in logs)")

    # Detect cross-file parameter conflicts (e.g. lr in config.yaml vs run.sh)
    conflicts: list[dict[str, Any]] = []
    by_norm_name: dict[str, list[dict[str, Any]]] = {}
    for p in params:
        by_norm_name.setdefault(_norm_param_name(p["name"]), []).append(p)
    for nk, plist in by_norm_name.items():
        vals = {_canonical_value(p["value"]) for p in plist}
        if len(vals) > 1:
            conflicts.append({
                "parameter": nk,
                "values": [{"value": p["value"], "source": p["source"]} for p in plist],
            })

    follow_ups: list[dict[str, Any]] = []
    for c in conflicts:
        desc = ", ".join(f"{v['value']} ({v['source']})" for v in c["values"])
        follow_ups.append({
            "category": "parameter_conflict",
            "parameter": c["parameter"],
            "question": f"Parameter '{c['parameter']}' has conflicting values across artifacts ({desc}); which effective value was used in the reported run?",
            "reason": "Cross-file parameter conflict detected.",
        })
    if not seeds:
        follow_ups.append({"category": "reproducibility", "question": "What random seed(s) and repetition counts were used?", "reason": "No seed/random_state found in configs or scripts."})
    if not splits:
        follow_ups.append({"category": "dataset_splits", "question": "What are exact train/val/test split sizes and preprocessing rules?", "reason": "No split specification found."})
    if not baselines:
        follow_ups.append({"category": "equal_budget_baselines", "question": "Which baseline versions were run under identical compute/token budgets?", "reason": "No explicit baseline comparison config found."})
    follow_ups.append({"category": "environment", "question": "Confirm exact GPU/CPU hardware and Python/framework versions.", "reason": "Required for full reproducibility."})

    return {
        "parameters": params[:60],
        "parameter_conflicts": conflicts,
        "seeds": seeds,
        "splits": splits,
        "metrics_observed": metrics[:30],
        "commands": commands[:15],
        "baselines": baselines,
        "missing_for_author_confirmation": missing,
        "author_follow_up_questions": follow_ups,
    }


def _draft_sections(facts: dict[str, Any]) -> tuple[str, str]:
    param_summary = ", ".join(f"{p['name']}={p['value']} [{p['source']}]" for p in facts["parameters"][:12])
    split_summary = ", ".join(f"{s['split']}={s['value']} [{s['source']}]" for s in facts["splits"][:6])
    cmd_summary = "; ".join(f"`{c['command']}` [{c['source']}]" for c in facts["commands"][:3])
    conflict_summary = "; ".join(
        f"{c['parameter']} (" + " vs ".join(f"{v['value']} [{v['source']}]" for v in c["values"]) + ")"
        for c in facts.get("parameter_conflicts", [])
    )

    methods_lines = [
        "## Methods",
        "",
        "1. **Step 1 — Configuration & Hyperparameter Loading:** "
        f"Input: supplied configuration/script artifacts -> Operation: load extracted parameters ({param_summary or 'not_reported_in_supplied_files'}) -> "
        "Output: initialized training/evaluation state -> Stop condition: parameter schema validated.",
        "2. **Step 2 — Execution Pipeline:** "
        f"Input: initialized configuration & dataset -> Operation: run {cmd_summary or 'not_reported_in_supplied_files'} -> "
        "Output: trained checkpoints and evaluation logs -> Stop condition: configured epoch/step budget reached.",
    ]
    if conflict_summary:
        methods_lines.append(
            f"3. **Step 3 — Cross-File Parameter Conflict Notice:** Discrepancy detected for {conflict_summary}; "
            "effective runtime override requires confirmation against execution logs or author input (`not_reported_confirm_with_author`)."
        )
    methods = "\n".join(methods_lines)

    experiments = (
        "## Experiments\n\n"
        f"- **Dataset & Train/Val/Test Separation:** {split_summary or 'not_reported_confirm_with_author'}.\n"
        f"- **Random Seeds & Repetitions:** {', '.join(s['seed'] + ' [' + s['source'] + ']' for s in facts['seeds']) or 'not_reported_confirm_with_author'}.\n"
        "- **Hardware & Software Environment:** not_reported_confirm_with_author.\n"
        f"- **Baselines & Equal-Budget Protocol:** {', '.join(facts['baselines']) or 'not_reported_confirm_with_author'}.\n"
        f"- **Observed Log Metrics:** {', '.join(m['metric'] + '=' + m['value'] + ' [' + m['source'] + ']' for m in facts['metrics_observed'][:8]) or 'not_reported'}.\n"
        "- **Limitations & Failure Scenarios:** not_reported_confirm_with_author."
    )
    return methods, experiments


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract experimental facts and scaffold Methods & Experiments.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    case_data: dict[str, Any] = {}
    if args.case_json.is_file():
        case_data = json.loads(args.case_json.read_text(encoding="utf-8"))

    scan_dir = args.input_dir or (args.case_json.parent if args.case_json else Path("."))
    files = _scan_files(scan_dir, args.case_json)
    if not files and not case_data:
        res = {
            "case_id": "",
            "status": "failed",
            "sources": [],
            "uncertainty": [{"issue": "missing_inputs", "detail": "No config, code, or log files found."}],
            "change_records": [{"step": "extract_exp_facts", "summary": "No input files found."}],
        }
        (args.output_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1

    facts = extract_facts(files, base_dir=scan_dir)
    (args.work_dir / "exp_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")

    methods, experiments = _draft_sections(facts)

    result: dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = {} if isinstance(v, dict) else ([] if isinstance(v, list) else "")

    result["case_id"] = case_data.get("case_id", result.get("case_id", ""))
    result["status"] = "partial" if (facts["missing_for_author_confirmation"] or facts["parameter_conflicts"]) else "completed"
    result["sources"] = [{"path": str(f)} for f in files]
    result["methods_text"] = methods
    result["experiments_text"] = experiments
    result["parameter_table"] = facts["parameters"]
    result["parameter_conflicts"] = facts.get("parameter_conflicts", [])
    result["reproducibility_checklist"] = {
        "commands": facts["commands"],
        "seeds": facts["seeds"],
        "splits": facts["splits"],
        "missing_items": facts["missing_for_author_confirmation"],
    }
    result["missing_for_author_confirmation"] = facts["missing_for_author_confirmation"]
    result["author_follow_up_questions"] = facts.get("author_follow_up_questions", [])
    result["uncertainty"] = [
        {"issue": "unreported_reproducibility_item", "detail": m}
        for m in facts["missing_for_author_confirmation"]
    ] + [
        {"issue": "parameter_conflict", "parameter": c["parameter"], "values": c["values"]}
        for c in facts.get("parameter_conflicts", [])
    ]
    result["change_records"] = [
        {
            "step": "extract_exp_facts",
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": (
                f"Scanned {len(files)} artifact(s); extracted {len(facts['parameters'])} params, "
                f"{len(facts['parameter_conflicts'])} conflict(s), and {len(facts['metrics_observed'])} metrics."
            ),
        }
    ]
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Extracted {len(facts['parameters'])} params from {len(files)} files -> {args.output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
