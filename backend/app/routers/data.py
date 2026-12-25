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


class WriteIn(BaseModel):
    path: str
    content: str = Field(max_length=9 * 1024 * 1024)


@router.post("/files/write")
def files_write(body: WriteIn, request: Request):
    """Save a text file edited in the Files 2.0 web editor."""
    security.require_same_origin(request)
    out = files_adapter.write_text(_p(body.path), body.content)
    audit_action(request, "files.write", target=out["path"][:256],
                 detail=f"{out['size']} bytes via {out['via']}")
    return out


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


class TransferJobIn(BaseModel):
    op: str = Field(pattern=r"^(copy|move)$")
    paths: list[str] = Field(min_length=1, max_length=100)
    dest_dir: str = Field(min_length=1, max_length=4096)


@router.post("/files/transfer")
def files_transfer_start(body: TransferJobIn, request: Request):
    """Start a copy/move job and return its id; poll /files/transfer/{id}
    for percent progress. Used by the Files page for every copy and move."""
    security.require_same_origin(request)
    user = getattr(request.state, "username", "")
    return files_adapter.start_transfer(body.op, [_p(p) for p in body.paths],
                                        _p(body.dest_dir), user=user)


@router.get("/files/transfer/{job_id}")
def files_transfer_status(job_id: str):
    return files_adapter.get_transfer_job(job_id)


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


# ---------------------------------------------------------------------------
# v1.3 — file manager 2.0: search, categories, recent, analyser, thumbnails,
# zip/extract, batch ops, trash management. Same jail + secret rules as above.
# ---------------------------------------------------------------------------

@router.get("/files/search")
def files_search(path: str, q: str, limit: int = 200):
    return files_adapter.search(_p(path), q, limit)


@router.get("/files/categories")
def files_categories(path: str):
    return files_adapter.categories(_p(path))


@router.get("/files/recent")
def files_recent(path: str, limit: int = 30):
    return files_adapter.recent(_p(path), limit)


@router.get("/files/category")
def files_category(path: str, cat: str, limit: int = 200):
    return files_adapter.category_list(_p(path), cat, limit)


@router.get("/files/analyze")
def files_analyze(path: str, top: int = 24):
    return files_adapter.analyze(_p(path), top)


@router.get("/files/thumb")
def files_thumb(path: str, size: int = 320):
    data, ctype = files_adapter.thumbnail(_p(path), size)
    return Response(content=data, media_type=ctype,
                    headers={"Cache-Control": "private, max-age=86400"})


class CompressIn(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=100)
    name: str = Field(default="", max_length=255)


class ExtractIn(BaseModel):
    path: str
    dest_dir: str


class BatchIn(BaseModel):
    op: str = Field(pattern=r"^(copy|move|delete)$")
    paths: list[str] = Field(min_length=1, max_length=100)
    dest_dir: str | None = None


class TrashRestoreIn(BaseModel):
    name: str = Field(min_length=1, max_length=1024)
    dest_dir: str


class TrashNameIn(BaseModel):
    name: str = Field(min_length=1, max_length=1024)


@router.post("/files/compress")
def files_compress(body: CompressIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.compress([_p(p) for p in body.paths], body.name)
    audit_action(request, "files.compress", target=out["path"][:256],
                 detail=f"{len(body.paths)} items")
    return out


@router.post("/files/extract")
def files_extract(body: ExtractIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.extract(_p(body.path), _p(body.dest_dir))
    audit_action(request, "files.extract", target=out["dest"][:256],
                 detail=f"{out['extracted']} files")
    return out


@router.post("/files/batch")
def files_batch(body: BatchIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.batch(body.op, [_p(p) for p in body.paths],
                              _p(body.dest_dir) if body.dest_dir else None)
    audit_action(request, f"files.batch_{body.op}",
                 detail=f"{out['done']}/{out['total']} ok")
    return out


@router.get("/files/trash")
def files_trash_list():
    return files_adapter.trash_list()


@router.post("/files/trash/restore")
def files_trash_restore(body: TrashRestoreIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.trash_restore(_p(body.name), _p(body.dest_dir))
    audit_action(request, "files.trash_restore", target=out["path"][:256])
    return out


@router.post("/files/trash/delete")
def files_trash_delete(body: TrashNameIn, request: Request):
    security.require_same_origin(request)
    out = files_adapter.trash_delete(_p(body.name))
    audit_action(request, "files.trash_delete", target=body.name[:256])
    return out


@router.post("/files/trash/empty")
def files_trash_empty(request: Request):
    security.require_same_origin(request)
    out = files_adapter.trash_empty()
    audit_action(request, "files.trash_empty", detail=f"{out['removed']} items")
    return out
