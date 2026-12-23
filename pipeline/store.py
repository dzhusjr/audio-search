"""State and index.

Redis holds per-track step state and the fan-in counter: Celery has no fan-in of
its own, so a step that finishes one branch increments a counter and the last one
in releases the next step. SQLite stands in for Elasticsearch: a real durable
write with a primary key, so a redelivered task cannot create a double.
"""

from __future__ import annotations

import json
import os
import sqlite3

import redis

_r: redis.Redis | None = None
_r_url: str | None = None


def redis_url() -> str:
    return os.environ.get("REDIS_URL", "redis://127.0.0.1:6399/0")


def index_db() -> str:
    """Defaults inside the repo's data directory, never a world-writable /tmp."""
    path = os.environ.get("INDEX_DB", "data/index.sqlite")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    return path


def rds() -> redis.Redis:
    global _r, _r_url
    url = redis_url()
    if _r is None or url != _r_url:
        _r = redis.Redis.from_url(url, decode_responses=True)
        _r_url = url
    return _r


def init_index() -> None:
    con = sqlite3.connect(index_db(), timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(
        "CREATE TABLE IF NOT EXISTS tracks ("
        " track_id TEXT PRIMARY KEY, path TEXT, genre TEXT, confidence REAL,"
        " tokens INTEGER, vector TEXT, indexed_at REAL)"
    )
    con.commit()
    con.close()


def put_result(track: str, step: str, value: dict) -> None:
    rds().hset(f"tr:{track}", step, json.dumps(value))
    rds().expire(f"tr:{track}", 3600)


def get_result(track: str, step: str) -> dict | None:
    raw = rds().hget(f"tr:{track}", step)
    return json.loads(raw) if raw else None


def fanin(track: str) -> int:
    """Returns the number of branches finished so far. idx runs when it hits 2."""
    n = rds().hincrby(f"fan:{track}", "n", 1)
    rds().expire(f"fan:{track}", 3600)
    return int(n)


def index_track(track: str, path: str, genre: dict, emb: dict, tokens: int) -> None:
    con = sqlite3.connect(index_db(), timeout=30)
    con.execute(
        "INSERT INTO tracks(track_id,path,genre,confidence,tokens,vector,indexed_at)"
        " VALUES(?,?,?,?,?,?,strftime('%s','now'))"
        " ON CONFLICT(track_id) DO UPDATE SET"
        " genre=excluded.genre, confidence=excluded.confidence,"
        " tokens=excluded.tokens, vector=excluded.vector, indexed_at=excluded.indexed_at",
        (
            track,
            path,
            genre.get("genre"),
            genre.get("confidence"),
            tokens,
            json.dumps(emb.get("vector")),
        ),
    )
    con.commit()
    con.close()


def index_count() -> int:
    con = sqlite3.connect(index_db(), timeout=30)
    try:
        return int(con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0])
    finally:
        con.close()


def reset(clear_index: bool = True) -> None:
    r = rds()
    for key in r.scan_iter("tr:*"):
        r.delete(key)
    for key in r.scan_iter("fan:*"):
        r.delete(key)
    if clear_index and os.path.exists(index_db()):
        con = sqlite3.connect(index_db(), timeout=30)
        con.execute("DELETE FROM tracks")
        con.commit()
        con.close()
