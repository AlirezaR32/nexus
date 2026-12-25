"""Tests for the online hub: device presence, the catalog endpoints, the
server-side online-stream relay and download wiring."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cinema import online as f2m

@pytest.fixture(scope="module")
def sc(client, media_files):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    return client

@pytest.fixture(scope="module")
def user(sc):
    r = sc.post("/api/cinema/v1/auth/register", json={
        "username": "hubber", "password": "password-123",
        "device_name": "HubPhone", "device_kind": "mobile"})
    assert r.status_code == 200, r.text
    return r.json()

def _h(user):
    return {"Authorization": f"Bearer {user['access_token']}"}

ARCHIVE_HTML = """
<html><body>
<article class="entry">
  <a href="/series/12345/dark-matter/" class="stretched-link"></a>
  <h2 class="entry-title">Dark Matter (2024)</h2>
  <img src="https://cdn.example.com/posters/dark.jpg">
  <strong>8.4</strong> / 10
  <div class="entry-ganers">
    <a href="/genres/sci-fi/?type=series">علمی تخیلی</a>
    <a href="/genres/drama/?type=series">درام</a>
  </div>
</article>
<article class="entry">
  <a href="/movies/987/some-movie-2019/" class="stretched-link"></a>
  <h2 class="entry-title">Some Movie 2019</h2>
  <img src="/wp-content/uploads/p2.jpg">
</article>
</body></html>
"""

POST_HTML = """
<html><head>
<meta property="og:title" content="Download Some Movie 2019">
<meta property="og:image" content="https://cdn.example.com/p2.jpg">
</head><body>
<h3>دوبله فارسی</h3>
کیفیت: 1080p x265 <a href="https://cdn.example.com/dub/some-movie-1080p.mkv">دانلود</a>
<h3>زیرنویس فارسی</h3>
کیفیت: 720p <a href="https://cdn.example.com/sub/some-movie-720p.mkv">دانلود</a>
</body></html>
"""

def test_device_online_follows_websocket_presence(client, user):
    """A device is online only while its app has a live socket."""
    from app.cinema.notifier import notifier

    device_id = user["device"]["id"]
    r = client.get("/api/cinema/v1/devices", headers=_h(user))
    devices = {d["id"]: d for d in r.json()["devices"]}
    assert devices[device_id]["online"] is False
    assert devices[device_id]["playing"] is False

    notifier.register(user["user"]["id"], device_id, object())
    try:
        r = client.get("/api/cinema/v1/devices", headers=_h(user))
        devices = {d["id"]: d for d in r.json()["devices"]}
        assert devices[device_id]["online"] is True
        # a fake-but-seen socket must never fake a playing state
        assert devices[device_id]["playing"] is False
    finally:
        notifier.unregister(user["user"]["id"], device_id, None)

def test_archive_browse_parses_entries(monkeypatch):
    from app.cinema import online as f2m

    def fake_get_any(path, timeout=None):
        return ARCHIVE_HTML.encode(), "http://fake/final", "http://fake"

    monkeypatch.setattr(f2m, "_get_any", fake_get_any)
    data = f2m.browse("series", "", "newest", 1)
    assert len(data["items"]) == 2
    first = data["items"][0]
    assert first["title"].startswith("Dark Matter")
    assert first["year"] == 2024
    assert first["rating"] == 8.4
    assert "علمی تخیلی" in first["genres"]
    assert first["image"] == "https://cdn.example.com/posters/dark.jpg"
    assert data["items"][0]["kind"] == "series"

def test_genres_parse(monkeypatch):
    from app.cinema import online as f2m

    html = """
    <li><a href="/genres/action/?type=movie">اکشن (120)</a></li>
    <li><a href="/genres/drama/?type=series">درام (55)</a></li>
    """
    monkeypatch.setattr(f2m, "_get_any",
                        lambda p, timeout=None: (html.encode(), "u", "b"))
    data = f2m.genres()
    slugs = [g["slug"] for g in data["movie"]]
    assert "action" in slugs and "drama" in [g["slug"] for g in data["series"]]

def test_client_online_browse_endpoint(client, user, monkeypatch):
    from app.cinema import online as f2m

    def fake_get_any(path, timeout=None):
        return ARCHIVE_HTML.encode(), "http://fake/final", "http://fake"

    monkeypatch.setattr(f2m, "_get_any", fake_get_any)
    r = client.get("/api/cinema/v1/online/browse",
                   params={"kind": "series", "page": 1}, headers=_h(user))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kind"] == "series"
    assert len(body["items"]) == 2

def test_client_online_item_and_download(client, user, monkeypatch):
    from app.cinema import online as f2m

    monkeypatch.setattr(f2m, "validate_post_url", lambda url: url)
    monkeypatch.setattr(f2m, "_get_any",
                        lambda p, timeout=None: (POST_HTML.encode(), "u", "b"))

    r = client.get("/api/cinema/v1/online/item",
                   params={"url": "https://cdn.example.com/p"},
                   headers=_h(user))
    assert r.status_code == 200, r.text
    sections = r.json()["sections"]
    assert [s["key"] for s in sections] == ["dubbed", "hardsub"]
    dubbed_url = sections[0]["links"][0]["url"]

    # the download endpoint must go through the aria2 bridge, with the title
    import app.routers.downloads as dl

    captured = {}

    def fake_add_uri(url, target_dir, route, added_by, title):
        captured["url"] = url
        captured["route"] = route
        return "gid-test-1"

    monkeypatch.setattr(dl, "_add_uri", fake_add_uri)
    r = client.post("/api/cinema/v1/online/download", headers=_h(user),
                    json={"urls": [dubbed_url], "title": "Some Movie", "via_vpn": False})
    assert r.status_code == 200, r.text
    assert captured["url"] == dubbed_url
    assert r.json()["added"][0]["gid"] == "gid-test-1"

    r = client.post("/api/cinema/v1/online/download", headers=_h(user),
                    json={"urls": ["ftp://nope"]})
    assert r.status_code == 400

class _FakeUpstream:
    def __init__(self, chunks):
        self._chunks = list(chunks)

    content_type = "video/mp4"
    content_length = 0
    accepts_ranges = True
    status = 206
    final_url = "http://fake/video.mp4"

    def content_range(self):
        return "bytes 0-5/12"

    def iter_chunks(self, size=1024):
        while self._chunks:
            yield self._chunks.pop(0)

    def close(self):
        pass

def test_online_stream_relay(client, user, monkeypatch):
    """The relay passes upstream bytes and status straight through."""
    # create an online session directly against the session manager
    # noqa contract shape

    class _FakeResp:
        status = 206
        headers = {"Content-Type": "video/mp4", "Content-Length": "6",
                   "Accept-Ranges": "bytes", "Content-Range": "bytes 0-5/12"}

        def geturl(self):
            return "http://fake/video.mp4"

        def read(self, n=-1):
            return b""

        def close(self):
            pass

    opened = {}

    def fake_open_stream(url, range_header=None, timeout=20):
        opened["url"] = url
        opened["range"] = range_header

        class _S(_FakeUpstream):
            pass

        return _S([b"HELLO-"])

    from app.cinema import explorer as explorer_mod
    monkeypatch.setattr(explorer_mod, "open_stream", fake_open_stream)

    auth = type("A", (), {})()
    # build a session the same way the API does, without the URL validator
    from app.db import SessionLocal
    from app.cinema.models import CinemaDevice, CinemaSession, CinemaUser

    with SessionLocal() as db:
        user_row = db.query(CinemaUser).filter_by(username="hubber").first()
        device = db.query(CinemaDevice).filter_by(user_id=user_row.id).first()
        row = CinemaSession(
            id="sess-relay-1", user_id=user_row.id, device_id=device.id,
            media_id=0, status="playing", position_s=0, volume=100,
            subtitle_index=-1, audio_index=0, speed=1.0, aspect="fit",
            online_url="https://upstream.example/video.mp4",
            online_kind="direct", online_title="Relay test", revision=1)
        db.add(row)
        db.commit()

    r = client.get("/api/cinema/v1/sessions/sess-relay-1/online-stream",
                   headers={**_h(user), "Range": "bytes=0-"})
    assert r.status_code == 206, r.text
    assert r.content.startswith(b"HELLO-")
    assert r.headers["content-range"] == "bytes 0-5/12"
    assert opened["range"] == "bytes=0-"
