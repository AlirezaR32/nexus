"""Agent Crush integration — real CLI runs (no -y/-yy ever), approvals queue,
strict allowlist executor."""
from __future__ import annotations

import datetime as dt
import re
import shlex
import shutil
import subprocess

from .. import config, helper

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\].*?\x07")
FENCE_RE = re.compile(r"```(?:bash|sh|shell|console)?\s*\n(.*?)```", re.DOTALL)
PROMPT_PREFIX_RE = re.compile(r"^\$\s+")

def _strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)

def crush_binary() -> str | None:
    p = shutil.which(config.CRUSH_BIN)
    if p:
        return p
    cand = config.CRUSH_HOME / ".local" / "bin" / "crush"
    if cand.exists():
        return str(cand)
    return None

def status() -> dict:
    binp = crush_binary()
    mode, reason, version = "unavailable", None, None
    if binp:
        r = helper.crush_run(str(config.WORKSPACE), ["--version"], timeout=20)
        if r.rc == 0:
            version = _strip_ansi(r.out).strip().splitlines()[0] if r.out.strip() else None
            mode = r.via
        else:
            # bridge may only whitelist `run`/`version`; report honestly
            reason = (r.err or r.out or "probe failed").strip()[:300]
            mode = r.via
    else:
        reason = f"crush binary not found (looked in PATH and {config.CRUSH_HOME}/.local/bin)"
    return {"crush": {"installed": bool(binp), "path": binp, "version": version,
                      "mode": mode, "reason": reason},
            "workspace": str(config.WORKSPACE),
            "approval_required": True,
            "note": "crush is never invoked with -y/-yy — all commands go through the "
                    "approval queue"}

def _extract_commands(reply: str) -> list[str]:
    cmds: list[str] = []
    for block in FENCE_RE.findall(reply):
        for line in block.splitlines():
            line = PROMPT_PREFIX_RE.sub("", line.strip())
            if line and not line.startswith("#") and len(line) < 500:
                cmds.append(line)
    for line in reply.splitlines():
        line = line.strip()
        if line.startswith("$ "):
            c = line[2:].strip()
            if c and not c.startswith("#") and len(c) < 500 and c not in cmds:
                cmds.append(c)
    return cmds[:8]

def chat(text: str) -> dict:
    started = dt.datetime.now(dt.timezone.utc)
    args = ["-c", str(config.WORKSPACE), text]
    r = helper.crush_run(str(config.WORKSPACE), args, timeout=config.CHAT_TIMEOUT_S)
    duration_ms = int((dt.datetime.now(dt.timezone.utc) - started).total_seconds() * 1000)
    reply = _strip_ansi(r.out).strip()
    if r.rc != 0 and not reply:
        reply = (f"crush failed (rc={r.rc}, via={r.via}): {r.err.strip()[:500] or 'no output'}"
                 if r.rc != 124 else f"crush timed out after {config.CHAT_TIMEOUT_S}s")
    proposed = _extract_commands(reply) if r.rc == 0 else []
    return {"reply": reply, "commands": proposed, "duration_ms": duration_ms,
            "via": r.via, "ok": r.rc == 0}

def _allowed(command: str) -> tuple[bool, str]:
    cmd = command.strip()
    low = cmd.lower()
    if any(b in low for b in config.COMMAND_BLOCKLIST):
        return False, "matches the hard blocklist"
    if cmd.startswith("sudo"):
        return False, "sudo is not allowed — privileged actions belong to NEXUS APIs"
    first = shlex.split(cmd)[0] if shlex.split(cmd) else ""
    if not first:
        return False, "empty command"
    for p in config.COMMAND_ALLOWLIST:
        p = p.strip()
        if p.endswith(" ") and cmd.startswith(p):
            return True, ""
        if not p.endswith(" ") and (cmd == p or cmd.startswith(p + " ")
                                    or (p in ("df", "du", "free", "uname", "uptime",
                                              "lsblk", "vmstat", "iostat", "who", "w",
                                              "last", "netstat") and first == p)):
            return True, ""
    return False, f"'{first}' is not in the diagnostic allowlist"

def execute_command(command: str) -> dict:
    ok, why = _allowed(command)
    if not ok:
        return {"ok": False, "status": "failed", "output": f"Refused: {why}"}
    try:
        p = subprocess.run(shlex.split(command), capture_output=True, text=True,
                           timeout=60,
                           env={"PATH": "/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                                "LANG": "C"})
        out = ((p.stdout or "") + (("\n[stderr] " + p.stderr) if p.stderr else ""))
        return {"ok": p.returncode == 0,
                "status": "executed" if p.returncode == 0 else "failed",
                "output": out.strip()[:8000]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": "failed", "output": "timeout after 60s"}
    except FileNotFoundError as e:
        return {"ok": False, "status": "failed", "output": f"binary not found: {e}"}
    except ValueError as e:
        return {"ok": False, "status": "failed", "output": f"unparsable command: {e}"}
