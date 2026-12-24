"""Online Explorer: validate user-supplied stream links and describe them.

Safety rules (enforced on the first URL *and* on every redirect):
* http/https only, no user:password in the URL
* host must resolve to public addresses only (no loopback, LAN, link-local,
  metadata or reserved ranges)
* known metadata hostnames are always refused
* no cookies, tokens or credentials are sent to the remote server, proxied to a
  TV or written to logs
* nothing here tries to bypass DRM, paywalls or access control: a 401/403
  answer is reported as an error
"""
from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException

from .. import config
from .models import CinemaOnlineLink

MAX_URL = 2048
MAX_REDIRECTS = 5
BLOCKED_HOSTS = {
    "localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback",
    "metadata", "metadata.google.internal", "metadata.goog",
    "instance-data", "instance-data.ec2.internal", "169.254.169.254",
    "100.100.100.200", "metadata.azure.com",
}
HLS_TYPES = {"application/vnd.apple.mpegurl", "application/x-mpegurl",
             "audio/mpegurl", "audio/x-mpegurl"}
DASH_TYPES = {"application/dash+xml"}
VIDEO_EXTS = (".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".ts",
              ".m2ts", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".wav")


def _is_public_ip(ip_text: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return bool(ip.is_global) and not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
        or ip.is_reserved or ip.is_unspecified)


def validate_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw or len(raw) > MAX_URL:
        raise HTTPException(400, "URL is empty or too long")
    try:
        parsed = urllib.parse.urlparse(raw)
    except ValueError as e:
        raise HTTPException(400, "Invalid URL") from e
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(400, "Only http:// and https:// links are supported")
    if parsed.username or parsed.password:
        raise HTTPException(400, "Links with a username or password are not allowed")
    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        raise HTTPException(400, "URL has no host name")
    if host in BLOCKED_HOSTS or host.endswith(".localhost") or host.endswith(".local"):
        raise HTTPException(403, "This host is blocked (local or metadata address)")
    if host.startswith("metadata.") or host.startswith("instance-data"):
        raise HTTPException(403, "This host is blocked (metadata endpoint)")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80),
                                   proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise HTTPException(400, f"Host name does not resolve: {host}") from e
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise HTTPException(400, f"Host name does not resolve: {host}")
    for addr in addresses:
        if not _is_public_ip(addr):
            raise HTTPException(403, "Private, local and metadata addresses are blocked")
    return raw


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(url: str, method: str = "GET", extra: dict | None = None,
             timeout: float = 12):
    """One request without following redirects. Returns (status, headers)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13) NEXUS-Cinema-LinkCheck/1.2",
        "Accept": "*/*",
    }
    headers.update(extra or {})
    req = urllib.request.Request(url, method=method, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.headers


def _probe(url: str, method: str, extra: dict | None = None):
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        validate_url(current)
        try:
            status, headers = _request(current, method=method, extra=extra)
        except HTTPException:
            raise
        except (urllib.error.URLError, OSError, socket.timeout) as e:
            raise HTTPException(502, f"Link could not be reached: {e}") from e
        if status in (301, 302, 303, 307, 308):
            location = headers.get("Location") or ""
            if not location:
                raise HTTPException(400, "Redirect without a target")
            current = urllib.parse.urljoin(current, location)
            continue
        return current, status, headers
    raise HTTPException(400, "Too many redirects")


def _detect_kind(url: str, content_type: str) -> str:
    ctype = (content_type or "").split(";")[0].strip().lower()
    path = urllib.parse.urlparse(url).path.lower()
    if path.endswith(".m3u8") or ctype in HLS_TYPES:
        return "hls"
    if path.endswith(".mpd") or ctype in DASH_TYPES:
        return "dash"
    if ctype.startswith(("video/", "audio/")) or ctype in (
            "application/octet-stream", "binary/octet-stream", "application/mp4"):
        return "direct"
    if path.endswith(VIDEO_EXTS):
        return "direct"
    if ctype in ("text/html", "application/xhtml+xml"):
        raise HTTPException(400, "This link opens a web page, not a media stream")
    return "direct"


class UpstreamStream:
    """An opened upstream media response that can be relayed chunk by chunk.

    Owns the socket; `close()` must be called when the relay finishes. The
    response object is the raw `http.client.HTTPResponse`, so reading it does
    not buffer the whole file in memory.
    """

    def __init__(self, response, final_url: str, status: int, headers) -> None:
        self._response = response
        self.final_url = final_url
        self.status = status
        self.headers = headers

    @property
    def content_type(self) -> str:
        return (self.headers.get("Content-Type") or "application/octet-stream").strip()

    @property
    def content_length(self) -> int:
        try:
            return int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return 0

    @property
    def accepts_ranges(self) -> bool:
        return (self.headers.get("Accept-Ranges") or "").strip().lower() == "bytes"

    def content_range(self) -> str:
        return (self.headers.get("Content-Range") or "").strip()

    def iter_chunks(self, size: int = 64 * 1024):
        while True:
            chunk = self._response.read(size)
            if not chunk:
                break
            yield chunk

    def close(self) -> None:
        try:
            self._response.close()
        except Exception:
            pass


def open_stream(url: str, range_header: str | None = None,
                timeout: float = 20) -> UpstreamStream:
    """Open an upstream media URL for server-side relaying.

    Every redirect hop is re-validated with the same SSRF rules as
    `validate_url`, so a public-looking entry point cannot bounce the server
    into reading a LAN or metadata address. Range headers pass through
    untouched, which keeps seek/scrub working on proxied online sessions.
    """
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        validate_url(current)
        headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13) NEXUS-Cinema-Relay/1.3",
            "Accept": "*/*",
        }
        if range_header:
            headers["Range"] = range_header
        req = urllib.request.Request(current, headers=headers)
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect())
        try:
            resp = opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308):
                location = e.headers.get("Location") or ""
                if not location:
                    raise HTTPException(400, "Redirect without a target") from e
                current = urllib.parse.urljoin(current, location)
                continue
            # HTTPError also carries 4xx/5xx bodies; relay those as-is so the
            # player sees the real upstream status instead of a generic 502.
            return UpstreamStream(e, current, e.code, e.headers)
        except (urllib.error.URLError, OSError, socket.timeout) as e:
            raise HTTPException(502, f"Stream source unreachable: {e}") from e
        return UpstreamStream(resp, resp.geturl(), resp.status, resp.headers)
    raise HTTPException(400, "Too many redirects")


def check(url: str) -> dict:
    clean = validate_url(url)
    final, status, headers = _probe(clean, "HEAD")
    if status in (405, 501):
        final, status, headers = _probe(clean, "GET", {"Range": "bytes=0-0"})
    if status in (401, 403):
        raise HTTPException(
            400, f"The server answered {status}. This link needs a sign-in, cookie "
                 f"or token; NEXUS does not bypass access control.")
    if status >= 400:
        raise HTTPException(400, f"The server answered HTTP {status} for this link")
    ctype = headers.get("Content-Type") or ""
    kind = _detect_kind(final, ctype)
    try:
        length = int(headers.get("Content-Length") or 0)
    except ValueError:
        length = 0
    filename = ""
    disposition = headers.get("Content-Disposition") or ""
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disposition, re.I)
    if m:
        filename = urllib.parse.unquote(m.group(1))
    if not filename:
        filename = urllib.parse.unquote(urllib.parse.urlparse(final).path.rsplit("/", 1)[-1])
    return {
        "ok": True,
        "url": final,
        "kind": kind,
        "content_type": ctype[:128],
        "content_length": length,
        "filename": filename[:200],
        "accepts_ranges": (headers.get("Accept-Ranges") or "").lower() == "bytes",
        "requires_auth": False,
    }


def link_dict(row: CinemaOnlineLink) -> dict:
    return {
        "id": row.id, "url": row.url, "title": row.title, "kind": row.kind,
        "content_type": row.content_type, "favorite": bool(row.favorite),
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def remember(db, user_id: int, url: str, title: str, kind: str, content_type: str):
    from ..db import now
    from sqlalchemy import select
    row = db.scalar(select(CinemaOnlineLink).where(
        CinemaOnlineLink.user_id == user_id, CinemaOnlineLink.url == url))
    if row is None:
        row = CinemaOnlineLink(user_id=user_id, url=url, title=(title or "")[:256],
                               kind=kind[:16], content_type=(content_type or "")[:128])
        db.add(row)
    else:
        if title:
            row.title = title[:256]
        row.kind = kind[:16]
        row.content_type = (content_type or "")[:128]
        row.last_used_at = now()
    db.commit()
    return row


def allowed_port(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return parsed.port in (None, 80, 443, 8080, 8443, 8000, 3000)
