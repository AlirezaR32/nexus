"""Telegram/Cinema schema (additive; existing NEXUS tables untouched)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, now


def _ts() -> dt.datetime:
    return now()


class TelegramUser(Base):
    __tablename__ = "telegram_users"
    __table_args__ = (UniqueConstraint("telegram_user_id", name="uq_telegram_user"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_user_id: Mapped[str] = mapped_column(String(32), nullable=False)
    chat_id: Mapped[str] = mapped_column(String(32), default="")
    nexus_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    permissions: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    last_seen_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class TelegramLinkCode(Base):
    __tablename__ = "telegram_link_codes"
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    nexus_user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class TelegramPendingDownload(Base):
    __tablename__ = "telegram_pending_downloads"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    telegram_user_id: Mapped[str] = mapped_column(String(32), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(String(256), default="")
    size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False)


class DownloadMeta(Base):
    __tablename__ = "download_meta"
    __table_args__ = (UniqueConstraint("gid", name="uq_download_meta_gid"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(String(256), default="")
    route: Mapped[str] = mapped_column(String(16), default="direct")
    requested_route: Mapped[str] = mapped_column(String(16), default="default")
    added_by: Mapped[str] = mapped_column(String(64), default="web")
    dir: Mapped[str] = mapped_column(Text, default="")
    proxy_url: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    level: Mapped[str] = mapped_column(String(16), default="info")
    title: Mapped[str] = mapped_column(String(160), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    channel: Mapped[str] = mapped_column(String(16), default="both")
    dedup_key: Mapped[str] = mapped_column(String(128), default="", index=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts, index=True)
    recovered_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class AgentRequest(Base):
    __tablename__ = "telegram_agent_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    telegram_user_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    chat_id: Mapped[str] = mapped_column(String(32), default="")
    prompt: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    reply: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(String(256), default="")
    approval_ids: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_ts)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
