from __future__ import annotations

import pytest


def _register(client, username="family", password="cinema-pass-123", kind="mobile"):
    r = client.post("/api/cinema/v1/auth/register", json={
        "username": username, "password": password,
        "display_name": "Family", "device_name": "Pixel",
        "device_kind": kind,
    })
    assert r.status_code == 200, r.text
    return r.json()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_health_is_public(client):
    r = client.get("/api/cinema/v1/health")
    assert r.status_code == 200
    assert r.json()["service"] == "nexus-cinema"


def test_register_login_and_me(client):
    data = _register(client, "alice", "password-123")
    assert data["access_token"] and data["refresh_token"]
    assert data["device"]["kind"] == "mobile"
    assert data["device"]["status"] == "approved"
    assert data["pairing"] is None

    r = client.get("/api/cinema/v1/auth/me", headers=_auth(data["access_token"]))
    assert r.status_code == 200
    assert r.json()["user"]["username"] == "alice"
    assert len(r.json()["devices"]) == 1


def test_login_rejects_bad_password(client):
    _register(client, "bob", "password-123")
    r = client.post("/api/cinema/v1/auth/login", json={
        "username": "bob", "password": "wrong-password"})
    assert r.status_code == 401


def test_login_rate_limit(client):
    # The limiter is per IP and the TestClient shares one IP across the suite,
    # so clear the cinema-specific window before exercising it.
    from app.cinema import security as csec
    csec._failures.clear()
    _register(client, "carol", "password-123")
    for i in range(5):
        r = client.post("/api/cinema/v1/auth/login", json={
            "username": "carol", "password": "wrong-password"})
        assert r.status_code == 401, (i, r.status_code)
    r = client.post("/api/cinema/v1/auth/login", json={
        "username": "carol", "password": "password-123"})
    assert r.status_code == 429
    assert "Retry-After" in r.headers
    csec._failures.clear()


def test_duplicate_username(client):
    _register(client, "dora", "password-123")
    r = client.post("/api/cinema/v1/auth/register", json={
        "username": "dora", "password": "password-123"})
    assert r.status_code == 409


def test_password_policy(client):
    r = client.post("/api/cinema/v1/auth/register", json={
        "username": "weak", "password": "short"})
    assert r.status_code in (400, 422)


def test_refresh_rotates_and_revokes_old(client):
    data = _register(client, "erin", "password-123")
    r = client.post("/api/cinema/v1/auth/refresh",
                    json={"refresh_token": data["refresh_token"]})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["access_token"] != data["access_token"]
    assert new["refresh_token"] != data["refresh_token"]
    # old refresh token is dead
    r2 = client.post("/api/cinema/v1/auth/refresh",
                     json={"refresh_token": data["refresh_token"]})
    assert r2.status_code == 401


def test_logout_revokes_access_token(client):
    data = _register(client, "frank", "password-123")
    headers = _auth(data["access_token"])
    r = client.post("/api/cinema/v1/auth/logout", headers=headers)
    assert r.status_code == 200
    r2 = client.get("/api/cinema/v1/auth/me", headers=headers)
    assert r2.status_code == 401


def test_logout_all(client):
    data = _register(client, "grace", "password-123")
    other = client.post("/api/cinema/v1/auth/login", json={
        "username": "grace", "password": "password-123"}).json()
    r = client.post("/api/cinema/v1/auth/logout-all",
                    headers=_auth(data["access_token"]))
    assert r.status_code == 200
    assert client.get("/api/cinema/v1/auth/me",
                      headers=_auth(other["access_token"])).status_code == 401


def test_cinema_token_cannot_call_admin(client):
    data = _register(client, "hank", "password-123")
    r = client.get("/api/cinema/v1/admin/stats",
                   headers=_auth(data["access_token"]))
    assert r.status_code == 401


def test_admin_cookie_cannot_call_client(client):
    # login as NEXUS admin
    r = client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"})
    assert r.status_code == 200, r.text
    r2 = client.get("/api/cinema/v1/media")
    assert r2.status_code == 401


def test_password_change_revokes_sessions(client):
    data = _register(client, "ivy", "password-123")
    headers = _auth(data["access_token"])
    r = client.post("/api/cinema/v1/auth/password", headers=headers, json={
        "current": "password-123", "new": "new-password-456"})
    assert r.status_code == 200
    assert client.get("/api/cinema/v1/auth/me", headers=headers).status_code == 401
    r2 = client.post("/api/cinema/v1/auth/login", json={
        "username": "ivy", "password": "new-password-456"})
    assert r2.status_code == 200


def test_registration_can_be_disabled(client, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "CINEMA_ALLOW_REGISTRATION", False)
    r = client.post("/api/cinema/v1/auth/register", json={
        "username": "zeta", "password": "password-123"})
    assert r.status_code == 403
