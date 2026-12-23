"""Session manager API — unified view of Crush and agent sessions."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from .. import rbac
from ..adapters import crush as crush_db
from ..audit import audit_action
from ..db import SessionLocal, now
from ..models import SessionRecord

router = APIRouter(prefix="/api/sessions", dependencies=[Depends(rbac.viewer)])


@router.get("")
def list_sessions(limit: int = 50, source: str = ""):
    out: list[dict] = []
    if source in ("", "crush"):
        c = crush_db.sessions(limit)
        for s in c.get("sessions", []):
            out.append({
                "id": s["id"], "source": "crush", "agent": "crush",
                "title": s["title"], "model": s["model"], "provider": s["provider"],
                "state": "ended", "messages": s["messages"],
                "tokens_in": s["tokens_in"], "tokens_out": s["tokens_out"],
                "cost": s["cost"], "tool_calls": s["tool_calls"],
                "started_at": dt.datetime.fromtimestamp(s["created_at"], dt.timezone.utc).isoformat()
                if s.get("created_at") else None,
                "ended_at": dt.datetime.fromtimestamp(s["updated_at"], dt.timezone.utc).isoformat()
                if s.get("updated_at") else None,
                "channel": s.get("channel", ""),
            })
        crush_error = c.get("error")
    else:
        crush_error = None
    if source in ("", "local"):
        with SessionLocal() as db:
            rows = db.scalars(select(SessionRecord).order_by(SessionRecord.id.desc())
                              .limit(max(1, min(500, limit)))).all()
            for r in rows:
                out.append({"id": f"local-{r.id}", "source": r.source, "agent": r.agent,
                            "title": r.title, "model": r.model, "provider": r.provider,
                            "state": r.state, "messages": 0, "tokens_in": r.tokens_in,
                            "tokens_out": r.tokens_out, "cost": 0, "tool_calls": r.tool_calls,
                            "started_at": r.started_at.isoformat() if r.started_at else None,
                            "ended_at": r.ended_at.isoformat() if r.ended_at else None,
                            "channel": ""})
    out.sort(key=lambda s: s.get("started_at") or "", reverse=True)
    return {"sessions": out[:max(1, min(500, limit))], "crush_error": crush_error,
            "crush": crush_db.stats()}


@router.get("/stats")
def stats():
    c = crush_db.stats()
    with SessionLocal() as db:
        total = db.scalar(select(SessionRecord).order_by(SessionRecord.id)) is not None
    return {"crush": c, "local_records": bool(total)}


@router.get("/crush/{session_id}")
def crush_messages(session_id: str, limit: int = 300):
    data = crush_db.messages(session_id, limit)
    if not data.get("available"):
        raise HTTPException(503, data.get("error", "crush database unavailable"))
    return {"session_id": session_id, **data}


@router.post("/sync")
def sync(request: Request, user=Depends(rbac.operator)):
    """Mirror Crush sessions into NEXUS' own index (read-only on Crush's DB)."""
    snap = crush_db.available()
    if not snap.get("ok"):
        raise HTTPException(503, f"crush snapshot failed: {snap.get('error')}")
    data = crush_db.sessions(200)
    if not data.get("available"):
        raise HTTPException(503, data.get("error", "crush sessions unavailable"))
    added = updated = 0
    with SessionLocal() as db:
        for s in data["sessions"]:
            row = db.scalar(select(SessionRecord).where(SessionRecord.ext_id == s["id"]))
            started = (dt.datetime.fromtimestamp(s["created_at"], dt.timezone.utc).replace(tzinfo=None)
                       if s.get("created_at") else None)
            ended = (dt.datetime.fromtimestamp(s["updated_at"], dt.timezone.utc).replace(tzinfo=None)
                     if s.get("updated_at") else None)
            if row is None:
                row = SessionRecord(ext_id=s["id"], source="crush", agent="crush")
                db.add(row)
                added += 1
            else:
                updated += 1
            row.title = s["title"][:250]
            row.model = s["model"][:128]
            row.provider = s["provider"][:64]
            row.state = "ended"
            row.started_at = started
            row.ended_at = ended
            row.tokens_in = s["tokens_in"]
            row.tokens_out = s["tokens_out"]
            row.tool_calls = s["tool_calls"]
            row.meta_json = {"messages": s["messages"], "cost": s["cost"],
                             "channel": s.get("channel", "")}
            row.synced_at = now()
        db.commit()
    audit_action(request, "sessions.sync", detail=f"added={added} updated={updated}")
    return {"ok": True, "added": added, "updated": updated}
