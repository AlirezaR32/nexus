"""Agent fleet API — discovery, registration, lifecycle, logs, events."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import rbac
from ..adapters import agents as fleet
from ..audit import audit_action
from ..db import SessionLocal, now
from ..models import Agent, AgentEvent, ApprovalRequest

router = APIRouter(prefix="/api/agents", dependencies=[Depends(rbac.viewer)])

KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,48}$")


def _event(db, key: str, kind: str, message: str) -> None:
    db.add(AgentEvent(agent_key=key, kind=kind, message=message[:2000]))


def _pending(db, key: str) -> bool:
    return db.scalar(select(ApprovalRequest).where(
        ApprovalRequest.agent == key, ApprovalRequest.status == "pending")) is not None


def _status_for(agent: Agent, pending: bool) -> dict:
    adapter = fleet.ADAPTERS.get(agent.kind)
    if adapter is None:
        return {"state": "unknown", "detail": f"no adapter '{agent.kind}'", "protected": True}
    try:
        st = adapter.status(agent)
    except Exception as e:
        st = {"state": "failed", "detail": f"status probe failed: {e}", "protected": True}
    if pending:
        st["state"] = "waiting_approval"
    st["capabilities"] = adapter.capabilities
    st["adapter"] = adapter.id
    st["adapter_label"] = adapter.label
    return st


@router.get("/adapters")
def adapters():
    return {"adapters": fleet.adapter_list(),
            "capability_vocabulary": fleet.ALL_CAPS}


@router.get("/discover")
def discover():
    return {"candidates": fleet.discover_all()}


@router.get("")
def list_agents():
    with SessionLocal() as db:
        rows = db.scalars(select(Agent).order_by(Agent.name)).all()
        agents = [{
            "key": a.key, "name": a.name, "kind": a.kind, "target": a.target,
            "description": a.description, "enabled": bool(a.enabled),
            "created_at": a.created_at.isoformat(),
            "last_seen": a.last_seen.isoformat() if a.last_seen else None,
            **_status_for(a, _pending(db, a.key)),
        } for a in rows]
    counts: dict[str, int] = {}
    for a in agents:
        counts[a["state"]] = counts.get(a["state"], 0) + 1
    return {"agents": agents, "counts": counts,
            "states": ["registered", "starting", "running", "idle", "waiting_approval",
                       "failed", "stopping", "stopped"]}


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=96)
    kind: str = Field(default="systemd")
    target: str = Field(min_length=1, max_length=250)
    description: str = Field(default="", max_length=250)
    unit: str = Field(default="", max_length=250)


@router.post("")
def register(body: RegisterIn, request: Request, user=Depends(rbac.operator)):
    if body.kind not in fleet.ADAPTERS:
        raise HTTPException(400, f"unknown adapter '{body.kind}'")
    key = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:48] or "agent"
    with SessionLocal() as db:
        if db.scalar(select(Agent).where(Agent.key == key)):
            raise HTTPException(409, f"agent '{key}' already registered")
        cfg = {"unit": body.unit} if body.unit else {}
        db.add(Agent(key=key, name=body.name[:96], kind=body.kind,
                     target=body.target[:250], description=body.description[:250],
                     config_json=cfg))
        _event(db, key, "action", f"registered by {getattr(user, 'username', '?')} "
                                  f"({body.kind} → {body.target})")
        db.commit()
    audit_action(request, "agent.register", target=key, detail=f"{body.kind}:{body.target}")
    return {"ok": True, "key": key}


@router.delete("/{key}")
def unregister(key: str, request: Request, user=Depends(rbac.operator)):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.key == key))
        if a is None:
            raise HTTPException(404, "agent not found")
        db.delete(a)
        _event(db, key, "action", f"unregistered by {getattr(user, 'username', '?')}")
        db.commit()
    audit_action(request, "agent.unregister", target=key)
    return {"ok": True}


class ActionIn(BaseModel):
    action: str = Field(pattern="^(start|stop|restart|enable|disable)$")


@router.post("/{key}/action")
def act(key: str, body: ActionIn, request: Request, user=Depends(rbac.operator)):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.key == key))
        if a is None:
            raise HTTPException(404, "agent not found")
        adapter = fleet.ADAPTERS.get(a.kind)
        if adapter is None:
            raise HTTPException(400, "agent has no adapter")
        if body.action not in adapter.capabilities:
            raise HTTPException(400, f"{adapter.label} adapter does not support '{body.action}'")
        ok, msg = adapter.action(a, body.action)
        _event(db, key, "action" if ok else "error",
               f"{body.action} by {getattr(user, 'username', '?')}: {msg[:400]}")
        a.last_seen = now()
        db.commit()
    audit_action(request, f"agent.{body.action}", target=key, detail=msg[:400],
                 result="ok" if ok else "error")
    if not ok:
        raise HTTPException(403 if "protected" in msg.lower() else 400, msg)
    return {"ok": True, "output": msg}


@router.get("/{key}/status")
def status(key: str):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.key == key))
        if a is None:
            raise HTTPException(404, "agent not found")
        return _status_for(a, _pending(db, key))


@router.get("/{key}/logs")
def logs(key: str, lines: int = 200):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.key == key))
        if a is None:
            raise HTTPException(404, "agent not found")
        adapter = fleet.ADAPTERS.get(a.kind)
        if adapter is None or "logs" not in adapter.capabilities:
            raise HTTPException(400, "this adapter has no log capability")
        return {"agent": key, **adapter.logs(a, max(10, min(1000, lines)))}


@router.get("/{key}/events")
def events(key: str, limit: int = 100):
    with SessionLocal() as db:
        rows = db.scalars(select(AgentEvent).where(AgentEvent.agent_key == key)
                          .order_by(AgentEvent.id.desc())
                          .limit(max(1, min(500, limit)))).all()
        return {"events": [{"ts": r.ts.isoformat(), "kind": r.kind, "message": r.message}
                           for r in rows]}
