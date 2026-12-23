"""Upload records: who owns a track, what they called it, where its bytes are.

The benchmark's `tracks` table is the search index and is rebuildable; this
table is the source of truth and is not.
"""

from __future__ import annotations

import json
import sqlite3
import time

from pipeline import store


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(store.index_db(), timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init() -> None:
    store.init_index()
    con = connect()
    con.execute(
        "CREATE TABLE IF NOT EXISTS uploads ("
        " track_id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT, artist TEXT,"
        " lyrics TEXT, object_key TEXT NOT NULL, path TEXT NOT NULL,"
        " bytes INTEGER, created_at REAL)"
    )
    con.execute("CREATE INDEX IF NOT EXISTS uploads_owner ON uploads(owner)")
    con.commit()
    con.close()


def add(track_id, owner, title, artist, lyrics, key, path, nbytes) -> dict:
    con = connect()
    con.execute(
        "INSERT INTO uploads(track_id, owner, title, artist, lyrics, object_key,"
        " path, bytes, created_at) VALUES(?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(track_id) DO UPDATE SET title=excluded.title,"
        " artist=excluded.artist, lyrics=excluded.lyrics",
        (track_id, owner, title, artist, lyrics, key, str(path), nbytes, time.time()),
    )
    con.commit()
    con.close()
    return get(track_id)


def get(track_id: str) -> dict | None:
    con = connect()
    row = con.execute("SELECT * FROM uploads WHERE track_id = ?", (track_id,)).fetchone()
    con.close()
    return dict(row) if row else None


def find_by_key(owner: str, key: str) -> dict | None:
    con = connect()
    row = con.execute(
        "SELECT * FROM uploads WHERE owner = ? AND object_key = ?", (owner, key)
    ).fetchone()
    con.close()
    return dict(row) if row else None


def list_for(owner: str, limit: int = 50) -> list[dict]:
    con = connect()
    rows = con.execute(
        "SELECT * FROM uploads WHERE owner = ? ORDER BY created_at DESC LIMIT ?",
        (owner, limit),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def indexed(track_id: str) -> dict | None:
    con = connect()
    row = con.execute(
        "SELECT genre, confidence, tokens, vector FROM tracks WHERE track_id = ?",
        (track_id,),
    ).fetchone()
    con.close()
    if not row:
        return None
    out = dict(row)
    out["vector"] = json.loads(out["vector"]) if out["vector"] else []
    return out
