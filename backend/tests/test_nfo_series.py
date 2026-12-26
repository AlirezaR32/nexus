"""Jellyfin `.nfo` sidecars, series grouping and subtitle upload."""
from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="module")
def nfo_client(client, media_files):
    """Create dedicated media with Jellyfin-style `.nfo` sidecars, then scan.

    New files are used instead of the shared fixtures so later test modules
    that rely on the untouched `Inception` row keep passing.
    """
    from tests.conftest import make_video
    media = media_files["root"]
    make_video(media / "Nfo Movies" / "Nfo.Demo.2019.1080p.mkv")
    make_video(media / "Nfo Series" / "Season 1" / "Nfo.Show.S01E01.720p.mkv")
    # Movie sidecar with a LOCAL poster + Persian title + metadata.
    (media / "Nfo Movies" / "nfodemo-poster.jpg").write_bytes(b"\x89PNG-fake-poster")
    (media / "Nfo Movies" / "Nfo.Demo.2019.1080p.nfo").write_text(
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        "<movie><title>تلقین</title><originaltitle>Nfo Demo</originaltitle>"
        "<year>2019</year><plot>A demo movie described by an nfo sidecar.</plot>"
        "<genre>Sci-Fi</genre><genre>Thriller</genre>"
        "<country>United States</country><director>Christopher Nolan</director>"
        "<actor><name>Leonardo DiCaprio</name><role>Cobb</role></actor>"
        "<rating>8.8</rating><id>tt1375666</id>"
        '<uniqueid type="tmdb">27205</uniqueid>'
        '<thumb aspect="poster">nfodemo-poster.jpg</thumb>'
        "</movie>", encoding="utf-8")
    # Series root with tvshow.nfo (series poster) and an episode sidecar.
    (media / "Nfo Series" / "tvshow.nfo").write_text(
        "<tvshow><title>Game of Thrones</title><year>2011</year>"
        '<thumb aspect="poster">series-poster.jpg</thumb></tvshow>',
        encoding="utf-8")
    (media / "Nfo Series" / "series-poster.jpg").write_bytes(b"\x89PNG-fake-series")
    (media / "Nfo Series" / "Season 1" / "Nfo.Show.S01E01.720p.nfo").write_text(
        "<episodedetails><title>Winter Is Coming</title>"
        "<showtitle>Game of Thrones</showtitle><season>1</season><episode>1</episode>"
        "<aired>2011-04-17</aired><plot>Episode plot here.</plot>"
        '<thumb aspect="poster">series-poster.jpg</thumb></episodedetails>',
        encoding="utf-8")
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    r = client.post("/api/cinema/v1/admin/scan", json={"force": True, "wait": 10})
    assert r.status_code == 200, r.text
    return client


@pytest.fixture(scope="module")
def user(nfo_client):
    r = nfo_client.post("/api/cinema/v1/auth/register", json={
        "username": "nfoer", "password": "password-123",
        "device_name": "Pixel", "device_kind": "mobile"})
    assert r.status_code == 200, r.text
    return r.json()


def _h(user):
    return {"Authorization": f"Bearer {user['access_token']}"}


def test_nfo_movie_metadata_applied(nfo_client, user):
    items = nfo_client.get("/api/cinema/v1/admin/library?q=demo").json()["items"]
    assert items, "movie row vanished"
    row = items[0]
    assert row["title"] == "تلقین"
    assert row["year"] == 2019
    assert row["overview"].startswith("A demo movie described")
    assert "sci-fi" in row["genres"]
    assert row["rating"] == 8.8
    assert row["imdb_id"] == "tt1375666"
    assert row["tmdb_id"] == 27205
    assert row["director"] == "Christopher Nolan"
    assert any(c["name"] == "Leonardo DiCaprio" for c in row["cast"])
    assert row["has_nfo"] is True
    # Local `<thumb>` (relative path next to the .nfo) became the poster.
    assert row["poster_url"]
    # The poster endpoint must answer with the local file bytes.
    r = nfo_client.get(f"/api/cinema/v1/media/{row['id']}/poster", headers=_h(user))
    assert r.status_code == 200
    assert b"PNG-fake-poster" in r.content


def test_nfo_episode_and_series_art(nfo_client, user):
    items = nfo_client.get("/api/cinema/v1/admin/library?q=Winter").json()["items"]
    assert items
    ep = items[0]
    assert ep["title"] == "Winter Is Coming"
    assert ep["series_name"] == "Game of Thrones"
    assert ep["season"] == 1 and ep["episode"] == 1
    r = nfo_client.get(f"/api/cinema/v1/media/{ep['id']}/poster", headers=_h(user))
    assert r.status_code == 200
    assert b"PNG-fake-series" in r.content


def test_series_endpoint_groups_episodes(nfo_client, user):
    r = nfo_client.get("/api/cinema/v1/series", headers=_h(user))
    assert r.status_code == 200, r.text
    cards = r.json()["items"]
    assert cards, "series cards missing"
    names = {c["series_name"].lower() for c in cards}
    assert "game of thrones" in names
    card = next(c for c in cards if c["series_name"] == "Game of Thrones")
    assert card["kind"] == "series"
    assert card["episode_count"] >= 1
    assert card["season_count"] >= 1
    assert card["poster_url"]
    # The card id opens a real media detail (seasons included).
    detail = nfo_client.get(f"/api/cinema/v1/media/{card['id']}", headers=_h(user))
    assert detail.status_code == 200
    assert detail.json()["seasons"]


def test_home_feed_has_no_loose_episodes(nfo_client, user):
    r = nfo_client.get("/api/cinema/v1/home", headers=_h(user))
    assert r.status_code == 200, r.text
    sections = {s["id"]: s for s in r.json()["sections"]}
    assert sections, "home feed empty"
    for sid in ("recently_added", "trending", "recommended", "movies", "tv_shows"):
        if sid in sections:
            kinds = {i["kind"] for i in sections[sid]["items"]}
            assert "episode" not in kinds, f"{sid} leaked raw episodes: {kinds}"
    if "tv_shows" in sections:
        shows = sections["tv_shows"]["items"]
        assert shows and all(i["kind"] == "series" for i in shows)


def test_subtitle_upload_becomes_selectable(nfo_client, user):
    items = nfo_client.get("/api/cinema/v1/admin/library?q=demo").json()["items"]
    media_id = items[0]["id"]
    srt = ("1\n00:00:01,000 --> 00:00:02,000\nسلام دنیا\n")
    r = nfo_client.post(
        f"/api/cinema/v1/media/{media_id}/subtitles/upload"
        f"?filename=my-sub.fa.srt&language=fa",
        headers={**_h(user), "Content-Type": "text/plain"},
        content=srt.encode("utf-8"))
    assert r.status_code == 200, r.text
    item = r.json()
    external = [s for s in item["subtitles"] if s.get("external")]
    assert external, item["subtitles"]
    track = external[-1]
    idx = track["index"]
    content = nfo_client.get(
        f"/api/cinema/v1/media/{media_id}/subtitles/{idx}", headers=_h(user))
    assert content.status_code == 200
    assert "سلام دنیا" in content.text


def test_subtitle_upload_rejects_bad_type(nfo_client, user):
    items = nfo_client.get("/api/cinema/v1/admin/library?q=demo").json()["items"]
    media_id = items[0]["id"]
    r = nfo_client.post(
        f"/api/cinema/v1/media/{media_id}/subtitles/upload?filename=virus.exe",
        headers={**_h(user), "Content-Type": "application/octet-stream"},
        content=b"MZfake")
    assert r.status_code == 422, r.text
