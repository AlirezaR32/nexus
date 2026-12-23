"""Web file manager — path-jailed to NEXUS_FILE_ROOTS, trash-delete, free-space
guard on upload, secret-file refusal."""
from __future__ import annotations

import mimetypes
import os
import re
import shutil
import stat as statmod
import subprocess
import time
import uuid

from fastapi import HTTPException

from .. import config, helper

SECRET_NAME_RE = re.compile(
    r"(^|/)(id_rsa|id_ed25519|id_ecdsa|id_dsa)(\.\w+)?$"
    r"|\.pem$|\.key$|\.p12$|\.pfx$|\.kdbx$|\.keystore$|\.env$"
    r"|(^|/)shadow$|authorized_keys$|known_hosts$|credentials",
    re.IGNORECASE)

def _resolve(path: str) -> str:
    if not path or not path.startswith("/") or "\x00" in path:
        raise HTTPException(400, "Invalid path")
    rp = os.path.realpath(path)
    if not any(rp == r or rp.startswith(r.rstrip("/") + "/") for r in config.FILE_ROOTS):
        raise HTTPException(403, "Path outside allowed roots")
    return rp

def _check_secret(name: str) -> None:
    if SECRET_NAME_RE.search(name):
        raise HTTPException(403,
                            "Refused: file looks like a credential/key — NEXUS never "
                            "serves secret-looking files through the web UI")

def free_bytes(path: str) -> int | None:
    try:
        return shutil.disk_usage(os.path.realpath(path) or "/").free
    except OSError:
        return None

def list_dir(path: str) -> dict:
    rp = _resolve(path)
    if not os.path.isdir(rp):
        raise HTTPException(404, "Not a directory")
    items = []
    try:
        entries = list(os.scandir(rp))
    except OSError as e:
        # Unreadable by the service user (e.g. 0700 home dirs) → privileged
        # helper listing, same roots, still logged. Honest error if it fails too.
        if config.PRIVILEGED:
            r = helper.files_list(rp)
            if r.rc == 0:
                import json as _json
                try:
                    d = _json.loads(r.out)
                    return {"path": rp, "root": _root_of(rp), "items": d["items"],
                            "free_bytes": d["free_bytes"], "total_bytes": d["total_bytes"],
                            "error": None, "via": "helper"}
                except (ValueError, KeyError):
                    pass
        return {"path": path, "root": _root_of(rp), "items": [],
                "free_bytes": free_bytes(rp), "total_bytes": None,
                "error": f"{e} — privileged listing {'also failed: ' + r.err.strip()[:200] if config.PRIVILEGED else 'needs the helper (NEXUS_PRIVILEGED=0)'}"}
    import pwd, grp
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
            m = st.st_mode
            kind = ("dir" if statmod.S_ISDIR(m) else
                    "symlink" if statmod.S_ISLNK(m) else
                    "file" if statmod.S_ISREG(m) else "other")
            try:
                owner = pwd.getpwuid(st.st_uid).pw_name
            except KeyError:
                owner = str(st.st_uid)
            try:
                group = grp.getgrgid(st.st_gid).gr_name
            except KeyError:
                group = str(st.st_gid)
            items.append({
                "name": e.name, "type": kind,
                "size": st.st_size if kind == "file" else 0,
                "mtime": int(st.st_mtime), "mode": statmod.filemode(m),
                "owner": owner, "group": group,
            })
        except OSError:
            continue
    items.sort(key=lambda x: (x["type"] != "dir", x["name"].lower()))
    total = None
    try:
        u = shutil.disk_usage(rp)
        total = u.total
    except OSError:
        pass
    return {"path": rp, "root": _root_of(rp), "items": items,
            "free_bytes": free_bytes(rp), "total_bytes": total, "error": None}

def _root_of(rp: str) -> str:
    for r in config.FILE_ROOTS:
        if rp == r or rp.startswith(r.rstrip("/") + "/"):
            return r
    return config.FILE_ROOTS[0]

def preview(path: str) -> dict:
    rp = _resolve(path)
    _check_secret(rp)
    if not os.path.isfile(rp):
        raise HTTPException(404, "Not a regular file")
    size = os.path.getsize(rp)
    try:
        with open(rp, "rb") as f:
            head = f.read(65536)
        via = "direct"
    except OSError as e:
        if not config.PRIVILEGED:
            raise HTTPException(403, f"Read refused: {e}") from e
        r = helper.files_read(rp)
        if r.rc != 0:
            raise HTTPException(403, f"Read refused: {e}; helper: {r.err.strip()[:200]}") from e
        head = r.out.encode("utf-8", "surrogateescape")[:65536]
        via = "helper"
    if b"\x00" in head:
        return {"path": path, "content": "", "truncated": False,
                "encoding": "binary-refused"}
    truncated = size > len(head)
    return {"path": path, "content": head.decode("utf-8", errors="replace"),
            "truncated": truncated, "encoding": "utf-8", "via": via}

def mkdir(path: str) -> dict:
    rp = _resolve(path)
    try:
        os.makedirs(rp, exist_ok=False)
        return {"ok": True, "path": rp, "via": "direct"}
    except FileExistsError as e:
        raise HTTPException(409, "Already exists") from e
    except PermissionError as e:
        if not config.PRIVILEGED:
            raise HTTPException(400, f"mkdir failed: {e}") from e
        r = helper.files_mkdir(rp)
        if r.rc != 0:
            raise HTTPException(400, f"mkdir failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "path": rp, "via": "helper"}
    except OSError as e:
        raise HTTPException(400, f"mkdir failed: {e}") from e

def rename(path: str, new_name: str) -> dict:
    rp = _resolve(path)
    if not new_name or "/" in new_name or "\x00" in new_name or new_name in (".", ".."):
        raise HTTPException(400, "Invalid new name")
    target = os.path.join(os.path.dirname(rp), new_name)
    _resolve(target)  # stays inside a root by construction, but be explicit
    try:
        os.rename(rp, target)
        return {"ok": True, "new_path": target, "via": "direct"}
    except PermissionError as e:
        if not config.PRIVILEGED:
            raise HTTPException(400, f"rename failed: {e}") from e
        r = helper.files_rename(rp, new_name)
        if r.rc != 0:
            raise HTTPException(400, f"rename failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "new_path": target, "via": "helper"}
    except OSError as e:
        raise HTTPException(400, f"rename failed: {e}") from e

def delete(path: str) -> dict:
    rp = _resolve(path)
    if rp in [os.path.realpath(r) for r in config.FILE_ROOTS]:
        raise HTTPException(403, "Refusing to delete a root itself")
    _check_secret(rp)
    try:
        trash_path = _direct_delete(rp)
        return {"ok": True, "trash_path": str(trash_path), "via": "direct"}
    except PermissionError as e:
        if not config.PRIVILEGED:
            raise HTTPException(400, f"delete failed: {e}") from e
        r = helper.files_delete(rp)
        if r.rc != 0:
            raise HTTPException(400, f"delete failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "trash_path": r.out.strip().replace("moved to trash: ", ""),
                "via": "helper"}
    except HTTPException:
        raise
    except OSError as e:
        raise HTTPException(400, f"delete failed: {e}") from e

def _direct_delete(rp: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    trash_name = f"{stamp}-{uuid.uuid4().hex[:6]}-{os.path.basename(rp)}"
    trash_path = config.TRASH_DIR / trash_name
    try:
        shutil.move(rp, str(trash_path))
    except OSError as e:
        if "Invalid cross-device link" in str(e) or getattr(e, "errno", None) == 18:
            try:
                if os.path.isdir(rp) and not os.path.islink(rp):
                    shutil.copytree(rp, str(trash_path), symlinks=True)
                    shutil.rmtree(rp)
                else:
                    shutil.copy2(rp, str(trash_path))
                    os.unlink(rp)
            except OSError as e2:
                raise OSError(f"delete failed: {e2}") from e2
        else:
            raise
    return trash_path

def chmod(path: str, mode: str) -> dict:
    rp = _resolve(path)
    try:
        m = int(mode, 8)
        if not 0 <= m <= 0o7777:
            raise ValueError
    except (ValueError, TypeError) as e:
        raise HTTPException(400, "mode must be octal, e.g. 644") from e
    try:
        os.chmod(rp, m)
        return {"ok": True, "path": rp, "mode": mode, "via": "direct"}
    except PermissionError as e:
        if not config.PRIVILEGED:
            raise HTTPException(400, f"chmod failed: {e}") from e
        r = helper.files_chmod(rp, mode)
        if r.rc != 0:
            raise HTTPException(400, f"chmod failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "path": rp, "mode": mode, "via": "helper"}
    except OSError as e:
        raise HTTPException(400, f"chmod failed: {e}") from e

def upload_stream(path: str, filename: str, chunks) -> dict:
    """chunks: iterator of bytes (from UploadFile). Direct write when possible,
    privileged helper (bytes-safe stdin) when the service user lacks rights."""
    rp = _resolve(path)
    if not os.path.isdir(rp):
        raise HTTPException(404, "Target directory does not exist")
    _check_secret(filename)
    free = free_bytes(rp)
    if free is not None and free < config.UPLOAD_MIN_FREE_BYTES:
        raise HTTPException(507, f"Insufficient free space on target filesystem "
                                 f"({free / 2**20:.0f} MiB free, guard {config.UPLOAD_MIN_FREE_BYTES // 2**20} MiB)")
    safe_name = os.path.basename(filename) or "upload.bin"
    dest = os.path.join(rp, safe_name)
    size = 0
    tmp = None
    try:
        tmp = os.path.join(rp, f".nexus-upload-{uuid.uuid4().hex}.tmp")
        with open(tmp, "wb") as out:
            for chunk in chunks:
                size += out.write(chunk)
        os.replace(tmp, dest)
        return {"ok": True, "path": dest, "size": size, "via": "direct"}
    except PermissionError as e:
        if not config.PRIVILEGED:
            raise HTTPException(400, f"upload failed: {e}") from e
        data = b"".join(chunks)
        r = helper.files_write(dest, data)
        if r.rc != 0:
            raise HTTPException(400, f"upload failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "path": dest, "size": len(data), "via": "helper"}
    except OSError as e:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise HTTPException(400, f"upload failed: {e}") from e

def can_download(rp: str) -> bool:
    """True if the service user can read the file directly (FileResponse path)."""
    try:
        with open(rp, "rb"):
            return True
    except OSError:
        return False

# ---------------------------------------------------------------------------
# v1.0.2 — copy / move / inline media types
# ---------------------------------------------------------------------------

TYPE_OVERRIDES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif",
    ".bmp": "image/bmp", ".ico": "image/x-icon", ".heic": "image/heic",
    ".svg": "image/svg+xml",
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
    ".webm": "video/webm", ".ogv": "video/ogg", ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo", ".mpg": "video/mpeg", ".mpeg": "video/mpeg",
    ".ts": "video/mp2t", ".flv": "video/x-flv", ".3gp": "video/3gpp",
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
    ".flac": "audio/flac", ".ogg": "audio/ogg", ".oga": "audio/ogg",
    ".opus": "audio/ogg", ".wav": "audio/wav", ".wma": "audio/x-ms-wma",
    ".srt": "text/plain; charset=utf-8", ".vtt": "text/vtt",
    ".txt": "text/plain; charset=utf-8", ".log": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8", ".json": "application/json",
}

def media_type(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in TYPE_OVERRIDES:
        return TYPE_OVERRIDES[ext]
    mt, _ = mimetypes.guess_type(path)
    return mt or "application/octet-stream"

def is_inline_media(path: str) -> bool:
    mt = media_type(path)
    return mt.startswith(("image/", "video/", "audio/"))

def _unique_target(dest_dir: str, name: str, label: str | None) -> str:
    """Never clobber: `name (copy).ext`, then `name (copy 2).ext` (or `(2)` for moves)."""
    target = os.path.join(dest_dir, name)
    if not os.path.lexists(target):
        return target
    stem, ext = os.path.splitext(name)
    for i in range(2, 100):
        if label == "copy":
            suffix = " (copy)" if i == 2 else f" (copy {i})"
        else:
            suffix = f" ({i})"
        cand = os.path.join(dest_dir, f"{stem}{suffix}{ext}")
        if not os.path.lexists(cand):
            return cand
    raise HTTPException(409, "Too many items with the same name — rename one first")

def _copy_direct(src: str, target: str) -> None:
    if os.path.islink(src):
        os.symlink(os.readlink(src), target)
    elif os.path.isdir(src):
        shutil.copytree(src, target, symlinks=True)
    else:
        shutil.copy2(src, target)

def _drop_path(p: str) -> None:
    try:
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p)
        else:
            os.unlink(p)
    except OSError:
        pass

def copy(path: str, dest_dir: str) -> dict:
    src = _resolve(path)
    dst = _resolve(dest_dir)
    if not os.path.isdir(dst):
        raise HTTPException(404, "Destination is not a directory")
    if not os.path.lexists(src):
        raise HTTPException(404, "Source does not exist")
    if dst == src or dst.startswith(src.rstrip("/") + "/"):
        raise HTTPException(400, "Cannot copy a directory into itself")
    _check_secret(src)
    target = _unique_target(dst, os.path.basename(src.rstrip("/")), "copy")
    try:
        _copy_direct(src, target)
        return {"ok": True, "path": target, "via": "direct"}
    except PermissionError as e:
        _drop_path(target)
        if not config.PRIVILEGED:
            raise HTTPException(400, f"copy failed: {e}") from e
        r = helper.files_copy(src, target)
        if r.rc != 0:
            raise HTTPException(400, f"copy failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "path": target, "via": "helper"}
    except OSError as e:
        _drop_path(target)
        raise HTTPException(400, f"copy failed: {e}") from e

def move(path: str, dest_dir: str) -> dict:
    src = _resolve(path)
    dst = _resolve(dest_dir)
    if not os.path.isdir(dst):
        raise HTTPException(404, "Destination is not a directory")
    if not os.path.lexists(src):
        raise HTTPException(404, "Source does not exist")
    if dst == src or dst.startswith(src.rstrip("/") + "/"):
        raise HTTPException(400, "Cannot move a directory into itself")
    if os.path.dirname(src) == dst:
        return {"ok": True, "path": src, "unchanged": True, "via": "direct"}
    _check_secret(src)
    target = _unique_target(dst, os.path.basename(src.rstrip("/")), None)
    try:
        os.rename(src, target)
        return {"ok": True, "path": target, "via": "direct"}
    except PermissionError as e:
        if not config.PRIVILEGED:
            raise HTTPException(400, f"move failed: {e}") from e
        r = helper.files_move(src, target)
        if r.rc != 0:
            raise HTTPException(400, f"move failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "path": target, "via": "helper"}
    except OSError as e:
        raise HTTPException(400, f"move failed: {e}") from e

def download_bytes(rp: str) -> tuple[bytes, str]:
    """Privileged fallback for downloads — capped at 1 MiB by the helper."""
    r = helper.files_read(rp)
    if r.rc != 0:
        raise HTTPException(403, f"Download refused: {r.err.strip()[:200]} "
                                 f"(privileged reader caps at 1 MiB)")
    return r.out.encode("utf-8", "surrogateescape"), "helper"
