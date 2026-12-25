export type SubtitleTrack = {
  index: number;
  stream_index?: number | null;
  language?: string;
  title?: string;
  codec?: string;
  embedded: boolean;
  url?: string | null;
  file?: string;
};

export type AudioTrack = {
  index: number;
  stream_index?: number | null;
  language?: string;
  title?: string;
  codec?: string;
  channels?: number | null;
};

export type MediaItem = {
  id: number;
  title: string;
  sort_title: string;
  kind: "movie" | "episode" | string;
  series_name: string;
  season?: number | null;
  episode?: number | null;
  year?: number | null;
  overview: string;
  genres: string[];
  rating?: number | null;
  tmdb_id?: number | null;
  imdb_id?: string;
  duration_s?: number | null;
  width?: number | null;
  height?: number | null;
  video_codec?: string;
  audio_codec?: string;
  container?: string;
  bitrate?: number | null;
  size: number;
  hidden: boolean;
  missing: boolean;
  poster_url: string;
  backdrop_url?: string | null;
  stream_url: string;
  remux_url: string;
  subtitles: SubtitleTrack[];
  audio_tracks: AudioTrack[];
  file: {
    name: string;
    size: number;
    container?: string;
    mtime?: number | null;
    path?: string;
  };
  created_at?: string | null;
  updated_at?: string | null;
  history_count?: number;
};

export type LibraryResponse = {
  items: MediaItem[];
  total: number;
  limit: number;
  offset: number;
  facets: { genres: [string, number][]; years: [number, number][] };
  collections: Collection[];
  scan: ScanStatus;
};

export type Collection = {
  id: number;
  name: string;
  slug: string;
  description?: string;
  count: number;
};

export type ScanStatus = {
  running: boolean;
  started_at?: number | null;
  finished_at?: number | null;
  current_root?: string;
  roots?: string[];
  scanned?: number;
  added?: number;
  updated?: number;
  unchanged?: number;
  missing?: number;
  errors?: number;
  truncated?: boolean;
  error?: string | null;
  duration_s?: number | null;
  started?: boolean;
  reason?: string;
  retry_in_s?: number;
};

export type CinemaStats = {
  library: {
    total: number;
    movies: number;
    episodes: number;
    hidden: number;
    missing: number;
    size: number;
  };
  accounts: {
    users: number;
    devices: number;
    pending: number;
    active_sessions: number;
  };
  roots: string[];
  scan: ScanStatus;
  last_scan: Record<string, unknown>;
  online: {
    base: string;
    mirrors: string[];
    download_dir: string;
    vpn_proxy?: string;
    vpn_available?: boolean;
  };
  registration: boolean;
  tmdb: boolean;
  ffmpeg: boolean;
  enrich?: {
    queued: number;
    pending: number;
    done: number;
    failed: number;
    running: boolean;
    worker_started: boolean;
    last_error?: string | null;
  };
  limits: { scan_limit: number; scan_depth: number; max_sessions: number };
};

export type OnlineItem = {
  id: string;
  post_id: string;
  kind: "movie" | "series" | string;
  title: string;
  title_fa: string;
  year?: number | null;
  rating?: string | null;
  image: string;
  url: string;
  imdb_id?: string;
  meta?: string;
  dubbed: boolean;
  hardsub: boolean;
  members_only: boolean;
  votes?: string | null;
};

export type OnlinePost = {
  title: string;
  year?: number | null;
  poster: string;
  sections: {
    key: string;
    label: string;
    links: { url: string; quality: string; encoder: string; filename: string }[];
  }[];
  source_url: string;
};

export type CinemaUser = {
  id: number;
  username: string;
  display_name: string;
  active: boolean;
  devices: number;
  created_at?: string | null;
  last_login_at?: string | null;
};

export type CinemaDevice = {
  id: string;
  user_id: number;
  username: string;
  name: string;
  kind: string;
  status: "pending" | "approved" | "revoked" | string;
  online?: boolean;
  playing?: boolean;
  last_seen_at?: string | null;
  last_ip?: string;
  created_at?: string | null;
};

export function durationLabel(seconds?: number | null): string {
  if (!seconds || seconds <= 0) return "—";
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

export function resolutionLabel(item: MediaItem): string {
  if (item.height) {
    if (item.height >= 2000) return "4K";
    if (item.height >= 1000) return "1080p";
    if (item.height >= 700) return "720p";
    return `${item.height}p`;
  }
  return (item.container || "").toUpperCase();
}

export function titleFor(item: MediaItem): string {
  if (item.kind === "episode" && item.series_name) {
    const se = item.season != null && item.episode != null
      ? `S${String(item.season).padStart(2, "0")}E${String(item.episode).padStart(2, "0")}`
      : "";
    return [item.series_name, se].filter(Boolean).join(" · ");
  }
  return item.title || item.file?.name || "Untitled";
}
