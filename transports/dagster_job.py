"""Transport D — Dagster.

The difference from the other three: here the DAG is declared, not assembled by
hand. Dagster resolves `stt -> emb`, runs `genre` in parallel and waits for both
before `idx`, so the fan-in counter that Celery needs is not needed at all.

The unit of work is one run per track; a pool of run workers pulls tracks off a
queue, which is what a Dagster deployment with a run queue does. Per-run
bookkeeping (instance, event log) is real overhead and is part of what the
benchmark measures.
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time

from dagster import DagsterInstance, In, Nothing, job, op

from pipeline import steps, store, trace

QUEUE = "dagster:q"
PROCESSING = "dagster:processing"
CLAIM_TTL = 10.0          # how long a claimed track may stay unfinished
TRACK_CFG = {"config_schema": {"track": str, "path": str}}


def _worker_name() -> str:
    return os.environ.get("WORKER_NAME", "dg")


@op(**TRACK_CFG)
def stt_op(context) -> str:
    c = context.op_config
    steps.run_step(c["track"], "stt", c["path"], worker=_worker_name())
    return c["track"]


@op(**TRACK_CFG)
def genre_op(context) -> str:
    c = context.op_config
    steps.run_step(c["track"], "genre", c["path"], worker=_worker_name())
    return c["track"]


@op(**TRACK_CFG, ins={"after_stt": In(str)})
def emb_op(context, after_stt: str) -> str:
    c = context.op_config
    steps.run_step(c["track"], "emb", c["path"], worker=_worker_name())
    return after_stt


@op(**TRACK_CFG, ins={"after_emb": In(str), "after_genre": In(str)})
def idx_op(context, after_emb: str, after_genre: str) -> Nothing:
    c = context.op_config
    steps.run_step(c["track"], "idx", c["path"], worker=_worker_name())


@job
def track_job():
    """upload ─┬─> stt ──> emb ─┐
               └─> genre ───────┴─> idx"""
    idx_op(after_emb=emb_op(after_stt=stt_op()), after_genre=genre_op())


def run_config(track: str, path: str) -> dict:
    cfg = {"track": track, "path": path}
    return {"ops": {name: {"config": cfg} for name in
                    ("stt_op", "genre_op", "emb_op", "idx_op")}}


def submit_track(track: str, path: str) -> None:
    trace.emit("uploaded", track=track)
    trace.emit("enqueued", track=track, step="stt", transport="dagster")
    store.rds().rpush(QUEUE, json.dumps({"track": track, "path": path}))


def reclaim_stale(r, now: float) -> int:
    """Put back tracks whose worker died holding them. The other transports get
    this from their broker; here the driver has to do it, so that a comparison
    of failure behaviour compares Dagster and not my queue."""
    moved = 0
    for raw in r.lrange(PROCESSING, 0, -1):
        try:
            claimed = json.loads(raw).get("claimed_at", 0)
        except json.JSONDecodeError:
            claimed = 0
        if now - claimed > CLAIM_TTL:
            if r.lrem(PROCESSING, 1, raw):
                item = json.loads(raw)
                item.pop("claimed_at", None)
                r.rpush(QUEUE, json.dumps(item))
                trace.emit("reclaimed", track=item.get("track"))
                moved += 1
    return moved


def work(name: str) -> None:
    os.environ["WORKER_NAME"] = name
    instance = DagsterInstance.get()
    r = store.rds()
    running = {"on": True}
    try:
        signal.signal(signal.SIGTERM, lambda *_: running.update(on=False))
    except ValueError:
        pass    # not the main thread (only happens in tests)
    trace.emit("consumer_up", worker=name)
    while running["on"]:
        raw = r.blpop(QUEUE, timeout=1)
        if not raw:
            reclaim_stale(r, time.time())
            continue
        req = json.loads(raw[1])
        claim = json.dumps({**req, "claimed_at": time.time()})
        r.rpush(PROCESSING, claim)          # held until the run finishes
        t0 = time.perf_counter()
        ok = False
        try:
            res = track_job.execute_in_process(
                run_config=run_config(req["track"], req["path"]),
                instance=instance, raise_on_error=False)
            ok = res.success
        except Exception as exc:
            trace.emit("failed", track=req["track"], error=type(exc).__name__)
        if ok:
            r.lrem(PROCESSING, 1, claim)
        else:
            r.lrem(PROCESSING, 1, claim)
            r.rpush(QUEUE, json.dumps(req))
            trace.emit("retry", track=req["track"], worker=name)
        trace.emit("run_done", track=req["track"], worker=name,
                   dur=round(time.perf_counter() - t0, 4))
    trace.emit("consumer_down", worker=name)


if __name__ == "__main__":
    work(sys.argv[1] if len(sys.argv) > 1 else "dg0")
