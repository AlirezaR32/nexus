from __future__ import annotations

import pytest


@pytest.fixture(scope="module")
def stream_client(client, media_files):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    r = client.post("/api/cinema/v1/admin/scan", json={"force": True, "wait": 10})
    assert r.status_code == 200
    return client


@pytest.fixture(scope="module")
def media_id(stream_client):
    items = stream_client.get("/api/cinema/v1/admin/library?q=Inception").json()["items"]
    assert items
    return items[0]["id"]


@pytest.fixture(scope="module")
def token(stream_client):
    r = stream_client.post("/api/cinema/v1/auth/register", json={
        "username": "streamer", "password": "password-123",
        "device_name": "Pixel", "device_kind": "mobile"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_full_get(stream_client, media_id, token):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream",
                          headers=_h(token))
    assert r.status_code == 200
    assert r.headers["accept-ranges"] == "bytes"
    assert int(r.headers["content-length"]) > 0
    assert r.headers["content-type"].startswith("video/")
    assert len(r.content) == int(r.headers["content-length"])


def test_range_from_start(stream_client, media_id, token):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream",
                          headers={**_h(token), "Range": "bytes=0-99"})
    assert r.status_code == 206
    assert len(r.content) == 100
    assert r.headers["content-range"].startswith("bytes 0-99/")
    assert int(r.headers["content-length"]) == 100


def test_range_middle(stream_client, media_id, token):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream",
                          headers={**_h(token), "Range": "bytes=100-199"})
    assert r.status_code == 206
    assert len(r.content) == 100
    assert r.headers["content-range"].startswith("bytes 100-199/")


def test_range_open_ended(stream_client, media_id, token):
    size = int(stream_client.get(
        f"/api/cinema/v1/media/{media_id}/stream",
        headers=_h(token)).headers["content-length"])
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream",
                          headers={**_h(token), "Range": f"bytes={size - 50}-"})
    assert r.status_code == 206
    assert len(r.content) == 50


def test_range_suffix(stream_client, media_id, token):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream",
                          headers={**_h(token), "Range": "bytes=-64"})
    assert r.status_code == 206
    assert len(r.content) == 64


def test_range_unsatisfiable(stream_client, media_id, token):
    size = int(stream_client.get(
        f"/api/cinema/v1/media/{media_id}/stream",
        headers=_h(token)).headers["content-length"])
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream",
                          headers={**_h(token),
                                   "Range": f"bytes={size + 10}-"})
    assert r.status_code == 416
    assert r.headers["content-range"] == f"bytes */{size}"


def test_head(stream_client, media_id, token):
    r = stream_client.head(f"/api/cinema/v1/media/{media_id}/stream",
                           headers=_h(token))
    assert r.status_code == 200
    assert int(r.headers["content-length"]) > 0
    assert r.content in (b"", None)


def test_stream_requires_token(stream_client, media_id):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream")
    assert r.status_code == 401


def test_stream_requires_approved_device(stream_client, media_id):
    tv = stream_client.post("/api/cinema/v1/auth/register", json={
        "username": "tvstream2", "password": "password-123",
        "device_name": "TV", "device_kind": "tv"}).json()
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/stream",
                          headers=_h(tv["access_token"]))
    assert r.status_code == 403


def test_unknown_media_404(stream_client, token):
    r = stream_client.get("/api/cinema/v1/media/999999/stream",
                          headers=_h(token))
    assert r.status_code == 404


def test_subtitle_sidecar_served(stream_client, media_id, token):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}",
                          headers=_h(token))
    sidecars = [s for s in r.json()["subtitles"] if not s["embedded"]]
    assert sidecars
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/subtitles/0",
                          headers=_h(token))
    assert r.status_code == 200
    assert "سلام" in r.text


def test_subtitle_out_of_range(stream_client, media_id, token):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/subtitles/99",
                          headers=_h(token))
    assert r.status_code == 404


def test_poster_missing_is_placeholder(stream_client, media_id, token):
    r = stream_client.get(f"/api/cinema/v1/media/{media_id}/poster",
                          headers=_h(token))
    # Titles without artwork get a generated SVG placeholder, never a broken
    # image or a raw 404.
    assert r.status_code == 200
    assert "image/svg" in r.headers.get("content-type", "")
    assert b"<svg" in r.content


def test_path_is_never_taken_from_the_client(stream_client, token, media_files):
    # There is no endpoint that accepts a path; a media id must resolve.
    r = stream_client.get("/api/cinema/v1/media/1/stream?path=/etc/passwd",
                          headers=_h(token))
    assert r.status_code in (200, 403, 404, 410)
    assert b"root:" not in r.content


def test_missing_file_returns_410(stream_client, token, media_files):
    items = stream_client.get("/api/cinema/v1/admin/library?q=Dark Knight").json()["items"]
    if not items:
        pytest.skip("fixture file already consumed by another test")
    mid = items[0]["id"]
    media_files["movie2"].unlink(missing_ok=True)
    stream_client.post("/api/cinema/v1/admin/scan", json={"force": True, "wait": 10})
    r = stream_client.get(f"/api/cinema/v1/media/{mid}/stream", headers=_h(token))
    assert r.status_code == 410
