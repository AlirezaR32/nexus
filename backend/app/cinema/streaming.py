"""Authenticated media streaming: HTTP Range, HEAD, subtitles and remux.

The path never comes from the client. Callers resolve a `CinemaMedia` row and
pass it here; the row's path is re-jailed and re-checked on every request.
"""
from __future__ import annotations

import asyncio
import contextlib
import html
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
        return placeholder_art_response(row, kind)
    media_type = files_adapter.media_type(path)
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise HTTPException(403, f"Read refused: {e}") from e
    return Response(content=data, media_type=media_type, headers={
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff"})


# Deterministic pastel gradients for poster/backdrop placeholders so a library
# without artwork still looks curated instead of full of broken images.
_PLACEHOLDER_PALETTES = [
    ("#1f2a44", "#3b4f7a"), ("#12312b", "#1f5c4d"), ("#31134a", "#55307c"),
    ("#43170e", "#7a3b26"), ("#0f3038", "#20555f"), ("#38173c", "#6b2f72"),
]


def placeholder_art_response(row: CinemaMedia, kind: str = "poster") -> Response:
    """An inline SVG fallback (title + year) when no artwork is available."""
    title = (row.title or "?").strip()
    year = str(row.year or "")
    label = html.escape(title[:28], quote=True)
    year = html.escape(year, quote=True)
    hue = (row.id or 0) % len(_PLACEHOLDER_PALETTES)
    top, bottom = _PLACEHOLDER_PALETTES[hue]
    width, height = (1280, 720) if kind == "backdrop" else (500, 750)
    font = 64 if kind == "backdrop" else 42
    svg = (
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' "
        f"viewBox='0 0 {width} {height}'>"
        f"<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
        f"<stop offset='0' stop-color='{top}'/>"
        f"<stop offset='1' stop-color='{bottom}'/></linearGradient></defs>"
        f"<rect width='{width}' height='{height}' fill='url(#g)'/>"
        f"<rect x='0' y='{height - 170}' width='{width}' height='170' fill='rgba(0,0,0,0.35)'/>"
        f"<text x='50%' y='{height - 100}' text-anchor='middle' "
        f"font-family='sans-serif' font-size='{font}' fill='#f4f6fb' "
        f"textLength='{width - 100}' lengthAdjust='spacingAndGlyphs'>{label}</text>"
        + (f"<text x='50%' y='{height - 50}' text-anchor='middle' "
           f"font-family='sans-serif' font-size='{font // 2}' fill='#9fb2d8'>{year}</text>"
           if year else "")
        + "</svg>")
    return Response(content=svg.encode("utf-8"), media_type="image/svg+xml",
                    headers={"Cache-Control": "private, max-age=600",
                             "X-Content-Type-Options": "nosniff"})


def online_stream_response(session: "CinemaSessionRow", request: Request,
                           head_only: bool = False) -> Response:
    """Relay an online session's upstream stream through the server.

    Devices (especially TVs) cannot always reach foreign file hosts directly -
    the NEXUS host usually can, and if it cannot either the same error is
    surfaced as an HTTP status instead of a dead player. Range requests pass
    through so seeking works exactly like a direct stream.
    """
    from . import explorer
    url = session.online_url or ""
    if not url:
        raise HTTPException(404, "This session is not an online stream")
    range_header = request.headers.get("Range")
    try:
        upstream = explorer.open_stream(url, range_header)
    except HTTPException:
        raise
    except Exception as e:  # never leak a bare traceback into the player
        raise HTTPException(502, f"Upstream stream failed: {e}") from e

    headers = {
        "Accept-Ranges": "bytes" if upstream.accepts_ranges or upstream.status == 206 else "none",
        "Cache-Control": "no-store",
        "Content-Type": upstream.content_type,
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'; media-src 'self';",
    }
    content_range = upstream.content_range()
    if content_range:
        headers["Content-Range"] = content_range
    length = upstream.content_length
    if length:
        headers["Content-Length"] = str(length)
    status = upstream.status if upstream.status in (200, 206) else (206 if content_range else 200)

    if head_only:
        upstream.close()
        return Response(status_code=status, headers=headers)

    def relay():
        try:
            for chunk in upstream.iter_chunks(CHUNK):
                yield chunk
        finally:
            upstream.close()

    return StreamingResponse(relay(), status_code=status, headers=headers)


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
