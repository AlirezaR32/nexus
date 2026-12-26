"""Cinema platform schema.

These tables are owned by the cinema subsystem and are deliberately separate
from the NEXUS admin tables: a cinema account can never reach the file manager,
terminal, backups or settings. All rows are additive; existing NEXUS data is
untouched by the migration in `db.init_db()`.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import (Boolean, DateTime, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, now


def _ts() -> dt.datetime:
    return now()


class CinemaUser(Base):
    """Independent cinema account (no relation to `users`)."""
    __tablename__ = "cinema_users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    pw_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class CinemaToken(Base):
    """Opaque access/refresh token. Only the SHA-256/HMAC hash is stored."""
    __tablename__ = "cinema_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    device_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(8), default="access")  # access|refresh
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class CinemaDevice(Base):
    """A TV or phone. TVs start pending and need approval; phones self-approve."""
    __tablename__ = "cinema_devices"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(96), default="")
    kind: Mapped[str] = mapped_column(String(16), default="mobile")  # tv|mobile|web
    status: Mapped[str] = mapped_column(String(16), default="pending",
                                        index=True)  # pending|approved|revoked
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    last_seen_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    last_ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(256), default="")


class CinemaPairCode(Base):
    """Short-lived six-digit code displayed by a TV and entered on a phone."""
    __tablename__ = "cinema_pair_codes"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    device_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class CinemaMedia(Base):
    """One row per playable video file. The path is the only link to disk and is
    never accepted from a client."""
    __tablename__ = "cinema_media"
    __table_args__ = (
        UniqueConstraint("path", name="uq_cinema_media_path"),
        Index("ix_cinema_media_title", "title"),
        Index("ix_cinema_media_mtime", "mtime_ns"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(String(256), default="")
    sort_title: Mapped[str] = mapped_column(String(256), default="")
    kind: Mapped[str] = mapped_column(String(16), default="movie")  # movie|episode
    series_name: Mapped[str] = mapped_column(String(256), default="")
    season: Mapped[int | None] = mapped_column(Integer, nullable=True)
    episode: Mapped[int | None] = mapped_column(Integer, nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overview: Mapped[str] = mapped_column(Text, default="")
    genres: Mapped[str] = mapped_column(String(512), default="")  # |action|drama|
    countries: Mapped[str] = mapped_column(String(256), default="")  # |us|iran|
    director: Mapped[str] = mapped_column(String(256), default="")
    cast_json: Mapped[str] = mapped_column(Text, default="[]")
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    tmdb_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    imdb_id: Mapped[str] = mapped_column(String(32), default="")
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_codec: Mapped[str] = mapped_column(String(32), default="")
    audio_codec: Mapped[str] = mapped_column(String(32), default="")
    container: Mapped[str] = mapped_column(String(16), default="")
    bitrate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    mtime_ns: Mapped[int] = mapped_column(Integer, default=0)
    cover_path: Mapped[str] = mapped_column(Text, default="")
    backdrop_path: Mapped[str] = mapped_column(Text, default="")
    subtitles_json: Mapped[str] = mapped_column(Text, default="[]")
    audio_tracks_json: Mapped[str] = mapped_column(Text, default="[]")
    scan_root: Mapped[str] = mapped_column(Text, default="")
    # Jellyfin/Kodi sidecar metadata (`.nfo` next to the video or `tvshow.nfo`)
    nfo_path: Mapped[str] = mapped_column(Text, default="")
    nfo_mtime_ns: Mapped[int] = mapped_column(Integer, default=0)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    missing: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    last_seen_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)


class CinemaCollection(Base):
    __tablename__ = "cinema_collections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)


class CinemaCollectionItem(Base):
    __tablename__ = "cinema_collection_items"
    __table_args__ = (UniqueConstraint("collection_id", "media_id",
                                       name="uq_cinema_collection_media"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class CinemaSession(Base):
    """Playback session. One active session per device; state is revisioned so
    clients can ignore out-of-order WebSocket frames."""
    __tablename__ = "cinema_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), default="playing",
                                        index=True)  # playing|paused|stopped|ended
    position_s: Mapped[float] = mapped_column(Float, default=0.0)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    volume: Mapped[int] = mapped_column(Integer, default=100)
    muted: Mapped[bool] = mapped_column(Boolean, default=False)
    subtitle_index: Mapped[int] = mapped_column(Integer, default=-1)
    audio_index: Mapped[int] = mapped_column(Integer, default=0)
    speed: Mapped[float] = mapped_column(Float, default=1.0)
    aspect: Mapped[str] = mapped_column(String(16), default="fit")
    online_url: Mapped[str] = mapped_column(Text, default="")
    online_kind: Mapped[str] = mapped_column(String(16), default="")  # hls|direct|dash
    online_title: Mapped[str] = mapped_column(String(256), default="")
    transfer_from: Mapped[str] = mapped_column(String(64), default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class CinemaHistory(Base):
    """Upserted resume point per user+media; `completed` hides it from Continue
    watching until the user starts the title again."""
    __tablename__ = "cinema_history"
    __table_args__ = (UniqueConstraint("user_id", "media_id",
                                       name="uq_cinema_history_media"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    position_s: Mapped[float] = mapped_column(Float, default=0.0)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    play_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts, index=True)


class CinemaFavorite(Base):
    """Per-user favorite titles."""
    __tablename__ = "cinema_favorites"
    __table_args__ = (UniqueConstraint("user_id", "media_id",
                                       name="uq_cinema_favorite"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)


class CinemaMediaSubtitle(Base):
    """Subtitle downloaded from an online provider and attached to a title."""
    __tablename__ = "cinema_media_subtitles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), default="")
    provider_id: Mapped[str] = mapped_column(String(128), default="")
    language: Mapped[str] = mapped_column(String(16), default="und")
    label: Mapped[str] = mapped_column(String(200), default="")
    release: Mapped[str] = mapped_column(String(256), default="")
    file_name: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)


class CinemaOnlineLink(Base):
    """Recent online stream links entered by a user (explorer)."""
    __tablename__ = "cinema_online_links"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(String(256), default="")
    kind: Mapped[str] = mapped_column(String(16), default="")  # hls|direct|dash
    content_type: Mapped[str] = mapped_column(String(128), default="")
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    last_used_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)


class CinemaEvent(Base):
    """Append-only session lifecycle log (capped per user by the session manager)."""
    __tablename__ = "cinema_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(64), default="")
    media_id: Mapped[int] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(24), default="state")
    position_s: Mapped[float] = mapped_column(Float, default=0.0)
    detail: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts, index=True)
