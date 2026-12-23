"""AI Assistant router — Crush chat + approval queue + executed-commands history."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import config, security, helper
from ..adapters import ai
from ..audit import audit_action
from ..db import SessionLocal, now as utcnow
from ..models import Approval

router = APIRouter(prefix="/api/ai", dependencies=[Depends(security.current_user)])


@router.get("/status")
def ai_status():
    return ai.status()


# ---------- v0.3.1: crush provider/model configuration (write-only keys) ----------

@router.get("/config")
def ai_config():
    """crush.json structure with api_key values MASKED + key NAMES only."""
    user = config.CRUSH_USER
    r = helper.crush_config_read(user)
    cfg = None
    if r.rc == 0:
        import json as _json
        try:
            cfg = _json.loads(r.out)
        except ValueError:
            cfg = None
    keys = helper.crush_keys_list(user)
    key_names = [] if keys.rc != 0 else [l for l in keys.out.splitlines() if l.strip()]
    return {"user": user,
            "config_path": helper.crush_config_path(user),
            "config": cfg,
            "config_error": None if r.rc == 0 else r.err.strip()[:300],
            "key_names": key_names,
            "note": "api_key values are masked and can only be SET, never read "
                    "back through the panel"}


class ConfigIn(BaseModel):
    config: dict


@router.post("/config")
def ai_config_write(body: ConfigIn, request: Request):
    security.require_same_origin(request)
    import json as _json
    text = _json.dumps(body.config, indent=2)
    r = helper.crush_config_write(config.CRUSH_USER, text)
    audit_action(request, "ai.config.write", target=helper.crush_config_path(config.CRUSH_USER),
                 result="ok" if r.rc == 0 else "error")
    if r.rc != 0:
        raise HTTPException(400, f"config write failed: {r.err.strip()[:300]}")
    return {"ok": True, "path": helper.crush_config_path(config.CRUSH_USER)}


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    value: str = Field(min_length=1, max_length=4096)


@router.post("/keys")
def ai_key_set(body: KeyIn, request: Request):
    security.require_same_origin(request)
    r = helper.crush_keys_set(config.CRUSH_USER, body.name, body.value)
    audit_action(request, "ai.key.set", target=body.name,
                 result="ok" if r.rc == 0 else "error",
                 detail="value never logged")
    if r.rc != 0:
        raise HTTPException(400, f"key write failed: {r.err.strip()[:300]}")
    return {"ok": True, "name": body.name}


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


@router.post("/chat")
def ai_chat(body: ChatIn, request: Request):
    security.require_same_origin(request)
    out = ai.chat(body.text)
    command_ids = []
    with SessionLocal() as db:
        for cmd in out["commands"]:
            row = Approval(command=cmd, status="pending")
            db.add(row)
            db.commit()
            db.refresh(row)
            command_ids.append({"id": row.id, "command": row.command,
                                "status": row.status})
    audit_action(request, "ai.chat", target="crush",
                 detail=f"duration={out['duration_ms']}ms proposed={len(command_ids)}")
    return {"reply": out["reply"], "commands": command_ids,
            "duration_ms": out["duration_ms"], "ok": out["ok"],
            "via": out["via"],
            "session_note": "phase 3 runs standalone prompts; session continuity "
                            "probes crush --session in phase 4"}


@router.get("/commands")
def ai_commands(status: str = ""):
    with SessionLocal() as db:
        q = db.query(Approval).order_by(Approval.id.desc()).limit(200)
        if status:
            q = q.filter(Approval.status == status)
        rows = q.all()
    return {"commands": [{"id": r.id, "command": r.command, "status": r.status,
                          "output": r.output, "created_at": r.created_at.isoformat(),
                          "decided_at": r.decided_at.isoformat() if r.decided_at else None}
                         for r in rows]}


@router.post("/commands/{command_id}/approve")
def ai_approve(command_id: int, request: Request):
    security.require_same_origin(request)
    with SessionLocal() as db:
        row = db.get(Approval, command_id)
        if row is None:
            raise HTTPException(404, "Command not found")
        if row.status not in ("pending",):
            raise HTTPException(409, f"Command already {row.status}")
        result = ai.execute_command(row.command)
        row.status = result["status"]
        row.output = result["output"]
        row.decided_at = utcnow()
        db.commit()
    audit_action(request, "ai.command.approve", target=row.command[:200],
                 detail=(row.output or "")[:500], result=row.status)
    return {"ok": result["ok"], "status": row.status, "output": row.output}


@router.post("/commands/{command_id}/reject")
def ai_reject(command_id: int, request: Request):
    security.require_same_origin(request)
    with SessionLocal() as db:
        row = db.get(Approval, command_id)
        if row is None:
            raise HTTPException(404, "Command not found")
        if row.status != "pending":
            raise HTTPException(409, f"Command already {row.status}")
        row.status = "rejected"
        row.decided_at = utcnow()
        db.commit()
    audit_action(request, "ai.command.reject", target=row.command[:200],
                 result="ok")
    return {"ok": True, "status": "rejected"}
