"""Turn benchmark traces into a compact replay file for the visualiser.

Event rows are [t_rel, kind, track_idx, step_idx, worker_idx]; kinds and the
worker/step dictionaries are in the header, so the whole thing stays small
enough to inline in a page.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import trace

KINDS = [
    "enqueued",
    "start",
    "done",
    "indexed",
    "cold_start",
    "killed",
    "retry",
    "rebalance",
    "uploaded",
    "model",
]
STEPS = ["stt", "genre", "emb", "idx"]
MAP = {
    "enqueued": "enqueued",
    "step_start": "start",
    "step_done": "done",
    "indexed": "indexed",
    "cold_start": "cold_start",
    "worker_killed": "killed",
    "retry": "retry",
    "rebalance": "rebalance",
    "uploaded": "uploaded",
    "model": "model",
}


def build(case: str, results: list[dict], summary: dict | None = None) -> dict | None:
    """Replays the median run of a case, not an arbitrary one."""
    info = (summary or {}).get(case)
    tag = info["median_run_tag"] if info else case
    path = ROOT / "bench" / "results" / f"trace_{tag}.jsonl"
    if not path.exists():
        path = ROOT / "bench" / "results" / f"trace_{case}_r0.jsonl"
    if not path.exists():
        path = ROOT / "bench" / "results" / f"trace_{case}.jsonl"
    if not path.exists():
        return None
    if not path.exists():
        return None
    ev = trace.read(str(path))
    if not ev:
        return None
    res = next(
        (r for r in results if r.get("run_tag") == tag),
        next((r for r in results if r["case"] == case), {}),
    )
    agg = (info or {}).get("metrics", {})
    t0 = min(e["t"] for e in ev if e["event"] in ("uploaded", "enqueued"))
    workers: list[str] = []
    rows = []
    for e in ev:
        kind = MAP.get(e["event"])
        if kind is None:
            continue
        t = round(e["t"] - t0, 3)
        if t < -0.5:
            continue
        track = e.get("track")
        ti = int(track.split("-")[1]) if isinstance(track, str) and "-" in track else -1
        si = STEPS.index(e["step"]) if e.get("step") in STEPS else -1
        w = e.get("worker")
        if w is None:
            wi = -1
        else:
            w = str(w)
            if w not in workers:
                workers.append(w)
            wi = workers.index(w)
        row = [t, KINDS.index(kind), ti, si, wi]
        if kind == "model":
            # the event lands when the call returns, so the real occupancy window
            # is [t-compute, t] busy and [t-compute-wait, t-compute] queued
            row += [round(e.get("wait", 0.0), 3), round(e.get("compute", 0.0), 3)]
        rows.append(row)
    rows.sort(key=lambda r: r[0])
    return {
        "case": case,
        "transport": res.get("transport"),
        "workers": res.get("workers"),
        "slots": res.get("model_slots"),
        "wall": res.get("wall_s"),
        "metrics": {
            k: res.get(k)
            for k in (
                "throughput_per_min",
                "p50_s",
                "p95_s",
                "max_s",
                "paid_s",
                "idle_s",
                "blocked_s",
                "efficiency",
                "cold_starts",
                "retries",
                "indexed",
                "tracks",
            )
        },
        "runs": (info or {}).get("n", 1),
        "cores": (info or {}).get("cores"),
        "spread": {
            k: [agg[k]["lo"], agg[k]["hi"]]
            for k in ("wall_s", "throughput_per_min", "p95_s")
            if k in agg
        },
        "worker_names": workers,
        "kinds": KINDS,
        "steps": STEPS,
        "events": rows,
    }


def main():
    results = json.loads((ROOT / "bench" / "results" / "results.json").read_text())
    spath = ROOT / "bench" / "results" / "summary.json"
    summary = json.loads(spath.read_text()) if spath.exists() else {}
    scenarios = {
        "balanced": [
            "celery_w2_s2_burst_n24",
            "log_w2_s2_burst_n24",
            "faas_w2_s2_burst_n24",
            "dagster_w2_s2_burst_n24",
        ],
        "oversub": [
            "celery_w4_s2_burst_n24",
            "log_w4_s2_burst_n24",
            "faas_w4_s2_burst_n24",
            "dagster_w4_s2_burst_n24",
        ],
        "widened": [
            "celery_w4_s4_burst_n24",
            "log_w4_s4_burst_n24",
            "faas_w4_s4_burst_n24",
            "dagster_w4_s4_burst_n24",
        ],
        "kill": [
            "celery_w4_s2_burst_n24_kill",
            "log_w4_s2_burst_n24_kill",
            "faas_w4_s2_burst_n24_kill",
            "dagster_w4_s2_burst_n24_kill",
        ],
        "sparse": [
            "celery_w2_s2_steady0.1_n6",
            "log_w2_s2_steady0.1_n6",
            "faas_w2_s2_steady0.1_n6",
            "dagster_w2_s2_steady0.1_n6",
        ],
    }
    alt = {c["case"] for c in results}
    out = {"scenarios": {}, "results": results}
    for name, cases in scenarios.items():
        runs = {}
        for case in cases:
            cand = case if case in alt else case.replace("_n24", "")
            if cand not in alt:
                cand = case
            built = build(cand, results, summary)
            if built and not built.get("transport"):
                print(f"  !! {cand}: no result row, skipped")
                built = None
            if built:
                runs[built["transport"]] = built
        if runs:
            out["scenarios"][name] = runs
    path = ROOT / "bench" / "results" / "replay.json"
    path.write_text(json.dumps(out, separators=(",", ":")))
    size = path.stat().st_size
    for name, runs in out["scenarios"].items():
        print(name, {k: len(v["events"]) for k, v in runs.items()})
    print(f"wrote {path} ({size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
