from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

class FakeSite(BaseHTTPRequestHandler):
    html = """
    <html><head>
      <meta property="og:title" content="دانلود فیلم Johnny English Strikes Again 2018">
      <meta property="og:image" content="/wp-content/uploads/poster.jpg">
    </head><body>
      <h3>دوبله فارسی بدون حذفیات</h3>
      <p>کیفیت :BluRay 1080p انکودر : YIFY
         <a href="https://cdn.example.com/movie.1080p.mkv">دانلود مستقیم</a></p>
      <p>کیفیت :BluRay 720p انکودر : Pahe
         <a href="https://cdn.example.com/movie.720p.mkv">دانلود مستقیم</a></p>
      <h3>زیرنویس فارسی چسبیده</h3>
      <p>کیفیت :BluRay 1080p انکودر : PSA
         <a href="https://cdn.example.com/movie.sub.1080p.mkv">دانلود مستقیم</a></p>
      <p><a href="/438/whatever/#downloads">دانلود باکس</a></p>
      <p><a href="https://cdn.example.com/subtitle.zip">دانلود زیرنویس</a></p>
    </body></html>
    """

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/quick-search"):
            payload = [{
                "post_id": 438, "type": "post", "title": "Johnny English Strikes Again",
                "title_fa": "جانی اینگلیش", "year": "2018", "rating": "6",
                "image": "/wp-content/uploads/poster.jpg",
                "url": "/438/johnny-english-strikes-again-2018/",
                "imdb_id": "tt6921996", "is_dubbled": 1, "is_hardsub": 1,
                "is_members_only": 0, "votes": "85419",
            }]
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = self.html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def fake_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeSite)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_search_normalizes(fake_server, monkeypatch):
    from app.cinema import online
    from app import config
    monkeypatch.setattr(config, "FILM2MEDIA_BASE", fake_server)
    monkeypatch.setattr(config, "FILM2MEDIA_MIRRORS", [])
    data = online.search("johnny", limit=5)
    assert data["items"]
    item = data["items"][0]
    assert item["title"] == "Johnny English Strikes Again"
    assert item["year"] == 2018
    assert item["image"].startswith(fake_server)
    assert item["url"].startswith(fake_server)
    assert item["dubbed"] is True


def test_post_parser_groups_links(fake_server, monkeypatch):
    from app.cinema import online
    from app import config
    monkeypatch.setattr(config, "FILM2MEDIA_BASE", fake_server)
    monkeypatch.setattr(config, "FILM2MEDIA_MIRRORS", [])
    data = online.post(fake_server + "/438/johnny-english-strikes-again-2018/")
    assert data["title"]
    sections = {s["key"]: s for s in data["sections"]}
    assert "dubbed" in sections and "hardsub" in sections
    assert len(sections["dubbed"]["links"]) == 2
    assert len(sections["hardsub"]["links"]) == 1
    first = sections["dubbed"]["links"][0]
    assert first["quality"] == "BluRay 1080p"
    assert first["encoder"] == "YIFY"
    assert first["url"] == "https://cdn.example.com/movie.1080p.mkv"


def test_parser_ignores_subtitle_and_box_links(fake_server, monkeypatch):
    from app.cinema import online
    from app import config
    monkeypatch.setattr(config, "FILM2MEDIA_BASE", fake_server)
    monkeypatch.setattr(config, "FILM2MEDIA_MIRRORS", [])
    data = online.post(fake_server + "/438/johnny-english-strikes-again-2018/")
    urls = [link["url"] for s in data["sections"] for link in s["links"]]
    assert all("subtitle.zip" not in u for u in urls)
    assert all("#downloads" not in u for u in urls)


def test_post_url_host_is_validated(fake_server, monkeypatch):
    from app.cinema import online
    from app import config
    monkeypatch.setattr(config, "FILM2MEDIA_BASE", fake_server)
    monkeypatch.setattr(config, "FILM2MEDIA_MIRRORS", [])
    with pytest.raises(Exception):
        online.validate_post_url("https://evil.example.com/post/1/")
    with pytest.raises(Exception):
        online.validate_post_url("file:///etc/passwd")
    assert online.validate_post_url(fake_server + "/post/") is not None


def test_search_query_validation(fake_server, monkeypatch):
    from app.cinema import online
    from app import config
    monkeypatch.setattr(config, "FILM2MEDIA_BASE", fake_server)
    monkeypatch.setattr(config, "FILM2MEDIA_MIRRORS", [])
    with pytest.raises(Exception):
        online.search("a")


def test_admin_online_endpoints(client, fake_server, monkeypatch):
    from app.cinema import online
    from app import config
    monkeypatch.setattr(config, "FILM2MEDIA_BASE", fake_server)
    monkeypatch.setattr(config, "FILM2MEDIA_MIRRORS", [])
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    r = client.get("/api/cinema/v1/admin/online/search?q=johnny")
    assert r.status_code == 200, r.text
    assert r.json()["items"]
    url = r.json()["items"][0]["url"]
    r = client.get("/api/cinema/v1/admin/online/post",
                   params={"url": url})
    assert r.status_code == 200, r.text
    assert r.json()["sections"]


def test_admin_download_rejects_non_http(client):
    from app.cinema import online
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    r = client.post("/api/cinema/v1/admin/online/download",
                    json={"urls": ["ftp://example.com/file.mkv"]})
    assert r.status_code == 400


def test_admin_download_vpn_choice_is_per_request(client, monkeypatch):
    from app import config
    from app.routers import downloads as dl
    calls = []

    def fake_rpc(method, params=None, timeout=12):
        calls.append((method, params))
        return "gid-test"

    monkeypatch.setattr(dl, "_rpc", fake_rpc)
    monkeypatch.setattr(dl, "_safe_dir", lambda p: p)
    monkeypatch.setattr(config, "DOWNLOAD_PROXY_URL", "http://127.0.0.1:10809")
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200

    r = client.post("/api/cinema/v1/admin/online/download",
                    json={"urls": ["https://cdn.example.com/a.mkv"],
                          "via_vpn": True})
    assert r.status_code == 200, r.text
    assert calls[-1][1][1]["all-proxy"] == "http://127.0.0.1:10809"

    r = client.post("/api/cinema/v1/admin/online/download",
                    json={"urls": ["https://cdn.example.com/b.mkv"],
                          "via_vpn": False})
    assert r.status_code == 200, r.text
    assert "all-proxy" not in calls[-1][1][1]
