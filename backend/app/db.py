"""SQLite (WAL) engine, session factory, schema bootstrap + in-place migrations."""
from __future__ import annotations

import datetime as dt
import secrets

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config

DB_PATH = str(config.DB_PATH)
engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False, "timeout": 30},
    pool_pre_ping=True,
)

@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA busy_timeout=10000")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

def now() -> dt.datetime:
    """Naive UTC — matches what SQLite stores back; comparisons stay consistent."""
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

# (table, column, DDL type + default) — additive only, safe on live databases
_ADDITIVE_COLUMNS = [
    ("users", "role", "VARCHAR(16) DEFAULT 'admin'"),
    ("users", "last_login_at", "DATETIME"),
    ("providers", "kind", "VARCHAR(32) DEFAULT 'openai'"),
    ("providers", "models", "TEXT DEFAULT ''"),
    ("providers", "enabled", "BOOLEAN DEFAULT 1"),
    ("providers", "health", "VARCHAR(16) DEFAULT 'unknown'"),
    ("providers", "health_detail", "VARCHAR(256) DEFAULT ''"),
    ("providers", "checked_at", "DATETIME"),
    # Cinema v1.2 additions (metadata, external subtitles, online sessions)
    ("cinema_media", "countries", "VARCHAR(256) DEFAULT ''"),
    ("cinema_media", "director", "VARCHAR(256) DEFAULT ''"),
    ("cinema_media", "cast_json", "TEXT DEFAULT '[]'"),
    ("cinema_sessions", "speed", "FLOAT DEFAULT 1.0"),
    ("cinema_sessions", "aspect", "VARCHAR(16) DEFAULT 'fit'"),
    ("cinema_sessions", "online_url", "TEXT DEFAULT ''"),
    ("cinema_sessions", "online_kind", "VARCHAR(16) DEFAULT ''"),
    ("cinema_sessions", "online_title", "VARCHAR(256) DEFAULT ''"),
    ("cinema_sessions", "transfer_from", "VARCHAR(64) DEFAULT ''"),
    # Jellyfin .nfo sidecar metadata
    ("cinema_media", "nfo_path", "TEXT DEFAULT ''"),
    ("cinema_media", "nfo_mtime_ns", "INTEGER DEFAULT 0"),
]

def _migrate(conn) -> None:
    for table, column, ddl in _ADDITIVE_COLUMNS:
        try:
            cols = {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}
            if not cols:
                continue  # table created fresh by create_all
            if column not in cols:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        except Exception:
            pass

def init_db() -> None:
    from . import models  # noqa: F401
    from .cinema import models as cinema_models  # noqa: F401  (registers cinema tables)
    from .telegram import models as telegram_models  # noqa: F401
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"))
        row = conn.execute(text("SELECT version FROM schema_version")).fetchone()
        if row is None:
            conn.execute(text("INSERT INTO schema_version (version) VALUES (3)"))
        else:
            _migrate(conn)
            conn.execute(text("UPDATE schema_version SET version = 3"))

def new_token() -> str:
    return secrets.token_urlsafe(32)
