"""Real audio handling: WAV I/O and a mel filterbank built with numpy only.

No ML framework here on purpose — the point of the benchmark is the transport,
so the compute has to be identical across transports and dependency-free.
"""

from __future__ import annotations

import struct
import wave
from pathlib import Path

import numpy as np

SR = 16_000
N_FFT = 1024
HOP = 256
N_MELS = 80


def write_wav(path: Path, seconds: float, seed: int) -> None:
    """Synthesise a track: a few harmonics plus noise, so every file differs."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    sig = np.zeros_like(t)
    for _ in range(rng.integers(3, 6)):
        f = float(rng.uniform(80, 2200))
        sig += rng.uniform(0.1, 0.5) * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28))
    sig += 0.05 * rng.standard_normal(t.size)
    sig = np.clip(sig / (np.abs(sig).max() + 1e-9), -1, 1)
    pcm = (sig * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def read_wav(path: str | Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
        n = w.getnframes()
    return np.frombuffer(raw, dtype="<i2").astype(np.float32)[:n] / 32768.0


def _mel_filters(n_fft: int = N_FFT, n_mels: int = N_MELS, sr: int = SR) -> np.ndarray:
    def hz_to_mel(f):
        return 2595.0 * np.log10(1.0 + f / 700.0)

    def mel_to_hz(m):
        return 700.0 * (10 ** (m / 2595.0) - 1.0)

    edges = mel_to_hz(np.linspace(hz_to_mel(20), hz_to_mel(sr / 2), n_mels + 2))
    bins = np.floor((n_fft + 1) * edges / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for i in range(n_mels):
        lo, mid, hi = bins[i], bins[i + 1], bins[i + 2]
        if mid == lo:
            mid = lo + 1
        if hi == mid:
            hi = mid + 1
        fb[i, lo:mid] = np.linspace(0, 1, mid - lo, endpoint=False)
        fb[i, mid:hi] = np.linspace(1, 0, hi - mid, endpoint=False)
    return fb


MEL_FB = _mel_filters()
WINDOW = np.hanning(N_FFT).astype(np.float32)


def log_mel(samples: np.ndarray) -> np.ndarray:
    """Frames x n_mels log-mel spectrogram — the same front end every real STT uses."""
    if samples.size < N_FFT:
        samples = np.pad(samples, (0, N_FFT - samples.size))
    n_frames = 1 + (samples.size - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n_frames)[:, None]
    frames = samples[idx] * WINDOW
    spec = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32) ** 2
    mel = spec @ MEL_FB.T
    return np.log10(mel + 1e-8)


def duration_s(path: str | Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def pcm_bytes(path: str | Path) -> bytes:
    with open(path, "rb") as f:
        return f.read()


__all__ = ["SR", "duration_s", "log_mel", "pcm_bytes", "read_wav", "struct", "write_wav"]
