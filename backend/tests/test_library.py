from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="module")
def library(client, media_files):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    r = client.post("/api/cinema/v1/admin/scan", json={"force": True, "wait": 10})
    assert r.status_code == 200, r.text
    return client


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _user(client, name="libuser"):
    r = client.post("/api/cinema/v1/auth/register", json={
        "username": name, "password": "password-123",
        "device_name": "Pixel", "device_kind": "mobile"})
    assert r.status_code == 200, r.text
    return r.json()


def test_scan_creates_rows(library, media_files):
    r = library.get("/api/cinema/v1/admin/stats")
    stats = r.json()
    assert stats["library"]["total"] >= 3
    assert stats["library"]["movies"] >= 2
    assert stats["library"]["episodes"] >= 1
    assert stats["library"]["size"] > 0


def test_title_and_episode_parsing(library):
    r = library.get("/api/cinema/v1/admin/library?limit=100")
    items = {i["title"]: i for i in r.json()["items"]}
    inception = next(i for i in r.json()["items"] if "Inception" in i["title"])
    assert inception["year"] == 2010
    assert inception["kind"] == "movie"
    assert inception["container"] == "mkv"

    ep = next(i for i in r.json()["items"] if i["kind"] == "episode")
    assert ep["series_name"] == "Series Name"
    assert ep["season"] == 1
    assert ep["episode"] == 1
    assert ep["title"]


def test_sidecar_subtitle_discovered(library):
    items = library.get("/api/cinema/v1/admin/library?q=Inception").json()["items"]
    assert items
    subs = items[0]["subtitles"]
    sidecars = [s for s in subs if not s["embedded"]]
    assert sidecars, subs
    assert sidecars[0]["language"] == "fa"
    assert sidecars[0]["url"].endswith("/subtitles/0")


def test_search_and_filters(library):
    r = library.get("/api/cinema/v1/admin/library?q=inception")
    assert r.json()["total"] >= 1
    assert all("inception" in i["title"].lower() for i in r.json()["items"])

    r = library.get("/api/cinema/v1/admin/library?kind=episode")
    assert r.json()["total"] >= 1
    assert all(i["kind"] == "episode" for i in r.json()["items"])

    r = library.get("/api/cinema/v1/admin/library?year=2010")
    assert r.json()["total"] >= 1
    assert all(i["year"] == 2010 for i in r.json()["items"])


def test_sorting(library):
    r = library.get("/api/cinema/v1/admin/library?sort=year&order=asc")
    years = [i["year"] for i in r.json()["items"] if i["year"]]
    assert years == sorted(years)

    r = library.get("/api/cinema/v1/admin/library?sort=title&order=desc")
    titles = [i["sort_title"] for i in r.json()["items"]]
    assert titles == sorted(titles, reverse=True)


def test_pagination(library):
    r1 = library.get("/api/cinema/v1/admin/library?limit=2&offset=0")
    r2 = library.get("/api/cinema/v1/admin/library?limit=2&offset=2")
    assert len(r1.json()["items"]) == 2
    assert r1.json()["items"][0]["id"] != r2.json()["items"][0]["id"]


def test_hidden_media_not_visible_to_clients(library):
    items = library.get("/api/cinema/v1/admin/library?limit=100").json()["items"]
    target = items[0]
    r = library.post(f"/api/cinema/v1/admin/media/{target['id']}/hidden",
                     json={"hidden": True})
    assert r.status_code == 200
    user = _user(library, "hideuser")
    r = library.get(f"/api/cinema/v1/media/{target['id']}",
                    headers=_h(user["access_token"]))
    assert r.status_code == 404
    # unhide for later tests
    library.post(f"/api/cinema/v1/admin/media/{target['id']}/hidden",
                 json={"hidden": False})


def test_scan_is_single_flight(library):
    r = library.post("/api/cinema/v1/admin/scan", json={"force": False})
    assert r.status_code == 200
    # A second immediate scan is either throttled or already running; both are
    # valid ways to avoid repeated directory walks.
    assert r.json().get("started") is False or r.json().get("running") is True


def test_cleanup_missing_is_safe(library, media_files):
    # Remove one file from disk, rescan, then clean the orphan row.
    victim = media_files["movie2"]
    victim.unlink()
    r = library.post("/api/cinema/v1/admin/scan", json={"force": True, "wait": 10})
    assert r.status_code == 200
    # wait for the background scan to finish marking the orphan
    import time
    for _ in range(50):
        stats = library.get("/api/cinema/v1/admin/stats").json()
        if stats["library"]["missing"] >= 1 and not stats["scan"]["running"]:
            break
        time.sleep(0.1)
    stats = library.get("/api/cinema/v1/admin/stats").json()
    assert stats["library"]["missing"] >= 1
    r = library.post("/api/cinema/v1/admin/library/cleanup-missing")
    assert r.status_code == 200
    assert r.json()["removed"] >= 1
    stats = library.get("/api/cinema/v1/admin/stats").json()
    assert stats["library"]["missing"] == 0


def test_forget_does_not_delete_file(library, media_files):
    items = library.get("/api/cinema/v1/admin/library?q=Inception").json()["items"]
    assert items
    mid = items[0]["id"]
    path = items[0]["file"]["path"]
    assert os.path.exists(path)
    r = library.delete(f"/api/cinema/v1/admin/media/{mid}")
    assert r.status_code == 200
    assert os.path.exists(path)
    assert library.get(f"/api/cinema/v1/admin/media/{mid}").status_code == 404
    # rescan so later tests still have a library
    library.post("/api/cinema/v1/admin/scan", json={"force": True, "wait": 10})


def test_collections(library):
    r = library.post("/api/cinema/v1/admin/collections", json={
        "name": "Weekend", "description": "test", "media_ids": []})
    assert r.status_code == 200
    slug = r.json()["slug"]
    r = library.get("/api/cinema/v1/admin/collections")
    cols = r.json()["collections"]
    assert any(c["slug"] == slug for c in cols)
    cid = next(c["id"] for c in cols if c["slug"] == slug)
    r = library.delete(f"/api/cinema/v1/admin/collections/{cid}")
    assert r.status_code == 200


def test_client_library_and_detail(library):
    user = _user(library, "clientlib")
    r = library.get("/api/cinema/v1/media", headers=_h(user["access_token"]))
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    item = r.json()["items"][0]
    assert item["stream_url"].startswith("/api/cinema/v1/media/")
    assert item["poster_url"].startswith("/api/cinema/v1/media/")
    assert "path" not in item["file"]

    r = library.get(f"/api/cinema/v1/media/{item['id']}",
                    headers=_h(user["access_token"]))
    assert r.status_code == 200
    assert r.json()["resume_position_s"] == 0


def test_client_library_empty_state(library):
    # Forget every row, confirm the clean empty payload, then rescan.
    items = library.get("/api/cinema/v1/admin/library?limit=500").json()["items"]
    for item in items:
        assert library.delete(f"/api/cinema/v1/admin/media/{item['id']}").status_code == 200
    user = _user(library, "emptylib")
    r = library.get("/api/cinema/v1/media", headers=_h(user["access_token"]))
    assert r.status_code == 200
    assert r.json()["total"] == 0
    assert r.json()["items"] == []
    assert library.post("/api/cinema/v1/admin/scan",
                        json={"force": True, "wait": 10}).status_code == 200
