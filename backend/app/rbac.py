"""Role-based access control (RBAC) for NEXUS.

Roles
  admin    — everything, including users, secrets, terminal, approvals
  operator — operational actions (service/agent control, approvals, terminal read)
  viewer   — read-only observability

The browser only ever sends a session cookie; the role is resolved server-side.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException

from . import security
from .models import User

RANK = {"viewer": 1, "operator": 2, "admin": 3}


def role_of(user: User) -> str:
    r = (getattr(user, "role", "") or "admin").lower()
    return r if r in RANK else "viewer"


def require(level: str):
    """Dependency factory: enforce a minimum role."""
    need = RANK[level]

    def _dep(user: User = Depends(security.current_user)) -> User:
        if RANK[role_of(user)] < need:
            raise HTTPException(403, f"Requires role: {level}")
        return user

    return _dep


viewer = require("viewer")
operator = require("operator")
admin = require("admin")
