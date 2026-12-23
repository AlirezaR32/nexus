"""Agent fleet — capability-declaring adapter registry.

Every adapter reports exactly what it can do. The UI disables actions an adapter
does not support (no fake buttons). Control flows through the narrow root helper
(`systemctl` only) or is refused — never an unrestricted shell.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from .. import config, helper

ALL_CAPS = ["view", "start", "stop", "restart", "enable", "disable", "logs", "config", "sessions"]


@dataclass
class AgentAdapter:
    id: str
    label: str
    description: str
    capabilities: list[str] = field(default_factory=list)

    def discover(self) -> list[dict]:
        return []

    def status(self, agent) -> dict:
        return {"state": "unknown", "detail": "adapter has no status probe"}

    def action(self, agent, action: str) -> tuple[bool, str]:
        return False, f"{self.label} adapter does not support '{action}'"

    def logs(self, agent, lines: int = 200) -> dict:
        return {"lines": [], "source": "none", "error": "adapter has no log source"}


# ---------------------------------------------------------------- systemd ----
_AI_HINTS = ("crush", "ollama", "llama", "open-webui", "nexus", "hermes", "agent",
             "jupyter", "fastapi", "uvicorn", "gradio", "vllm", "litellm", "autogpt")


class SystemdAdapter(AgentAdapter):
    def __init__(self) -> None:
        super().__init__("systemd", "systemd service", "Any systemd unit as an agent runtime",
                         ["view", "start", "stop", "restart", "enable", "disable", "logs"])

    def discover(self) -> list[dict]:
        r = helper.systemctl_list_services()
        out = []
        for line in r.out.splitlines():
            parts = line.split(None, 4)
            if len(parts) >= 4 and parts[0].endswith(".service"):
                unit = parts[0]
                desc = parts[4] if len(parts) == 5 else ""
                hay = (unit + " " + desc).lower()
                if any(h in hay for h in _AI_HINTS):
                    out.append({"name": unit.removesuffix(".service"), "kind": "systemd",
                                "target": unit, "description": desc.strip(),
                                "reason": "name/description matches an AI-runtime hint"})
        return out

    def status(self, agent) -> dict:
        unit = agent.target
        show = helper.systemctl_show([unit])
        d = helper._parse_show(show.out).get(unit, {})
        active = d.get("ActiveState", "unknown")
        sub = d.get("SubState", "")
        enabled = d.get("UnitFileState", "")
        pid = d.get("ExecMainPID", "") or ""
        state = {"active": "running", "activating": "starting", "deactivating": "stopping",
                 "failed": "failed", "inactive": "stopped"}.get(active, "unknown")
        mem = cpu = 0
        if pid.isdigit() and int(pid) > 0:
            try:
                p = psutil.Process(int(pid))
                mem = p.memory_info().rss
                cpu = round(p.cpu_percent(interval=None), 1)
                if state == "running" and cpu < 1.0:
                    state = "idle"
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return {"state": state, "detail": f"{active}/{sub}" + (f" · {enabled}" if enabled else ""),
                "pid": int(pid) if pid.isdigit() else None, "cpu": cpu, "memory": mem,
                "protected": unit in config.PROTECTED_UNITS, "unit": unit}

    def action(self, agent, action: str) -> tuple[bool, str]:
        unit = agent.target
        if unit in config.PROTECTED_UNITS and action in ("stop", "restart", "disable"):
            return False, f"{unit} is protected by NEXUS policy"
        r = helper.systemctl_action(action, unit)
        return r.rc == 0, (r.out or r.err or f"{action} {unit}").strip()[:600]

    def logs(self, agent, lines: int = 200) -> dict:
        r = helper.journalctl(agent.target, lines)
        return {"lines": [l for l in r.out.splitlines() if l.strip()][-lines:],
                "source": r.via, "error": None if r.rc == 0 else (r.err or "").strip()[:300]}


# ---------------------------------------------------------------- process ----
_PROC_HINTS = {
    "crush": ("crush server", "crush"),
    "ollama": ("ollama serve",),
    "python-agent": ("agent.py", "agent_runner", "main.py --agent"),
}


class ProcessAdapter(AgentAdapter):
    """Observe long-running agent processes. Control is intentionally absent:
    the service user has no rights over other users' processes (honest by design)."""

    def __init__(self) -> None:
        super().__init__("process", "process", "Observe an agent process by command match",
                         ["view"])

    def _match(self, pattern: str) -> list[psutil.Process]:
        hits = []
        for p in psutil.process_iter(["pid", "cmdline", "username"]):
            try:
                cmd = " ".join(p.info.get("cmdline") or [])
                if pattern and pattern in cmd:
                    hits.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return hits

    def discover(self) -> list[dict]:
        found = []
        for kind, patterns in _PROC_HINTS.items():
            for pat in patterns:
                for p in self._match(pat):
                    found.append({"name": f"{kind} (pid {p.pid})", "kind": "process",
                                  "target": str(p.pid),
                                  "description": (p.info.get("cmdline") and
                                                  " ".join(p.info["cmdline"])[:120]) or pat,
                                  "reason": f"process command line contains '{pat}'"})
                    break
        return found[:20]

    def status(self, agent) -> dict:
        try:
            pid = int(agent.target)
        except (TypeError, ValueError):
            return {"state": "unknown", "detail": "target is not a pid"}
        try:
            p = psutil.Process(pid)
            with p.oneshot():
                cpu = p.cpu_percent(interval=None)
                return {"state": "running" if cpu >= 1 else "idle", "pid": pid,
                        "cpu": round(cpu, 1), "memory": p.memory_info().rss,
                        "detail": f"up {int(time.time() - p.create_time())}s · {p.username()}",
                        "protected": True}
        except psutil.NoSuchProcess:
            return {"state": "stopped", "detail": "process no longer exists", "protected": True}
        except psutil.AccessDenied:
            return {"state": "unknown", "detail": "process is not inspectable by this user",
                    "protected": True}


# ------------------------------------------------------------------ crush ----
class CrushAdapter(AgentAdapter):
    """Charm Crush — CLI coding agent. Sessions come from a read-only DB snapshot;
    there is no daemon to start/stop, so those capabilities are absent on purpose."""

    def __init__(self) -> None:
        super().__init__("crush", "Crush (charmbracelet)",
                         "Crush CLI agent: status, sessions, token usage, logs",
                         ["view", "logs", "sessions", "config"])

    def _binary(self) -> str | None:
        for cand in (shutil.which(config.CRUSH_BIN),
                     str(config.CRUSH_HOME / ".local" / "bin" / "crush"),
                     "/usr/local/bin/crush"):
            if cand and Path(cand).exists():
                return cand
        return None

    def discover(self) -> list[dict]:
        binp = self._binary()
        if not binp:
            return []
        return [{"name": "crush", "kind": "crush", "target": binp,
                 "description": "Charm Crush CLI coding agent", "reason": "binary found on PATH"}]

    def status(self, agent) -> dict:
        from . import crush as crush_db
        binp = agent.target or self._binary()
        version = ""
        if binp:
            try:
                p = subprocess.run([binp, "--version"], capture_output=True, text=True,
                                   timeout=8, env={"PATH": "/usr/local/bin:/usr/bin:/bin",
                                                   "HOME": str(config.CRUSH_HOME), "LANG": "C"})
                version = (p.stdout or p.stderr or "").strip().splitlines()[0][:80] if (p.stdout or p.stderr) else ""
            except (subprocess.TimeoutExpired, OSError) as e:
                version = f"probe failed: {e}"
        running = []
        for p in psutil.process_iter(["pid", "cmdline", "username"]):
            try:
                cmd = " ".join(p.info.get("cmdline") or [])
                if "crush" in cmd and "nexus" not in cmd:
                    running.append({"pid": p.pid, "user": p.info.get("username"),
                                    "cmd": cmd[:160]})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        snap = crush_db.available()
        return {"state": "idle" if binp else "stopped",
                "detail": f"{version or 'crush'} · db {'readable' if snap.get('ok') else 'unavailable'}",
                "version": version, "running_processes": running[:5],
                "sessions_db": snap, "protected": True, "capabilities_note":
                "crush is a CLI; start/stop are not applicable"}

    def logs(self, agent, lines: int = 200) -> dict:
        logp = config.CRUSH_STATE.parent / "logs" / "crush.log"
        try:
            text = logp.read_text(encoding="utf-8", errors="replace")
            return {"lines": text.splitlines()[-lines:], "source": "file", "error": None,
                    "path": str(logp)}
        except OSError as e:
            return {"lines": [], "source": "file", "path": str(logp),
                    "error": f"cannot read {logp}: {e.strerror or e}"}


# ------------------------------------------------------------ python agent ----
class PythonAgentAdapter(AgentAdapter):
    """Python agents registered with a script path, optionally behind a unit."""

    def __init__(self) -> None:
        super().__init__("python", "python agent", "A Python agent script (optionally as a unit)",
                         ["view", "start", "stop", "restart", "logs"])

    def status(self, agent) -> dict:
        cfg = agent.config_json or {}
        unit = cfg.get("unit", "")
        if unit:
            return SystemdAdapter().status(type("A", (), {"target": unit})())
        script = agent.target
        for p in psutil.process_iter(["pid", "cmdline"]):
            try:
                cmd = " ".join(p.info.get("cmdline") or [])
                if script and script in cmd:
                    return {"state": "running", "pid": p.pid, "detail": "process matched script path",
                            "memory": psutil.Process(p.pid).memory_info().rss, "protected": True}
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return {"state": "stopped", "detail": "no process matched the script path",
                "protected": True}

    def action(self, agent, action: str) -> tuple[bool, str]:
        unit = (agent.config_json or {}).get("unit", "")
        if not unit:
            return False, ("This python agent has no systemd unit registered, so NEXUS cannot "
                           "manage it. Register it with a unit for start/stop control.")
        return SystemdAdapter().action(type("A", (), {"target": unit})(), action)

    def logs(self, agent, lines: int = 200) -> dict:
        unit = (agent.config_json or {}).get("unit", "")
        if not unit:
            return {"lines": [], "source": "none", "error": "no unit registered for log access"}
        return SystemdAdapter().logs(type("A", (), {"target": unit})(), lines)


# ----------------------------------------------------------------- custom ----
class CustomAgentAdapter(AgentAdapter):
    """Custom agent: anything reachable through a registered systemd unit."""

    def __init__(self) -> None:
        super().__init__("custom", "custom", "Bring your own agent via a systemd unit name",
                         ["view", "start", "stop", "restart", "logs"])

    def status(self, agent) -> dict:
        unit = agent.target
        if not re.match(r"^[A-Za-z0-9_.@:\-]+(\.service)?$", unit or ""):
            return {"state": "unknown", "detail": "custom agent target is not a valid unit name"}
        if not unit.endswith(".service"):
            unit += ".service"
        return SystemdAdapter().status(type("A", (), {"target": unit})())

    def action(self, agent, action: str) -> tuple[bool, str]:
        unit = agent.target if (agent.target or "").endswith(".service") else f"{agent.target}.service"
        return SystemdAdapter().action(type("A", (), {"target": unit})(), action)

    def logs(self, agent, lines: int = 200) -> dict:
        unit = agent.target if (agent.target or "").endswith(".service") else f"{agent.target}.service"
        return SystemdAdapter().logs(type("A", (), {"target": unit})(), lines)


ADAPTERS: dict[str, AgentAdapter] = {
    a.id: a for a in (SystemdAdapter(), ProcessAdapter(), CrushAdapter(),
                      PythonAgentAdapter(), CustomAgentAdapter())
}


def adapter_list() -> list[dict]:
    return [{"id": a.id, "label": a.label, "description": a.description,
             "capabilities": a.capabilities} for a in ADAPTERS.values()]


def discover_all() -> list[dict]:
    found = []
    seen = set()
    for a in ADAPTERS.values():
        try:
            for item in a.discover():
                k = (item["kind"], item["target"])
                if k in seen:
                    continue
                seen.add(k)
                item["adapter"] = a.id
                found.append(item)
        except Exception as e:  # a broken adapter must not break the fleet view
            found.append({"adapter": a.id, "name": a.label, "kind": a.id, "target": "",
                          "description": f"discovery failed: {e}", "error": True})
    return found
