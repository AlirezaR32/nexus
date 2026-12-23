"""Terminal router — audited one-shot command execution as the admin user.

NOT a root shell: every command runs as the configured admin account (the same
user that owns crush) via the nexus-helper `exec-as` bridge. Fresh shell per
command, hard 60s timeout, every invocation logged to /var/log/nexus-helper.log
and the panel audit trail. Root access stays in SSH where it belongs.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import config, security
from .. import helper
from ..audit import audit_action

router = APIRouter(prefix="/api/terminal", dependencies=[Depends(security.current_user)])


class ExecIn(BaseModel):
    command: str = Field(min_length=1, max_length=4000)


@router.post("/exec")
def terminal_exec(body: ExecIn, request: Request):
    security.require_same_origin(request)
    cmd = body.command.strip()
    if not cmd:
        raise HTTPException(400, "empty command")
    r = helper.exec_as(config.CRUSH_USER, cmd)
    out = (r.out or "").strip()
    err = (r.err or "").strip()
    if r.rc == 124:
        err = err or f"timeout after 60s"
    audit_action(request, "terminal.exec", target=cmd[:300],
                 detail=f"rc={r.rc} via={r.via}",
                 result="ok" if r.rc == 0 else "error")
    output = (out + (("\n[stderr] " + err) if err else "")).strip()
    return {"ok": r.rc == 0, "rc": r.rc, "output": output[:20000] or "(no output)",
            "via": r.via, "user": config.CRUSH_USER,
            "error": None if r.rc == 0 or r.rc == 124 else err[:500]}
