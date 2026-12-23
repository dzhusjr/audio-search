"""Model service — the shared bottleneck, identical for all three transports.

Models live behind their own HTTP service with a hard concurrency limit, not
inside the workers, so they can sit on a machine of their own and be scaled
independently of the queue. Inference is real numpy matmul work
(untrained dense stacks over a log-mel front end), not sleep(), so CPU
contention, queueing and latency tails are genuine.
"""

from __future__ import annotations

import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel

from pipeline.audio import log_mel, read_wav

SLOTS = int(os.environ.get("MODEL_SLOTS", "2"))
VOCAB = 256

rng = np.random.default_rng(7)
# Layer sizes are chosen so one call costs about what a small real model costs on
# a CPU core: ~1 s of STT per 30 s of audio, genre ~8x cheaper, embedding nearly free.
HID = int(os.environ.get("STT_HIDDEN", "2048"))
W_STT = (
    [rng.standard_normal((80, HID)).astype(np.float32) * 0.05]
    + [rng.standard_normal((HID, HID)).astype(np.float32) * 0.04 for _ in range(3)]
    + [rng.standard_normal((HID, VOCAB)).astype(np.float32) * 0.04]
)
W_GENRE = [
    rng.standard_normal((80, 512)).astype(np.float32) * 0.05,
    rng.standard_normal((512, 512)).astype(np.float32) * 0.05,
    rng.standard_normal((512, 10)).astype(np.float32) * 0.05,
]
W_EMB = [
    rng.standard_normal((VOCAB, 384)).astype(np.float32) * 0.05,
    rng.standard_normal((384, 768)).astype(np.float32) * 0.05,
    rng.standard_normal((768, 256)).astype(np.float32) * 0.05,
]
GENRES = [
    "rock",
    "pop",
    "hiphop",
    "jazz",
    "electronic",
    "folk",
    "metal",
    "classical",
    "rnb",
    "reggae",
]

app = FastAPI(title="audio-search model service")
pool = ThreadPoolExecutor(max_workers=SLOTS)
sem = asyncio.Semaphore(SLOTS)
state = {"inflight": 0, "peak": 0, "calls": 0, "wait_s": 0.0, "busy_s": 0.0}


def _relu(x):
    return np.maximum(x, 0.0, out=x)


def _stt(path: str) -> dict:
    mel = log_mel(read_wav(path))
    h = mel
    for w in W_STT[:-1]:
        h = _relu(h @ w)
    logits = h @ W_STT[-1]
    ids = logits.argmax(axis=1)
    # collapse repeats, exactly like a CTC decode would
    keep = np.concatenate(([True], ids[1:] != ids[:-1]))
    tokens = ids[keep].tolist()
    return {"tokens": tokens[:400], "frames": int(mel.shape[0])}


def _genre(path: str) -> dict:
    mel = log_mel(read_wav(path))
    h = _relu(mel @ W_GENRE[0])
    h = _relu(h @ W_GENRE[1])
    scores = (h @ W_GENRE[2]).mean(axis=0)
    e = np.exp(scores - scores.max())
    p = e / e.sum()
    i = int(p.argmax())
    return {"genre": GENRES[i], "confidence": round(float(p[i]), 4)}


def _embed(tokens: list[int]) -> dict:
    if not tokens:
        tokens = [0]
    x = W_EMB[0][np.asarray(tokens) % VOCAB]
    h = _relu(x @ W_EMB[1])
    h = _relu(h @ W_EMB[2]).mean(axis=0)
    v = h / (np.linalg.norm(h) + 1e-9)
    return {"vector": [round(float(q), 5) for q in v[:16]], "dim": int(v.size)}


class Req(BaseModel):
    kind: str
    path: str | None = None
    tokens: list[int] | None = None


@app.post("/infer")
async def infer(req: Req):
    t0 = time.perf_counter()
    async with sem:
        waited = time.perf_counter() - t0
        state["inflight"] += 1
        state["peak"] = max(state["peak"], state["inflight"])
        t1 = time.perf_counter()
        loop = asyncio.get_running_loop()
        try:
            if req.kind == "stt":
                out = await loop.run_in_executor(pool, _stt, req.path)
            elif req.kind == "genre":
                out = await loop.run_in_executor(pool, _genre, req.path)
            elif req.kind == "emb":
                out = await loop.run_in_executor(pool, _embed, req.tokens or [])
            else:
                return {"error": f"unknown kind {req.kind}"}
        finally:
            state["inflight"] -= 1
    busy = time.perf_counter() - t1
    state["calls"] += 1
    state["wait_s"] += waited
    state["busy_s"] += busy
    return {"result": out, "wait_s": round(waited, 4), "compute_s": round(busy, 4)}


@app.get("/stats")
def stats():
    return {"slots": SLOTS, **state}


@app.get("/healthz")
def healthz():
    return {"ok": True, "slots": SLOTS}
