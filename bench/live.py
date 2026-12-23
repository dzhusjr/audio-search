"""Runs the recommended setup for real and prints what happens as it happens.

Not a replay and not the benchmark: it brings up the model service and the
workers, feeds tracks in, and streams every event with its wall-clock offset, so
the architecture can be watched end to end in one go.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.run import (
    OUT,
    Procs,
    base_env,
    clean_state,
    make_tracks,
    metrics,
    wait_http,
)
from pipeline import store, trace

MODEL_PORT = 8099
LABEL = {"stt": "транскрипція", "genre": "жанр", "emb": "ембедінг", "idx": "індексація"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", type=int, default=8)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--slots", type=int, default=2)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    trace_file = OUT / "trace_live.jsonl"
    trace_file.unlink(missing_ok=True)
    env = base_env(trace_file, args.slots, args.workers)
    os.environ["TRACE_FILE"] = str(trace_file)
    os.environ["INDEX_DB"] = env["INDEX_DB"]

    store.init_index()
    clean_state(args.workers)
    procs = Procs()

    print(f"$ модель: {args.slots} слоти   $ воркери: {args.workers}   $ треків: {args.tracks}\n")
    print("  старт сервісу моделей ...", end="", flush=True)
    procs.spawn(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "modelsvc.main:app",
            "--port",
            str(MODEL_PORT),
            "--log-level",
            "error",
        ],
        env,
    )
    t_boot = time.time()
    if not wait_http(f"http://127.0.0.1:{MODEL_PORT}/healthz"):
        procs.stop()
        sys.exit("model service did not start")
    print(f" готовий за {time.time() - t_boot:.1f} с")

    print("  старт воркерів ...", end="", flush=True)
    for i in range(args.workers):
        procs.spawn(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "transports.celery_app",
                "worker",
                "-c",
                "1",
                "-Q",
                "steps",
                "--loglevel",
                "error",
                "-n",
                f"cw{i}@%h",
            ],
            dict(env, WORKER_NAME=f"cw{i}"),
        )
    time.sleep(3.5)
    print(f" {args.workers} воркери на черзі RabbitMQ\n")

    tracks = make_tracks(args.tracks)
    from transports import celery_app

    t0 = time.time()
    for track, path in tracks:
        celery_app.submit_track(track, path)
    secs = sum(float(Path(p).stem.split("_")[-1].rstrip("s")) for _, p in tracks)
    print(f"[{0:6.2f}s] завантажено {len(tracks)} треків, {secs:.0f} с аудіо — усі в черзі\n")

    seen = 0
    done = 0
    try:
        while time.time() - t0 < 180:
            if trace_file.exists():
                events = trace.read(str(trace_file))
                for e in events[seen:]:
                    rel = e["t"] - t0
                    kind, track = e["event"], e.get("track", "")
                    if kind == "step_start":
                        who = e.get("worker", "?")
                        what = LABEL.get(e["step"], e["step"])
                        print(f"[{rel:6.2f}s] {who:4s} → {what:14s} {track}")
                    elif kind == "model" and e.get("wait", 0) > 0.05:
                        waited = e["wait"]
                        print(f"[{rel:6.2f}s] {'':4s}   чекав слот {waited:.2f} с  ({track})")
                    elif kind == "indexed":
                        done += 1
                        print(f"[{rel:6.2f}s] {'':4s} ✓ {track} у індексі  ({done}/{len(tracks)})")
                seen = len(events)
            if done >= len(tracks):
                break
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    wall = time.time() - t0
    time.sleep(0.3)
    procs.stop()

    m = metrics(trace_file, "celery", args.workers, args.slots, wall, len(tracks), done)
    print(
        f"\n  {done}/{len(tracks)} оброблено за {wall:.1f} с"
        f"  ·  {m['throughput_per_min']} треків/хв"
        f"  ·  p95 {m['p95_s']} с"
        f"  ·  корисна частка {m['efficiency']}"
    )

    con = __import__("sqlite3").connect(env["INDEX_DB"])
    rows = con.execute(
        "SELECT track_id, genre, confidence, tokens,"
        " length(vector) FROM tracks ORDER BY track_id LIMIT 6"
    ).fetchall()
    total = con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    con.close()
    print(f"\n  в індексі {total} записів, перші з них:")
    for r in rows:
        print(
            f"    {r[0]:9s} жанр={r[1]:10s} впевненість={r[2]:.3f}"
            f" токенів={r[3]:3d} вектор={r[4]} байт"
        )


if __name__ == "__main__":
    main()
