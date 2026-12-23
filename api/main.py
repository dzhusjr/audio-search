"""The service in front of the pipeline.

Upload, status, search, playback. Nothing here does the processing: an upload
lands in the object store, a row goes into the catalog and a job goes on the
queue, which is what keeps the request fast and the workers independent.

Who the caller is comes from the `X-User` header. That is a stand-in for real
auth and nothing else in the code assumes more than "a stable id per person";
every read is scoped by it, so tracks stay private to their owner.
"""

from __future__ import annotations

import hashlib
import os
import time

from fastapi import Depends, FastAPI, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from api import catalog, objects, security
from pipeline import steps, store

ALLOWED = {".wav", ".mp3", ".flac"}
MAX_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 100 * 1024 * 1024))
RATE_PER_HOUR = int(os.environ.get("UPLOAD_RATE_PER_HOUR", "60"))

app = FastAPI(title="audio-search", version="0.1.0")


@app.on_event("startup")
def startup() -> None:
    catalog.init()


def caller(x_user: str | None = Header(default=None)) -> str:
    if not x_user:
        raise HTTPException(401, "X-User header is required")
    return x_user


def throttle(owner: str) -> None:
    """A fixed window per owner, kept in Redis so every API process shares it."""
    key = f"rate:{owner}:{int(time.time() // 3600)}"
    used = store.rds().incr(key)
    store.rds().expire(key, 3700)
    if used > RATE_PER_HOUR:
        raise HTTPException(429, f"limit is {RATE_PER_HOUR} uploads per hour; try the next hour")


class TrackOut(BaseModel):
    track_id: str
    title: str | None = None
    artist: str | None = None
    bytes: int | None = None
    status: str
    steps: dict[str, bool] = {}
    genre: str | None = None
    confidence: float | None = None


def status_of(track_id: str) -> TrackOut:
    row = catalog.get(track_id)
    if not row:
        raise HTTPException(404, "no such track")
    done = {s: store.get_result(track_id, s) is not None for s in ("stt", "genre", "emb")}
    idx = catalog.indexed(track_id)
    if idx:
        state = "ready"
    elif any(done.values()):
        state = "processing"
    else:
        state = "queued"
    return TrackOut(
        track_id=track_id,
        title=row["title"],
        artist=row["artist"],
        bytes=row["bytes"],
        status=state,
        steps={**done, "idx": idx is not None},
        genre=(idx or {}).get("genre"),
        confidence=(idx or {}).get("confidence"),
    )


@app.post("/tracks", response_model=TrackOut, status_code=201)
async def upload(
    file: UploadFile,
    title: str | None = Query(default=None),
    artist: str | None = Query(default=None),
    lyrics: str | None = Query(default=None),
    owner: str = Depends(caller),
) -> TrackOut:
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in ALLOWED:
        raise HTTPException(415, f"audio only: {', '.join(sorted(ALLOWED))}")
    throttle(owner)

    key, path = objects.put(file.file, suffix)
    nbytes = objects.size_of(path)
    if nbytes > MAX_BYTES:
        path.unlink(missing_ok=True)
        raise HTTPException(413, f"file is larger than {MAX_BYTES} bytes")

    existing = catalog.find_by_key(owner, key)
    if existing:  # same bytes, same owner: one track
        return status_of(existing["track_id"])

    track_id = hashlib.sha256(f"{owner}:{key}".encode()).hexdigest()[:16]
    catalog.add(track_id, owner, title or file.filename, artist, lyrics, key, path, nbytes)
    if lyrics:
        store.put_result(track_id, "stt", {"tokens": steps.tokens_from_text(lyrics), "frames": 0})
    enqueue(track_id, str(path))
    return status_of(track_id)


def enqueue(track_id: str, path: str) -> None:
    """Off by default in tests; the worker is a separate process in every setup."""
    if os.environ.get("API_ENQUEUE", "on") == "off":
        return
    from transports import celery_app

    celery_app.submit_track(track_id, path)


@app.get("/tracks", response_model=list[TrackOut])
def my_tracks(owner: str = Depends(caller)) -> list[TrackOut]:
    return [status_of(r["track_id"]) for r in catalog.list_for(owner)]


@app.get("/tracks/{track_id}", response_model=TrackOut)
def track(track_id: str, owner: str = Depends(caller)) -> TrackOut:
    row = catalog.get(track_id)
    if not row or row["owner"] != owner:
        raise HTTPException(404, "no such track")  # same answer either way
    return status_of(track_id)


class Link(BaseModel):
    url: str
    expires: int


@app.get("/tracks/{track_id}/link", response_model=Link)
def link(track_id: str, owner: str = Depends(caller)) -> Link:
    row = catalog.get(track_id)
    if not row or row["owner"] != owner:
        raise HTTPException(404, "no such track")
    token, expires = security.sign(track_id)
    return Link(url=f"/tracks/{track_id}/audio?expires={expires}&token={token}", expires=expires)


@app.get("/tracks/{track_id}/audio")
def audio(track_id: str, expires: int, token: str):
    """No header here on purpose: the signature is what grants access, so the
    link can go straight into an <audio> tag."""
    if not security.verify(track_id, expires, token):
        raise HTTPException(403, "link expired or invalid")
    row = catalog.get(track_id)
    if not row or not os.path.exists(row["path"]):
        raise HTTPException(404, "no such track")
    return FileResponse(row["path"], media_type="audio/wav")


class Hit(BaseModel):
    track_id: str
    title: str | None
    artist: str | None
    genre: str | None
    score: float
    matched: str


@app.get("/search", response_model=list[Hit])
def search(
    q: str = Query(min_length=1),
    genre: str | None = None,
    semantic: bool = True,
    limit: int = 20,
    owner: str = Depends(caller),
) -> list[Hit]:
    """Keyword over title, artist and lyrics; meaning over the stored embedding.
    Both are filtered to the caller's own tracks before anything is scored."""
    needle = f"%{q.lower()}%"
    con = catalog.connect()
    rows = con.execute(
        "SELECT u.track_id, u.title, u.artist, u.lyrics, t.genre, t.vector"
        " FROM uploads u LEFT JOIN tracks t ON t.track_id = u.track_id"
        " WHERE u.owner = ?",
        (owner,),
    ).fetchall()
    con.close()

    query_vec = steps.embed_text(q) if semantic else []
    hits: list[Hit] = []
    for r in rows:
        if genre and (r["genre"] or "") != genre:
            continue
        text = " ".join(filter(None, (r["title"], r["artist"], r["lyrics"]))).lower()
        if needle.strip("%") in text:
            hits.append(
                Hit(
                    track_id=r["track_id"],
                    title=r["title"],
                    artist=r["artist"],
                    genre=r["genre"],
                    score=1.0,
                    matched="keyword",
                )
            )
            continue
        if query_vec and r["vector"]:
            score = steps.cosine(query_vec, catalog.indexed(r["track_id"])["vector"])
            if score > 0.2:
                hits.append(
                    Hit(
                        track_id=r["track_id"],
                        title=r["title"],
                        artist=r["artist"],
                        genre=r["genre"],
                        score=round(score, 4),
                        matched="semantic",
                    )
                )
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:limit]


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
