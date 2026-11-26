#!/usr/bin/env python3
"""Preflight validator for Bohrium Playground Skill bundles."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024

SECRET_PATTERNS = [
    re.compile(r"asp_[0-9a-fA-F]{20,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"PLAYGROUND_TOKEN\s*=\s*['\"]?asp_"),
]

LOCAL_PATH_PATTERN = re.compile(r"(?<![A-Za-z0-9_])/Users/[A-Za-z0-9_.-]+")
JUNK_NAMES = {".DS_Store", "Thumbs.db"}
JUNK_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}


def parse_yaml_frontmatter(text: str) -> tuple[dict[str, str], list[str]]:
    """Parse minimal YAML frontmatter from SKILL.md without external deps."""
    errors: list[str] = []
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return {}, ["SKILL.md must start with YAML frontmatter '---'."]
    lines = text.splitlines()
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, ["SKILL.md YAML frontmatter is missing closing '---'."]

    data: dict[str, str] = {}
    current_key: str | None = None
    for raw in lines[1:end_idx]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if raw.startswith((" ", "\t")) and current_key is not None:
            data[current_key] = (data[current_key] + " " + stripped).strip()
            continue
        if ":" not in raw:
            errors.append(f"Invalid YAML frontmatter line: {raw!r}")
            continue
        k, v = raw.split(":", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        data[key] = "" if val in ("|", ">", "|-", ">-") else val
        current_key = key

    if not data.get("name"):
        errors.append("SKILL.md frontmatter requires non-empty 'name'.")
    if not data.get("description"):
        errors.append("SKILL.md frontmatter requires non-empty 'description'.")
    return data, errors


def validate_skill_dir(
    skill_dir: Path,
    require_github_url: bool = False,
    ignore_junk: bool = False,
) -> dict[str, Any]:
    """Validate a skill directory against Harbor submission limits."""
    errors: list[str] = []
    warnings: list[str] = []

    if not skill_dir.exists() or not skill_dir.is_dir():
        return {
            "ok": False,
            "skill_dir": str(skill_dir),
            "errors": [f"Directory does not exist: {skill_dir}"],
            "warnings": [],
        }

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        errors.append("Missing required root file: SKILL.md")

    files: list[Path] = []
    total_bytes = 0

    for root, dirs, filenames in os.walk(skill_dir, followlinks=False):
        root_path = Path(root)
        # Check directory symlinks
        for d in list(dirs):
            d_path = root_path / d
            if d_path.is_symlink():
                errors.append(f"Symlink directory forbidden: {d_path.relative_to(skill_dir)}")
                dirs.remove(d)
            elif ignore_junk and d in JUNK_DIRS:
                dirs.remove(d)
            elif d in JUNK_DIRS:
                errors.append(f"Junk/VCS directory forbidden in submission: {d_path.relative_to(skill_dir)}")
                dirs.remove(d)

        for fname in filenames:
            f_path = root_path / fname
            rel = str(f_path.relative_to(skill_dir))
            if f_path.is_symlink():
                errors.append(f"Symlink file forbidden: {rel}")
                continue
            if fname in JUNK_NAMES:
                if ignore_junk:
                    continue
                errors.append(f"Junk file forbidden in submission: {rel}")
                continue
            files.append(f_path)

    file_count = len(files)
    if file_count > MAX_FILES:
        errors.append(f"File count {file_count} exceeds limit of {MAX_FILES}.")

    frontmatter: dict[str, str] = {}
    for f_path in sorted(files):
        rel = str(f_path.relative_to(skill_dir))
        size = f_path.stat().st_size
        total_bytes += size
        if size > MAX_FILE_BYTES:
            errors.append(f"File {rel} size ({size} bytes) exceeds 500 KB ({MAX_FILE_BYTES} bytes).")

        raw_bytes = f_path.read_bytes()
        if b"\x00" in raw_bytes:
            errors.append(f"Binary / NUL-byte file forbidden (must be UTF-8 text): {rel}")
            continue
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"Non-UTF-8 file forbidden ({exc}): {rel}")
            continue

        if rel == "SKILL.md":
            frontmatter, fm_errs = parse_yaml_frontmatter(text)
            errors.extend(fm_errs)

        for pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"Potential secret/token detected in {rel} matching {pat.pattern}")

        if LOCAL_PATH_PATTERN.search(text):
            errors.append(f"Hardcoded local /Users/... path detected in {rel}")

    if total_bytes > MAX_TOTAL_BYTES:
        errors.append(f"Total size ({total_bytes} bytes) exceeds 2 MB ({MAX_TOTAL_BYTES} bytes).")

    github_file = skill_dir / "GITHUB_URL.txt"
    if require_github_url:
        if not github_file.is_file():
            errors.append("Missing required GITHUB_URL.txt (--require-github-url).")
        else:
            lines = [ln.strip() for ln in github_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            if not lines or not lines[0].startswith("https://github.com/"):
                errors.append("GITHUB_URL.txt line 1 must be a public https://github.com/... URL.")
    elif not github_file.is_file():
        warnings.append("GITHUB_URL.txt not present (required for Reading #1-#5 +5 bonus points).")

    return {
        "ok": len(errors) == 0,
        "skill_dir": str(skill_dir),
        "frontmatter": frontmatter,
        "file_count": file_count,
        "total_bytes": total_bytes,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Bohrium Playground Skill bundle.")
    parser.add_argument("skill_dir", type=Path, help="Path to the skill directory")
    parser.add_argument("--require-github-url", action="store_true", help="Require GITHUB_URL.txt at root")
    parser.add_argument("--ignore-junk", action="store_true", help="Ignore .DS_Store / __pycache__ during check")
    args = parser.parse_args()

    report = validate_skill_dir(
        args.skill_dir.resolve(),
        require_github_url=args.require_github_url,
        ignore_junk=args.ignore_junk,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
