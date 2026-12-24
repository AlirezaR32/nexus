from __future__ import annotations


def _register_tv(client, username="tvuser"):
    r = client.post("/api/cinema/v1/auth/register", json={
        "username": username, "password": "password-123",
        "device_name": "Living Room", "device_kind": "tv"})
    assert r.status_code == 200, r.text
    return r.json()


def _register_mobile(client, username="phoneuser"):
    r = client.post("/api/cinema/v1/auth/register", json={
        "username": username, "password": "password-123",
        "device_name": "Pixel", "device_kind": "mobile"})
    assert r.status_code == 200, r.text
    return r.json()


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_tv_starts_pending_with_pairing_code(client):
    data = _register_tv(client, "tvpending")
    assert data["device"]["status"] == "pending"
    assert data["pairing"]["code"].isdigit()
    assert len(data["pairing"]["code"]) == 6


def test_pending_tv_cannot_stream(client, media_files, client_factory=None):
    data = _register_tv(client, "tvstream")
    # create a library row by scanning through the admin API
    admin = client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"})
    assert admin.status_code == 200
    r = client.post("/api/cinema/v1/admin/scan", json={"force": True, "wait": 10})
    assert r.status_code == 200, r.text
    libs = client.get("/api/cinema/v1/admin/library").json()
    assert libs["total"] >= 3
    mid = libs["items"][0]["id"]
    r = client.get(f"/api/cinema/v1/media/{mid}/stream", headers=_h(data["access_token"]))
    assert r.status_code == 403
    assert r.headers.get("x-nexus-device-status") == "pending"


def test_pairing_flow_approves_tv(client):
    tv = _register_tv(client, "pairtv")
    code = tv["pairing"]["code"]

    # A second account must not be able to approve the code.
    other = _register_mobile(client, "otheruser")
    r = client.post("/api/cinema/v1/devices/pair", headers=_h(other["access_token"]),
                    json={"code": code})
    assert r.status_code == 403

    # A phone on the same account approves it.
    r = client.post("/api/cinema/v1/auth/login", json={
        "username": "pairtv", "password": "password-123",
        "device_name": "Pixel", "device_kind": "mobile"})
    phone = r.json()
    assert phone["device"]["status"] == "approved"
    r = client.post("/api/cinema/v1/devices/pair", headers=_h(phone["access_token"]),
                    json={"code": code})
    assert r.status_code == 200, r.text
    assert r.json()["device"]["status"] == "approved"

    # The TV sees the new status on its own poll.
    r = client.get(f"/api/cinema/v1/devices/{tv['device']['id']}",
                   headers=_h(tv["access_token"]))
    assert r.status_code == 200
    assert r.json()["device"]["status"] == "approved"

    # The code cannot be reused.
    r = client.post("/api/cinema/v1/devices/pair", headers=_h(phone["access_token"]),
                    json={"code": code})
    assert r.status_code == 400


def test_device_list_and_removal(client):
    data = _register_mobile(client, "listuser")
    r = client.get("/api/cinema/v1/devices", headers=_h(data["access_token"]))
    assert r.status_code == 200
    assert len(r.json()["devices"]) == 1

    # Add a second TV.
    r = client.post("/api/cinema/v1/devices", headers=_h(data["access_token"]),
                    json={"name": "Bedroom", "kind": "tv"})
    assert r.status_code == 200
    tv = r.json()["device"]
    assert tv["status"] == "pending"

    r = client.delete(f"/api/cinema/v1/devices/{tv['id']}",
                      headers=_h(data["access_token"]))
    assert r.status_code == 200
    r = client.get("/api/cinema/v1/devices", headers=_h(data["access_token"]))
    assert all(d["status"] != "pending" for d in r.json()["devices"])


def test_cannot_remove_current_device(client):
    data = _register_mobile(client, "removecurrent")
    r = client.delete(f"/api/cinema/v1/devices/{data['device']['id']}",
                      headers=_h(data["access_token"]))
    assert r.status_code == 400


def test_admin_can_approve_device(client):
    data = _register_tv(client, "adminapprove")
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    r = client.post(
        f"/api/cinema/v1/admin/devices/{data['device']['id']}/approve")
    assert r.status_code == 200
    r = client.get(f"/api/cinema/v1/devices/{data['device']['id']}",
                   headers=_h(data["access_token"]))
    assert r.json()["device"]["status"] == "approved"


def test_admin_can_revoke_device(client):
    data = _register_mobile(client, "revokeuser")
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    r = client.post(
        f"/api/cinema/v1/admin/devices/{data['device']['id']}/revoke")
    assert r.status_code == 200
    r = client.get("/api/cinema/v1/auth/me", headers=_h(data["access_token"]))
    assert r.status_code == 401


def test_device_heartbeat(client):
    data = _register_mobile(client, "heartbeat")
    r = client.post(f"/api/cinema/v1/devices/{data['device']['id']}/heartbeat",
                    headers=_h(data["access_token"]))
    assert r.status_code == 200
    assert r.json()["device"]["last_seen_at"]
