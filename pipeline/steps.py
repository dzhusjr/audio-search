"""The pipeline itself. Every transport calls exactly this — that is what makes
the comparison fair: only the way `run_step` gets invoked changes.

    upload ─┬─> stt ──> emb ─┐
            └─> genre ───────┴─> idx   (idx waits for both branches)
"""

from __future__ import annotations

import os
import time

import httpx

from pipeline import store, trace

_client: httpx.Client | None = None


def model_url() -> str:
    return os.environ.get("MODEL_URL", "http://127.0.0.1:8099")


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=120.0)
    return _client


def call_model(kind: str, **payload) -> dict:
    r = client().post(f"{model_url()}/infer", json={"kind": kind, **payload})
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        raise RuntimeError(body["error"])
    return body


def run_step(track: str, step: str, path: str, worker: str = "?") -> list[str]:
    """Runs one step and returns the steps that become runnable because of it."""
    t0 = time.perf_counter()
    trace.emit("step_start", track=track, step=step, worker=worker)
    nxt: list[str] = []

    if step == "stt":
        done = store.get_result(track, "stt")  # idempotency: a redelivered
        if done is None:  # task must not redo the work
            body = call_model("stt", path=path)
            store.put_result(track, "stt", body["result"])
            trace.emit(
                "model", track=track, step=step, wait=body["wait_s"], compute=body["compute_s"]
            )
        nxt = ["emb"]

    elif step == "genre":
        if store.get_result(track, "genre") is None:
            body = call_model("genre", path=path)
            store.put_result(track, "genre", body["result"])
            trace.emit(
                "model", track=track, step=step, wait=body["wait_s"], compute=body["compute_s"]
            )
        if store.fanin(track) >= 2:
            nxt = ["idx"]

    elif step == "emb":
        if store.get_result(track, "emb") is None:
            stt = store.get_result(track, "stt") or {"tokens": []}
            body = call_model("emb", tokens=stt.get("tokens", []))
            store.put_result(track, "emb", body["result"])
            trace.emit(
                "model", track=track, step=step, wait=body["wait_s"], compute=body["compute_s"]
            )
        if store.fanin(track) >= 2:
            nxt = ["idx"]

    elif step == "idx":
        genre = store.get_result(track, "genre") or {}
        emb = store.get_result(track, "emb") or {}
        stt = store.get_result(track, "stt") or {}
        store.index_track(track, path, genre, emb, len(stt.get("tokens", [])))
        trace.emit("indexed", track=track)

    else:
        raise ValueError(f"unknown step {step}")

    trace.emit(
        "step_done",
        track=track,
        step=step,
        worker=worker,
        dur=round(time.perf_counter() - t0, 4),
        next=nxt,
    )
    return nxt


FIRST_STEPS = ("stt", "genre")

VOCAB = 256


def tokens_from_text(text: str) -> list[int]:
    """Words to token ids, in the same space the model's embedding layer uses.

    A real system would run the text through the encoder's own tokenizer; this
    keeps the API able to embed a query with the same service the pipeline uses.
    """
    import hashlib

    out = []
    for word in text.lower().split():
        h = hashlib.sha256(word.encode()).digest()
        out.append(int.from_bytes(h[:2], "big") % VOCAB)
    return out[:400] or [0]


def embed_text(text: str) -> list[float]:
    """The query side of semantic search: same model, same vector space."""
    try:
        body = call_model("emb", tokens=tokens_from_text(text))
    except Exception:
        return []
    return body["result"]["vector"]


def cosine(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if not n:
        return 0.0
    dot = sum(x * y for x, y in zip(a[:n], b[:n], strict=False))
    na = sum(x * x for x in a[:n]) ** 0.5
    nb = sum(y * y for y in b[:n]) ** 0.5
    return dot / (na * nb) if na and nb else 0.0
