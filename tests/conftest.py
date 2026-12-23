"""Shared fixtures. Redis and the model service are started once per session on
ports of their own, so a test run never touches benchmark state."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

REDIS_PORT = 6411
MODEL_PORT = 8111


def _free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture(scope="session", autouse=True)
def env(tmp_path_factory):
    d = tmp_path_factory.mktemp("as")
    os.environ.update(
        REDIS_URL=f"redis://127.0.0.1:{REDIS_PORT}/0",
        INDEX_DB=str(d / "index.sqlite"),
        TRACE_FILE=str(d / "trace.jsonl"),
        MODEL_URL=f"http://127.0.0.1:{MODEL_PORT}",
        PYTHONPATH=str(ROOT),
        OMP_NUM_THREADS="1",
    )
    procs = []
    if _free(REDIS_PORT):
        procs.append(
            subprocess.Popen(
                ["redis-server", "--port", str(REDIS_PORT), "--save", "", "--appendonly", "no"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        )
    for _ in range(100):
        if not _free(REDIS_PORT):
            break
        time.sleep(0.1)
    yield d
    for p in procs:
        p.terminate()


@pytest.fixture(scope="session")
def model_service(env):
    import httpx

    e = dict(os.environ, MODEL_SLOTS="2")
    p = subprocess.Popen(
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
        env=e,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{MODEL_PORT}"
    for _ in range(200):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.2)
    else:
        p.terminate()
        pytest.fail("model service did not start")
    yield url
    p.terminate()


@pytest.fixture
def track(env):
    from pipeline.audio import write_wav

    path = env / "t.wav"
    if not path.exists():
        write_wav(path, 2.0, seed=5)
    return str(path)


@pytest.fixture(autouse=True)
def clean(env):
    """Each test starts with an empty system: no state, no index, no uploads,
    no rate-limit counters."""
    import sqlite3

    from pipeline import store

    store.init_index()
    store.reset(clear_index=True)
    con = sqlite3.connect(store.index_db(), timeout=30)
    con.execute("DELETE FROM uploads WHERE 1=1" if _has_uploads(con) else "SELECT 1")
    con.commit()
    con.close()
    r = store.rds()
    for key in r.scan_iter("rate:*"):
        r.delete(key)
    yield


def _has_uploads(con) -> bool:
    row = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='uploads'"
    ).fetchone()
    return row is not None
