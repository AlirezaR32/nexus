"""Audit log helper — every privileged/mutating action is recorded."""
from __future__ import annotations

from .db import SessionLocal
from .models import AuditLog

def audit(action: str, user: str = "", target: str = "", detail: str = "",
          result: str = "ok") -> None:
    try:
        with SessionLocal() as db:
            db.add(AuditLog(user=user[:64], action=action[:64], target=target[:256],
                            detail=detail[:2000], result=result))
            db.commit()
    except Exception:
        pass  # auditing must never break the request path

def audit_action(request, action: str, target: str = "", detail: str = "",
                 result: str = "ok") -> None:
    user = getattr(request.state, "username", "") if request is not None else ""
    audit(action, user=user, target=target, detail=detail, result=result)
