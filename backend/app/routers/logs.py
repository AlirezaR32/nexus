"""Logs & audit API — journald, auth events, audit trail, app log."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from .. import rbac
from ..adapters import logs as logs_adapter

router = APIRouter(prefix="/api/logs", dependencies=[Depends(rbac.viewer)])


@router.get("/journal")
def journal(lines: int = 200, unit: str = "", priority: str = ""):
    return logs_adapter.journal(lines=lines, unit=unit, priority=priority)


@router.get("/errors")
def errors(lines: int = 200):
    return logs_adapter.errors(lines)


@router.get("/auth")
def auth_events(lines: int = 200):
    return logs_adapter.auth_events(lines)


@router.get("/audit")
def audit(limit: int = 200, action: str = "", failures: bool = False):
    return logs_adapter.audit_trail(limit=limit, action=action, only_failures=failures)


@router.get("/stats")
def stats(days: int = 7):
    return logs_adapter.audit_buckets(days)


@router.get("/app")
def app(lines: int = 200):
    return logs_adapter.app_log(lines)
