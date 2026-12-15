"""Append-only event trace. One line per event, O_APPEND so many processes can
share one file without a lock (lines stay well under PIPE_BUF)."""
from __future__ import annotations

import json
import os
import time

_fd = None
_open_path = None


def _handle() -> int:
    global _fd, _open_path
    path = os.environ.get("TRACE_FILE", "/tmp/trace.jsonl")
    if _fd is None or path != _open_path:
        if _fd is not None:
            try:
                os.close(_fd)
            except OSError:
                pass
        _fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        _open_path = path
    return _fd


def emit(event: str, **fields) -> None:
    rec = {"t": round(time.time(), 6), "pid": os.getpid(), "event": event, **fields}
    os.write(_handle(), (json.dumps(rec, separators=(",", ":")) + "\n").encode())


def read(path: str) -> list[dict]:
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    out.sort(key=lambda r: r["t"])
    return out
