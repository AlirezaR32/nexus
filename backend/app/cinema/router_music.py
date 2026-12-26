"""Persian music endpoints (`/api/cinema/v1/music`).

Dual authentication: cinema bearer tokens (phone/TV/web-apps) or the NEXUS
administrator session cookie (admin web UI). Browsing is metadata-only; the
actual audio either streams straight from Radio Javan's CDN (Android, HLS) or
is remuxed by ffmpeg for the web `<audio>` element, which cannot play HLS
natively.
"""
from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from .. import rbac
from . import music
from .security import authenticate

router = APIRouter(prefix="/api/cinema/v1/music", tags=["cinema-music"])


def _dual_auth(request: Request):
    """Cinema token first, administrator cookie second."""
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        auth = authenticate(auth_header[7:].strip())
        if auth is not None:
            return auth
    try:
        rbac.viewer(request)
    except HTTPException:
        raise HTTPException(401, "Sign in to browse the music library")
    return None


@router.get("/status")
def music_status(_=Depends(_dual_auth)):
    return music.status()


@router.get("/search")
def music_search(q: str = Query(..., min_length=2, max_length=120),
                 _=Depends(_dual_auth)):
    return music.search(q)


@router.get("/trending")
def music_trending(_=Depends(_dual_auth)):
    return music.trending_searches()


@router.get("/songs/{track_id}")
def music_song(track_id: str, _=Depends(_dual_auth)):
    return music.song(track_id)


@router.get("/songs/{track_id}/hls")
def music_song_hls(track_id: str, request: Request,
                   _=Depends(_dual_auth)):
    """Playable URL for remote players. Radio Javan currently serves direct
    MP3 links, so the kind follows the actual URL instead of assuming HLS."""
    track = music.song(track_id)
    url = track["hls_url"]
    kind = track.get("audio_kind") or ("hls" if ".m3u8" in url.lower() else "direct")
    return {"id": track["id"], "title": f"{track['artist']} - {track['song']}",
            "artist": track["artist"], "song": track["song"],
            "url": url, "kind": kind,
            "thumbnail": track["thumbnail"],
            "duration_s": track.get("duration_s")}


@router.get("/songs/{track_id}/audio")
async def music_song_audio(track_id: str, _=Depends(_dual_auth)):
    """Fragmented MP4 remux for the web `<audio>` element (no HLS support)."""
    from .streaming import files_adapter_ffmpeg
    track = music.song(track_id)
    ff = files_adapter_ffmpeg()
    if not ff:
        raise HTTPException(501, "ffmpeg is not available on this host")
    args = [ff, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", track["hls_url"], "-vn", "-c:a", "copy",
            "-movflags", "frag_keyframe+empty_moov+default_base_moof",
            "-f", "mp4", "pipe:1"]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, stdin=asyncio.subprocess.DEVNULL)
    except OSError as e:
        raise HTTPException(500, f"ffmpeg failed to start: {e}") from e

    async def gen():
        try:
            out = proc.stdout
            if out is None:
                return
            while True:
                chunk = await out.read(256 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                with contextlib.suppress(Exception):
                    await proc.wait()

    return StreamingResponse(gen(), media_type="audio/mp4", headers={
        "Accept-Ranges": "none", "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})
