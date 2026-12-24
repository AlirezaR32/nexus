"""Tests for the v2.0 cinema features: home feed, favorites, related titles,
session transfer, playback settings, explorer URL safety and subtitles."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def sc(client, media_files):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    assert client.post("/api/cinema/v1/admin/scan",
                       json={"force": True, "wait": 10}).status_code == 200
    return client


@pytest.fixture(scope="module")
def user(sc):
    r = sc.post("/api/cinema/v1/auth/register", json={
        "username": "redesign", "password": "password-123",
        "device_name": "Redesign Phone", "device_kind": "mobile"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def tv(sc, user):
    h = {"Authorization": f"Bearer {user['access_token']}"}
    r = sc.post("/api/cinema/v1/devices", headers=h,
                json={"name": "Living Room TV", "kind": "tv"})
    assert r.status_code == 200, r.text
    device = r.json()["device"]
    assert device["status"] == "pending"
    r = sc.post(f"/api/cinema/v1/admin/devices/{device['id']}/approve")
    assert r.status_code == 200, r.text
    return device


@pytest.fixture(scope="module")
def movie(sc):
    items = sc.get("/api/cinema/v1/admin/library?q=Inception").json()["items"]
    assert items
    return items[0]


@pytest.fixture(scope="module")
def episode(sc):
    items = sc.get("/api/cinema/v1/admin/library?kind=episode&limit=50").json()["items"]
    assert items
    return items[0]


def _h(user):
    return {"Authorization": f"Bearer {user['access_token']}"}


# ---------------------------------------------------------------------------
# home feed + library extras
# ---------------------------------------------------------------------------
def test_home_feed_has_real_sections(sc, user):
    r = sc.get("/api/cinema/v1/home", headers=_h(user))
    assert r.status_code == 200, r.text
    data = r.json()
    ids = [s["id"] for s in data["sections"]]
    assert "recently_added" in ids
    assert "movies" in ids
    for section in data["sections"]:
        assert section["items"] or section["id"] == "genres"
    assert data["facets"]["counts"]["total"] >= 2
    assert data["facets"]["counts"]["movie"] + data["facets"]["counts"]["episode"] == data["facets"]["counts"]["total"]
    for name, count in data["facets"]["genres"]:
        assert isinstance(name, str) and count >= 1


def test_favorites_toggle_and_filter(sc, user, movie):
    r = sc.post(f"/api/cinema/v1/media/{movie['id']}/favorite", headers=_h(user),
                json={"favorite": True})
    assert r.status_code == 200
    assert r.json()["favorite"] is True

    listing = sc.get("/api/cinema/v1/media?favorite=true", headers=_h(user)).json()
    assert movi_id_in(listing["items"], movie["id"])
    assert all(i["favorite"] for i in listing["items"])

    detail = sc.get(f"/api/cinema/v1/media/{movie['id']}", headers=_h(user)).json()
    assert detail["favorite"] is True
    assert isinstance(detail["similar"], list)

    home = sc.get("/api/cinema/v1/home", headers=_h(user)).json()
    fav_section = next((s for s in home["sections"] if s["id"] == "favorites"), None)
    assert fav_section is not None
    assert movi_id_in(fav_section["items"], movie["id"])

    r = sc.delete(f"/api/cinema/v1/media/{movie['id']}/favorite", headers=_h(user))
    assert r.status_code == 200
    detail = sc.get(f"/api/cinema/v1/media/{movie['id']}", headers=_h(user)).json()
    assert detail["favorite"] is False


def movi_id_in(items, media_id):
    return any(i["id"] == media_id for i in items)


def test_media_detail_has_seasons_and_next_episode(sc, user, episode):
    data = sc.get(f"/api/cinema/v1/media/{episode['id']}", headers=_h(user)).json()
    assert data["seasons"], "episode detail must list its seasons"
    eps = data["seasons"][0]["episodes"]
    assert any(e["id"] == episode["id"] for e in eps)
    assert "next_episode" in data
    assert isinstance(data["cast"], list)
    assert isinstance(data["countries"], list)
    assert data["director"] is not None


def test_library_filters_by_kind_and_unknown_metadata_returns_empty(sc, user):
    movies = sc.get("/api/cinema/v1/media?kind=movie", headers=_h(user)).json()
    assert movies["items"] and all(i["kind"] == "movie" for i in movies["items"])
    eps = sc.get("/api/cinema/v1/media?kind=episode", headers=_h(user)).json()
    assert eps["items"] and all(i["kind"] == "episode" for i in eps["items"])
    # No metadata exists in the test library, so actor/director filters are empty.
    none = sc.get("/api/cinema/v1/media?actor=Nobody", headers=_h(user)).json()
    assert none["items"] == []
    assert none["total"] == 0


# ---------------------------------------------------------------------------
# playback: settings + one-tap transfer to TV
# ---------------------------------------------------------------------------
def test_speed_and_aspect_commands(sc, user, movie):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": movie["id"]}).json()
    sid = s["id"]
    assert s["speed"] == 1.0 and s["aspect"] == "fit"

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_SPEED", "speed": 1.5})
    assert r.status_code == 200, r.text
    assert r.json()["speed"] == 1.5

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_ASPECT", "aspect": "zoom"})
    assert r.status_code == 200
    assert r.json()["aspect"] == "zoom"

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_SPEED", "speed": 99})
    assert r.status_code == 422 or r.status_code == 400
    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_ASPECT", "aspect": "tiny"})
    assert r.status_code == 400


def test_transfer_session_to_tv_keeps_position_and_tracks(sc, user, tv, movie):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": movie["id"], "position_s": 1.0}).json()
    sid = s["id"]
    sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
            json={"command": "PAUSE", "position_s": 1.0})
    sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
            json={"command": "SET_SPEED", "speed": 1.25})
    before = sc.get(f"/api/cinema/v1/sessions/{sid}", headers=_h(user)).json()

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/transfer", headers=_h(user),
                json={"device_id": tv["id"]})
    assert r.status_code == 200, r.text
    moved = r.json()
    assert moved["device_id"] == tv["id"]
    assert moved["status"] == "playing"
    assert moved["position_s"] == before["position_s"]
    assert moved["speed"] == 1.25
    assert moved["revision"] > before["revision"]
    assert moved["transfer_from"] == user["device"]["id"]

    # The old phone session is no longer listed as active on the phone.
    active = sc.get("/api/cinema/v1/sessions", headers=_h(user)).json()["sessions"]
    mine = [x for x in active if x["id"] == sid]
    assert mine and mine[0]["device_id"] == tv["id"]

    # Unknown target device is rejected.
    r = sc.post(f"/api/cinema/v1/sessions/{sid}/transfer", headers=_h(user),
                json={"device_id": "does-not-exist"})
    assert r.status_code == 404
    sc.post(f"/api/cinema/v1/sessions/{sid}/stop", headers=_h(user))
    sc.post(f"/api/cinema/v1/sessions/{sid}/stop", headers=_h(user))


def test_transfer_rejects_pending_tv(sc, user, movie):
    r = sc.post("/api/cinema/v1/devices", headers=_h(user),
                json={"name": "Pending TV", "kind": "tv"})
    pending = r.json()["device"]
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": movie["id"]}).json()
    r = sc.post(f"/api/cinema/v1/sessions/{s['id']}/transfer", headers=_h(user),
                json={"device_id": pending["id"]})
    assert r.status_code == 403
    sc.post(f"/api/cinema/v1/sessions/{s['id']}/stop", headers=_h(user))


# ---------------------------------------------------------------------------
# online explorer safety
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [
    "file:///etc/passwd",
    "ftp://example.com/video.mp4",
    "http://localhost/video.mp4",
    "http://127.0.0.1/video.mp4",
    "http://10.0.0.5/video.mp4",
    "http://192.168.1.200/video.mp4",
    "http://169.254.169.254/latest/meta-data/",
    "http://metadata.google.internal/computeMetadata/v1/",
    "http://user:pass@example.com/video.mp4",
    "javascript:alert(1)",
    "",
])
def test_explorer_blocks_unsafe_urls(bad):
    from app.cinema import explorer
    with pytest.raises(Exception) as exc:
        explorer.validate_url(bad)
    assert getattr(exc.value, "status_code", None) in (400, 403)


def test_explorer_detects_stream_kind():
    from app.cinema import explorer
    assert explorer._detect_kind("https://cdn.example.com/a/index.m3u8", "") == "hls"
    assert explorer._detect_kind("https://cdn.example.com/live", "application/vnd.apple.mpegurl") == "hls"
    assert explorer._detect_kind("https://cdn.example.com/movie.mp4", "video/mp4") == "direct"
    assert explorer._detect_kind("https://cdn.example.com/stream", "application/dash+xml") == "dash"
    with pytest.raises(Exception):
        explorer._detect_kind("https://example.com/page", "text/html; charset=utf-8")


def test_explorer_check_requires_auth(client):
    r = client.post("/api/cinema/v1/explorer/check", json={"url": "https://example.com/a.mp4"})
    assert r.status_code == 401


def test_explorer_check_rejects_private_url_for_users(sc, user):
    r = sc.post("/api/cinema/v1/explorer/check", headers=_h(user),
                json={"url": "http://127.0.0.1:8096/video.mp4"})
    assert r.status_code == 403
    r = sc.post("/api/cinema/v1/explorer/send", headers=_h(user),
                json={"url": "http://169.254.169.254/latest/", "device_id": "dev-1234"})
    assert r.status_code in (403, 404)


# ---------------------------------------------------------------------------
# subtitles
# ---------------------------------------------------------------------------
def test_subtitle_search_reports_unconfigured_providers(sc, user, movie):
    r = sc.get(f"/api/cinema/v1/subtitles/search?media_id={movie['id']}",
               headers=_h(user))
    assert r.status_code == 200, r.text
    data = r.json()
    names = {p["name"]: p for p in data["providers"]}
    assert "opensubtitles" in names and "subdl" in names
    # Keys are not configured in tests: providers are reported, not faked.
    assert names["opensubtitles"]["configured"] is False
    assert data["results"] == []


def test_subtitle_delay_shift_and_external_serving(sc, user, movie):
    from app import config
    from app.cinema import subtitles
    from app.cinema.models import CinemaMediaSubtitle
    from app.db import SessionLocal

    srt = "1\n00:00:01,000 --> 00:00:02,500\nHello\n\n2\n00:01:00,000 --> 00:01:01,000\nBye\n"
    shifted = subtitles.shift_text(srt, 1500)
    assert "00:00:02,500 --> 00:00:04,000" in shifted
    assert "00:01:01,500 --> 00:01:02,500" in shifted
    clamped = subtitles.shift_text("1\n00:00:00,500 --> 00:00:01,000\nx\n", -5000)
    assert "00:00:00,000 --> 00:00:00,000" in clamped

    folder = config.CINEMA_SUBTITLE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    name = f"media_{movie['id']}_test_external.srt"
    (folder / name).write_text(srt, encoding="utf-8")
    with SessionLocal() as db:
        row = CinemaMediaSubtitle(media_id=movie["id"], provider="test",
                                  provider_id="t1", language="fa",
                                  label="Test subtitle", release="Test",
                                  file_name=name)
        db.add(row)
        db.commit()
        row_id = row.id

    detail = sc.get(f"/api/cinema/v1/media/{movie['id']}", headers=_h(user)).json()
    ext = [s for s in detail["subtitles"] if s.get("external")]
    assert ext and ext[0]["language"] == "fa"
    index = ext[0]["index"]
    r = sc.get(f"/api/cinema/v1/media/{movie['id']}/subtitles/{index}?delay_ms=1000",
               headers=_h(user))
    assert r.status_code == 200
    assert "00:00:02,000 --> 00:00:03,500" in r.text

    with SessionLocal() as db:
        db.delete(db.get(CinemaMediaSubtitle, row_id))
        db.commit()
    try:
        (folder / name).unlink()
    except OSError:
        pass
