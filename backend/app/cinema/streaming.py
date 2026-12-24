"""Authenticated media streaming: HTTP Range, HEAD, subtitles and remux.

The path never comes from the client. Callers resolve a `CinemaMedia` row and
pass it here; the row's path is re-jailed and re-checked on every request.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import urllib.parse
from pathlib import Path

from fastapi import HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from .. import config
from ..adapters import files as files_adapter
from .library import path_allowed
from .models import CinemaMedia

CHUNK = 1024 * 1024


def resolve_media_file(row: CinemaMedia) -> str:
    if row.missing:
        raise HTTPException(410, "File is missing from disk — run a scan")
    real = os.path.realpath(row.path)
    if not path_allowed(real):
        raise HTTPException(403, "File is outside the cinema roots")
    files_adapter._check_secret(real)
    if not os.path.isfile(real):
        raise HTTPException(410, "File is missing from disk — run a scan")
    return real


def parse_range(header: str | None, size: int) -> tuple[int, int, int] | None:
    """Return (start, end, status) or None for an unsatisfiable range.

    Only the first byte range is honoured, which is what every browser and
    ExoPlayer sends. Multi-range responses would need multipart/byteranges and
    buy nothing for video seeking.
    """
    if not header:
        return (0, size - 1, 200) if size > 0 else (0, -1, 200)
    if not header.lower().startswith("bytes="):
        return None
    spec = header[6:].split(",", 1)[0].strip()
    if "-" not in spec:
        return None
    first, _, last = spec.partition("-")
    try:
        if first == "":
            suffix = int(last)
            if suffix <= 0:
                return None
            start = max(0, size - suffix)
            end = size - 1
        else:
            start = int(first)
            end = int(last) if last else size - 1
    except ValueError:
        return None
    if start < 0 or start >= size or end < start:
        return None
    return (start, min(end, size - 1), 206)


def _headers(real: str, start: int, end: int, status: int) -> dict:
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(max(0, end - start + 1)),
        "Content-Type": files_adapter.media_type(real),
        "Content-Disposition": "inline; filename*=UTF-8''" +
                               urllib.parse.quote(os.path.basename(real)),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
        "Content-Security-Policy": "sandbox; default-src 'none'; "
                                   "style-src 'unsafe-inline'",
    }
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{os.path.getsize(real)}"
    return headers


def _file_stream(fp, start: int, end: int):
    fp.seek(start)
    left = end - start + 1
    try:
        while left > 0:
            data = fp.read(min(CHUNK, left))
            if not data:
                break
            left -= len(data)
            yield data
    finally:
        fp.close()


def stream_response(row: CinemaMedia, request: Request,
                    head_only: bool = False) -> Response:
    real = resolve_media_file(row)
    size = os.path.getsize(real)
    rng = request.headers.get("range")
    parsed = parse_range(rng, size)
    if parsed is None:
        return Response(status_code=416, headers={
            "Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes",
            "Cache-Control": "no-store"}, media_type="application/json")
    start, end, status = parsed
    headers = _headers(real, start, end, status)
    if head_only or request.method == "HEAD":
        return Response(status_code=status, headers=headers, media_type=None)
    try:
        fp = open(real, "rb")
    except OSError as e:
        raise HTTPException(403, f"Read refused: {e}") from e
    return StreamingResponse(_file_stream(fp, start, end), status_code=status,
                             media_type=headers["Content-Type"], headers=headers)


def subtitle_response(row: CinemaMedia, index: int) -> Response:
    import json
    try:
        subs = json.loads(row.subtitles_json or "[]")
    except ValueError:
        subs = []
    if not (0 <= index < len(subs)):
        raise HTTPException(404, "Subtitle track not found")
    sub = subs[index]
    if sub.get("embedded"):
        raise HTTPException(409, "Embedded track: select it in the player; "
                                 "sidecar tracks are served over HTTP")
    path = sub.get("file")
    if not path:
        raise HTTPException(404, "Subtitle track not found")
    real = os.path.realpath(path)
    if not path_allowed(real):
        raise HTTPException(403, "Subtitle outside the cinema roots")
    files_adapter._check_secret(real)
    if not os.path.isfile(real):
        raise HTTPException(410, "Subtitle file is missing")
    ext = os.path.splitext(real)[1].lower()
    media_type = {".srt": "application/x-subrip", ".vtt": "text/vtt",
                  ".ass": "text/x-ssa", ".ssa": "text/x-ssa",
                  ".sub": "text/plain"}.get(ext, "text/plain")
    try:
        data = Path(real).read_bytes()
    except OSError as e:
        raise HTTPException(403, f"Read refused: {e}") from e
    return Response(content=data, media_type=media_type, headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def art_response(row: CinemaMedia, kind: str = "poster") -> Response:
    from .library import art_file
    path = art_file(row, kind)
    if not path:
        raise HTTPException(404, "No artwork")
    media_type = files_adapter.media_type(path)
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise HTTPException(403, f"Read refused: {e}") from e
    return Response(content=data, media_type=media_type, headers={
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff"})


async def remux_response(row: CinemaMedia, start_s: float = 0.0):
    """Remux a container the client cannot decode (AVI/TS/WMV) to fragmented
    MP4 without re-encoding. Codec copy keeps this I/O bound."""
    real = resolve_media_file(row)
    ff = files_adapter_ffmpeg()
    if not ff:
        raise HTTPException(501, "ffmpeg is not available on this host")
    start = max(0.0, min(float(start_s or 0), 86400.0))
    args = [ff, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", real, "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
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

    return StreamingResponse(gen(), media_type="video/mp4", headers={
        "Accept-Ranges": "none", "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})


def files_adapter_ffmpeg() -> str | None:
    for cand in (config.FFMPEG_BIN, "/usr/lib/jellyfin-ffmpeg/ffmpeg",
                 "/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None
