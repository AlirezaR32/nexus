"""Library v1.2 extras: favorites, external subtitles, home feed, artwork,
series grouping.

Kept separate from `library.py` so the scan/query core stays small. Nothing
here scans the disk or accepts a path from a client.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, or_, select

from .. import config
from ..db import now
from . import library as base
from .models import (CinemaFavorite, CinemaHistory, CinemaMedia)


def _cast_list(raw: str | None) -> list[dict]:
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    out = []
    for person in data if isinstance(data, list) else []:
        if isinstance(person, dict) and person.get("name"):
            out.append({"name": str(person.get("name"))[:120],
                        "role": str(person.get("role") or "")[:120]})
        elif isinstance(person, str) and person.strip():
            out.append({"name": person.strip()[:120], "role": ""})
    return out


def media_dict(row: CinemaMedia, prefix: str = "/api/cinema/v1",
               include_path: bool = False) -> dict:
    """Extend the base media dict with the v1.2 metadata fields."""
    item = base.media_dict(row, prefix=prefix, include_path=include_path)
    item["countries"] = [c for c in (row.countries or "").split("|") if c]
    item["director"] = row.director or ""
    item["cast"] = _cast_list(row.cast_json)
    return item


def favorite_ids(db, user_id: int | None, media_ids: list[int]) -> set[int]:
    if user_id is None or not media_ids:
        return set()
    rows = db.scalars(select(CinemaFavorite.media_id).where(
        CinemaFavorite.user_id == user_id,
        CinemaFavorite.media_id.in_(media_ids))).all()
    return set(rows)


def set_favorite(db, user_id: int, media_id: int, favorite: bool) -> bool:
    row = db.scalar(select(CinemaFavorite).where(
        CinemaFavorite.user_id == user_id, CinemaFavorite.media_id == media_id))
    if favorite and row is None:
        db.add(CinemaFavorite(user_id=user_id, media_id=media_id))
    elif not favorite and row is not None:
        db.delete(row)
    db.commit()
    return favorite


def attach_extras(db, items: list[dict], prefix: str = "/api/cinema/v1",
                  user_id: int | None = None) -> list[dict]:
    """Add external subtitles and the per-user favorite flag to media dicts."""
    if not items:
        return items
    from .subtitles import external_dict, external_rows
    ids = [int(i["id"]) for i in items if i.get("id") is not None]
    ext_map: dict[int, list] = {}
    for mid in ids:
        rows = external_rows(db, mid)
        if rows:
            ext_map[mid] = rows
    favs = favorite_ids(db, user_id, ids)
    for item in items:
        mid = int(item["id"])
        subs = list(item.get("subtitles") or [])
        for row in ext_map.get(mid, []):
            subs.append(external_dict(row, len(subs), prefix))
        item["subtitles"] = subs
        item["favorite"] = mid in favs
    return items


def media_payload(db, row: CinemaMedia, user_id: int | None = None,
                  prefix: str = "/api/cinema/v1", include_path: bool = False) -> dict:
    item = media_dict(row, prefix=prefix, include_path=include_path)
    return attach_extras(db, [item], prefix, user_id)[0]


def _episode_key(row: CinemaMedia) -> tuple[int, int, int]:
    return (row.season if row.season is not None else 0,
            row.episode if row.episode is not None else 0, row.id)


def _series_card(db, rows: list[CinemaMedia], user_id: int | None = None) -> dict:
    """One card per series built from its episode rows.

    The card is MediaItem-shaped (the id is the episode the client should
    open: the resume point when one exists, otherwise the first episode), so
    existing detail screens and posters keep working unchanged.
    """
    rows = sorted(rows, key=_episode_key)
    name = rows[0].series_name or rows[0].title
    open_ep = rows[0]
    if user_id is not None:
        ids = [r.id for r in rows]
        hist = db.scalars(select(CinemaHistory).where(
            CinemaHistory.user_id == user_id,
            CinemaHistory.media_id.in_(ids),
            CinemaHistory.completed.is_(False))).all()
        if hist:
            open_ep = next(r for r in rows if r.id == max(
                hist, key=lambda h: h.updated_at or now()).media_id)
    card = base.media_dict(open_ep)
    years = [r.year for r in rows if r.year]
    ratings = [r.rating for r in rows if r.rating is not None]
    genres: list[str] = []
    for r in rows:
        for g in base._pipe_values(r.genres):
            if g.lower() not in genres:
                genres.append(g.lower())
    seasons = {r.season for r in rows if r.season is not None}
    card.update({
        "title": name,
        "kind": "series",
        "series_name": name,
        "episode_count": len(rows),
        "season_count": len(seasons) or 1,
        "year": years[0] if years else None,
        "overview": next((r.overview for r in rows if r.overview), ""),
        "genres": genres,
        "rating": max(ratings) if ratings else None,
        "duration_s": None,
        "continue_episode": base.media_dict(open_ep) if open_ep.id != rows[0].id else None,
    })
    return card


def _episode_filters(stmt, q: str, genre: str, year: int | None):
    if q:
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(
            func.lower(CinemaMedia.title).like(needle),
            func.lower(CinemaMedia.series_name).like(needle),
            func.lower(CinemaMedia.overview).like(needle)))
    if genre:
        stmt = stmt.where(base._pipe_match(CinemaMedia.genres, genre))
    if year:
        stmt = stmt.where(CinemaMedia.year == int(year))
    return stmt


def series_cards(db, q: str = "", genre: str = "", year: int | None = None,
                 sort: str = "title", limit: int = 60, offset: int = 0,
                 user_id: int | None = None) -> tuple[list[dict], int]:
    """Episodes grouped into one card per series (folder/library view)."""
    stmt = _episode_filters(
        select(CinemaMedia).where(
            CinemaMedia.kind == "episode", CinemaMedia.hidden.is_(False),
            CinemaMedia.missing.is_(False), CinemaMedia.series_name != ""),
        q, genre, year)
    episodes = db.scalars(stmt).all()
    groups: dict[str, list[CinemaMedia]] = {}
    for ep in episodes:
        key = ep.series_name.strip().lower()
        if key:
            groups.setdefault(key, []).append(ep)
    cards = [_series_card(db, rows, user_id) for rows in groups.values()]
    if sort == "added":
        cards.sort(key=lambda c: (c.get("created_at") or ""), reverse=True)
    elif sort == "year":
        cards.sort(key=lambda c: (c.get("year") or 0), reverse=True)
    elif sort == "rating":
        cards.sort(key=lambda c: (c.get("rating") or 0), reverse=True)
    else:
        cards.sort(key=lambda c: (c.get("sort_title") or "").lower())
    total = len(cards)
    return cards[max(0, offset): max(0, offset) + max(1, limit)], total


def next_episode(db, row: CinemaMedia) -> CinemaMedia | None:
    if row.kind != "episode" or not row.series_name:
        return None
    rows = db.scalars(select(CinemaMedia).where(
        CinemaMedia.kind == "episode",
        func.lower(CinemaMedia.series_name) == row.series_name.lower(),
        CinemaMedia.hidden.is_(False),
        CinemaMedia.missing.is_(False))).all()
    ordered = sorted(rows, key=_episode_key)
    current = _episode_key(row)
    for other in ordered:
        if _episode_key(other) > current:
            return other
    return None


def related_for(db, row: CinemaMedia) -> dict:
    """Series seasons/episodes, next episode and similar titles for a title."""
    result: dict = {"seasons": [], "next_episode": None, "similar": []}
    if row.kind == "episode" and row.series_name:
        rows = db.scalars(select(CinemaMedia).where(
            CinemaMedia.kind == "episode",
            func.lower(CinemaMedia.series_name) == row.series_name.lower(),
            CinemaMedia.hidden.is_(False),
            CinemaMedia.missing.is_(False))).all()
        by_season: dict[int, list[CinemaMedia]] = {}
        for ep in sorted(rows, key=_episode_key):
            by_season.setdefault(ep.season if ep.season is not None else 0, []).append(ep)
        result["seasons"] = [
            {"season": season, "episodes": eps}
            for season, eps in sorted(by_season.items())
        ]
        result["next_episode"] = next_episode(db, row)
        result["series_name"] = row.series_name
        return result
    genres = base._pipe_values(row.genres)
    if genres:
        rows = db.scalars(select(CinemaMedia).where(
            CinemaMedia.id != row.id,
            CinemaMedia.kind == "movie",
            CinemaMedia.hidden.is_(False),
            CinemaMedia.missing.is_(False),
            base._pipe_match(CinemaMedia.genres, genres[0]),
        ).order_by(CinemaMedia.rating.desc().nullslast(),
                   CinemaMedia.year.desc().nullslast()).limit(12)).all()
        result["similar"] = rows
    return result


def _top_genres_for_user(db, user_id: int) -> list[str]:
    rows = db.execute(
        select(CinemaMedia.genres, CinemaHistory.play_count)
        .join(CinemaHistory, CinemaHistory.media_id == CinemaMedia.id)
        .where(CinemaHistory.user_id == user_id)
        .order_by(CinemaHistory.updated_at.desc()).limit(100)).all()
    counts: dict[str, int] = {}
    for raw, plays in rows:
        for g in base._pipe_values(raw):
            key = g.lower()
            counts[key] = counts.get(key, 0) + max(1, int(plays or 0))
    return [g for g, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:3]]


def _group_episodes(db, user_id: int | None) -> dict[str, list[CinemaMedia]]:
    """All visible episodes grouped by series (lower-cased name)."""
    eps = db.scalars(select(CinemaMedia).where(
        CinemaMedia.kind == "episode", CinemaMedia.hidden.is_(False),
        CinemaMedia.missing.is_(False), CinemaMedia.series_name != "")).all()
    groups: dict[str, list[CinemaMedia]] = {}
    for ep in eps:
        key = ep.series_name.strip().lower()
        if key:
            groups.setdefault(key, []).append(ep)
    return groups


def home_feed(db, user_id: int) -> dict:
    """Home rows built only from real library data; empty rows are omitted.

    Episodes never appear as loose cards: every series is collapsed into one
    card (its continue/first episode), so home stays a library of series and
    movies instead of hundreds of episodes.
    """
    sections: list[dict] = []

    def add(sid: str, title: str, rows: list[CinemaMedia] | None = None,
            items: list[dict] | None = None, layout: str = "poster") -> None:
        payload = items if items is not None else [media_dict(r) for r in (rows or [])]
        if payload:
            sections.append({"id": sid, "title": title, "layout": layout,
                             "items": payload})

    add("continue_watching", "Continue Watching",
        items=base.continue_watching(db, user_id, 20), layout="landscape")

    groups = _group_episodes(db, user_id)
    series_cards = [_series_card(db, rows, user_id) for rows in groups.values()]

    # Recently added: movies and series interleaved by their real timestamps.
    recent_movies = base.query_library(db, kind="movie", sort="added", limit=30)[0]
    recent: list[tuple[str, dict]] = []
    for r in recent_movies:
        recent.append((r.created_at.isoformat() if r.created_at else "",
                       media_dict(r)))
    for key, rows in groups.items():
        stamp = max((r.created_at.isoformat() if r.created_at else "" for r in rows),
                    default="")
        recent.append((stamp + "s", _series_card(db, rows, user_id)))
    recent.sort(key=lambda pair: pair[0], reverse=True)
    add("recently_added", "Recently Added",
        items=[card for _, card in recent[:24]])

    # Trending = most played MOVIES across all accounts (real play counts).
    plays = func.coalesce(func.sum(CinemaHistory.play_count), 0).label("plays")
    trending = db.execute(
        select(CinemaMedia).join(CinemaHistory, CinemaHistory.media_id == CinemaMedia.id)
        .where(CinemaMedia.hidden.is_(False), CinemaMedia.missing.is_(False),
               CinemaMedia.kind == "movie")
        .group_by(CinemaMedia.id).having(plays > 0)
        .order_by(plays.desc(), CinemaMedia.rating.desc().nullslast())
        .limit(20)).scalars().all()
    add("trending", "Trending Now", trending)

    # Recommended = movies from this user's most watched genres.
    top_genres = _top_genres_for_user(db, user_id)
    recs: list[CinemaMedia] = []
    if top_genres:
        seen: set[int] = set()
        for g in top_genres:
            rows = db.scalars(select(CinemaMedia).where(
                CinemaMedia.hidden.is_(False), CinemaMedia.missing.is_(False),
                CinemaMedia.kind == "movie",
                base._pipe_match(CinemaMedia.genres, g),
            ).order_by(CinemaMedia.rating.desc().nullslast(),
                       CinemaMedia.year.desc().nullslast()).limit(12)).all()
            for r in rows:
                if r.id not in seen:
                    seen.add(r.id)
                    recs.append(r)
            if len(recs) >= 20:
                break
    add("recommended", "Recommended For You", recs[:20])
    add("movies", "Movies",
        base.query_library(db, kind="movie", sort="added", limit=20)[0])

    # TV shows: one card per series, sorted by name.
    series_sorted = sorted(series_cards, key=lambda c: c["title"].lower())
    add("tv_shows", "TV Shows", items=series_sorted[:20])

    watched_rows = base.history_rows(db, user_id, 20)
    seen_media: set[int] = set()
    recently_watched: list[dict] = []
    for entry in watched_rows:
        mid = int(entry["media"]["id"])
        if mid in seen_media:
            continue
        seen_media.add(mid)
        recently_watched.append(entry["media"])
    add("recently_watched", "Recently Watched", items=recently_watched,
        layout="landscape")

    fav_rows = db.scalars(select(CinemaMedia).join(
        CinemaFavorite, CinemaFavorite.media_id == CinemaMedia.id).where(
        CinemaFavorite.user_id == user_id, CinemaMedia.hidden.is_(False),
        CinemaMedia.missing.is_(False)).order_by(
        CinemaFavorite.created_at.desc()).limit(20)).all()
    add("favorites", "Favorites", fav_rows)

    # Genre rows, only genres that exist in the real metadata (movies only:
    # series are already reachable through the TV Shows row and the library).
    all_genres = base.facets(db, include_hidden=False)["genres"][:14]
    genre_items = []
    for name, _count in all_genres:
        rows = db.scalars(select(CinemaMedia).where(
            CinemaMedia.hidden.is_(False), CinemaMedia.missing.is_(False),
            CinemaMedia.kind == "movie",
            base._pipe_match(CinemaMedia.genres, name),
        ).order_by(CinemaMedia.rating.desc().nullslast()).limit(20)).all()
        if rows:
            genre_items.append({"id": f"genre-{name}", "name": name,
                                "label": name.title(),
                                "items": [media_dict(r) for r in rows]})
    add("genres", "Browse by Genre", items=genre_items)
    return {"sections": sections, "total": db.scalar(
        select(func.count()).select_from(CinemaMedia).where(
            CinemaMedia.hidden.is_(False))) or 0}


# ---------------------------------------------------------------------------
# alternative artwork from TMDB
# ---------------------------------------------------------------------------
def _safe_tmdb_path(path: str) -> str:
    p = (path or "").strip()
    if not re.fullmatch(r"/[A-Za-z0-9_.-]{3,80}\.(jpg|jpeg|png|webp)", p, re.I):
        raise HTTPException(400, "Invalid image path")
    return p


def artwork_candidates(db, media_id: int) -> dict:
    row = db.get(CinemaMedia, media_id)
    if row is None:
        raise HTTPException(404, "Media not found")
    if not config.TMDB_API_KEY:
        raise HTTPException(503, "TMDB is not configured (NEXUS_TMDB_API_KEY)")
    if not row.tmdb_id:
        raise HTTPException(409, "Fetch metadata first to link this title to TMDB")
    data = base._tmdb_get(f"/movie/{row.tmdb_id}/images",
                          {"include_image_language": "en,null,fa"})
    posters = sorted(data.get("posters") or [],
                     key=lambda x: -(x.get("vote_average") or 0))[:24]
    backdrops = sorted(data.get("backdrops") or [],
                       key=lambda x: -(x.get("vote_average") or 0))[:24]
    return {
        "tmdb_id": row.tmdb_id,
        "current_poster": bool(row.cover_path),
        "current_backdrop": bool(row.backdrop_path),
        "posters": [{"path": p.get("file_path"),
                     "url": "https://image.tmdb.org/t/p/w500" + str(p.get("file_path")),
                     "width": p.get("width"), "height": p.get("height"),
                     "language": p.get("iso_639_1")}
                    for p in posters if p.get("file_path")],
        "backdrops": [{"path": p.get("file_path"),
                       "url": "https://image.tmdb.org/t/p/w1280" + str(p.get("file_path")),
                       "width": p.get("width"), "height": p.get("height"),
                       "language": p.get("iso_639_1")}
                      for p in backdrops if p.get("file_path")],
    }


def apply_artwork(db, media_id: int, poster_path: str | None,
                  backdrop_path: str | None) -> CinemaMedia:
    row = db.get(CinemaMedia, media_id)
    if row is None:
        raise HTTPException(404, "Media not found")
    if not config.TMDB_API_KEY:
        raise HTTPException(503, "TMDB is not configured (NEXUS_TMDB_API_KEY)")
    if not row.tmdb_id:
        raise HTTPException(409, "Fetch metadata first to link this title to TMDB")
    if not poster_path and not backdrop_path:
        raise HTTPException(400, "Choose a poster or a backdrop")
    stamp = int(time.time())
    if poster_path:
        p = _safe_tmdb_path(poster_path)
        dest = Path(config.CINEMA_POSTER_DIR) / f"tmdb_{row.tmdb_id}_poster_{stamp}.jpg"
        if not base._download("https://image.tmdb.org/t/p/w500" + p, dest):
            raise HTTPException(502, "Could not download the poster")
        row.cover_path = str(dest)
    if backdrop_path:
        p = _safe_tmdb_path(backdrop_path)
        dest = Path(config.CINEMA_BACKDROP_DIR) / f"tmdb_{row.tmdb_id}_backdrop_{stamp}.jpg"
        if not base._download("https://image.tmdb.org/t/p/w1280" + p, dest):
            raise HTTPException(502, "Could not download the backdrop")
        row.backdrop_path = str(dest)
    row.updated_at = now()
    db.commit()
    return row
