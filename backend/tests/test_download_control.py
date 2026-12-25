"""Download control: routes, dedup, retry, pause-for-route-change, limits.

aria2 is replaced by a stateful fake so every option that NEXUS passes for a
download is inspectable. VPN routing runs in "external proxy" mode (a
DOWNLOAD_PROXY_URL without a selected node) so no xray process is started.
"""
from __future__ import annotations

import os
import secrets

import pytest
from fastapi import HTTPException


class FakeAria2:
    """Minimal aria2 JSON-RPC double with per-download options."""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}
        self.seq = 0
        self.prefix = secrets.token_hex(4)

    # ------------------------------------------------------------------ rpc
    def rpc(self, method: str, params: list | None = None, timeout: float = 12):
        params = params or []
        gid_methods = {"aria2.tellStatus", "aria2.getOption", "aria2.pause",
                       "aria2.forcePause", "aria2.unpause", "aria2.remove",
                       "aria2.forceRemove", "aria2.removeDownloadResult",
                       "aria2.changeOption", "aria2.changePosition"}
        if method in gid_methods and params and params[0] not in self.items:
            # the real daemon answers with an RPC error for unknown gids
            raise HTTPException(400, "Download engine: gid not found")
        if method == "aria2.addUri":
            self.seq += 1
            gid = f"{self.prefix}{self.seq:04d}"
            urls, opts = params[0], (params[1] if len(params) > 1 else {})
            self.items[gid] = {
                "gid": gid,
                "status": "active",
                "downloadSpeed": "1024",
                "totalLength": "4096",
                "completedLength": "512",
                "connections": "1",
                "errorMessage": "",
                "errorCode": "",
                "dir": opts.get("dir", "/tmp"),
                "files": [{"path": os.path.join(opts.get("dir", "/tmp"), "f.bin"),
                           "uris": [{"uri": urls[0]}]}],
                "options": dict(opts),
            }
            return gid
        if method == "aria2.tellActive":
            return [i for i in self.items.values() if i["status"] == "active"]
        if method == "aria2.tellWaiting":
            n = int(params[1]) if len(params) > 1 else 200
            return [i for i in self.items.values()
                    if i["status"] in ("waiting", "paused")][:n]
        if method == "aria2.tellStopped":
            n = int(params[1]) if len(params) > 1 else 50
            return [i for i in self.items.values()
                    if i["status"] in ("complete", "error", "removed")][:n]
        if method == "aria2.tellStatus":
            item = self.items.get(params[0])
            if item is None:
                raise HTTPException(400, "Download engine: gid not found")
            keys = params[1] if len(params) > 1 else None
            if keys:
                return {k: item[k] for k in keys if k in item}
            return {k: v for k, v in item.items() if k != "options"}
        if method == "aria2.getOption":
            item = self.items.get(params[0])
            if item is None:
                raise HTTPException(400, "Download engine: gid not found")
            return dict(item["options"])
        if method == "aria2.getGlobalStat":
            counts = {"active": 0, "waiting": 0, "stopped": 0}
            for i in self.items.values():
                key = ("active" if i["status"] == "active"
                       else "stopped" if i["status"] in ("complete", "error", "removed")
                       else "waiting")
                counts[key] += 1
            return {"downloadSpeed": "1024",
                    "numActive": str(counts["active"]),
                    "numWaiting": str(counts["waiting"]),
                    "numStopped": str(counts["stopped"])}
        if method == "aria2.getGlobalOption":
            return {"max-overall-download-limit": "0"}
        if method == "aria2.getVersion":
            return {"version": "1.36-fake"}
        if method == "aria2.pause":
            self.items[params[0]]["status"] = "paused"
            return params[0]
        if method == "aria2.forcePause":
            self.items[params[0]]["status"] = "paused"
            return params[0]
        if method == "aria2.unpause":
            self.items[params[0]]["status"] = "waiting"
            return params[0]
        if method == "aria2.remove":
            if params[0] in self.items:
                self.items[params[0]]["status"] = "removed"
            return params[0]
        if method == "aria2.forceRemove":
            if params[0] in self.items:
                self.items[params[0]]["status"] = "removed"
            return params[0]
        if method == "aria2.removeDownloadResult":
            self.items.pop(params[0], None)
            return "OK"
        if method == "aria2.purgeDownloadResult":
            for gid in [g for g, i in self.items.items()
                        if i["status"] in ("complete", "error", "removed")]:
                self.items.pop(gid, None)
            return "OK"
        if method == "aria2.changeOption":
            self.items[params[0]]["options"].update(params[1])
            return "OK"
        if method == "aria2.changePosition":
            return int(params[1])
        raise HTTPException(400, f"FakeAria2 does not implement {method}")

    # --------------------------------------------------------------- helpers
    def status_of(self, gid: str) -> str:
        return self.items[gid]["status"] if gid in self.items else "gone"

    def options_of(self, gid: str) -> dict:
        return self.items[gid]["options"]


@pytest.fixture()
def aria2(client, monkeypatch):
    fake = FakeAria2()
    from app.routers import downloads as dl
    monkeypatch.setattr(dl, "_rpc", fake.rpc)
    return fake


@pytest.fixture(scope="module")
def sc(client):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    return client


def _media_dir() -> str:
    return os.environ["NEXUS_FILE_ROOTS"]


def _unique_url(tag: str) -> str:
    return f"https://files.example/{tag}-{secrets.token_hex(4)}.bin"


def test_add_and_list_shape(sc, aria2):
    url1, url2 = _unique_url("a"), _unique_url("b")
    r = sc.post("/api/downloads", json={"urls": f"{url1}\n{url2}",
                                        "dir": _media_dir()})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["gids"]) == 2
    assert body["route"] in ("direct", "vpn")

    listing = sc.get("/api/downloads").json()
    assert listing["engine"]["version"].endswith("-fake")
    assert "default_route" in listing and "vpn" in listing
    items = {i["gid"]: i for i in listing["items"]}
    for gid in body["gids"]:
        item = items[gid]
        assert item["url"] in (url1, url2)
        assert item["route"] in ("direct", "vpn")
        assert item["actual_route"] == item["route"]
        assert item["percent"] == 12.5  # 512 / 4096


def test_duplicates_are_rejected_once_per_url(sc, aria2):
    url = _unique_url("dup")
    r = sc.post("/api/downloads", json={"urls": url, "dir": _media_dir()})
    assert r.status_code == 200 and len(r.json()["gids"]) == 1

    r = sc.post("/api/downloads", json={"urls": url, "dir": _media_dir()})
    assert r.status_code == 200
    assert r.json()["gids"] == []
    assert [d["gid"] for d in r.json()["duplicates"]]

    r = sc.post("/api/downloads/add-one", json={"urls": url, "dir": _media_dir()})
    assert r.status_code == 409


def test_vpn_route_pins_all_proxy(sc, aria2, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "DOWNLOAD_PROXY_URL", "http://127.0.0.1:10899")
    url = _unique_url("vpn")
    r = sc.post("/api/downloads/add-one", json={"urls": url, "dir": _media_dir(),
                                                "route": "vpn"})
    assert r.status_code == 200, r.text
    gid = r.json()["gid"]
    assert r.json()["route"] == "vpn"
    opts = aria2.options_of(gid)
    assert opts.get("all-proxy") == "http://127.0.0.1:10899"

    listing = sc.get("/api/downloads").json()
    item = next(i for i in listing["items"] if i["gid"] == gid)
    assert item["route"] == "vpn"
    assert item["actual_route"] == "vpn"
    assert item["route_status"] == "active"


def test_vpn_unavailable_refuses_and_never_falls_back(sc, aria2, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "DOWNLOAD_PROXY_URL", "")
    url = _unique_url("novpn")
    r = sc.post("/api/downloads/add-one", json={"urls": url, "dir": _media_dir(),
                                                "route": "vpn"})
    assert r.status_code == 503, "without any proxy the request must fail, not fall back to direct"
    assert aria2.items == {}, "nothing may be queued without a VPN proxy"


def test_route_change_requires_pause_when_active(sc, aria2):
    url = _unique_url("route1")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir()}).json()["gid"]
    assert aria2.status_of(gid) == "active"
    r = sc.post("/api/downloads/route", json={"gid": gid, "route": "vpn"})
    assert r.status_code == 409


def test_route_change_after_pause_requeues(sc, aria2):
    url = _unique_url("route2")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir()}).json()["gid"]
    assert sc.post("/api/downloads/pause", json={"gid": gid}).status_code == 200
    assert aria2.status_of(gid) == "paused"

    r = sc.post("/api/downloads/route", json={"gid": gid, "route": "vpn"})
    assert r.status_code == 200, r.text
    new_gid = r.json()["gid"]
    assert new_gid != gid
    assert aria2.options_of(new_gid).get("all-proxy") == "http://127.0.0.1:10809"
    # the old entry must be gone so the queue never shows it twice
    assert gid not in aria2.items or aria2.status_of(gid) == "removed"

    listing = sc.get("/api/downloads").json()
    gids = {i["gid"] for i in listing["items"]}
    assert new_gid in gids


def test_retry_requeues_and_keeps_route(sc, aria2):
    url = _unique_url("retry")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir(), "route": "vpn",
                        "title": "sample movie"}).json()["gid"]
    assert sc.post("/api/downloads/pause", json={"gid": gid}).status_code == 200

    r = sc.post("/api/downloads/retry", json={"gid": gid})
    assert r.status_code == 200, r.text
    new_gid = r.json()["gid"]
    assert r.json()["route"] == "vpn"
    assert new_gid != gid
    assert aria2.options_of(new_gid).get("all-proxy") == "http://127.0.0.1:10809"

    listing = sc.get("/api/downloads").json()
    item = next(i for i in listing["items"] if i["gid"] == new_gid)
    assert item["title"] == "sample movie"
    # the stale metadata row was replaced
    assert gid not in {i["gid"] for i in listing["items"]}


def test_per_download_speed_and_priority(sc, aria2):
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": _unique_url("speed"), "dir": _media_dir()}).json()["gid"]
    r = sc.post("/api/downloads/speed", json={"gid": gid, "limit": 1024})
    assert r.status_code == 200
    assert aria2.options_of(gid).get("max-download-limit") == "1024"

    r = sc.post("/api/downloads/priority", json={"gid": gid, "direction": "up"})
    assert r.status_code == 200

    r = sc.post("/api/downloads/speed", json={"gid": "nope", "limit": 1})
    assert r.status_code == 400


def test_pause_resume_roundtrip(sc, aria2):
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": _unique_url("pause"), "dir": _media_dir()}).json()["gid"]
    assert sc.post("/api/downloads/pause", json={"gid": gid}).status_code == 200
    assert aria2.status_of(gid) == "paused"
    assert sc.post("/api/downloads/resume", json={"gid": gid}).status_code == 200
    assert aria2.status_of(gid) == "waiting"


# ------------------------------------------------------------------ history --

def _finish(aria2, gid: str, *, status: str = "complete",
            done: int = 4096, total: int = 4096, error: str = "") -> None:
    """Drive a fake download into a terminal state, like a real aria2 would."""
    item = aria2.items[gid]
    item["status"] = status
    item["completedLength"] = str(done)
    item["totalLength"] = str(total)
    item["errorMessage"] = error
    item["errorCode"] = "1" if status == "error" else ""


def _hist_for(sc, url: str) -> list[dict]:
    body = sc.get("/api/downloads/history", params={"q": url, "limit": 50}).json()
    return [i for i in body["items"] if i["url"] == url]


def test_completed_download_is_harvested_once(sc, aria2):
    url = _unique_url("hist1")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir(), "title": "history one"}).json()["gid"]
    _finish(aria2, gid)

    sc.get("/api/downloads")  # poll harvests terminal states
    rows = _hist_for(sc, url)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "complete"
    assert row["size"] == 4096 and row["downloaded"] == 4096
    assert row["name"] == "f.bin"
    assert row["dir"] == _media_dir()
    assert row["title"] == "history one"
    assert row["started_at"] is not None and row["finished_at"]

    # polling again must not duplicate the entry
    sc.get("/api/downloads")
    assert len(_hist_for(sc, url)) == 1


def test_history_survives_clear_finished(sc, aria2):
    url = _unique_url("hist2")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir()}).json()["gid"]
    _finish(aria2, gid)
    sc.get("/api/downloads")

    assert sc.post("/api/downloads/clear").status_code == 200
    assert gid not in aria2.items, "clear purges the daemon result"
    assert len(_hist_for(sc, url)) == 1, "history keeps what the queue forgets"


def test_history_search_filter_and_stats(sc, aria2):
    ok_url, bad_url = _unique_url("histok"), _unique_url("histbad")
    gid_ok = sc.post("/api/downloads/add-one",
                     json={"urls": ok_url, "dir": _media_dir()}).json()["gid"]
    gid_bad = sc.post("/api/downloads/add-one",
                      json={"urls": bad_url, "dir": _media_dir()}).json()["gid"]
    _finish(aria2, gid_ok)
    _finish(aria2, gid_bad, status="error", done=512,
            error="connection timed out")

    sc.get("/api/downloads")

    all_rows = sc.get("/api/downloads/history",
                      params={"q": "histok", "limit": 50}).json()["items"]
    assert {r["url"] for r in all_rows} == {ok_url}

    errs = sc.get("/api/downloads/history",
                  params={"q": "histbad", "status": "error", "limit": 50}).json()["items"]
    assert len(errs) == 1 and errs[0]["error"] == "connection timed out"
    assert errs[0]["error_code"] == "1"

    done_only = sc.get("/api/downloads/history",
                       params={"q": "histbad", "status": "complete", "limit": 50}).json()
    assert done_only["items"] == []

    stats = sc.get("/api/downloads/history", params={"q": "histbad"}).json()["stats"]
    assert stats["by_status"]["error"]["count"] == 1
    assert stats["by_status"]["error"]["bytes"] == 512


def test_history_retry_requeues_with_same_route(sc, aria2, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "DOWNLOAD_PROXY_URL", "http://127.0.0.1:10899")
    url = _unique_url("histretry")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir(), "route": "vpn"}).json()["gid"]
    _finish(aria2, gid)
    sc.get("/api/downloads")
    row = _hist_for(sc, url)[0]

    r = sc.post("/api/downloads/history/retry", json={"id": row["id"]})
    assert r.status_code == 200, r.text
    new_gid = r.json()["gid"]
    assert new_gid != gid
    assert r.json()["route"] == "vpn"
    assert aria2.options_of(new_gid).get("all-proxy") == "http://127.0.0.1:10899"

    listing = sc.get("/api/downloads").json()
    item = next(i for i in listing["items"] if i["gid"] == new_gid)
    assert item["url"] == url

    # while the re-added copy is still queued, a second retry must be refused
    r2 = sc.post("/api/downloads/history/retry", json={"id": row["id"]})
    assert r2.status_code == 409


def test_history_retry_without_link_is_refused(sc, aria2):
    row = sc.get("/api/downloads/history", params={"limit": 1}).json()
    if not row["items"]:
        pytest.skip("no history rows yet")
    # every harvested row in this suite carries its url; a link-less entry is
    # only possible for exotic sources, so exercise the guard directly
    from app.db import SessionLocal
    from app.telegram.models import DownloadHistory
    with SessionLocal() as db:
        bare = DownloadHistory(gid=f"bare-{secrets.token_hex(4)}", url="")
        db.add(bare)
        db.commit()
        bare_id = bare.id
    assert sc.post("/api/downloads/history/retry",
                   json={"id": bare_id}).status_code == 400


def test_history_delete_and_clear(sc, aria2):
    url = _unique_url("histdel")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir()}).json()["gid"]
    _finish(aria2, gid, status="removed")
    sc.get("/api/downloads")
    row = _hist_for(sc, url)[0]

    assert sc.post("/api/downloads/history/delete", json={"id": row["id"]}).status_code == 200
    assert _hist_for(sc, url) == []
    assert sc.post("/api/downloads/history/delete", json={"id": row["id"]}).status_code == 404


def test_history_export_csv(sc, aria2):
    url = _unique_url("histcsv")
    gid = sc.post("/api/downloads/add-one",
                  json={"urls": url, "dir": _media_dir()}).json()["gid"]
    _finish(aria2, gid)
    sc.get("/api/downloads")

    r = sc.get("/api/downloads/history/export", params={"q": url})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers.get("content-disposition", "")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("finished_at,status,name")
    assert any(url in line for line in lines[1:])
    ok_row = next(line for line in lines[1:] if url in line)
    assert ok_row.split(",")[1] == "complete"
