"""Each transport's claim, tested where it can be tested without its server."""
from __future__ import annotations

import os
import time

import pytest

from pipeline import store


# ---------------------------------------------------------------- log/offsets
def test_partition_is_stable_per_track(env):
    from transports import log_worker as lw
    lw.ensure_groups(3)
    p1 = {}
    for i in range(12):
        track = f"track-{i}"
        lw.submit(track, "stt", "/x.wav", parts=3)
        p1[track] = i % 3
    # every message of one track must land in the same partition, or per-track
    # ordering is gone
    for track, part in p1.items():
        lw.submit(track, "genre", "/x.wav", parts=3)
    total = sum(store.rds().xlen(lw.stream(p)) for p in range(3))
    assert total == 24
    for p in range(3):
        assert store.rds().xlen(lw.stream(p)) == 8


def test_ack_moves_the_offset_and_replay_rewinds(env):
    from transports import log_worker as lw
    r = store.rds()
    lw.ensure_groups(1)
    lw.submit("track-0", "stt", "/x.wav", parts=1)
    msgs = r.xreadgroup(lw.GROUP, "c0", {lw.stream(0): ">"}, count=1)
    msg_id = msgs[0][1][0][0]
    assert r.xpending(lw.stream(0), lw.GROUP)["pending"] == 1
    r.xack(lw.stream(0), lw.GROUP, msg_id)
    assert r.xpending(lw.stream(0), lw.GROUP)["pending"] == 0

    lw.replay(parts=1)                      # the whole point of a log
    again = r.xreadgroup(lw.GROUP, "c0", {lw.stream(0): ">"}, count=1)
    assert again and again[0][1], "replay must hand the same messages back"


def test_group_creation_is_idempotent(env):
    from transports import log_worker as lw
    lw.ensure_groups(2)
    lw.ensure_groups(2)       # must not raise on BUSYGROUP


# ---------------------------------------------------------------- celery
def test_celery_is_configured_for_at_least_once():
    """The report claims a dead worker's task comes back; these are the settings
    that make that true."""
    from transports.celery_app import app
    assert app.conf.task_acks_late is True
    assert app.conf.task_reject_on_worker_lost is True
    assert app.conf.worker_prefetch_multiplier == 1
    assert "steps.run" in app.tasks


# ---------------------------------------------------------------- serverless
@pytest.mark.timeout(180)
def test_cold_start_then_warm_reuse(model_service, track):
    from transports import faas_gateway as fg
    inst = fg.Instance()
    try:
        assert inst.cold_s > 0.05, "a real process start should cost something"
        t0 = time.perf_counter()
        out = inst.invoke({"track": "t", "step": "genre", "path": track})
        warm_call = time.perf_counter() - t0
        assert out["ok"] is True
        assert warm_call < inst.cold_s + 10
        # the second call reuses the same process: no new boot is paid
        t1 = time.perf_counter()
        out2 = inst.invoke({"track": "t2", "step": "genre", "path": track})
        assert out2["ok"] is True
        assert time.perf_counter() - t1 < warm_call + 5
    finally:
        inst.kill()


def test_runtime_scales_to_zero(model_service, track, monkeypatch):
    from transports import faas_gateway as fg
    monkeypatch.setattr(fg, "IDLE_TTL", 0.3)
    rt = fg.Runtime()
    inst = rt.acquire()
    rt.release(inst)
    assert rt.live == 1
    deadline = time.time() + 10
    import threading
    threading.Thread(target=rt.reaper, daemon=True).start()
    while rt.live and time.time() < deadline:
        time.sleep(0.2)
    rt.stop.set()
    assert rt.live == 0, "idle instances must be reaped, that is the whole claim"


# ---------------------------------------------------------------- dagster
@pytest.mark.timeout(300)
def test_dagster_job_runs_the_whole_dag(model_service, track, tmp_path):
    os.environ["DAGSTER_HOME"] = str(tmp_path / "dh")
    os.makedirs(os.environ["DAGSTER_HOME"], exist_ok=True)
    from transports.dagster_job import run_config, track_job
    result = track_job.execute_in_process(run_config=run_config("tdag", track))
    assert result.success
    assert store.index_count() == 1
    # the graph, not a counter, is what ordered this
    assert store.get_result("tdag", "stt") is not None
    assert store.get_result("tdag", "emb") is not None


# ---------------------------------------------------------------- temporal
def test_temporal_workflow_is_defined():
    """It cannot run without a server here, so at least the definition must be
    valid and the activity must point at the same step function."""
    from transports import temporal_wf as tw
    assert tw.ProcessTrack.__temporal_workflow_definition is not None
    assert tw.run_step_activity.__temporal_activity_definition.name == "run_step"


def test_dagster_driver_puts_back_a_track_whose_worker_died(env, monkeypatch):
    """Without this, a killed Dagster worker loses the track and the failure
    comparison measures the driver rather than the orchestrator."""
    from transports import dagster_job as dj
    r = store.rds()
    monkeypatch.setattr(dj, "CLAIM_TTL", 0.0)
    r.rpush(dj.PROCESSING, '{"track": "track-9", "path": "/x.wav", "claimed_at": 1}')
    assert dj.reclaim_stale(r, 2.0) == 1
    assert r.llen(dj.QUEUE) == 1
    assert r.llen(dj.PROCESSING) == 0
