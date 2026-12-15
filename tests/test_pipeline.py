"""The pipeline's own guarantees: the shape of the DAG, idempotency, fan-in."""
from __future__ import annotations

import numpy as np
import pytest

from pipeline import steps, store
from pipeline.audio import SR, duration_s, log_mel, read_wav, write_wav


def test_wav_roundtrip(tmp_path):
    p = tmp_path / "a.wav"
    write_wav(p, 1.5, seed=1)
    x = read_wav(p)
    assert abs(duration_s(p) - 1.5) < 0.01
    assert x.size == int(1.5 * SR)
    assert np.abs(x).max() <= 1.0


def test_log_mel_shape_scales_with_length(tmp_path):
    short, long = tmp_path / "s.wav", tmp_path / "l.wav"
    write_wav(short, 1.0, seed=2)
    write_wav(long, 4.0, seed=3)
    ms, ml = log_mel(read_wav(short)), log_mel(read_wav(long))
    assert ms.shape[1] == ml.shape[1] == 80
    assert ml.shape[0] > 3.5 * ms.shape[0]        # frames grow with audio
    assert np.isfinite(ms).all()


def test_fanin_counter_releases_only_on_second_branch():
    assert store.fanin("x") == 1
    assert store.fanin("x") == 2


def test_index_upsert_does_not_duplicate():
    for _ in range(3):
        store.index_track("t1", "/p.wav", {"genre": "rock", "confidence": 0.5},
                          {"vector": [0.1]}, 7)
    assert store.index_count() == 1


def test_step_order_and_fanin(model_service, track):
    """stt unblocks emb; idx only becomes runnable once both branches are in."""
    assert steps.run_step("t", "stt", track) == ["emb"]
    assert steps.run_step("t", "genre", track) == []      # first branch, waits
    assert steps.run_step("t", "emb", track) == ["idx"]    # second branch releases
    steps.run_step("t", "idx", track)
    assert store.index_count() == 1


def test_steps_are_idempotent(model_service, track):
    """A redelivered task must not redo the model call nor double the index row."""
    steps.run_step("t", "stt", track)
    first = store.get_result("t", "stt")
    steps.run_step("t", "stt", track)                      # redelivery
    assert store.get_result("t", "stt") == first

    steps.run_step("t", "genre", track)
    steps.run_step("t", "emb", track)
    steps.run_step("t", "idx", track)
    steps.run_step("t", "idx", track)                      # redelivery of the write
    assert store.index_count() == 1


def test_embedding_depends_on_transcript(model_service, track):
    steps.run_step("t", "stt", track)
    steps.run_step("t", "emb", track)
    emb = store.get_result("t", "emb")
    assert emb["dim"] == 256
    assert len(emb["vector"]) == 16
    assert any(abs(v) > 1e-6 for v in emb["vector"])


def test_unknown_step_rejected(model_service, track):
    with pytest.raises(ValueError):
        steps.run_step("t", "nope", track)
