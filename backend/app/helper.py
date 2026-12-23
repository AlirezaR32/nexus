"""Privilege bridge — talks to the narrow sudo helpers installed by install-nexus.sh
(/usr/local/bin/nexus-helper as root, /usr/local/bin/nexus-crush as the crush owner).
In dev (NEXUS_PRIVILEGED=0) it falls back to direct subprocess calls so the panel
still works, reporting the degraded path honestly."""
from __future__ import annotations

import shlex
import shutil
import subprocess

from . import config

class ProcResult:
    def __init__(self, rc: int, out: str, err: str, via: str):
        self.rc, self.out, self.err, self.via = rc, out, err, via
    @property
    def ok(self) -> bool:
        return self.rc == 0
    def __repr__(self):  # pragma: no cover
        return f"<Proc rc={self.rc} via={self.via}>"

def _parse_show(out: str) -> dict[str, dict]:
    """Parse `systemctl show` output (Property=Value blocks per unit)."""
    units: dict[str, dict] = {}
    block: dict[str, str] = {}
    for line in out.splitlines():
        if not line.strip():
            if block:
                units[block.get("Id", "")] = block
                block = {}
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            block[k] = v
    if block:
        units[block.get("Id", "")] = block
    return units

def _run(argv: list[str], timeout: int = 30) -> ProcResult:
    try:
        p = subprocess.run(argv, capture_output=True, text=True,
                           timeout=timeout, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                                                 "LANG": "C"})
        return ProcResult(p.returncode, p.stdout or "", p.stderr or "", "direct")
    except FileNotFoundError:
        return ProcResult(127, "", f"binary not found: {argv[0]}", "direct")
    except subprocess.TimeoutExpired:
        return ProcResult(124, "", f"timeout after {timeout}s: {shlex.join(argv[:3])}…", "direct")

def _sudo_helper(*args: str, timeout: int = 30, input_text: str | None = None) -> ProcResult:
    argv = ["/usr/bin/sudo", "-n", config.HELPER, *args]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                           input=input_text,
                           env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"})
        return ProcResult(p.returncode, p.stdout or "", p.stderr or "", "sudo-helper")
    except FileNotFoundError:
        return ProcResult(127, "", "sudo/nexus-helper not found", "sudo-helper")
    except subprocess.TimeoutExpired:
        return ProcResult(124, "", f"timeout after {timeout}s", "sudo-helper")

def run_privileged(*args: str, timeout: int = 30) -> ProcResult:
    """Root-level operations via nexus-helper; direct fallback in dev."""
    if config.PRIVILEGED:
        r = _sudo_helper(*args, timeout=timeout)
        if r.rc == 127:  # helper missing — honest error
            return r
        return r
    return _run(list(args), timeout=timeout)

def systemctl_action(action: str, unit: str) -> ProcResult:
    if config.PRIVILEGED:
        return _sudo_helper("systemctl", action, unit, timeout=60)
    return _run(["/bin/systemctl", action, unit], timeout=60)

def systemctl_show(units: list[str]) -> ProcResult:
    if config.PRIVILEGED:
        r = _sudo_helper("systemctl-show", *units)
        if r.ok:
            return r
    return _run(["/bin/systemctl", "show", "--property=Id,LoadState,ActiveState,SubState,"
                 "UnitFileState,Description,NMemoryCurrent,ExecMainPID", *units])

def systemctl_list_services() -> ProcResult:
    if config.PRIVILEGED:
        r = _sudo_helper("systemctl-list")
        if r.ok:
            return r
    return _run(["/bin/systemctl", "list-units", "--type=service", "--all",
                 "--no-pager", "--no-legend"])

def journalctl(unit: str, lines: int = 200) -> ProcResult:
    lines = max(1, min(1000, lines))
    if config.PRIVILEGED:
        return _sudo_helper("journalctl", unit, str(lines), timeout=30)
    return _run(["/bin/journalctl", "-u", unit, "-n", str(lines), "--no-pager",
                 "-o", "short-iso"])

def du_top(path: str, depth: int = 1) -> ProcResult:
    depth = max(1, min(3, depth))
    if config.PRIVILEGED:
        return _sudo_helper("du-top", path, str(depth), timeout=90)
    return _run(["/usr/bin/du", "-x", "-m", f"--max-depth={depth}", path], timeout=90)

def ss_ports() -> ProcResult:
    if config.PRIVILEGED:
        return _sudo_helper("ports")
    return _run(["/bin/ss", "-tlnp"])

def ss_ports_udp() -> ProcResult:
    return _run(["/bin/ss", "-ulnp"])

def ip_addr_json() -> ProcResult:
    return _run(["/sbin/ip", "-j", "-4", "addr"])

def ip_route() -> ProcResult:
    return _run(["/sbin/ip", "route"])

def ip_rule() -> ProcResult:
    return _run(["/sbin/ip", "rule"])

def xray_validate(config_path: str) -> ProcResult:
    """xray run -test -c <path> (v1.8+) with -test -c legacy fallback."""
    if config.PRIVILEGED:
        r = _sudo_helper("xray-test", config_path, timeout=45)
        if r.rc == 0:
            return r
        if "unknown command" not in r.err.lower() and "flag provided" not in r.err.lower():
            return r
    binp = shutil.which("xray") or "/usr/bin/xray"
    r = _run([binp, "run", "-test", "-c", config_path], timeout=45)
    if r.rc != 0 and ("flag provided" in r.err.lower() or "unknown command" in r.err.lower()):
        r = _run([binp, "-test", "-c", config_path], timeout=45)
    return r

def set_timezone(tz: str) -> ProcResult:
    if config.PRIVILEGED:
        return _sudo_helper("set-timezone", tz)
    return _run(["/usr/bin/timedatectl", "set-timezone", tz])


def set_env_admin_password(password: str) -> ProcResult:
    """Persist a new admin password into /etc/nexus/nexus.env so the env file and
    the database cannot drift apart. The value travels on stdin only — never in
    argv (visible in ps) and never in helper output."""
    if config.PRIVILEGED:
        return _sudo_helper("set-admin-password", timeout=15, input_text=password)
    return ProcResult(0, "skipped (dev mode)", "", "direct")

def exec_as(user: str, command: str) -> ProcResult:
    """Audited one-shot command as the admin user (terminal page). Never root."""
    return _sudo_helper("exec-as", user, command, timeout=70)


def files_list(path: str) -> ProcResult:
    return _sudo_helper("files-list", path, timeout=30)


def files_read(path: str) -> ProcResult:
    return _sudo_helper("files-read", path, timeout=30)


def _sudo_helper_bin(*args: str, timeout: int = 30, data: bytes | None = None) -> ProcResult:
    """Binary-safe stdin variant (uploads) — output decoded with replacement."""
    argv = ["/usr/bin/sudo", "-n", config.HELPER, *args]
    try:
        p = subprocess.run(argv, capture_output=True, timeout=timeout,
                           input=data if data is not None else b"",
                           env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"})
        return ProcResult(p.returncode, (p.stdout or b"").decode("utf-8", "replace"),
                          (p.stderr or b"").decode("utf-8", "replace"), "sudo-helper")
    except FileNotFoundError:
        return ProcResult(127, "", "sudo/nexus-helper not found", "sudo-helper")
    except subprocess.TimeoutExpired:
        return ProcResult(124, "", f"timeout after {timeout}s", "sudo-helper")


def files_write(path: str, content: bytes) -> ProcResult:
    return _sudo_helper_bin("files-write", path, timeout=60, data=content)


def files_mkdir(path: str) -> ProcResult:
    return _sudo_helper("files-mkdir", path, timeout=30)


def files_rename(path: str, new_name: str) -> ProcResult:
    return _sudo_helper("files-rename", path, new_name, timeout=30)


def files_delete(path: str) -> ProcResult:
    return _sudo_helper("files-delete", path, timeout=60)


def files_chmod(path: str, mode: str) -> ProcResult:
    return _sudo_helper("files-chmod", path, mode, timeout=30)


def files_copy(src: str, target: str) -> ProcResult:
    return _sudo_helper("files-copy", src, target, timeout=120)


def files_move(src: str, target: str) -> ProcResult:
    return _sudo_helper("files-move", src, target, timeout=120)


def crush_keys_list(user: str) -> ProcResult:
    return _sudo_helper("crush-keys-list", user, timeout=15)


def crush_keys_set(user: str, name: str, value: str) -> ProcResult:
    return _sudo_helper("crush-keys-set", name, user, timeout=15,
                        input_text=value)


def crush_config_path(user: str) -> str:
    # crush v0.101 keeps its config under ~/.local/share/crush (the old
    # ~/.config path is kept accepted by the helper for older installs).
    return str(config.CRUSH_SHARE / "crush.json")


def crush_config_read(user: str) -> ProcResult:
    return _sudo_helper("crush-config-read", crush_config_path(user), user,
                        timeout=15)


def crush_config_write(user: str, json_text: str) -> ProcResult:
    return _sudo_helper("crush-config-write", crush_config_path(user), user,
                        timeout=15, input_text=json_text)


def crush_run(cwd: str, args: list[str], timeout: int | None = None) -> ProcResult:
    """Run crush as its owning user. Server: nexus-crush sudo bridge (strips -y/-yy
    by design). Dev: direct call."""
    timeout = timeout or config.CHAT_TIMEOUT_S
    if config.PRIVILEGED:
        argv = ["/usr/bin/sudo", "-n", "-u", config.CRUSH_USER, config.CRUSH_BRIDGE, *args]
        try:
            p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                               cwd=cwd,
                               env={"PATH": "/usr/local/bin:/usr/bin:/bin",
                                    "HOME": str(config.CRUSH_HOME), "LANG": "C.UTF-8"})
            return ProcResult(p.returncode, p.stdout or "", p.stderr or "", "sudo-bridge")
        except subprocess.TimeoutExpired:
            return ProcResult(124, "", f"crush timeout after {timeout}s", "sudo-bridge")
        except FileNotFoundError as e:
            return ProcResult(127, "", f"bridge missing: {e}", "sudo-bridge")
    binp = shutil.which(config.CRUSH_BIN) or str(config.CRUSH_HOME / ".local" / "bin" / "crush")
    argv = [binp, "run", *args]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, cwd=cwd,
                           env={"PATH": "/usr/local/bin:/usr/bin:/bin",
                                "HOME": str(config.CRUSH_HOME), "LANG": "C.UTF-8"})
        return ProcResult(p.returncode, p.stdout or "", p.stderr or "", "direct")
    except subprocess.TimeoutExpired:
        return ProcResult(124, "", f"crush timeout after {timeout}s", "direct")
    except FileNotFoundError:
        return ProcResult(127, "", "crush binary not found", "direct")


# ---------------------------------------------------------------------------
# v1.0 bridges: global journal queries, Crush read-only snapshots, timers.
# ---------------------------------------------------------------------------

def journal_query(lines: int = 200, unit: str = "", priority: str = "",
                  since: str = "") -> ProcResult:
    """Global journal query. Server: root helper (nexus is not in systemd-journal)."""
    lines = max(10, min(1000, int(lines)))
    if config.PRIVILEGED:
        return _sudo_helper("journal", str(lines), unit or "-", priority or "-",
                            since or "-", timeout=30)
    argv = ["/bin/journalctl", "-n", str(lines), "--no-pager", "-o", "short-iso"]
    if unit:
        argv += ["-u", unit]
    if priority:
        argv += ["-p", priority]
    if since:
        argv += ["--since", since]
    return _run(argv, timeout=30)


def crush_snapshot() -> ProcResult:
    """Ask the root helper for a consistent read-only copy of Crush's database."""
    if config.PRIVILEGED:
        return _sudo_helper("crush-snapshot", str(config.CRUSH_STATE),
                            str(config.DATA_DIR / "crush"), timeout=60)
    return ProcResult(127, "", "crush-snapshot bridge requires NEXUS_PRIVILEGED=1", "direct")


def systemd_timers() -> ProcResult:
    if config.PRIVILEGED:
        r = _sudo_helper("timers", timeout=15)
        if r.rc == 0:
            return r
    return _run(["/bin/systemctl", "list-timers", "--all", "--no-pager", "--no-legend"],
                timeout=15)
