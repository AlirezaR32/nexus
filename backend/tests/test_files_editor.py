"""Files 2.0 web text editor: /api/files/write roundtrip and guards."""
from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="module")
def sc(client):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    return client


def _media() -> str:
    return os.environ["NEXUS_FILE_ROOTS"]


def test_write_then_preview_roundtrip(sc):
    path = f"{_media()}/editor-roundtrip.txt"
    r = sc.post("/api/files/write", json={"path": path,
                                          "content": "line one\nline two\n"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True and body["size"] > 0

    prev = sc.get("/api/files/preview", params={"path": path}).json()
    assert prev["content"] == "line one\nline two\n"
    assert prev["truncated"] is False

    # saving an edit replaces the content atomically
    r = sc.post("/api/files/write", json={"path": path, "content": "edited"})
    assert r.status_code == 200
    prev = sc.get("/api/files/preview", params={"path": path}).json()
    assert prev["content"] == "edited"
    assert os.path.getsize(path) == len("edited".encode())


def test_write_refuses_secret_files(sc):
    for name in (".env", "id_rsa", "server.key"):
        r = sc.post("/api/files/write",
                    json={"path": f"{_media()}/{name}", "content": "x"})
        assert r.status_code in (400, 403), f"{name} must be refused"


def test_write_refuses_paths_outside_roots(sc):
    r = sc.post("/api/files/write",
                json={"path": "/etc/nexus-should-not-exist.txt", "content": "x"})
    assert r.status_code in (400, 403)


def test_write_size_cap(sc):
    big = "a" * (8 * 1024 * 1024 + 1)
    r = sc.post("/api/files/write",
                json={"path": f"{_media()}/too-big.txt", "content": big})
    assert r.status_code == 413


def test_write_unicode_survives(sc):
    path = f"{_media()}/unicode.txt"
    text = "سلام دنیا\n中文测试\nemoji-free utf-8 ✓\n"
    assert sc.post("/api/files/write",
                   json={"path": path, "content": text}).status_code == 200
    prev = sc.get("/api/files/preview", params={"path": path}).json()
    assert prev["content"] == text
