from __future__ import annotations

import json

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
        "username": "player", "password": "password-123",
        "device_name": "Pixel", "device_kind": "mobile"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def media_id(sc):
    items = sc.get("/api/cinema/v1/admin/library?q=Inception").json()["items"]
    assert items
    return items[0]["id"]


def _h(user):
    return {"Authorization": f"Bearer {user['access_token']}"}


def test_create_session(sc, user, media_id):
    r = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id, "position_s": 0})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "playing"
    assert data["media"]["id"] == media_id
    assert data["revision"] == 1
    assert data["device_id"] == user["device"]["id"]


def test_session_commands(sc, user, media_id):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id}).json()
    sid = s["id"]

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "PAUSE", "position_s": 1})
    assert r.status_code == 200
    assert r.json()["status"] == "paused"
    assert r.json()["position_s"] == 1
    assert r.json()["revision"] > 1

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "RESUME"})
    assert r.status_code == 200
    assert r.json()["status"] == "playing"

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SEEK", "position_s": 1.5})
    assert r.status_code == 200
    assert r.json()["position_s"] == 1.5

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_VOLUME", "volume": 55, "muted": True})
    assert r.status_code == 200
    assert r.json()["volume"] == 55
    assert r.json()["muted"] is True

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_SUBTITLE", "subtitle_index": -1})
    assert r.status_code == 200
    assert r.json()["subtitle_index"] == -1

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_AUDIO_TRACK", "audio_index": 0})
    assert r.status_code == 200

    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "STOP", "position_s": 60})
    assert r.status_code == 200
    assert r.json()["status"] == "stopped"


def test_command_validation(sc, user, media_id):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id}).json()
    sid = s["id"]
    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "EXPLODE"})
    assert r.status_code == 400
    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SEEK"})
    assert r.status_code == 400
    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "SET_VOLUME", "volume": 200})
    assert r.status_code in (400, 422)
    sc.post(f"/api/cinema/v1/sessions/{sid}/stop", headers=_h(user))


def test_session_ownership(sc, user, media_id):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id}).json()
    other = sc.post("/api/cinema/v1/auth/register", json={
        "username": "intruder", "password": "password-123",
        "device_name": "Other", "device_kind": "mobile"}).json()
    r = sc.get(f"/api/cinema/v1/sessions/{s['id']}",
               headers=_h(other))
    assert r.status_code == 404
    r = sc.post(f"/api/cinema/v1/sessions/{s['id']}/command",
                headers=_h(other), json={"command": "STOP"})
    assert r.status_code == 404


def test_resume_same_media_reuses_session(sc, user, media_id):
    a = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id}).json()
    b = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id, "position_s": 5}).json()
    assert b["id"] == a["id"]
    assert b["resumed"] is True
    sc.post(f"/api/cinema/v1/sessions/{a['id']}/stop", headers=_h(user))


def test_new_media_stops_previous_on_same_device(sc, user, media_id):
    a = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id}).json()
    items = sc.get("/api/cinema/v1/admin/library?kind=episode").json()["items"]
    assert items
    b = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": items[0]["id"]}).json()
    assert b["id"] != a["id"]
    r = sc.get(f"/api/cinema/v1/sessions/{a['id']}", headers=_h(user))
    assert r.json()["status"] == "stopped"
    sc.post(f"/api/cinema/v1/sessions/{b['id']}/stop", headers=_h(user))


def test_history_and_continue_watching(sc, user, media_id):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id, "position_s": 1}).json()
    sc.post(f"/api/cinema/v1/sessions/{s['id']}/command", headers=_h(user),
            json={"command": "PAUSE", "position_s": 1})
    r = sc.get("/api/cinema/v1/history", headers=_h(user))
    assert r.status_code == 200
    cw = r.json()["continue_watching"]
    assert any(i["id"] == media_id for i in cw)
    assert any(i["resume_position_s"] == 1 for i in cw)
    sc.post(f"/api/cinema/v1/sessions/{s['id']}/stop", headers=_h(user))


def test_clear_history(sc, user, media_id):
    r = sc.delete("/api/cinema/v1/history", headers=_h(user))
    assert r.status_code == 200
    r = sc.get("/api/cinema/v1/history", headers=_h(user))
    assert r.json()["continue_watching"] == []
    assert r.json()["history"] == []


def test_concurrency_limit(sc, media_id):
    u = sc.post("/api/cinema/v1/auth/register", json={
        "username": "many", "password": "password-123",
        "device_name": "Pixel", "device_kind": "mobile"}).json()
    headers = _h(u)
    devs = []
    for i in range(5):
        d = sc.post("/api/cinema/v1/devices", headers=headers,
                    json={"name": f"D{i}", "kind": "mobile"}).json()["device"]
        devs.append(d["id"])
    created = 0
    saw_429 = False
    for dev in devs:
        r = sc.post("/api/cinema/v1/sessions", headers=headers,
                    json={"media_id": media_id, "device_id": dev})
        if r.status_code == 200:
            created += 1
        elif r.status_code == 429:
            saw_429 = True
            break
    assert created == 4
    assert saw_429


def _recv_until(ws, kind: str, limit: int = 10):
    for _ in range(limit):
        msg = ws.receive_json()
        if msg.get("type") == kind:
            return msg
    raise AssertionError(f"no {kind} frame")


def test_websocket_roundtrip(sc, user, media_id):
    with TestClient(sc.app) as ws_client:
        with ws_client.websocket_connect(
                "/api/cinema/v1/ws",
                headers={"Authorization": f"Bearer {user['access_token']}"}) as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"
            assert hello["device"]["id"] == user["device"]["id"]
            resume = ws.receive_json()
            assert resume["type"] == "resume"
            assert isinstance(resume["sessions"], list)

            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"

            s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                        json={"media_id": media_id}).json()
            _recv_until(ws, "playback_state")  # start broadcast

            ws.send_json({"type": "command", "session_id": s["id"],
                          "command": "PAUSE", "position_s": 1,
                          "request_id": "r1"})
            ack = _recv_until(ws, "ack")
            assert ack["session"]["status"] == "paused"
            state = _recv_until(ws, "playback_state")
            assert state["session"]["position_s"] == 1
            assert state["origin_device_id"] == user["device"]["id"]

            ws.send_json({"type": "command", "session_id": "nope",
                          "command": "PAUSE"})
            err = _recv_until(ws, "error")
            assert err["code"] == "command_failed"
            sc.post(f"/api/cinema/v1/sessions/{s['id']}/stop", headers=_h(user))


def test_websocket_rejects_bad_token(sc):
    with TestClient(sc.app) as ws_client:
        try:
            with ws_client.websocket_connect(
                    "/api/cinema/v1/ws",
                    headers={"Authorization": "Bearer not-a-token"}) as ws:
                ws.receive_json()
            assert False, "connection should have been rejected"
        except Exception:
            pass


def test_websocket_subprotocol_auth(sc, user):
    with TestClient(sc.app) as ws_client:
        with ws_client.websocket_connect(
                "/api/cinema/v1/ws",
                headers={"Sec-WebSocket-Protocol":
                         f"nexus.{user['access_token']}"}) as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"


def test_progress_command_updates_position(sc, user, media_id):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id}).json()
    sid = s["id"]
    r = sc.post(f"/api/cinema/v1/sessions/{sid}/command", headers=_h(user),
                json={"command": "PROGRESS", "position_s": 1.25})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "playing"          # status untouched by PROGRESS
    assert body["position_s"] == 1.25           # inside the clip duration
    assert body["revision"] > 1
    assert sc.get(f"/api/cinema/v1/sessions/{sid}",
                  headers=_h(user)).json()["position_s"] == 1.25
    sc.post(f"/api/cinema/v1/sessions/{sid}/stop", headers=_h(user))


def test_progress_rejected_for_stopped_session(sc, user, media_id):
    s = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                json={"media_id": media_id}).json()
    sc.post(f"/api/cinema/v1/sessions/{s['id']}/stop", headers=_h(user))
    r = sc.post(f"/api/cinema/v1/sessions/{s['id']}/command", headers=_h(user),
                json={"command": "PROGRESS", "position_s": 10})
    assert r.status_code == 409


def test_stale_device_session_does_not_block_new_playback(sc, user, media_id):
    """A crashed player leaves its session 'playing'. Replaying on the same
    device must resume or retire it — never answer 429."""
    items = sc.get("/api/cinema/v1/admin/library").json()["items"]
    others = [i["id"] for i in items if i["id"] != media_id]
    if not others:
        pytest.skip("library has a single item")
    other = others[0]
    s1 = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                 json={"media_id": media_id}).json()
    assert s1["status"] == "playing"
    # same device, different title: stale session must be retired, not 429
    s2 = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                 json={"media_id": other}).json()
    assert s2["status"] == "playing"
    # same device, same title: the surviving session is resumed
    s3 = sc.post("/api/cinema/v1/sessions", headers=_h(user),
                 json={"media_id": other}).json()
    assert s3.get("resumed") is True
    assert s3["id"] == s2["id"]
    sc.post(f"/api/cinema/v1/sessions/{s2['id']}/stop", headers=_h(user))
