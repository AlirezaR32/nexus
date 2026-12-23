"""AI provider center — encrypted API keys (Fernet), health probes, usage ledger.

Keys are encrypted at rest with a key file owned by root:nexus (0600) and are
never returned to the frontend: the API exposes only a short hint + presence flag.
"""
from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from .. import config
from ..db import SessionLocal, now
from ..models import Provider, ProviderUsage

_cached_key: bytes | None = None


def _key() -> bytes:
    global _cached_key
    if _cached_key:
        return _cached_key
    env = os.environ.get("NEXUS_SECRETS_KEY")
    if env:
        _cached_key = env.encode()
        return _cached_key
    try:
        data = config.KEY_FILE.read_bytes().strip()
        if data:
            _cached_key = data
            return data
    except OSError:
        pass
    data = Fernet.generate_key()
    try:
        config.KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        config.KEY_FILE.write_bytes(data)
        os.chmod(config.KEY_FILE, 0o600)
    except OSError:
        pass
    _cached_key = data
    return data


def _fernet() -> Fernet:
    return Fernet(_key())


def encrypt(plain: str) -> str:
    if not plain:
        return ""
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def hint(plain: str) -> str:
    if not plain:
        return ""
    if len(plain) <= 8:
        return "•" * len(plain)
    return f"{plain[:3]}…{plain[-4:]}"


def public(row: Provider) -> dict:
    """Serialise for the frontend — never includes the key material."""
    return {"id": row.id, "name": row.name, "kind": row.kind or "openai",
            "base_url": row.base_url, "models": [m for m in (row.models or "").split(",") if m],
            "proxy": row.proxy, "timeout_s": row.timeout_s, "enabled": bool(row.enabled),
            "is_default": bool(row.is_default), "has_key": bool(row.api_key_encrypted),
            "key_hint": row.api_key_hint, "health": row.health or "unknown",
            "health_detail": row.health_detail or "",
            "checked_at": row.checked_at.isoformat() if row.checked_at else None}


def list_all() -> list[dict]:
    with SessionLocal() as db:
        rows = db.scalars(select(Provider).order_by(Provider.name)).all()
        return [public(r) for r in rows]


def upsert(data: dict, key_plain: str | None = None) -> dict:
    with SessionLocal() as db:
        row = None
        if data.get("id"):
            row = db.get(Provider, int(data["id"]))
        if row is None and data.get("name"):
            row = db.scalar(select(Provider).where(Provider.name == data["name"]))
        created = row is None
        if created:
            row = Provider(name=data.get("name", "provider"))
            db.add(row)
        for f in ("name", "kind", "base_url", "proxy"):
            if data.get(f) is not None:
                setattr(row, f, str(data[f])[:256])
        if data.get("models") is not None:
            models = data["models"]
            row.models = ",".join(models) if isinstance(models, list) else str(models)
        if data.get("timeout_s") is not None:
            row.timeout_s = max(5, min(600, int(data["timeout_s"])))
        if data.get("enabled") is not None:
            row.enabled = bool(data["enabled"])
        if key_plain:
            row.api_key_encrypted = encrypt(key_plain)
            row.api_key_hint = hint(key_plain)
        if data.get("is_default"):
            db.query(Provider).update({Provider.is_default: False})
            row.is_default = True
        db.commit()
        db.refresh(row)
        return public(row)


def delete(pid: int) -> bool:
    with SessionLocal() as db:
        row = db.get(Provider, pid)
        if row is None:
            return False
        db.delete(row)
        db.commit()
        return True


def _probe_url(row: Provider) -> str:
    base = (row.base_url or "").rstrip("/")
    if not base:
        defaults = {"openai": "https://api.openai.com/v1",
                    "anthropic": "https://api.anthropic.com/v1",
                    "ollama": "http://127.0.0.1:11434/v1"}
        base = defaults.get(row.kind, "")
    return base


def check(row_id: int) -> dict:
    """Real connectivity probe — DNS/TCP/HTTP, 6s budget, honest result."""
    with SessionLocal() as db:
        row = db.get(Provider, row_id)
        if row is None:
            return {"ok": False, "detail": "provider not found"}
        base = _probe_url(row)
        key = decrypt(row.api_key_encrypted)
        result = {"ok": False, "detail": "", "latency_ms": 0, "status": None}
        if not base:
            result["detail"] = "no base URL configured"
        else:
            from urllib.parse import urlparse
            u = urlparse(base)
            host = u.hostname or ""
            port = u.port or (443 if u.scheme == "https" else 80)
            t0 = time.time()
            try:
                socket.create_connection((host, port), timeout=4).close()
                result["tcp_ok"] = True
            except OSError as e:
                result.update(detail=f"TCP {host}:{port} failed: {e.strerror or e}",
                              latency_ms=int((time.time() - t0) * 1000))
            if result.get("tcp_ok"):
                url = f"{base}/models"
                req = urllib.request.Request(url, headers={"User-Agent": "nexus/1.0"})
                if key:
                    if row.kind == "anthropic":
                        req.add_header("x-api-key", key)
                        req.add_header("anthropic-version", "2023-06-01")
                    else:
                        req.add_header("Authorization", f"Bearer {key}")
                try:
                    with urllib.request.urlopen(req, timeout=6) as resp:
                        body = resp.read(400_000).decode("utf-8", "replace")
                        result.update(ok=True, status=resp.status)
                        try:
                            data = json.loads(body)
                            ids = [m.get("id") or m.get("name") for m in (data.get("data") or [])]
                            result["models"] = [m for m in ids if m][:40]
                        except (json.JSONDecodeError, AttributeError):
                            pass
                        result["detail"] = f"HTTP {resp.status}"
                except urllib.error.HTTPError as e:
                    # 401/403 is a *reachable* provider with a bad key — report precisely
                    result.update(ok=e.code in (401, 403, 404), status=e.code,
                                  detail=f"reachable, HTTP {e.code}"
                                         + (" (key rejected)" if e.code in (401, 403) else ""),
                                  key_rejected=e.code in (401, 403))
                except (urllib.error.URLError, TimeoutError, OSError) as e:
                    result["detail"] = f"HTTP probe failed: {getattr(e, 'reason', e)}"
                result["latency_ms"] = int((time.time() - t0) * 1000)
        health = "ok" if result["ok"] and not result.get("key_rejected") else (
            "auth-error" if result.get("key_rejected") else "error")
        if not result.get("tcp_ok") and not result["detail"]:
            health = "unreachable"
        row.health = health
        row.health_detail = (result.get("detail") or "")[:250]
        row.checked_at = now()
        if result.get("models"):
            existing = [m for m in (row.models or "").split(",") if m]
            merged = existing + [m for m in result["models"] if m not in existing]
            row.models = ",".join(merged[:60])
        db.commit()
        return {**result, "health": health, "name": row.name, "base_url": base}


def record_usage(provider: str, model: str, tokens_in: int = 0, tokens_out: int = 0,
                 ok: bool = True, error: str = "", latency_ms: int = 0) -> None:
    try:
        with SessionLocal() as db:
            db.add(ProviderUsage(provider=provider[:64], model=model[:96],
                                 tokens_in=tokens_in, tokens_out=tokens_out, ok=ok,
                                 error=error[:250], latency_ms=latency_ms))
            db.commit()
    except Exception:
        pass


def usage_summary(days: int = 30) -> dict:
    import datetime as dt
    since = now() - dt.timedelta(days=max(1, min(365, days)))
    with SessionLocal() as db:
        rows = db.scalars(select(ProviderUsage).where(ProviderUsage.ts >= since)).all()
    by_provider: dict[str, dict] = {}
    by_day: dict[str, dict] = {}
    for r in rows:
        p = by_provider.setdefault(r.provider or "(unset)",
                                   {"provider": r.provider or "(unset)", "requests": 0,
                                    "tokens_in": 0, "tokens_out": 0, "errors": 0})
        p["requests"] += r.requests
        p["tokens_in"] += r.tokens_in
        p["tokens_out"] += r.tokens_out
        p["errors"] += 0 if r.ok else 1
        d = r.ts.strftime("%Y-%m-%d")
        day = by_day.setdefault(d, {"date": d, "tokens": 0, "requests": 0})
        day["tokens"] += r.tokens_in + r.tokens_out
        day["requests"] += r.requests
    return {"window_days": days,
            "by_provider": sorted(by_provider.values(), key=lambda x: -x["requests"]),
            "by_day": sorted(by_day.values(), key=lambda x: x["date"]),
            "totals": {"requests": sum(p["requests"] for p in by_provider.values()),
                       "tokens_in": sum(p["tokens_in"] for p in by_provider.values()),
                       "tokens_out": sum(p["tokens_out"] for p in by_provider.values()),
                       "errors": sum(p["errors"] for p in by_provider.values())}}
