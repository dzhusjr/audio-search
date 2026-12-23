"""Prints the summary table from results.json."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"celery": "Celery+RabbitMQ", "log": "Log/offsets", "faas": "Serverless"}
ORDER = {"celery": 0, "log": 1, "faas": 2}


def main():
    rows = json.loads((ROOT / "bench" / "results" / "results.json").read_text())
    rows.sort(key=lambda r: (r["case"].split("_", 1)[1], ORDER[r["transport"]]))
    head = (
        f"{'scenario':26s}{'transport':17s}{'wall':>7}{'thr/min':>9}{'p50':>7}{'p95':>7}"
        f"{'paid':>8}{'idle':>7}{'blocked':>9}{'eff':>6}{'cold':>6}{'ok':>8}"
    )
    print(head)
    print("-" * len(head))
    prev = None
    for r in rows:
        scen = r["case"].split("_", 1)[1]
        if prev and scen != prev:
            print()
        prev = scen
        print(
            f"{scen:26s}{NAMES[r['transport']]:17s}{r['wall_s']:7.1f}"
            f"{r['throughput_per_min']:9.1f}{(r['p50_s'] or 0):7.1f}{(r['p95_s'] or 0):7.1f}"
            f"{r['paid_s']:8.1f}{r['idle_s']:7.1f}{r['blocked_s']:9.1f}"
            f"{(r['efficiency'] or 0):6.2f}{r['cold_starts']:6d}"
            f"{str(r['indexed']) + '/' + str(r['tracks']):>8}"
        )


if __name__ == "__main__":
    main()
