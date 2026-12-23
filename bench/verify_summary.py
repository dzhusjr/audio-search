"""Checks that the committed summary really is the summary of the committed runs.

The report quotes `summary.json`. If that file can drift from `results.json`,
every number in the report is just a claim. This recomputes the aggregate and
compares; it runs in pre-commit and in CI.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.aggregate import summarise  # noqa: E402


def main() -> int:
    results = ROOT / "bench" / "results" / "results.json"
    summary = ROOT / "bench" / "results" / "summary.json"
    if not results.exists() or not summary.exists():
        print("no results to verify yet")
        return 0

    want = summarise(json.loads(results.read_text()))
    have = json.loads(summary.read_text())

    problems = []
    for case, expected in want.items():
        actual = have.get(case)
        if actual is None:
            problems.append(f"{case}: missing from summary.json")
            continue
        for metric, stats in expected["metrics"].items():
            got = actual.get("metrics", {}).get(metric)
            if got != stats:
                problems.append(f"{case}.{metric}: summary says {got}, runs give {stats}")
    for case in have.keys() - want.keys():
        problems.append(f"{case}: in summary.json but not in results.json")

    if problems:
        print("summary.json does not match results.json:")
        for p in problems[:10]:
            print("  " + p)
        print("regenerate it with `make aggregate`")
        return 1
    print(f"summary.json matches results.json ({len(want)} cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
