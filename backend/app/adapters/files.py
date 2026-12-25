"""Web file manager — path-jailed to NEXUS_FILE_ROOTS, trash-delete, free-space
guard on upload, secret-file refusal."""
from __future__ import annotations

import fnmatch
import hashlib
import io
import mimetypes
import os
import re
import shutil
import stat as statmod
import subprocess
import time
import uuid
import zipfile
from pathlib import Path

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


def write_text(path: str, content: str) -> dict:
    """Save a text file edited in the web UI (Files 2.0 editor).

    Same jail rules as everything else: path must resolve inside FILE_ROOTS,
    secrets stay refused, and the write is atomic (tmp file + os.replace) so a
    failed save never truncates the original. Privileged helper fallback when
    the service user lacks rights, mirroring upload_stream().
    """
    rp = _resolve(path)
    _check_secret(rp)
    data = content.encode("utf-8")
    if len(data) > config.EDIT_MAX_BYTES:
        raise HTTPException(413, f"Text too large to save "
                                 f"(cap {config.EDIT_MAX_BYTES // 2**20} MiB)")
    free = free_bytes(rp)
    if free is not None and free < config.UPLOAD_MIN_FREE_BYTES:
        raise HTTPException(507, f"Insufficient free space "
                                 f"({free / 2**20:.0f} MiB free)")
    tmp = os.path.join(os.path.dirname(rp) or "/",
                       f".nexus-edit-{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "wb") as out:
            out.write(data)
        os.replace(tmp, rp)
        return {"ok": True, "path": rp, "size": len(data), "via": "direct"}
    except PermissionError as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        if not config.PRIVILEGED:
            raise HTTPException(400, f"save failed: {e}") from e
        r = helper.files_write(rp, data)
        if r.rc != 0:
            raise HTTPException(400, f"save failed: {r.err.strip()[:200]}") from e
        return {"ok": True, "path": rp, "size": len(data), "via": "helper"}
    except OSError as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise HTTPException(400, f"save failed: {e}") from e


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


# ---------------------------------------------------------------------------
# v1.3 — file manager 2.0: search, categories, recent, analyzer, zip, batch,
# trash management, thumbnails. Every walk is time/entry-budgeted so a huge
# tree can never pin the API; results always say how far the scan got.
# ---------------------------------------------------------------------------

import fnmatch
import hashlib

SCAN_TIME_BUDGET = 5.0          # seconds per bounded walk
SEARCH_TIME_BUDGET = 4.0
SCAN_MAX_ENTRIES = 60_000       # hard cap on os.walk iterations

IMG_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".bmp", ".ico", ".heic", ".svg", ".tiff", ".tif"}
VID_EXTS = {".mp4", ".m4v", ".mkv", ".avi", ".mov", ".webm", ".mpg", ".mpeg", ".ts", ".flv", ".wmv", ".ogv", ".3gp"}
AUD_EXTS = {".mp3", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus", ".wav", ".wma", ".mid"}
DOC_EXTS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp",
            ".txt", ".md", ".rtf", ".csv", ".log", ".epub", ".json", ".xml", ".yaml", ".yml", ".html"}
ARC_EXTS = {".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar", ".tgz", ".tbz2", ".zst", ".iso", ".apk", ".deb"}

CAT_MAP = [("images", IMG_EXTS), ("videos", VID_EXTS), ("audio", AUD_EXTS),
           ("documents", DOC_EXTS), ("archives", ARC_EXTS)]


def _classify(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    for cat, exts in CAT_MAP:
        if ext in exts:
            return cat
    return "other"


def _bounded_walk(root: str, budget_s: float, max_entries: int = SCAN_MAX_ENTRIES):
    """Yield (dirpath, name, is_dir) for everything under root within budget.
    Symlink dirs are never followed (no loops, no escapes). Callers stop when
    they see (None, None, None)."""
    deadline = time.monotonic() + budget_s
    scanned = 0
    for cur, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(cur, d))]
        for name in dirs:
            scanned += 1
            yield cur, name, True, deadline
        for name in files:
            scanned += 1
            yield cur, name, False, deadline
        if scanned > max_entries or time.monotonic() > deadline:
            break
    yield None, None, None, deadline  # end marker


def search(path: str, query: str, limit: int = 200) -> dict:
    rp = _resolve(path)
    q = (query or "").strip().lower()
    if not q:
        raise HTTPException(400, "Empty search query")
    limit = max(1, min(int(limit), 500))
    results, truncated, scanned = [], False, 0
    deadline = time.monotonic() + SEARCH_TIME_BUDGET
    for cur, name, is_dir, _ in _bounded_walk(rp, SEARCH_TIME_BUDGET):
        scanned += 1
        if name is None or cur is None:
            break
        if scanned > SCAN_MAX_ENTRIES or time.monotonic() > deadline:
            truncated = True
            break
        if q not in name.lower() and not fnmatch.fnmatch(name.lower(), f"*{q}*"):
            continue
        full = os.path.join(cur, name)
        try:
            st = os.stat(full, follow_symlinks=False)
        except OSError:
            continue
        results.append({"name": name, "path": full, "dir": bool(is_dir),
                        "size": st.st_size if not is_dir else 0, "mtime": int(st.st_mtime)})
        if len(results) >= limit:
            truncated = True
            break
    return {"root": rp, "query": query, "results": results,
            "truncated": truncated, "scanned": scanned}


def categories(path: str) -> dict:
    rp = _resolve(path)
    cats = {c: {"count": 0, "size": 0} for c, _ in CAT_MAP}
    cats["other"] = {"count": 0, "size": 0}
    cats["folders"] = {"count": 0, "size": 0}
    scanned, truncated = 0, False
    deadline = time.monotonic() + SCAN_TIME_BUDGET
    for cur, name, is_dir, _ in _bounded_walk(rp, SCAN_TIME_BUDGET):
        if name is None or cur is None:
            break
        scanned += 1
        if scanned > SCAN_MAX_ENTRIES or time.monotonic() > deadline:
            truncated = True
            break
        if is_dir:
            cats["folders"]["count"] += 1
            continue
        cat = _classify(name)
        try:
            sz = os.stat(os.path.join(cur, name), follow_symlinks=False).st_size
        except OSError:
            sz = 0
        cats[cat]["count"] += 1
        cats[cat]["size"] += sz
    return {"root": rp, "categories": cats, "truncated": truncated, "scanned": scanned}


def recent(path: str, limit: int = 30) -> dict:
    rp = _resolve(path)
    limit = max(1, min(int(limit), 100))
    files, truncated, scanned = [], False, 0
    deadline = time.monotonic() + SCAN_TIME_BUDGET
    for cur, name, is_dir, _ in _bounded_walk(rp, SCAN_TIME_BUDGET):
        if name is None or cur is None:
            break
        scanned += 1
        if scanned > SCAN_MAX_ENTRIES or time.monotonic() > deadline:
            truncated = True
            break
        if is_dir:
            continue
        try:
            st = os.stat(os.path.join(cur, name), follow_symlinks=False)
        except OSError:
            continue
        files.append({"name": name, "path": os.path.join(cur, name),
                      "size": st.st_size, "mtime": int(st.st_mtime), "category": _classify(name)})
    files.sort(key=lambda x: -x["mtime"])
    return {"root": rp, "files": files[:limit], "total_seen": len(files),
            "truncated": truncated or len(files) > limit, "scanned": scanned}


def category_list(path: str, cat: str, limit: int = 200) -> dict:
    """All files of one category (images/videos/audio/documents/archives/other)
    under path — the Files page category views are built on this."""
    rp = _resolve(path)
    valid = {c for c, _ in CAT_MAP} | {"other"}
    if cat not in valid:
        raise HTTPException(400, f"Unknown category: {cat}")
    limit = max(1, min(int(limit), 500))
    files, truncated, scanned = [], False, 0
    deadline = time.monotonic() + SCAN_TIME_BUDGET
    for cur, name, is_dir, _ in _bounded_walk(rp, SCAN_TIME_BUDGET):
        if name is None or cur is None:
            break
        scanned += 1
        if scanned > SCAN_MAX_ENTRIES or time.monotonic() > deadline:
            truncated = True
            break
        if is_dir or _classify(name) != cat:
            continue
        try:
            st = os.stat(os.path.join(cur, name), follow_symlinks=False)
        except OSError:
            continue
        files.append({"name": name, "path": os.path.join(cur, name),
                      "size": st.st_size, "mtime": int(st.st_mtime)})
    files.sort(key=lambda x: -x["mtime"])
    return {"root": rp, "category": cat, "files": files[:limit],
            "total_seen": len(files), "truncated": truncated or len(files) > limit,
            "scanned": scanned}


def _du(root: str, deadline: float, max_entries: int) -> int:
    total, scanned = 0, 0
    for cur, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(cur, d))]
        for name in files:
            scanned += 1
            try:
                total += os.stat(os.path.join(cur, name), follow_symlinks=False).st_size
            except OSError:
                pass
        if scanned > max_entries or time.monotonic() > deadline:
            break
    return total


def analyze(path: str, top: int = 24) -> dict:
    """Storage analyser: recursive size of every first-level child plus a
    category breakdown of the whole subtree — bounded, never pins the API."""
    rp = _resolve(path)
    top = max(5, min(int(top), 50))
    deadline = time.monotonic() + SCAN_TIME_BUDGET
    children = []
    try:
        entries = list(os.scandir(rp))
    except OSError as e:
        raise HTTPException(400, f"Cannot read directory: {e}") from e
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if e.is_dir(follow_symlinks=False) and not e.is_symlink():
            sz = _du(e.path, deadline, max(2000, SCAN_MAX_ENTRIES // max(1, len(entries))))
            children.append({"name": e.name, "path": e.path, "type": "dir", "size": sz,
                             "truncated": time.monotonic() > deadline})
        elif e.is_file(follow_symlinks=False):
            children.append({"name": e.name, "path": e.path, "type": "file", "size": st.st_size})
        if time.monotonic() > deadline:
            break
    children.sort(key=lambda x: -x["size"])
    # recursive category breakdown — one shared bounded walk over the subtree
    cats = {c: {"count": 0, "size": 0} for c, _ in CAT_MAP}
    cats["other"] = {"count": 0, "size": 0}
    scanned = 0
    for cur, name, is_dir, _ in _bounded_walk(rp, max(1.0, deadline - time.monotonic())):
        if name is None or cur is None:
            break
        scanned += 1
        if is_dir:
            continue
        try:
            sz = os.stat(os.path.join(cur, name), follow_symlinks=False).st_size
        except OSError:
            sz = 0
        cat = _classify(name)
        cats[cat]["count"] += 1
        cats[cat]["size"] += sz
    return {"path": rp, "children": children[:top],
            "categories": cats, "total_bytes": sum(c["size"] for c in children),
            "free_bytes": free_bytes(rp), "truncated": time.monotonic() > deadline,
            "scanned": scanned}


# --------------------------------------------------------------- zip / unzip --

def _all_roots_ok(p: str) -> str:
    rp = os.path.realpath(p)
    if not any(rp == r or rp.startswith(r.rstrip("/") + "/") for r in config.FILE_ROOTS):
        raise HTTPException(403, "Path outside allowed roots")
    return rp


def compress(paths: list, zip_name: str = "") -> dict:
    """Zip one or more jailed paths into the first item's parent directory.
    Directory members are stored relative to their parent, symlinks skipped."""
    if not paths:
        raise HTTPException(400, "No paths given")
    resolved = [_all_roots_ok(p) for p in paths[:100]]
    for rp in resolved:
        _check_secret(rp)
    base_dir = os.path.dirname(resolved[0].rstrip("/"))
    if not zip_name:
        zip_name = time.strftime("%Y%m%d-%H%M%S") + ".zip"
    zip_name = zip_name.strip()
    if "/" in zip_name or zip_name in (".", "..") or not zip_name.lower().endswith(".zip"):
        if not zip_name.lower().endswith(".zip"):
            zip_name += ".zip"
        zip_name = os.path.basename(zip_name)
    target = _unique_target(base_dir, zip_name, None)
    count = 0
    try:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rp in resolved:
                if os.path.islink(rp):
                    continue
                parent = os.path.dirname(rp.rstrip("/"))
                if os.path.isdir(rp):
                    for cur, dirs, files in os.walk(rp, followlinks=False):
                        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(cur, d))]
                        rel = os.path.relpath(cur, parent)
                        if cur != rp:
                            zf.writestr(rel + "/", "")
                            count += 1
                        for f in files:
                            if os.path.islink(os.path.join(cur, f)):
                                continue
                            zf.write(os.path.join(cur, f), os.path.join(rel, f))
                            count += 1
                else:
                    zf.write(rp, os.path.basename(rp))
                    count += 1
        return {"ok": True, "path": target, "entries": count, "size": os.path.getsize(target)}
    except OSError as e:
        _drop_path(target)
        raise HTTPException(400, f"compress failed: {e}") from e


def _safe_zip_members(zf: zipfile.ZipFile, dest: str) -> list:
    """ZipSlip guard: every member must resolve inside dest, no absolute
    paths, no '..'. Returns the filtered member list."""
    ok = []
    dest_rp = os.path.realpath(dest)
    for m in zf.infolist():
        name = m.filename
        if name.startswith("/") or "\\" in name:
            continue
        target = os.path.realpath(os.path.join(dest, name))
        if target == dest_rp or target.startswith(dest_rp + os.sep):
            ok.append(m)
    return ok


def extract(zip_path: str, dest_dir: str) -> dict:
    zp = _all_roots_ok(zip_path)
    dd = _all_roots_ok(dest_dir)
    try:
        os.makedirs(dd, exist_ok=True)
    except OSError as e:
        raise HTTPException(400, f"cannot create destination: {e}") from e
    if not os.path.isdir(dd):
        raise HTTPException(404, "Destination is not a directory")
    _check_secret(zp)
    if not zipfile.is_zipfile(zp):
        raise HTTPException(400, "Not a valid zip archive — only .zip is supported (use unzip/7z for tar/rar)")
    try:
        with zipfile.ZipFile(zp) as zf:
            members = _safe_zip_members(zf, dd)
            if not members:
                raise HTTPException(400, "Nothing safe to extract — all members failed the path check")
            extracted = 0
            for m in members:
                if m.is_dir():
                    os.makedirs(os.path.join(dd, m.filename), exist_ok=True)
                    continue
                parent = os.path.dirname(os.path.join(dd, m.filename))
                os.makedirs(parent, exist_ok=True)
                with zf.open(m) as src, open(os.path.join(dd, m.filename), "wb") as out:
                    shutil.copyfileobj(src, out)
                extracted += 1
            return {"ok": True, "extracted": extracted, "skipped": len(zf.infolist()) - len(members),
                    "dest": dd}
    except OSError as e:
        raise HTTPException(400, f"extract failed: {e}") from e


# ------------------------------------------------------------------- batch --

def batch(op: str, paths: list, dest_dir: str | None = None) -> dict:
    """Copy / move / delete many paths; every item gets its own result so one
    bad path never sinks the whole selection."""
    if op not in ("copy", "move", "delete"):
        raise HTTPException(400, "op must be copy, move or delete")
    if not paths:
        raise HTTPException(400, "No paths given")
    results = []
    ok_count = 0
    for p in paths[:100]:
        try:
            if op == "delete":
                delete(p)
                results.append({"path": p, "ok": True})
            elif op == "copy":
                r = copy(p, dest_dir)
                results.append({"path": p, "ok": True, "target": r["path"]})
            else:
                r = move(p, dest_dir)
                results.append({"path": p, "ok": True, "target": r["path"]})
            ok_count += 1
        except HTTPException as e:
            results.append({"path": p, "ok": False, "error": e.detail})
        except Exception as e:  # never let one item abort the batch
            results.append({"path": p, "ok": False, "error": str(e)[:200]})
    return {"ok": ok_count == len(results), "done": ok_count, "total": len(results),
            "results": results}


# ------------------------------------------------------------------- trash --

def _trash_path(name: str) -> str:
    if not name or "/" in name or "\x00" in name or name in (".", ".."):
        raise HTTPException(400, "Invalid trash item name")
    rp = os.path.realpath(os.path.join(str(config.TRASH_DIR), name))
    if rp != os.path.realpath(str(config.TRASH_DIR)) and \
            not rp.startswith(os.path.realpath(str(config.TRASH_DIR)) + "/"):
        raise HTTPException(403, "Outside trash")
    return rp


def trash_list() -> dict:
    td = str(config.TRASH_DIR)
    items = []
    try:
        entries = list(os.scandir(td))
    except OSError:
        entries = []
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        items.append({"name": e.name, "type": "dir" if e.is_dir(follow_symlinks=False) else "file",
                      "size": st.st_size if e.is_file(follow_symlinks=False) else 0,
                      "mtime": int(st.st_mtime)})
    items.sort(key=lambda x: -x["mtime"])
    return {"trash": td, "items": items, "free_bytes": free_bytes(td)}


def trash_delete(name: str) -> dict:
    rp = _trash_path(name)
    try:
        _drop_path(rp)
    except OSError as e:
        raise HTTPException(400, f"trash delete failed: {e}") from e
    return {"ok": True, "removed": name}


def trash_empty() -> dict:
    td = str(config.TRASH_DIR)
    removed = 0
    try:
        entries = list(os.scandir(td))
    except OSError:
        entries = []
    for e in entries:
        try:
            _drop_path(e.path)
            removed += 1
        except OSError:
            continue
    return {"ok": True, "removed": removed}


def trash_restore(name: str, dest_dir: str) -> dict:
    rp = _trash_path(name)
    dd = _all_roots_ok(dest_dir)
    if not os.path.isdir(dd):
        raise HTTPException(404, "Destination is not a directory")
    if not os.path.lexists(rp):
        raise HTTPException(404, "Trash item no longer exists")
    target = _unique_target(dd, name, None)
    try:
        shutil.move(rp, target)
    except OSError as e:
        raise HTTPException(400, f"restore failed: {e}") from e
    return {"ok": True, "path": target}


# -------------------------------------------------------------- thumbnails --

THUMB_CACHE_MAX_AGE = 7 * 24 * 3600


def thumbnail(path: str, size: int = 320) -> tuple[bytes, str]:
    """Small JPEG preview for image files, disk-cached under DATA_DIR/thumbs.
    Returns (jpeg_bytes, media_type); the router wraps it in a Response."""
    rp = _resolve(path)
    _check_secret(rp)
    ext = os.path.splitext(rp)[1].lower()
    if ext not in IMG_EXTS - {".svg", ".heic"}:
        raise HTTPException(404, "No thumbnail for this type")
    try:
        st = os.stat(rp)
    except OSError as e:
        raise HTTPException(404, f"Not readable: {e}") from e
    size = max(64, min(int(size), 640))
    cache_dir = Path(config.DATA_DIR) / "thumbs"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    key = hashlib.sha1(f"{rp}|{st.st_mtime_ns}|{st.st_size}|{size}".encode()).hexdigest()[:24]
    cache_path = cache_dir / f"{key}.jpg"
    if cache_path.exists() and time.time() - cache_path.stat().st_mtime < THUMB_CACHE_MAX_AGE:
        return cache_path.read_bytes(), "image/jpeg"
    try:
        from PIL import Image
        with Image.open(rp) as img:
            img = img.convert("RGB")
            img.thumbnail((size, size))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=80)
        data = buf.getvalue()
    except Exception as e:
        raise HTTPException(404, f"Thumbnail failed: {type(e).__name__}") from e
    try:
        cache_path.write_bytes(data)
    except OSError:
        pass
    return data, "image/jpeg"
