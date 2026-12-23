"""The numbers in the report come out of metrics(); a synthetic trace pins down
what each of them means."""

from __future__ import annotations

import json
from pathlib import Path

from bench.run import metrics


def write(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def test_metrics_on_a_known_trace(tmp_path):
    t = 1000.0
    rows = [
        {"t": t, "event": "uploaded", "track": "track-0"},
        {"t": t, "event": "enqueued", "track": "track-0", "step": "stt"},
        {"t": t + 0.1, "event": "step_start", "track": "track-0", "step": "stt", "worker": "w0"},
        {
            "t": t + 2.1,
            "event": "model",
            "track": "track-0",
            "step": "stt",
            "wait": 0.5,
            "compute": 1.5,
        },
        {
            "t": t + 2.1,
            "event": "step_done",
            "track": "track-0",
            "step": "stt",
            "worker": "w0",
            "dur": 2.0,
        },
        {"t": t + 2.2, "event": "indexed", "track": "track-0"},
    ]
    f = tmp_path / "trace.jsonl"
    write(f, rows)

    m = metrics(f, "celery", workers=2, slots=2, wall=4.0, n_tracks=1, done=1)

    assert m["indexed"] == 1
    assert m["p50_s"] == 2.2  # uploaded -> indexed
    assert m["busy_s"] == 2.0  # the step held a worker for 2 s
    assert m["blocked_s"] == 0.5  # of which half a second was queueing
    assert m["effective_s"] == 1.5
    assert m["paid_s"] == 8.0  # 2 workers alive for 4 s
    assert m["idle_s"] == 6.0
    assert m["utilization"] == 0.25
    assert m["efficiency"] == 0.19  # 1.5 / 8, rounded
    assert m["throughput_per_min"] == 15.0
    assert m["cores"] >= 1


def test_serverless_pays_only_while_instances_live(tmp_path):
    """For serverless, paid time is instance lifetime, not workers x wall."""
    t = 500.0
    rows = [
        {"t": t, "event": "uploaded", "track": "track-0"},
        {"t": t, "event": "cold_start", "worker": "fn1", "cold_s": 0.4},
        {
            "t": t + 1.0,
            "event": "step_done",
            "track": "track-0",
            "step": "idx",
            "worker": "fn1",
            "dur": 0.6,
        },
        {"t": t + 1.1, "event": "indexed", "track": "track-0"},
        {"t": t + 3.0, "event": "scaled_to_zero", "worker": "fn1"},
    ]
    f = tmp_path / "t2.jsonl"
    write(f, rows)
    m = metrics(f, "faas", workers=4, slots=2, wall=10.0, n_tracks=1, done=1)
    assert m["cold_starts"] == 1
    assert m["paid_s"] == 3.0  # alive 3 s, not 4 workers x 10 s
    assert m["busy_s"] == 0.6
