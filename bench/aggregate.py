"""Collapses repeated runs into a median and a spread.

One run of anything on a 2-core box is a number, not a measurement: the first
version of this benchmark ran each case once, which made differences of a second
look like findings. Every case now runs several times and the report quotes the
median with the observed range, so a reader can see when two transports are
simply indistinguishable.
"""

from __future__ import annotations

import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "bench" / "results" / "results.json"
SUMMARY = ROOT / "bench" / "results" / "summary.json"

NUMERIC = (
    "wall_s",
    "throughput_per_min",
    "p50_s",
    "p95_s",
    "max_s",
    "paid_s",
    "idle_s",
    "blocked_s",
    "effective_s",
    "utilization",
    "efficiency",
    "cold_starts",
    "retries",
    "indexed",
)


def summarise(rows: list[dict]) -> dict:
    """{case: {metric: {median, lo, hi, n}}} plus the run metadata."""
    out: dict[str, dict] = {}
    by_case: dict[str, list[dict]] = {}
    for r in rows:
        by_case.setdefault(r["case"], []).append(r)
    for case, runs in by_case.items():
        agg = {}
        for key in NUMERIC:
            vals = [r[key] for r in runs if isinstance(r.get(key), (int, float))]
            if not vals:
                continue
            agg[key] = {
                "median": round(st.median(vals), 2),
                "lo": round(min(vals), 2),
                "hi": round(max(vals), 2),
            }
        first = runs[0]
        # the run whose wall time is the median is the one worth replaying
        ordered = sorted(runs, key=lambda r: r["wall_s"])
        rep = ordered[len(ordered) // 2]
        out[case] = {
            "transport": first["transport"],
            "workers": first["workers"],
            "model_slots": first["model_slots"],
            "mode": first["mode"],
            "tracks": first["tracks"],
            "cores": first.get("cores"),
            "n": len(runs),
            "complete_runs": sum(1 for r in runs if r.get("complete")),
            "median_run_tag": rep.get("run_tag", case + "_r0"),
            "metrics": agg,
        }
    return out


def spread(agg: dict, key: str) -> str:
    m = agg.get(key)
    if not m:
        return "—"
    if m["lo"] == m["hi"]:
        return f"{m['median']}"
    return f"{m['median']} ({m['lo']}–{m['hi']})"


def main():
    rows = json.loads(RESULTS.read_text())
    summary = summarise(rows)
    SUMMARY.write_text(json.dumps(summary, indent=1))

    order = {"celery": 0, "log": 1, "faas": 2, "dagster": 3}
    names = {
        "celery": "Celery+RabbitMQ",
        "log": "Log/offsets",
        "faas": "Serverless",
        "dagster": "Dagster",
    }
    cases = sorted(
        summary.items(), key=lambda kv: (kv[0].split("_", 1)[1], order.get(kv[1]["transport"], 9))
    )
    head = (
        f"{'scenario':24s}{'transport':17s}{'n':>3}{'wall (range)':>18}"
        f"{'thr/min':>16}{'p95':>15}{'ok':>8}"
    )
    print(head)
    print("-" * len(head))
    prev = None
    for case, s in cases:
        scen = case.split("_", 1)[1]
        if prev and scen != prev:
            print()
        prev = scen
        a = s["metrics"]
        print(
            f"{scen:24s}{names.get(s['transport'], s['transport']):17s}{s['n']:>3}"
            f"{spread(a, 'wall_s'):>18}{spread(a, 'throughput_per_min'):>16}"
            f"{spread(a, 'p95_s'):>15}"
            f"{str(s['complete_runs']) + '/' + str(s['n']):>8}"
        )
    print(f"\ncores: {cases[0][1]['cores']}  ·  wrote {SUMMARY}")


if __name__ == "__main__":
    main()
