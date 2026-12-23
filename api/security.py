"""Signed, short-lived links for audio.

The file never becomes public: a link carries the track, an expiry and an HMAC
over both, so it stops working on its own and cannot be edited into a link for
someone else's track.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time


def secret() -> bytes:
    return os.environ.get("LINK_SECRET", "dev-only-secret").encode()


def sign(track_id: str, ttl: int = 300) -> tuple[str, int]:
    expires = int(time.time()) + ttl
    msg = f"{track_id}:{expires}".encode()
    return hmac.new(secret(), msg, hashlib.sha256).hexdigest(), expires


def verify(track_id: str, expires: int, token: str) -> bool:
    if expires < time.time():
        return False
    msg = f"{track_id}:{expires}".encode()
    want = hmac.new(secret(), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, token)
