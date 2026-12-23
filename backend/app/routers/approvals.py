"""Approval center API — sensitive operations need an explicit human decision."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import rbac
from ..adapters import ai as ai_adapter
from ..adapters import services
from ..audit import audit_action
from ..db import SessionLocal, now
from ..models import AgentEvent, ApprovalRequest

router = APIRouter(prefix="/api/approvals", dependencies=[Depends(rbac.viewer)])

RISK_ORDER = ["low", "medium", "high", "critical"]


def classify(operation: str, target: str, command: str) -> str:
    """Deterministic risk classification (no model guessing)."""
    low = f"{operation} {target} {command}".lower()
    if any(k in low for k in ("apt ", "apt-get", "dpkg ", "dnf ", "pacman", "pip install",
                              "systemctl disable", "rm -rf", "disk", "mkfs", "fstab",
                              "firewall", "nft ", "iptables", "passwd", "useradd")):
        return "critical"
    if any(k in low for k in ("restart", "stop", "disable", "kill", "chmod", "chown",
                              "mv ", "delete", "truncate", "git push", "deploy")):
        return "high"
    if any(k in low for k in ("write", "patch", "install", "enable", "start")):
        return "medium"
    return "low"


@router.get("")
def list_requests(status: str = "", limit: int = 100):
    with SessionLocal() as db:
        q = db.query(ApprovalRequest).order_by(ApprovalRequest.id.desc())
        if status:
            q = q.filter(ApprovalRequest.status == status)
        rows = q.limit(max(1, min(500, limit))).all()
        out = [{"id": r.id, "agent": r.agent, "operation": r.operation, "target": r.target,
                "command": r.command, "risk": r.risk, "status": r.status,
                "requested_by": r.requested_by,
                "requested_at": r.requested_at.isoformat() if r.requested_at else None,
                "decided_by": r.decided_by,
                "decided_at": r.decided_at.isoformat() if r.decided_at else None,
                "executed_at": r.executed_at.isoformat() if r.executed_at else None,
                "result": r.result, "ok": r.ok} for r in rows]
    counts: dict[str, int] = {}
    for r in out:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"requests": out, "counts": counts}


class RequestIn(BaseModel):
    agent: str = Field(default="operator", max_length=64)
    operation: str = Field(min_length=1, max_length=64)
    target: str = Field(default="", max_length=128)
    command: str = Field(default="", max_length=4000)
    risk: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")


@router.post("")
def create(body: RequestIn, request: Request, user=Depends(rbac.operator)):
    risk = body.risk or classify(body.operation, body.target, body.command)
    with SessionLocal() as db:
        row = ApprovalRequest(agent=body.agent[:64], operation=body.operation[:64],
                              target=body.target[:128], command=body.command[:4000],
                              risk=risk, requested_by=getattr(user, "username", "")[:64])
        db.add(row)
        db.flush()
        db.add(AgentEvent(agent_key=body.agent[:64], kind="info",
                          message=f"approval #{row.id} requested: {body.operation} "
                                  f"{body.target} ({risk})"))
        db.commit()
        rid = row.id
    audit_action(request, "approval.request", target=body.target,
                 detail=f"#{rid} {body.operation} risk={risk}")
    return {"ok": True, "id": rid, "risk": risk}


def _execute(row: ApprovalRequest) -> tuple[bool, str]:
    op = (row.operation or "").lower()
    if op in ("service", "systemctl", "restart", "start", "stop"):
        action = "restart" if op == "restart" else ("start" if op == "start" else
                                                   ("stop" if op == "stop" else "restart"))
        ok, msg = services.do_action(row.target, action)
        return ok, msg
    if not row.command.strip():
        return False, "nothing to execute: the request carries no command"
    out = ai_adapter.execute_command(row.command)
    return bool(out.get("ok")), out.get("output", "")[:4000]


class DecideIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


@router.post("/{rid}/decide")
def decide(rid: int, body: DecideIn, request: Request, user=Depends(rbac.operator)):
    with SessionLocal() as db:
        row = db.get(ApprovalRequest, rid)
        if row is None:
            raise HTTPException(404, "approval not found")
        if row.status != "pending":
            raise HTTPException(409, f"already {row.status}")
        row.decided_by = getattr(user, "username", "")[:64]
        row.decided_at = now()
        if not body.approve:
            row.status = "rejected"
            row.result = body.note or "rejected by operator"
            db.add(AgentEvent(agent_key=row.agent, kind="info",
                              message=f"approval #{rid} rejected by {row.decided_by}"))
            db.commit()
            audit_action(request, "approval.reject", target=row.target, detail=f"#{rid}")
            return {"ok": True, "status": "rejected"}
        if row.risk == "critical" and getattr(user, "role", "admin") not in ("admin",):
            row.status = "pending"
            db.commit()
            raise HTTPException(403, "critical operations require an admin")
        row.status = "approved"
        db.commit()

    ok, output = _execute(row)
    with SessionLocal() as db:
        row = db.get(ApprovalRequest, rid)
        row.status = "executed" if ok else "failed"
        row.executed_at = now()
        row.ok = ok
        row.result = (output or ("ok" if ok else "failed"))[:4000]
        db.add(AgentEvent(agent_key=row.agent, kind="action" if ok else "error",
                          message=f"approval #{rid} executed={ok} by {row.decided_by}: "
                                  f"{row.result[:300]}"))
        db.commit()
    audit_action(request, "approval.execute", target=row.target,
                 detail=f"#{rid} {row.operation} ok={ok}", result="ok" if ok else "error")
    return {"ok": ok, "status": "executed" if ok else "failed", "result": row.result}


@router.get("/stats")
def stats():
    with SessionLocal() as db:
        rows = db.query(ApprovalRequest).all()
    counts: dict[str, int] = {}
    risk: dict[str, int] = {}
    for r in rows:
        counts[r.status] = counts.get(r.status, 0) + 1
        if r.status == "pending":
            risk[r.risk] = risk.get(r.risk, 0) + 1
    return {"by_status": counts, "pending_by_risk": risk, "total": len(rows)}
