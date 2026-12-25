"""Cinema administration API (`/api/cinema/v1/admin`).

Authenticated with the NEXUS administrator session (never with a cinema token).
This is the only surface that can scan, hide, enrich or forget library items and
approve devices.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from .. import config, rbac, security
from ..audit import audit_action
from ..db import SessionLocal, now
from . import library, library_ext, music, online, subtitles
from .models import (CinemaCollection, CinemaCollectionItem, CinemaDevice,
                     CinemaHistory, CinemaMedia, CinemaPairCode, CinemaSession,
                     CinemaUser)
from .notifier import notifier
from .security import revoke_device_tokens, revoke_user_tokens

router = APIRouter(prefix="/api/cinema/v1/admin", tags=["cinema-admin"],
                   dependencies=[Depends(rbac.viewer)])
write = APIRouter(prefix="/api/cinema/v1/admin", tags=["cinema-admin"],
                  dependencies=[Depends(rbac.operator)])


def _device_dict(d: CinemaDevice, username: str = "") -> dict:
    return {"id": d.id, "user_id": d.user_id, "username": username,
            "name": d.name, "kind": d.kind, "status": d.status,
            "online": d.id in notifier.connected_devices(d.user_id),
            "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
            "last_ip": d.last_ip, "created_at":
                d.created_at.isoformat() if d.created_at else None}


@router.get("/stats")
def stats():
    with SessionLocal() as db:
        total = db.scalar(select(func.count()).select_from(CinemaMedia)) or 0
        movies = db.scalar(select(func.count()).select_from(CinemaMedia).where(
            CinemaMedia.kind == "movie")) or 0
        episodes = total - movies
        hidden = db.scalar(select(func.count()).select_from(CinemaMedia).where(
            CinemaMedia.hidden.is_(True))) or 0
        missing = db.scalar(select(func.count()).select_from(CinemaMedia).where(
            CinemaMedia.missing.is_(True))) or 0
        size = db.scalar(select(func.coalesce(func.sum(CinemaMedia.size), 0))) or 0
        users = db.scalar(select(func.count()).select_from(CinemaUser)) or 0
        devices = db.scalar(select(func.count()).select_from(CinemaDevice)) or 0
        pending = db.scalar(select(func.count()).select_from(CinemaDevice).where(
            CinemaDevice.status == "pending")) or 0
        sessions = db.scalar(select(func.count()).select_from(
            CinemaSession) .where(
            CinemaSession.status.in_(("playing", "paused")))) or 0
    return {
        "library": {"total": total, "movies": movies, "episodes": episodes,
                    "hidden": hidden, "missing": missing, "size": size},
        "accounts": {"users": users, "devices": devices, "pending": pending,
                     "active_sessions": sessions},
        "roots": list(config.CINEMA_ROOTS),
        "scan": library.scan_status(),
        "last_scan": library.last_scan_summary(),
        "online": {"base": config.FILM2MEDIA_BASE,
                   "mirrors": config.FILM2MEDIA_MIRRORS,
                   "download_dir": config.CINEMA_DOWNLOAD_DIR,
                   "vpn_proxy": config.DOWNLOAD_PROXY_URL,
                   "vpn_available": bool(config.DOWNLOAD_PROXY_URL)},
        "registration": config.CINEMA_ALLOW_REGISTRATION,
        "tmdb": bool(config.TMDB_API_KEY),
        "enrich": library.enrich_status(),
        "music": music.status(),
        "subtitles": {"opensubtitles": bool(config.OPENSUBTITLES_API_KEY),
                      "subdl": bool(config.SUBDL_API_KEY)},
        "ffmpeg": bool(library._ffprobe_bin()),
        "limits": {"scan_limit": config.CINEMA_SCAN_LIMIT,
                   "scan_depth": config.CINEMA_SCAN_DEPTH,
                   "max_sessions": config.CINEMA_MAX_ACTIVE_SESSIONS},
    }


@router.get("/library")
def admin_library(q: str = Query("", max_length=200),
                  genre: str = Query("", max_length=64),
                  year: int | None = Query(None, ge=1900, le=2100),
                  kind: str = Query("", pattern="^(movie|episode)?$"),
                  collection: str = Query("", max_length=140),
                  sort: str = Query("title", max_length=24),
                  order: str = Query("", pattern="^(asc|desc)?$"),
                  include_hidden: bool = Query(False),
                  include_missing: bool = Query(False),
                  limit: int = Query(60, ge=1, le=500),
                  offset: int = Query(0, ge=0)):
    with SessionLocal() as db:
        rows, total = library.query_library(
            db, q=q, genre=genre, year=year, kind=kind, collection=collection,
            sort=sort, order=order, limit=limit, offset=offset,
            include_hidden=include_hidden, include_missing=include_missing)
        items = [library_ext.media_dict(r, prefix="/api/cinema/v1/admin",
                                        include_path=True) for r in rows]
        ids = [int(i["id"]) for i in items if i.get("id") is not None]
        from .subtitles import external_dict, external_rows
        for item in items:
            base_subs = item.get("subtitles") or []
            for row in external_rows(db, int(item["id"])):
                base_subs.append(external_dict(row, len(base_subs),
                                               "/api/cinema/v1/admin"))
            item["subtitles"] = base_subs
        return {
            "items": items,
            "total": total, "limit": limit, "offset": offset,
            "facets": library.facets(db),
            "collections": library.list_collections(db),
            "scan": library.scan_status(),
        }


@router.get("/media/{media_id}")
def admin_media(media_id: int):
    with SessionLocal() as db:
        row = db.get(CinemaMedia, media_id)
        if row is None:
            raise HTTPException(404, "Media not found")
        item = library_ext.media_dict(row, prefix="/api/cinema/v1/admin",
                                      include_path=True)
        from .subtitles import external_dict, external_rows
        subs = item.get("subtitles") or []
        for ext in external_rows(db, media_id):
            subs.append(external_dict(ext, len(subs), "/api/cinema/v1/admin"))
        item["subtitles"] = subs
        item["history_count"] = db.scalar(select(func.count()).select_from(
            CinemaHistory).where(CinemaHistory.media_id == media_id)) or 0
        return item


class ScanIn(BaseModel):
    force: bool = False
    roots: list[str] | None = None
    wait: float = Field(default=0, ge=0, le=10)


@write.post("/scan")
def scan(body: ScanIn, request: Request):
    status = library.start_scan(force=body.force, roots=body.roots,
                                wait=body.wait > 0,
                                wait_timeout=min(10.0, body.wait))
    audit_action(request, "cinema.scan",
                 detail=f"force={body.force} running={status.get('running')}")
    return status


@router.get("/scan/status")
def scan_status():
    return {**library.scan_status(), "last_scan": library.last_scan_summary(),
            "enrich": library.enrich_status()}


class EnrichIn(BaseModel):
    media_ids: list[int] | None = Field(default=None, max_length=1000)


@write.post("/library/enrich-all")
def enrich_all(body: EnrichIn, request: Request):
    """Queue artwork/metadata auto-lookup for specific titles (or all missing)."""
    if body.media_ids:
        queued = library.queue_enrichment(body.media_ids)
    else:
        queued = library.enqueue_missing_art()
    audit_action(request, "cinema.enrich", detail=f"queued={queued}")
    return {"ok": True, "queued": queued, "status": library.enrich_status()}


@write.post("/media/{media_id}/metadata")
def refresh_metadata(media_id: int, request: Request):
    with SessionLocal() as db:
        row = library.enrich_media(db, media_id)
        audit_action(request, "cinema.metadata", target=str(media_id),
                     detail=f"tmdb={row.tmdb_id}")
        return library_ext.media_dict(row, prefix="/api/cinema/v1/admin",
                                      include_path=True)


@router.get("/media/{media_id}/artwork")
def artwork_candidates(media_id: int):
    """Online poster/backdrop choices from TMDB for this title."""
    with SessionLocal() as db:
        return library_ext.artwork_candidates(db, media_id)


class ArtworkIn(BaseModel):
    poster_path: str | None = Field(default=None, max_length=120)
    backdrop_path: str | None = Field(default=None, max_length=120)


@write.post("/media/{media_id}/artwork")
def choose_artwork(media_id: int, body: ArtworkIn, request: Request):
    """Download the chosen TMDB poster/backdrop and store it for this title."""
    with SessionLocal() as db:
        row = library_ext.apply_artwork(db, media_id, body.poster_path,
                                        body.backdrop_path)
        audit_action(request, "cinema.artwork", target=str(media_id),
                     detail=f"poster={bool(body.poster_path)} "
                            f"backdrop={bool(body.backdrop_path)}")
        return library_ext.media_payload(db, row, prefix="/api/cinema/v1/admin",
                                         include_path=True)


class HiddenIn(BaseModel):
    hidden: bool


@write.post("/media/{media_id}/hidden")
def set_hidden(media_id: int, body: HiddenIn, request: Request):
    with SessionLocal() as db:
        row = db.get(CinemaMedia, media_id)
        if row is None:
            raise HTTPException(404, "Media not found")
        row.hidden = bool(body.hidden)
        row.updated_at = now()
        db.commit()
    audit_action(request, "cinema.hide" if body.hidden else "cinema.unhide",
                 target=str(media_id))
    return {"ok": True, "hidden": body.hidden}


@write.delete("/media/{media_id}")
def forget_media(media_id: int, request: Request):
    """Remove the library row only. The file on disk is never touched."""
    with SessionLocal() as db:
        row = db.get(CinemaMedia, media_id)
        if row is None:
            raise HTTPException(404, "Media not found")
        db.execute(delete(CinemaHistory).where(CinemaHistory.media_id == media_id))
        db.execute(delete(CinemaCollectionItem).where(
            CinemaCollectionItem.media_id == media_id))
        subtitles.delete_for_media(db, media_id)
        db.delete(row)
        db.commit()
    audit_action(request, "cinema.forget", target=str(media_id),
                 detail="library row removed; file untouched")
    return {"ok": True}


@write.post("/library/cleanup-missing")
def cleanup_missing(request: Request):
    with SessionLocal() as db:
        ids = [r.id for r in db.scalars(select(CinemaMedia).where(
            CinemaMedia.missing.is_(True))).all()]
        if ids:
            db.execute(delete(CinemaHistory).where(
                CinemaHistory.media_id.in_(ids)))
            db.execute(delete(CinemaCollectionItem).where(
                CinemaCollectionItem.media_id.in_(ids)))
            db.execute(delete(CinemaMedia).where(CinemaMedia.id.in_(ids)))
            db.commit()
    audit_action(request, "cinema.cleanup_missing", detail=f"{len(ids)} rows")
    return {"ok": True, "removed": len(ids)}


# ---------------------------------------------------------------------------
# online catalog (Film2Media)
# ---------------------------------------------------------------------------
@router.get("/online/search")
def online_search(q: str = Query("", min_length=2, max_length=200),
                  limit: int = Query(30, ge=1, le=50)):
    return online.search(q, limit)


@router.get("/online/browse")
def online_browse(kind: str = Query("movie", pattern="^(movie|series)$"),
                  genre: str = Query("", max_length=48),
                  sortby: str = Query("newest", max_length=24),
                  page: int = Query(1, ge=1, le=200)):
    return online.browse(kind, genre, sortby, page)


@router.get("/online/genres")
def online_genres():
    return online.genres()


@router.get("/online/post")
def online_post(url: str = Query("", min_length=8, max_length=2048)):
    return online.post(url)


class DownloadIn(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=20)
    dir: str | None = Field(default=None, max_length=4096)
    via_vpn: bool = False


@write.post("/online/download")
def online_download(body: DownloadIn, request: Request):
    from ..routers import downloads as dl
    for u in body.urls:
        if not u.startswith(("http://", "https://")):
            raise HTTPException(400, "Only http(s) links can be scheduled")
    target = dl._safe_dir(body.dir or config.CINEMA_DOWNLOAD_DIR)
    # via_vpn pins to VPN; otherwise the global default route applies. Going
    # through _add_uri keeps route metadata, dedup bookkeeping and the VPN
    # proxy lifecycle identical for web, Telegram and cinema downloads.
    route = "vpn" if body.via_vpn else dl.default_download_route()
    if route == "vpn":
        dl.vpn_proxy.ensure()
    gids = [dl._add_uri(u, target, route,
                        f"web:{getattr(request.state, 'username', '')}", "")
            for u in body.urls]
    audit_action(request, "cinema.download", target=target[:256],
                 detail=f"{len(gids)} Film2Media link(s) route={route} via_vpn={body.via_vpn}")
    return {"ok": True, "gids": gids, "dir": target, "route": route,
            "via_vpn": body.via_vpn}


# ---------------------------------------------------------------------------
# accounts + devices
# ---------------------------------------------------------------------------
@router.get("/users")
def list_users():
    with SessionLocal() as db:
        users = db.scalars(select(CinemaUser).order_by(CinemaUser.id)).all()
        counts = dict(db.execute(
            select(CinemaDevice.user_id, func.count())
            .group_by(CinemaDevice.user_id)).all())
        return {"users": [{
            "id": u.id, "username": u.username, "display_name": u.display_name,
            "active": u.active, "devices": counts.get(u.id, 0),
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        } for u in users]}


class ActiveIn(BaseModel):
    active: bool


@write.post("/users/{user_id}/active")
def set_user_active(user_id: int, body: ActiveIn, request: Request):
    with SessionLocal() as db:
        user = db.get(CinemaUser, user_id)
        if user is None:
            raise HTTPException(404, "User not found")
        user.active = body.active
        if not body.active:
            revoke_user_tokens(db, user.id)
        db.commit()
    audit_action(request, "cinema.user_active", target=str(user_id),
                 detail=str(body.active))
    return {"ok": True, "active": body.active}


@write.post("/users/{user_id}/revoke")
def revoke_user(user_id: int, request: Request):
    with SessionLocal() as db:
        user = db.get(CinemaUser, user_id)
        if user is None:
            raise HTTPException(404, "User not found")
        count = revoke_user_tokens(db, user.id)
        db.commit()
    audit_action(request, "cinema.user_revoke", target=str(user_id),
                 detail=f"{count} tokens")
    return {"ok": True, "revoked": count}


@router.get("/devices")
def list_devices():
    with SessionLocal() as db:
        rows = db.scalars(select(CinemaDevice).order_by(
            CinemaDevice.created_at.desc())).all()
        users = {u.id: u.username for u in db.scalars(select(CinemaUser)).all()}
        return {"devices": [_device_dict(d, users.get(d.user_id, "")) for d in rows]}


@write.post("/devices/{device_id}/approve")
def approve_device(device_id: str, request: Request):
    with SessionLocal() as db:
        device = db.get(CinemaDevice, device_id)
        if device is None:
            raise HTTPException(404, "Device not found")
        if device.status == "revoked":
            raise HTTPException(409, "Device was revoked")
        device.status = "approved"
        device.last_seen_at = now()
        for code in db.scalars(select(CinemaPairCode).where(
                CinemaPairCode.device_id == device.id,
                CinemaPairCode.used.is_(False))).all():
            code.used = True
        db.commit()
        payload = {"type": "device_updated",
                   "device": {"id": device.id, "name": device.name,
                              "kind": device.kind, "status": device.status}}
    notifier.broadcast_user_threadsafe(device.user_id, payload)
    audit_action(request, "cinema.device_approve", target=device_id)
    return {"ok": True, "status": "approved"}


@write.post("/devices/{device_id}/revoke")
def revoke_device(device_id: str, request: Request):
    with SessionLocal() as db:
        device = db.get(CinemaDevice, device_id)
        if device is None:
            raise HTTPException(404, "Device not found")
        device.status = "revoked"
        revoke_device_tokens(db, device.id)
        db.commit()
        payload = {"type": "device_updated",
                   "device": {"id": device.id, "name": device.name,
                              "kind": device.kind, "status": "revoked"}}
    notifier.broadcast_user_threadsafe(device.user_id, payload)
    audit_action(request, "cinema.device_revoke", target=device_id)
    return {"ok": True, "status": "revoked"}


@write.delete("/devices/{device_id}")
def delete_device(device_id: str, request: Request):
    with SessionLocal() as db:
        device = db.get(CinemaDevice, device_id)
        if device is None:
            raise HTTPException(404, "Device not found")
        db.execute(delete(CinemaPairCode).where(
            CinemaPairCode.device_id == device_id))
        db.execute(delete(CinemaDevice).where(CinemaDevice.id == device_id))
        db.commit()
    audit_action(request, "cinema.device_delete", target=device_id)
    return {"ok": True}


# ---------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------
class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    media_ids: list[int] = Field(default_factory=list, max_length=500)


@router.get("/collections")
def admin_collections():
    with SessionLocal() as db:
        return {"collections": library.list_collections(db)}


@write.post("/collections")
def add_collection(body: CollectionIn, request: Request):
    with SessionLocal() as db:
        col = library.create_collection(db, body.name, body.description,
                                        body.media_ids)
        audit_action(request, "cinema.collection", target=col.slug,
                     detail=f"{len(body.media_ids)} items")
        return {"id": col.id, "name": col.name, "slug": col.slug}


class FolderIn(BaseModel):
    folder: str = Field(min_length=1, max_length=4096)


@write.post("/collections/from-folder")
def collection_from_folder(body: FolderIn, request: Request):
    with SessionLocal() as db:
        col = library.collection_from_folder(db, body.folder)
        count = db.scalar(select(func.count()).select_from(
            CinemaCollectionItem).where(
            CinemaCollectionItem.collection_id == col.id)) or 0
        audit_action(request, "cinema.collection_folder", target=body.folder,
                     detail=f"{count} items")
        return {"id": col.id, "name": col.name, "slug": col.slug, "count": count}


@write.delete("/collections/{collection_id}")
def delete_collection(collection_id: int, request: Request):
    with SessionLocal() as db:
        col = db.get(CinemaCollection, collection_id)
        if col is None:
            raise HTTPException(404, "Collection not found")
        db.execute(delete(CinemaCollectionItem).where(
            CinemaCollectionItem.collection_id == collection_id))
        db.delete(col)
        db.commit()
    audit_action(request, "cinema.collection_delete", target=str(collection_id))
    return {"ok": True}


@router.get("/settings")
def cinema_settings():
    return {
        "roots": list(config.CINEMA_ROOTS),
        "scan_depth": config.CINEMA_SCAN_DEPTH,
        "scan_limit": config.CINEMA_SCAN_LIMIT,
        "scan_min_interval_s": config.CINEMA_SCAN_MIN_INTERVAL_S,
        "auto_scan": config.CINEMA_AUTO_SCAN,
        "download_dir": config.CINEMA_DOWNLOAD_DIR,
        "film2media_base": config.FILM2MEDIA_BASE,
        "film2media_mirrors": config.FILM2MEDIA_MIRRORS,
        "tmdb_configured": bool(config.TMDB_API_KEY),
        "opensubtitles_configured": bool(config.OPENSUBTITLES_API_KEY),
        "subdl_configured": bool(config.SUBDL_API_KEY),
        "registration": config.CINEMA_ALLOW_REGISTRATION,
        "max_sessions": config.CINEMA_MAX_ACTIVE_SESSIONS,
        "access_ttl_s": config.CINEMA_ACCESS_TTL_S,
        "refresh_ttl_s": config.CINEMA_REFRESH_TTL_S,
    }
