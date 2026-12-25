"""NEXUS configuration — env-driven, safe defaults."""
import os
from pathlib import Path

APP_VERSION = "1.3.0"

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
# Web editor save cap (Files 2.0): anything bigger should go through upload.
EDIT_MAX_BYTES = 8 * 1024 * 1024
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
# Optional local proxy used when a download is pinned to VPN. aria2 talks HTTP
# proxy; the system xray service exposes one on loopback (see /usr/local/etc/xray).
# Leave empty to hide the VPN option.
DOWNLOAD_PROXY_URL = _env("NEXUS_DOWNLOAD_PROXY_URL", "http://127.0.0.1:10809")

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

# ---------------------------------------------------------------------------
# Cinema platform (v1.1). LAN-only personal cinema: independent accounts,
# device pairing, playback sessions and a DB-backed media library.
# ---------------------------------------------------------------------------
# Access tokens are short-lived; refresh tokens rotate on every use.
CINEMA_ACCESS_TTL_S = max(60, int(_env("NEXUS_CINEMA_ACCESS_TTL_S", "3600")))
CINEMA_REFRESH_TTL_S = max(3600, int(_env("NEXUS_CINEMA_REFRESH_TTL_S", str(30 * 24 * 3600))))
CINEMA_ALLOW_REGISTRATION = _flag("NEXUS_CINEMA_ALLOW_REGISTRATION", "1")
CINEMA_MAX_ACTIVE_SESSIONS = max(1, min(16, int(_env("NEXUS_CINEMA_MAX_SESSIONS", "4"))))
CINEMA_PAIRING_TTL_S = max(60, int(_env("NEXUS_CINEMA_PAIRING_TTL_S", "600")))

# Library roots default to the file-manager roots; override to narrow the scan.
CINEMA_ROOTS = [p for p in _env("NEXUS_CINEMA_ROOTS", "").split(":") if p] or list(FILE_ROOTS)
CINEMA_SCAN_DEPTH = max(1, min(32, int(_env("NEXUS_CINEMA_SCAN_DEPTH", "12"))))
CINEMA_SCAN_LIMIT = max(100, int(_env("NEXUS_CINEMA_SCAN_LIMIT", "50000")))
CINEMA_SCAN_MIN_INTERVAL_S = max(0, int(_env("NEXUS_CINEMA_SCAN_MIN_INTERVAL_S", "30")))
CINEMA_AUTO_SCAN = _flag("NEXUS_CINEMA_AUTO_SCAN", "1")
CINEMA_DOWNLOAD_DIR = _env("NEXUS_CINEMA_DOWNLOAD_DIR", "/home/alireza/media/Downloads")
CINEMA_POSTER_DIR = DATA_DIR / "cinema" / "posters"
CINEMA_BACKDROP_DIR = DATA_DIR / "cinema" / "backdrops"
CINEMA_HISTORY_MIN_POSITION_S = max(1, int(_env("NEXUS_CINEMA_HISTORY_MIN_POSITION_S", "30")))
CINEMA_COMPLETED_PERCENT = min(100.0, max(50.0, float(_env("NEXUS_CINEMA_COMPLETED_PERCENT", "92"))))

# Film2Media online catalog (search, archive browsing, post pages). The catalog
# feeds the apps' Online hub; download links are handed to aria2, never fetched
# by NEXUS itself.
FILM2MEDIA_BASE = _env("NEXUS_FILM2MEDIA_BASE", "https://f2mc.top").rstrip("/")
FILM2MEDIA_MIRRORS = [m.rstrip("/") for m in _env(
    "NEXUS_FILM2MEDIA_MIRRORS",
    "https://f2mc.top,https://www.f2mkadr.top,https://www.myf2ms.top,https://myf2ms.top",
).split(",") if m.strip()]
FILM2MEDIA_TIMEOUT_S = max(3, min(60, int(_env("NEXUS_FILM2MEDIA_TIMEOUT_S", "20"))))
FILM2MEDIA_USER_AGENT = _env(
    "NEXUS_FILM2MEDIA_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# Artwork auto-enrichment. After every scan, titles without poster art are
# looked up on TMDB (when NEXUS_TMDB_API_KEY is set) and fall back to the
# Film2Media catalog image, so a fresh library never shows blank covers.
CINEMA_AUTO_ENRICH = _flag("NEXUS_CINEMA_AUTO_ENRICH", "1")
CINEMA_ENRICH_FALLBACK_F2M = _flag("NEXUS_CINEMA_ENRICH_FALLBACK_F2M", "1")
CINEMA_ENRICH_INTERVAL_S = max(0.2, float(_env("NEXUS_CINEMA_ENRICH_INTERVAL_S", "0.6")))

# Persian music (Radio Javan public JSON API - no key required, reachable from
# Iranian ISPs). Streams are HLS links resolved per track.
MUSIC_API_BASE = _env("NEXUS_MUSIC_API_BASE", "https://rj-deskcloud.com/api2").rstrip("/")
MUSIC_TIMEOUT_S = max(3, min(30, int(_env("NEXUS_MUSIC_TIMEOUT_S", "12"))))
MUSIC_USER_AGENT = _env(
    "NEXUS_MUSIC_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) RadioJavan/5.2.0 Chrome/130.0.6723.118 Electron/33.2.0 Safari/537.36")

# Online subtitle providers. Keys live only on the server; the apps never see them.
# OpenSubtitles (https://www.opensubtitles.com) and Subdl (https://subdl.com).
OPENSUBTITLES_API_KEY = _env("NEXUS_OPENSUBTITLES_API_KEY", "")
OPENSUBTITLES_BASE = _env("NEXUS_OPENSUBTITLES_BASE", "https://api.opensubtitles.com/api/v1").rstrip("/")
OPENSUBTITLES_USER_AGENT = _env("NEXUS_OPENSUBTITLES_UA", "NEXUS-Cinema v1.2")
SUBDL_API_KEY = _env("NEXUS_SUBDL_API_KEY", "")
SUBDL_BASE = _env("NEXUS_SUBDL_BASE", "https://api.subdl.com/api/v1").rstrip("/")
SUBDL_DOWNLOAD_BASE = _env("NEXUS_SUBDL_DOWNLOAD_BASE", "https://dl.subdl.com").rstrip("/")
CINEMA_SUBTITLE_DIR = DATA_DIR / "cinema" / "subtitles"

FFPROBE_BIN = _env("NEXUS_FFPROBE", "/usr/bin/ffprobe")

