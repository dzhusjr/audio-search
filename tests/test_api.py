"""The service in front of the pipeline: what it accepts, what it refuses, and
who can see what."""

from __future__ import annotations

import io
import os
import time

import pytest
from fastapi.testclient import TestClient

from api import catalog, security
from pipeline import store
from pipeline.audio import write_wav


@pytest.fixture(scope="module", autouse=True)
def no_queue():
    os.environ["API_ENQUEUE"] = "off"  # the worker is tested on its own
    yield
    os.environ.pop("API_ENQUEUE", None)


@pytest.fixture
def client(env):
    os.environ["OBJECT_STORE"] = str(env / "objects")
    from api.main import app

    catalog.init()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def wav_bytes(env):
    p = env / "upload.wav"
    if not p.exists():
        write_wav(p, 1.0, seed=11)
    return p.read_bytes()


def upload(client, wav, user="roman", name="song.wav", **params):
    return client.post(
        "/tracks",
        files={"file": (name, io.BytesIO(wav), "audio/wav")},
        params=params,
        headers={"X-User": user},
    )


def test_upload_creates_a_queued_track(client, wav_bytes):
    r = upload(client, wav_bytes, title="Believer", artist="Imagine Dragons")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "queued"
    assert body["title"] == "Believer"
    assert body["bytes"] == len(wav_bytes)
    assert body["steps"] == {"stt": False, "genre": False, "emb": False, "idx": False}


def test_same_bytes_do_not_create_a_second_track(client, wav_bytes):
    first = upload(client, wav_bytes, title="One").json()
    again = upload(client, wav_bytes, title="One again").json()
    assert first["track_id"] == again["track_id"]
    assert len(client.get("/tracks", headers={"X-User": "roman"}).json()) == 1


def test_lyrics_skip_transcription(client, wav_bytes):
    body = upload(client, wav_bytes, title="With words", lyrics="rain falls on the city").json()
    assert store.get_result(body["track_id"], "stt") is not None
    assert client.get(f"/tracks/{body['track_id']}", headers={"X-User": "roman"}).json()["steps"][
        "stt"
    ]


def test_non_audio_is_refused(client):
    r = client.post(
        "/tracks",
        files={"file": ("notes.txt", io.BytesIO(b"hello"), "text/plain")},
        headers={"X-User": "roman"},
    )
    assert r.status_code == 415
    assert client.get("/tracks", headers={"X-User": "roman"}).json() == []


def test_caller_must_identify_itself(client, wav_bytes):
    assert client.get("/tracks").status_code == 401
    r = client.post("/tracks", files={"file": ("a.wav", io.BytesIO(wav_bytes), "audio/wav")})
    assert r.status_code == 401


def test_a_track_is_private_to_its_owner(client, wav_bytes):
    mine = upload(client, wav_bytes, user="roman", title="Private").json()
    seen = client.get(f"/tracks/{mine['track_id']}", headers={"X-User": "someone-else"})
    assert seen.status_code == 404  # not 403: no existence leak
    assert client.get("/tracks", headers={"X-User": "someone-else"}).json() == []
    found = client.get("/search", params={"q": "Private"}, headers={"X-User": "someone-else"})
    assert found.json() == []


def test_throttle_rejects_past_the_hourly_limit(client, wav_bytes, monkeypatch):
    import api.main as apimain

    monkeypatch.setattr(apimain, "RATE_PER_HOUR", 2)
    for i in range(2):
        assert upload(client, wav_bytes + bytes([i]), name=f"t{i}.wav").status_code == 201
    r = upload(client, wav_bytes + b"xx", name="t3.wav")
    assert r.status_code == 429
    assert "per hour" in r.json()["detail"]


def test_keyword_search_finds_title_and_lyrics(client, wav_bytes):
    upload(client, wav_bytes, title="Believer", artist="Imagine Dragons")
    upload(client, wav_bytes + b"\0", name="b.wav", title="Other", lyrics="rain on the roof")

    by_title = client.get("/search", params={"q": "believer"}, headers={"X-User": "roman"}).json()
    assert [h["title"] for h in by_title] == ["Believer"]
    assert by_title[0]["matched"] == "keyword"

    by_lyric = client.get("/search", params={"q": "rain"}, headers={"X-User": "roman"}).json()
    assert [h["title"] for h in by_lyric] == ["Other"]


def test_genre_filter_uses_the_index(client, wav_bytes):
    body = upload(client, wav_bytes, title="Tagged").json()
    store.index_track(body["track_id"], "/x.wav", {"genre": "jazz", "confidence": 0.4}, {}, 0)

    hit = client.get(
        "/search", params={"q": "tagged", "genre": "jazz"}, headers={"X-User": "roman"}
    ).json()
    assert len(hit) == 1 and hit[0]["genre"] == "jazz"
    miss = client.get(
        "/search", params={"q": "tagged", "genre": "metal"}, headers={"X-User": "roman"}
    ).json()
    assert miss == []


def test_playback_link_is_signed_and_expires(client, wav_bytes):
    body = upload(client, wav_bytes, title="Playable").json()
    track_id = body["track_id"]
    link = client.get(f"/tracks/{track_id}/link", headers={"X-User": "roman"}).json()

    ok = client.get(link["url"])
    assert ok.status_code == 200
    assert ok.content == wav_bytes

    tampered = link["url"].replace("token=", "token=0")
    assert client.get(tampered).status_code == 403

    stale, _ = security.sign(track_id, ttl=-10)
    expired = f"/tracks/{track_id}/audio?expires={int(time.time()) - 10}&token={stale}"
    assert client.get(expired).status_code == 403


def test_status_turns_ready_once_indexed(client, wav_bytes):
    body = upload(client, wav_bytes, title="Done soon").json()
    assert body["status"] == "queued"
    store.index_track(
        body["track_id"], "/x.wav", {"genre": "rock", "confidence": 0.9}, {"vector": [0.1, 0.2]}, 12
    )
    after = client.get(f"/tracks/{body['track_id']}", headers={"X-User": "roman"}).json()
    assert after["status"] == "ready"
    assert after["genre"] == "rock"
    assert after["steps"]["idx"] is True
