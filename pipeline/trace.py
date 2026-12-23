"""Append-only event trace. One line per event, O_APPEND so many processes can
share one file without a lock (lines stay well under PIPE_BUF)."""

from __future__ import annotations

import contextlib
import json
import os
import time

_fd = None
_open_path = None


def _handle() -> int:
    global _fd, _open_path
    path = os.environ.get("TRACE_FILE", "data/trace.jsonl")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if _fd is None or path != _open_path:
        if _fd is not None:
            with contextlib.suppress(OSError):
                os.close(_fd)
        _fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        _open_path = path
    return _fd


def emit(event: str, **fields) -> None:
    rec = {"t": round(time.time(), 6), "pid": os.getpid(), "event": event, **fields}
    os.write(_handle(), (json.dumps(rec, separators=(",", ":")) + "\n").encode())


def read(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            with contextlib.suppress(json.JSONDecodeError):
                out.append(json.loads(line))
    out.sort(key=lambda r: r["t"])
    return out
