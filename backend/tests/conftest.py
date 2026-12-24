"""Shared test fixtures for the Cinema backend suite.

The suite runs the real FastAPI app with a temporary SQLite database and a
temporary media root. `NEXUS_ALLOW_PUBLIC=1` is set because the Starlette test
client uses the non-private host "testclient".
"""
from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def workspace(tmp_path_factory):
    base = tmp_path_factory.mktemp("nexus")
    data = base / "data"
    media = base / "media"
    for p in (data, data / "cinema" / "posters", data / "cinema" / "backdrops",
              media / "Movies", media / "Series" / "Season 1"):
        p.mkdir(parents=True, exist_ok=True)
    env = {
        "NEXUS_DATA_DIR": str(data),
        "NEXUS_DB": str(data / "nexus.db"),
        "NEXUS_SECRET_FILE": str(data / "session.secret"),
        "NEXUS_KEY_FILE": str(data / "secrets.key"),
        "NEXUS_TRASH": str(data / "trash"),
        "NEXUS_BACKUPS": str(data / "backups"),
        "NEXUS_WORKSPACE": str(data / "workspace"),
        "NEXUS_CONFIG_DIR": str(data / "config"),
        "NEXUS_FILE_ROOTS": str(media),
        "NEXUS_CINEMA_ROOTS": str(media),
        "NEXUS_ALLOW_PUBLIC": "1",
        "NEXUS_ADMIN_PASSWORD": "test-admin-password",
        "NEXUS_CINEMA_ALLOW_REGISTRATION": "1",
        "NEXUS_CINEMA_SCAN_MIN_INTERVAL_S": "0",
        "NEXUS_CINEMA_AUTO_SCAN": "0",
        "NEXUS_CINEMA_HISTORY_MIN_POSITION_S": "1",
        "NEXUS_CINEMA_DOWNLOAD_DIR": str(media / "Downloads"),
        "NEXUS_FILM2MEDIA_BASE": "http://127.0.0.1:1",
        "NEXUS_FILM2MEDIA_MIRRORS": "",
        "NEXUS_TMDB_API_KEY": "",
        "NEXUS_JELLYFIN_API_KEY": "",
        "NEXUS_ARIA2_SECRET": "",
    }
    os.environ.update(env)
    return base


def _reset_modules():
    for name in list(sys.modules):
        if name.startswith("app.") or name == "app":
            del sys.modules[name]


@pytest.fixture(scope="session")
def app(workspace):
    _reset_modules()
    from app.main import app as fastapi_app
    return fastapi_app


@pytest.fixture(scope="session")
def client(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c


def _ffmpeg_available() -> bool:
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=10,
                       check=True)
        return True
    except Exception:
        return False


def make_video(path: Path, seconds: int = 2, size: int = 256 * 1024) -> Path:
    """Create a real, small, seekable MP4 so Range tests are honest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if _ffmpeg_available():
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"testsrc=size=160x90:rate=10:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(path),
        ], check=True, capture_output=True, timeout=60)
    else:
        # Deterministic pseudo-video: still a regular file with a stable size.
        path.write_bytes(b"\x00" * size)
    return path


@pytest.fixture(scope="session")
def media_files(workspace):
    media = workspace / "media"
    movie = make_video(media / "Movies" / "Inception.2010.1080p.BluRay.x264.mkv")
    movie2 = make_video(media / "Movies" / "The Dark Knight.2008.720p.mp4")
    episode = make_video(media / "Series" / "Season 1" / "Series.Name.S01E01.720p.mkv")
    (media / "Movies" / "Inception.2010.1080p.BluRay.x264.fa.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nسلام\n", encoding="utf-8")
    return {"movie": movie, "movie2": movie2, "episode": episode, "root": media}
