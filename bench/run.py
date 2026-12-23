"""Benchmark harness: same workload, same pipeline, same model service — three
transports. Every number in the report comes out of here.

Workers are always N single-task processes so the three are comparable:
  celery -> N worker processes, concurrency 1
  log    -> N consumers, N partitions
  faas   -> at most N live instances
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import contextlib

from pipeline import audio, store, trace

DATA = ROOT / "data" / "tracks"
OUT = ROOT / "bench" / "results"
MODEL_PORT = 8099
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6399/0")
BROKER = os.environ.get("CELERY_BROKER", "amqp://guest:guest@127.0.0.1:5672//")

# a realistic library: mostly 3-4 minute songs, scaled down so a run takes seconds,
# with two long outliers so head-of-line blocking has something to block on
LENGTHS = [12, 18, 9, 24, 15, 11, 30, 14, 20, 10, 16, 22, 13, 60, 17, 12, 55, 19]


def make_tracks(n: int) -> list[tuple[str, str]]:
    DATA.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        secs = LENGTHS[i % len(LENGTHS)]
        p = DATA / f"track_{i:03d}_{secs}s.wav"
        if not p.exists():
            audio.write_wav(p, secs, seed=1000 + i)
        out.append((f"track-{i}", str(p)))
    return out


def wait_http(url: str, timeout: float = 60) -> bool:
    import httpx

    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


class Procs:
    def __init__(self):
        self.items: list[subprocess.Popen] = []

    def spawn(self, cmd, env):
        p = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.items.append(p)
        return p

    def stop(self):
        for p in self.items:
            with contextlib.suppress(Exception):
                p.send_signal(signal.SIGTERM)
        t0 = time.time()
        for p in self.items:
            try:
                p.wait(timeout=max(0.5, 6 - (time.time() - t0)))
            except Exception:
                with contextlib.suppress(Exception):
                    p.kill()
        self.items.clear()


def base_env(trace_file: Path, slots: int, workers: int) -> dict:
    return dict(
        os.environ,
        PYTHONPATH=str(ROOT),
        TRACE_FILE=str(trace_file),
        REDIS_URL=REDIS_URL,
        CELERY_BROKER=BROKER,
        MODEL_URL=f"http://127.0.0.1:{MODEL_PORT}",
        MODEL_SLOTS=str(slots),
        PARTITIONS=str(workers),
        MAX_INSTANCES=str(workers),
        INDEX_DB=str(ROOT / "data" / "index.sqlite"),
        OMP_NUM_THREADS="1",  # one thread per call, so slots mean what they say
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        STT_HIDDEN=os.environ.get("STT_HIDDEN", "3072"),
    )


def clean_state(workers: int):
    store.reset(clear_index=True)
    r = store.rds()
    r.delete("faas:q")
    r.delete("dagster:q")
    r.delete("dagster:processing")
    for p in range(16):
        r.delete(f"steps:p{p}")
        r.delete(f"own:p{p}")
    try:
        from transports.celery_app import app as capp

        with capp.connection_for_write() as conn:
            conn.default_channel.queue_purge("steps")
    except Exception:
        pass


def child_pids(pid: int) -> list[int]:
    try:
        with open(f"/proc/{pid}/task/{pid}/children") as f:
            return [int(x) for x in f.read().split()]
    except OSError:
        return []


def run_case(
    transport: str,
    workers: int,
    slots: int,
    n_tracks: int,
    mode: str = "burst",
    rate: float = 1.0,
    kill_at: float | None = None,
    timeout: float = 240,
    tracks: int | None = None,
    idle_ttl: float | None = None,
    rep: int = 0,
) -> dict:
    n_tracks = tracks or n_tracks
    tag = f"{transport}_w{workers}_s{slots}_{mode}"
    if mode != "burst":
        tag += f"{rate:g}"
    tag += f"_n{n_tracks}" + ("_kill" if kill_at else "")
    run_tag = f"{tag}_r{rep}"
    OUT.mkdir(parents=True, exist_ok=True)
    trace_file = OUT / f"trace_{run_tag}.jsonl"
    trace_file.unlink(missing_ok=True)
    env = base_env(trace_file, slots, workers)
    if idle_ttl is not None:
        env["IDLE_TTL"] = str(idle_ttl)
    os.environ["TRACE_FILE"] = str(trace_file)  # the feeder writes here too
    os.environ["INDEX_DB"] = env["INDEX_DB"]
    os.environ["PARTITIONS"] = str(workers)
    (ROOT / "data" / "dagster_home").mkdir(parents=True, exist_ok=True)

    store.init_index()
    clean_state(workers)
    procs = Procs()
    print(f"  ▸ {run_tag} ...", end="", flush=True)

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
    if not wait_http(f"http://127.0.0.1:{MODEL_PORT}/healthz"):
        procs.stop()
        raise RuntimeError("model service did not start")

    killable: list[subprocess.Popen] = []
    if transport == "celery":
        for i in range(workers):
            e = dict(env, WORKER_NAME=f"cw{i}")
            killable.append(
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
                    e,
                )
            )
        time.sleep(3.5)
    elif transport == "dagster" or transport == "dagster":
        for i in range(workers):
            e = dict(env, WORKER_NAME=f"dg{i}", DAGSTER_HOME=str(ROOT / "data" / "dagster_home"))
            killable.append(
                procs.spawn(
                    [sys.executable, str(ROOT / "transports" / "dagster_job.py"), f"dg{i}"], e
                )
            )
        time.sleep(4.0)
    elif transport == "log":
        from transports import log_worker

        log_worker.ensure_groups(workers)
        for i in range(workers):
            killable.append(
                procs.spawn(
                    [sys.executable, str(ROOT / "transports" / "log_worker.py"), str(i), f"lw{i}"],
                    env,
                )
            )
        time.sleep(1.2)
    else:
        killable.append(
            procs.spawn([sys.executable, str(ROOT / "transports" / "faas_gateway.py")], env)
        )
        time.sleep(1.0)

    tracks = make_tracks(n_tracks)
    t_start = time.time()

    def feed(track, path):
        if transport == "celery":
            from transports import celery_app

            celery_app.submit_track(track, path)
        elif transport == "dagster":
            from transports import dagster_job

            dagster_job.submit_track(track, path)
        elif transport == "log":
            from transports import log_worker

            log_worker.submit_track(track, path, parts=workers)
        else:
            from transports import faas_gateway

            faas_gateway.submit_track(track, path)

    killed = False
    if mode == "burst":
        for track, path in tracks:
            feed(track, path)
    else:
        for i, (track, path) in enumerate(tracks):
            feed(track, path)
            if i < len(tracks) - 1:
                time.sleep(1.0 / rate)

    done, t_end = 0, None
    while time.time() - t_start < timeout:
        if kill_at and not killed and time.time() - t_start >= kill_at:
            if transport == "faas":
                # kill one function instance, not the runtime itself
                kids = child_pids(killable[0].pid)
                if kids:
                    trace.emit("worker_killed", worker=f"instance:{kids[0]}")
                    os.kill(kids[0], signal.SIGKILL)
                    killed = True
            else:
                trace.emit("worker_killed", worker="w0")
                killable[0].kill()
                killed = True
        done = store.index_count()
        if done >= n_tracks:
            t_end = time.time()
            break
        time.sleep(0.25)
    wall = (t_end or time.time()) - t_start
    time.sleep(0.4)
    procs.stop()

    res = metrics(trace_file, transport, workers, slots, wall, n_tracks, done)
    res.update(
        case=tag,
        run_tag=run_tag,
        rep=rep,
        mode=mode,
        killed=bool(kill_at),
        complete=done >= n_tracks,
    )
    print(f" {wall:5.1f}s  done {done}/{n_tracks}  p95 {res['p95_s']}s  util {res['utilization']}")
    return res


def metrics(
    trace_file: Path,
    transport: str,
    workers: int,
    slots: int,
    wall: float,
    n_tracks: int,
    done: int,
) -> dict:
    ev = trace.read(str(trace_file))
    up, idx = {}, {}
    busy = 0.0
    model_wait = 0.0
    model_compute = 0.0
    colds, cold_s, retries, fails = 0, 0.0, 0, 0
    inst_alive: dict[str, list] = {}
    t_first, t_last = None, None

    for e in ev:
        t_first = e["t"] if t_first is None else t_first
        t_last = e["t"]
        k = e["event"]
        if k == "uploaded":
            up[e["track"]] = e["t"]
        elif k == "indexed":
            idx[e["track"]] = e["t"]
        elif k == "step_done":
            busy += e.get("dur", 0.0)
        elif k == "model":
            model_wait += e.get("wait", 0.0)
            model_compute += e.get("compute", 0.0)
        elif k == "cold_start":
            colds += 1
            cold_s += e.get("cold_s", 0.0)
            inst_alive[e["worker"]] = [e["t"], None]
        elif k == "scaled_to_zero":
            if e["worker"] in inst_alive:
                inst_alive[e["worker"]][1] = e["t"]
        elif k == "retry":
            retries += 1
        elif k == "failed":
            fails += 1

    lat = sorted(idx[t] - up[t] for t in idx if t in up)

    def q(p):
        return round(lat[min(len(lat) - 1, int(len(lat) * p))], 2) if lat else None

    if transport == "faas":
        paid = sum((end or (t_last or 0)) - start for start, end in inst_alive.values())
    else:
        paid = workers * wall

    return {
        "cores": os.cpu_count(),
        "transport": transport,
        "workers": workers,
        "model_slots": slots,
        "tracks": n_tracks,
        "indexed": done,
        "wall_s": round(wall, 2),
        "throughput_per_min": round(done / wall * 60, 1) if wall else 0,
        "p50_s": q(0.5),
        "p95_s": q(0.95),
        "max_s": round(lat[-1], 2) if lat else None,
        "busy_s": round(busy, 1),
        "paid_s": round(paid, 1),
        "idle_s": round(max(0.0, paid - busy), 1),
        "blocked_s": round(model_wait, 1),
        "effective_s": round(max(0.0, busy - model_wait), 1),
        "utilization": round(busy / paid, 2) if paid else None,
        "efficiency": round(max(0.0, busy - model_wait) / paid, 2) if paid else None,
        "model_wait_s": round(model_wait, 1),
        "model_compute_s": round(model_compute, 1),
        "cold_starts": colds,
        "cold_total_s": round(cold_s, 1),
        "retries": retries,
        "failures": fails,
    }


SUITE = [
    {"workers": 2, "slots": 2, "mode": "burst"},  # 0 baseline
    {"workers": 4, "slots": 2, "mode": "burst"},  # 1 workers > model slots
    {"workers": 4, "slots": 4, "mode": "burst"},  # 2 bottleneck widened
    {"workers": 2, "slots": 2, "mode": "steady", "rate": 1.5},  # 3 steady arrivals
    {
        "workers": 4,
        "slots": 2,
        "mode": "burst",
        "kill_at": 5.0,
        "timeout": 90,
    },  # 4 worker dies mid-run
    {
        "workers": 2,
        "slots": 2,
        "mode": "steady",
        "rate": 0.1,
        "tracks": 6,
        "timeout": 150,
        "idle_ttl": 4,
    },  # 5 sparse: idle cost
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", type=int, default=18)
    ap.add_argument("--only", default=None)
    ap.add_argument("--cases", default=None, help="comma separated indices into the suite")
    ap.add_argument(
        "--repeats",
        type=int,
        default=1,
        help="run each case this many times; the report takes the median",
    )
    args = ap.parse_args()

    transports = args.only.split(",") if args.only else ["celery", "log", "faas", "dagster"]
    picks = [int(i) for i in args.cases.split(",")] if args.cases else range(len(SUITE))
    make_tracks(args.tracks)

    results = []
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "results.json"
    if path.exists():
        results = json.loads(path.read_text())

    for rep in range(args.repeats):
        for i in picks:
            cfg = SUITE[i]
            print(f"case {i} (rep {rep + 1}/{args.repeats}): {cfg}")
            for tr in transports:
                try:
                    r = run_case(tr, n_tracks=args.tracks, rep=rep, **cfg)
                except Exception as exc:
                    print(f"    !! {tr} failed: {exc}")
                    continue
                results = [x for x in results if x.get("run_tag") != r["run_tag"]]
                results.append(r)
                path.write_text(json.dumps(results, indent=1))
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
