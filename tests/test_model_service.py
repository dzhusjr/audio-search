"""The model service is the shared bottleneck, so its concurrency limit is the
one property the whole benchmark rests on."""
from __future__ import annotations

import concurrent.futures as cf

import httpx
import pytest


def test_infer_returns_real_output(model_service, track):
    r = httpx.post(f"{model_service}/infer", json={"kind": "stt", "path": track}, timeout=60)
    body = r.json()
    assert r.status_code == 200
    assert body["result"]["frames"] > 0
    assert len(body["result"]["tokens"]) > 0
    assert body["compute_s"] > 0


def test_genre_is_a_label_with_confidence(model_service, track):
    out = httpx.post(f"{model_service}/infer", json={"kind": "genre", "path": track},
                     timeout=60).json()["result"]
    assert isinstance(out["genre"], str) and out["genre"]
    assert 0.0 <= out["confidence"] <= 1.0


def test_unknown_kind_is_an_error(model_service):
    body = httpx.post(f"{model_service}/infer", json={"kind": "bogus"}, timeout=30).json()
    assert "error" in body


def test_concurrency_limit_is_enforced(model_service, track):
    """Fire more calls than slots: the service must never run more than its limit
    at once, and the extra callers must report waiting."""
    slots = httpx.get(f"{model_service}/stats", timeout=10).json()["slots"]
    n = slots * 3

    def call():
        return httpx.post(f"{model_service}/infer",
                          json={"kind": "stt", "path": track}, timeout=120).json()

    with cf.ThreadPoolExecutor(max_workers=n) as pool:
        bodies = [f.result() for f in [pool.submit(call) for _ in range(n)]]

    stats = httpx.get(f"{model_service}/stats", timeout=10).json()
    assert stats["peak"] <= slots, f"peak {stats['peak']} exceeded {slots} slots"
    assert stats["inflight"] == 0
    assert sum(1 for b in bodies if b["wait_s"] > 0.01) >= n - slots
