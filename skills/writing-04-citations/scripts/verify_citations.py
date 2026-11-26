#!/usr/bin/env python3
"""Verify bi-directional consistency between in-text citations and bibliography."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NUM_CITE_BRACKET_RE = re.compile(r"\[(\d+(?:\s*[-,]\s*\d+)*)\]")
LATEX_CITE_RE = re.compile(r"\\cite[pt]?\*?(?:\[[^\]]*\])*\{([^}]+)\}")


def _expand(spec: str) -> list[str]:
    out: list[str] = []
    for p in spec.split(","):
        p = p.strip()
        if "-" in p:
            a, b = p.split("-", 1)
            if a.strip().isdigit() and b.strip().isdigit():
                out.extend(str(n) for n in range(int(a), int(b) + 1))
        elif p.isdigit():
            out.append(p)
    return out


def verify_citations(case_path: Path, result_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not result_path.is_file():
        return {"ok": False, "errors": [f"Missing result.json: {result_path}"], "warnings": []}

    res = json.loads(result_path.read_text(encoding="utf-8"))
    if case_path.is_file():
        cd = json.loads(case_path.read_text(encoding="utf-8"))
        if cd.get("case_id") and res.get("case_id") != cd["case_id"]:
            errors.append("case_id mismatch.")
        if isinstance(cd.get("output_contract"), dict):
            miss = [k for k in cd["output_contract"] if k not in res]
            if miss:
                errors.append(f"Missing output_contract keys: {miss}")

    for k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if k not in res:
            errors.append(f"Missing audit key: {k}")

    bib = res.get("synced_bibliography", [])
    bib_keys = {str(e.get("key")) for e in bib}
    ms = res.get("synced_manuscript", "")

    cited: list[str] = []
    for spec in NUM_CITE_BRACKET_RE.findall(ms):
        cited.extend(_expand(spec))
    for grp in LATEX_CITE_RE.findall(ms):
        cited.extend(k.strip() for k in grp.split(",") if k.strip())

    orphans = sorted(set(cited) - bib_keys)
    if orphans:
        errors.append(f"Unresolved in-text citations: {orphans}")

    uncited = sorted(bib_keys - set(cited))
    if uncited:
        warnings.append(f"Uncited bibliography entries: {uncited}")

    return {
        "ok": len(errors) == 0,
        "bibliography_count": len(bib),
        "cited_keys_count": len(set(cited)),
        "orphans": orphans,
        "uncited": uncited,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify citation-bibliography bi-directional sync.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    args = parser.parse_args()

    rep = verify_citations(args.case_json, args.result)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
