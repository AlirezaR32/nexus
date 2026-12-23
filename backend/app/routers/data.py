"""Data routers: storage (disks/top/samba/jellyfin) and web file manager."""
from __future__ import annotations

import asyncio
import contextlib
import os
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .. import config, security
from ..adapters import files as files_adapter
from ..adapters import storage
from ..audit import audit_action

router = APIRouter(prefix="/api", dependencies=[Depends(security.current_user)])

# ---------- storage ----------

@router.get("/storage/disks")
def storage_disks():
    return storage.disks()


@router.get("/storage/top")
def storage_top(path: str = "/home", depth: int = 1):
    return storage.top_consumers(path, depth)


@router.get("/storage/samba")
def storage_samba():
    return storage.samba()


@router.get("/storage/jellyfin")
def storage_jellyfin():
    return storage.jellyfin()


# ---------- files ----------

@router.get("/files/roots")
def files_roots():
    return {"roots": files_adapter.config.FILE_ROOTS,
            "trash": str(files_adapter.config.TRASH_DIR)}


def _p(path: str) -> str:
    try:
        return urllib.parse.unquote(path)
    except Exception as e:
        raise HTTPException(400, "bad path encoding") from e


@router.get("/files/list")
def files_list(path: str):
    return files_adapter.list_dir(_p(path))


@router.get("/files/preview")
def files_preview(path: str):
    return files_adapter.preview(_p(path))


@router.get("/files/download")
def files_download(path: str, request: Request,
                   user=Depends(security.current_user)):
    rp = files_adapter._resolve(_p(path))
    files_adapter._check_secret(rp)
    import os
    if not os.path.isfile(rp):
        raise HTTPException(404, "Not a regular file")
    audit_action(request, "files.download", target=rp[:256])
    if files_adapter.can_download(rp):
        return FileResponse(rp, filename=os.path.basename(rp))
    # service user cannot read it — privileged helper (1 MiB cap, honest error)
    data, via = files_adapter.download_bytes(rp)
    from fastapi.responses import Response
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition":
                             f'attachment; filename="{os.path.basename(rp)}"'})


class PathIn(BaseModel):
    path: str


class RenameIn(PathIn):
    new_name: str = Field(min_length=1, max_length=255)


class TransferIn(PathIn):
    dest_dir: str = Field(min_length=1, max_length=4096)


class ChmodIn(PathIn):
    mode: str = Field(pattern=r"^[0-7]{3,4}$")


@router.post("/files/mkdir")
def files_mkdir(body: PathIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.mkdir(_p(body.path))
    audit_action(request, "files.mkdir", target=out["path"][:256])
    return out


@router.post("/files/rename")
def files_rename(body: RenameIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.rename(_p(body.path), body.new_name)
    audit_action(request, "files.rename", target=out["new_path"][:256])
    return out


@router.post("/files/delete")
def files_delete(body: PathIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.delete(_p(body.path))
    audit_action(request, "files.delete", target=out["trash_path"][:256])
    return out


@router.post("/files/chmod")
def files_chmod(body: ChmodIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.chmod(_p(body.path), body.mode)
    audit_action(request, "files.chmod", target=out["path"][:256], detail=body.mode)
    return out


@router.post("/files/copy")
def files_copy(body: TransferIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.copy(_p(body.path), _p(body.dest_dir))
    audit_action(request, "files.copy", target=out["path"][:256])
    return out


@router.post("/files/move")
def files_move(body: TransferIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.move(_p(body.path), _p(body.dest_dir))
    if not out.get("unchanged"):
        audit_action(request, "files.move", target=out["path"][:256])
    return out


_RANGE_CHUNK = 256 * 1024


def _stream(fp, start: int, end: int):
    fp.seek(start)
    left = end - start + 1
    try:
        while left > 0:
            data = fp.read(min(_RANGE_CHUNK, left))
            if not data:
                break
            left -= len(data)
            yield data
    finally:
        fp.close()


@router.get("/files/raw")
def files_raw(path: str, request: Request):
    """Inline bytes for the image/video/audio player, with HTTP Range support so
    video seeking works. Same jail + secret-file rules as every other file call."""
    rp = files_adapter._resolve(_p(path))
    files_adapter._check_secret(rp)
    if not os.path.isfile(rp):
        raise HTTPException(404, "Not a regular file")
    size = os.path.getsize(rp)
    ctype = files_adapter.media_type(rp)
    try:
        fp = open(rp, "rb")
    except OSError as e:
        raise HTTPException(403, f"Read refused: {e}") from e

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": f"inline; filename*=UTF-8''{urllib.parse.quote(os.path.basename(rp))}",
        "X-Content-Type-Options": "nosniff",
    }
    if ctype == "image/svg+xml":
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"

    start, end, status = 0, size - 1, 200
    rng = (request.headers.get("range") or "").strip()
    if rng.startswith("bytes=") and size > 0:
        spec = rng[6:].split(",", 1)[0].strip()
        a, _, b = spec.partition("-")
        try:
            if not a:
                length = int(b)
                start = max(0, size - length)
            else:
                start = int(a)
                end = int(b) if b else size - 1
        except ValueError:
            start, end = 0, size - 1
        if start >= size or start > end:
            fp.close()
            return Response(status_code=416,
                            headers={"Content-Range": f"bytes */{size}"})
        end = min(end, size - 1)
        status = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"

    headers["Content-Length"] = str(max(0, end - start + 1))
    return StreamingResponse(_stream(fp, start, end), status_code=status,
                             media_type=ctype, headers=headers)


@router.get("/files/stream")
async def files_stream(path: str, request: Request, t: float = 0):
    """Remux a container the browser cannot play (MKV/AVI/TS…) into fragmented MP4
    without re-encoding — codecs are copied, so this is I/O bound, not CPU bound.
    Seeking works only inside the already-buffered range; the direct endpoint is
    used for MP4/WebM, where the browser seeks natively via HTTP Range."""
    rp = files_adapter._resolve(_p(path))
    files_adapter._check_secret(rp)
    if not os.path.isfile(rp):
        raise HTTPException(404, "Not a regular file")
    ff = _ffmpeg()
    if not ff:
        raise HTTPException(501, "ffmpeg is not available on this host — download the file instead")
    start = max(0.0, min(float(t or 0), 86400.0))
    args = [ff, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", rp, "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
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
                chunk = await out.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            # Starlette cancels this generator on client disconnect, so a closed
            # player tab never leaves an orphan remux behind.
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                with contextlib.suppress(Exception):
                    await proc.wait()

    audit_action(request, "files.stream", target=rp[:256])
    return StreamingResponse(gen(), media_type="video/mp4",
                             headers={"Accept-Ranges": "none", "Cache-Control": "no-store"})


def _ffmpeg() -> str | None:
    for cand in (config.FFMPEG_BIN, "/usr/lib/jellyfin-ffmpeg/ffmpeg", "/usr/bin/ffmpeg"):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


@router.post("/files/upload")
def files_upload(path: str, file: UploadFile, request: Request):
    security.require_same_origin(request)
    def chunks():
        while True:
            data = file.file.read(1024 * 1024)
            if not data:
                break
            yield data
    out = files_adapter.upload_stream(_p(path), file.filename or "upload.bin", chunks())
    audit_action(request, "files.upload", target=out["path"][:256],
                 detail=f"{out['size']} bytes")
    return out
