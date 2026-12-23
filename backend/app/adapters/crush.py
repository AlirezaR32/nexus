"""Crush integration — strictly read-only.

Crush's SQLite database is never opened directly by the panel. The root helper
takes a consistent snapshot with `sqlite3 .backup` into /var/lib/nexus/crush/
and the backend reads that copy. This makes corruption impossible by construction.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import time
from pathlib import Path

from .. import config, helper

SNAP_DIR = Path(str(config.DATA_DIR / "crush"))
SNAP_DB = SNAP_DIR / "crush-snapshot.db"


def _refresh_snapshot() -> dict:
    if config.PRIVILEGED:
        r = helper.crush_snapshot()
        if r.rc != 0:
            return {"ok": False, "error": (r.err or r.out or "snapshot failed").strip()[:300]}
        return {"ok": True, "via": r.via}
    # dev path: local copy if we can read it
    src = config.CRUSH_STATE
    if not src.exists():
        return {"ok": False, "error": f"crush database not found at {src}"}
    try:
        SNAP_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, SNAP_DB)
        return {"ok": True, "via": "direct"}
    except OSError as e:
        return {"ok": False, "error": f"cannot copy crush db: {e}"}


def available() -> dict:
    return _refresh_snapshot()


def _ensure_fresh(max_age_s: int = 60) -> None:
    """Refresh the snapshot when it is missing or older than max_age_s.
    Cheap (60 s) so every read path can call it safely."""
    try:
        if SNAP_DB.exists() and (time.time() - SNAP_DB.stat().st_mtime) < max_age_s:
            return
    except OSError:
        pass
    _refresh_snapshot()


def _open() -> sqlite3.Connection | None:
    if not SNAP_DB.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{SNAP_DB}?mode=ro", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error:
        return None


def _mask(text: str, limit: int = 4000) -> str:
    """Never surface anything that looks like a credential."""
    import re
    text = re.sub(r"\b(sk|pk|ghp|xoxb|AIza)[-_A-Za-z0-9]{12,}", "***redacted***", text)
    text = re.sub(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*\S+", r"\1=***", text)
    return text[:limit]


def sessions(limit: int = 50) -> dict:
    _ensure_fresh()
    conn = _open()
    if conn is None:
        return {"available": False, "sessions": [],
                "error": "crush session database is not readable yet (snapshot unavailable)"}
    try:
        rows = conn.execute(
            "SELECT id, title, message_count, prompt_tokens, completion_tokens, cost,"
            " created_at, updated_at, channel FROM sessions"
            " ORDER BY updated_at DESC LIMIT ?", (max(1, min(500, limit)),)).fetchall()
        out = []
        for r in rows:
            last = conn.execute(
                "SELECT model, provider FROM messages WHERE session_id = ? AND model IS NOT NULL"
                " ORDER BY created_at DESC LIMIT 1", (r["id"],)).fetchone()
            tools = conn.execute(
                "SELECT COUNT(*) c FROM messages WHERE session_id = ? AND parts LIKE '%tool_call%'",
                (r["id"],)).fetchone()
            out.append({
                "id": r["id"], "title": _mask(r["title"] or "(untitled)", 200),
                "messages": r["message_count"],
                "tokens_in": r["prompt_tokens"], "tokens_out": r["completion_tokens"],
                "cost": r["cost"], "created_at": r["created_at"], "updated_at": r["updated_at"],
                "channel": r["channel"] or "", "model": (last["model"] if last else "") or "",
                "provider": (last["provider"] if last else "") or "",
                "tool_calls": tools["c"] if tools else 0,
            })
        return {"available": True, "sessions": out}
    except sqlite3.Error as e:
        return {"available": False, "sessions": [], "error": f"query failed: {e}"}
    finally:
        conn.close()


def messages(session_id: str, limit: int = 200) -> dict:
    _ensure_fresh()
    conn = _open()
    if conn is None:
        return {"available": False, "messages": [], "error": "snapshot unavailable"}
    try:
        rows = conn.execute(
            "SELECT id, role, parts, model, provider, created_at FROM messages"
            " WHERE session_id = ? ORDER BY created_at ASC LIMIT ?",
            (session_id, max(1, min(1000, limit)))).fetchall()
        out = []
        for r in rows:
            text, kinds = "", []
            try:
                parts = json.loads(r["parts"] or "[]")
            except json.JSONDecodeError:
                parts = []
            for p in parts:
                if not isinstance(p, dict):
                    continue
                t = p.get("type", "")
                kinds.append(t)
                d = p.get("data") or {}
                if t == "text":
                    text += (d.get("text") or "") + "\n"
                elif t == "tool_call":
                    text += f"[tool_call] {d.get('name', '')} {str(d.get('input', ''))[:200]}\n"
                elif t == "tool_result":
                    text += f"[tool_result] {str(d.get('content', ''))[:400]}\n"
                elif t == "reasoning":
                    text += f"[reasoning] {str(d.get('thinking', ''))[:300]}\n"
            out.append({"id": r["id"], "role": r["role"], "text": _mask(text.strip(), 8000),
                        "kinds": sorted(set(kinds)), "model": r["model"] or "",
                        "provider": r["provider"] or "", "created_at": r["created_at"]})
        return {"available": True, "messages": out}
    except sqlite3.Error as e:
        return {"available": False, "messages": [], "error": f"query failed: {e}"}
    finally:
        conn.close()


def stats() -> dict:
    _ensure_fresh()
    conn = _open()
    if conn is None:
        return {"available": False, "error": "snapshot unavailable"}
    try:
        s = conn.execute(
            "SELECT COUNT(*) sessions, COALESCE(SUM(prompt_tokens),0) tin,"
            " COALESCE(SUM(completion_tokens),0) tout, COALESCE(SUM(cost),0) cost,"
            " COALESCE(SUM(message_count),0) msgs FROM sessions").fetchone()
        by_model = [dict(r) for r in conn.execute(
            "SELECT COALESCE(model,'(unknown)') model, COUNT(*) messages"
            " FROM messages GROUP BY model ORDER BY messages DESC LIMIT 10").fetchall()]
        by_provider = [dict(r) for r in conn.execute(
            "SELECT COALESCE(provider,'(unknown)') provider, COUNT(*) messages"
            " FROM messages GROUP BY provider ORDER BY messages DESC LIMIT 10").fetchall()]
        return {"available": True, "sessions": s["sessions"], "messages": s["msgs"],
                "tokens_in": s["tin"], "tokens_out": s["tout"], "cost": s["cost"],
                "by_model": by_model, "by_provider": by_provider}
    except sqlite3.Error as e:
        return {"available": False, "error": f"query failed: {e}"}
    finally:
        conn.close()


def configured_models() -> dict:
    """Model aliases referenced by crush.json (keys are masked by the helper).
    /home/<user> is 0700, so the service user normally needs the bridge."""
    path = config.CRUSH_SHARE / "crush.json"
    data = None
    error = None
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError) as e:
        error = str(e)
    if data is None and config.PRIVILEGED:
        r = helper.crush_config_read(config.CRUSH_USER)
        if r.rc == 0 and r.out.strip():
            try:
                data = json.loads(r.out)
                error = None
            except json.JSONDecodeError:
                pass
        else:
            error = (r.err or error or "unreadable").strip()[:300]
    if data is None:
        return {"ok": False, "error": f"cannot read {path}: {error}"}
    return {"ok": True, "models": data.get("models", {}),
            "recent": data.get("recent_models", [])}
