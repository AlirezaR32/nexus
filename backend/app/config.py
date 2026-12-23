"""NEXUS configuration — env-driven, safe defaults."""
import os
from pathlib import Path

APP_VERSION = "1.0.5"

def _env(name: str, default: str) -> str:
    return os.environ.get(name, default).strip()

def _flag(name: str, default: str = "0") -> bool:
    return _env(name, default) in ("1", "true", "yes", "on")

DATA_DIR = Path(_env("NEXUS_DATA_DIR", "/var/lib/nexus"))
DB_PATH = Path(_env("NEXUS_DB", str(DATA_DIR / "nexus.db")))
TRASH_DIR = Path(_env("NEXUS_TRASH", str(DATA_DIR / "trash")))
BACKUP_DIR = Path(_env("NEXUS_BACKUPS", str(DATA_DIR / "backups")))
WORKSPACE = Path(_env("NEXUS_WORKSPACE", "/opt/nexus/workspace"))
CONFIG_DIR = Path(_env("NEXUS_CONFIG_DIR", "/etc/nexus"))
FRONTEND_DIST = Path(_env("NEXUS_FRONTEND_DIST", str(Path(__file__).resolve().parents[2] / "frontend" / "dist")))
SECRET_FILE = Path(_env("NEXUS_SECRET_FILE", str(CONFIG_DIR / "session.secret")))
KEY_FILE = Path(_env("NEXUS_KEY_FILE", str(CONFIG_DIR / "secrets.key")))

# ffmpeg used only for on-the-fly remux (container change, no re-encode) in the
# file manager's video player. Jellyfin ships one that is not always on PATH.
FFMPEG_BIN = _env("NEXUS_FFMPEG", "/usr/lib/jellyfin-ffmpeg/ffmpeg")

HOST = _env("NEXUS_HOST", "0.0.0.0")
PORT = int(_env("NEXUS_PORT", "8787"))

# Comma-separated file-manager roots (path safety boundary)
FILE_ROOTS = [p for p in _env("NEXUS_FILE_ROOTS", "/home:/srv:/mnt:/media").split(":") if p]

# Privilege bridge: 1 = use sudo nexus-helper / nexus-crush (server install), 0 = direct (dev)
PRIVILEGED = _env("NEXUS_PRIVILEGED", "0") == "1"
HELPER = "/usr/local/bin/nexus-helper"
CRUSH_BRIDGE = "/usr/local/bin/nexus-crush"

# Crush integration
CRUSH_BIN = _env("NEXUS_CRUSH_BIN", "crush")
CRUSH_USER = _env("NEXUS_CRUSH_USER", "alireza")          # account owning crush config/keys
CRUSH_HOME = Path(_env("NEXUS_CRUSH_HOME", f"/home/{CRUSH_USER}"))
CRUSH_STATE = Path(_env("NEXUS_CRUSH_STATE", str(CRUSH_HOME / ".crush" / "crush.db")))
CRUSH_SHARE = Path(_env("NEXUS_CRUSH_SHARE", str(CRUSH_HOME / ".local" / "share" / "crush")))
CHAT_TIMEOUT_S = int(_env("NEXUS_CHAT_TIMEOUT_S", "180"))

# Metrics
METRICS_INTERVAL_S = max(2, min(60, int(_env("NEXUS_METRICS_INTERVAL_S", "5"))))
METRICS_RETENTION_DAYS = max(1, min(90, int(_env("NEXUS_METRICS_RETENTION_DAYS", "14"))))

# Session
SESSION_TTL_S = int(_env("NEXUS_SESSION_TTL_S", str(7 * 24 * 3600)))
COOKIE_NAME = "nexus_session"

# Access control: loopback + private LAN + tailscale CGNAT only (no public exposure)
ALLOW_PUBLIC = _flag("NEXUS_ALLOW_PUBLIC")
ALLOWED_NETS = [n for n in _env(
    "NEXUS_ALLOWED_NETS",
    "127.0.0.1/32,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fd7a:115c:a1e0::/48"
).split(",") if n.strip()]

# Protected units — never stop/restart/disable from the panel
PROTECTED_UNITS = [
    "ssh.service", "tailscaled.service", "NetworkManager.service",
    "networking.service", "dnsmasq.service", "nginx.service",
]

# Diagnostic allowlist for AI-proposed commands (prefix match)
COMMAND_ALLOWLIST = [
    "df", "du", "free", "uptime", "uname", "lsblk", "ss ", "ip a", "ip r", "ip -",
    "systemctl status", "systemctl list-units", "systemctl list-unit-files",
    "journalctl", "tail ", "head ", "cat /var/log/", "zcat /var/log/",
    "ping ", "top -b", "vmstat", "iostat", "who", "w ", "last ", "dmesg | tail",
    "lsof ", "netstat ", "ps ", "env | grep -i tail", "hostnamectl", "timedatectl status",
    "docker ps", "jellyfin --version", "tailscale status",
]

# Blocklist — always refuse (defense in depth; approvals queue also applies this)
COMMAND_BLOCKLIST = [
    "rm -rf /", "mkfs", "dd if=", "shutdown", "reboot", "halt", "poweroff",
    ":(){", "chmod -r 777 /", "> /dev/sda", "wget | sh", "curl | sh", "curl | bash",
]

UPLOAD_MIN_FREE_BYTES = 200 * 1024 * 1024
PUBLIC_IP_TTL_S = 3600

for _d in (DATA_DIR, TRASH_DIR, BACKUP_DIR, WORKSPACE):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:
        # On the server install-nexus.sh owns these directories; in dev override
        # via env (see run_dev.sh / tests). Never crash at import time.
        pass

# aria2 download engine used by the Downloads page. It runs as a local service
# (systemd unit aria2.service) and only listens on loopback; the RPC secret is
# read from the service environment and never sent to the browser.
ARIA2_RPC = _env("NEXUS_ARIA2_RPC", "http://127.0.0.1:6800/jsonrpc")
ARIA2_SECRET = _env("NEXUS_ARIA2_SECRET", "")
ARIA2_DIR = _env("NEXUS_ARIA2_DIR", "/srv/downloads")

# xray binary used by the VPN page for real per-node connection tests. Each test
# starts a short-lived loopback client; the system xray service is not touched.
XRAY_BIN = _env("NEXUS_XRAY_BIN", "/usr/local/bin/xray")

# Jellyfin media server integration (read-only). The API key is optional; without
# it the Cinema page still lists local video files and uses aria2 downloads.
JELLYFIN_URL = _env("NEXUS_JELLYFIN_URL", "http://127.0.0.1:8096")
JELLYFIN_API_KEY = _env("NEXUS_JELLYFIN_API_KEY", "")

# TMDB metadata/cover lookup for the Cinema page (optional).
TMDB_API_KEY = _env("NEXUS_TMDB_API_KEY", "")
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"
