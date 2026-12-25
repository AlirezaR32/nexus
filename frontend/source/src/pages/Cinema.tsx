import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Icon from "../components/Icon";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorNote,
  Modal,
  Spinner,
  Tabs,
  useToast,
} from "../components/ui";
import MovieCard from "../components/cinema/MovieCard";
import MovieDetail from "../components/cinema/MovieDetail";
import OnlinePanel from "../components/cinema/OnlinePanel";
import DevicesPanel from "../components/cinema/DevicesPanel";
import { api, qs } from "../lib/api";
import { bytes } from "../lib/format";
import {
  durationLabel,
  titleFor,
  type CinemaStats,
  type LibraryResponse,
  type MediaItem,
  type ScanStatus,
} from "../lib/cinemaTypes";

type Tab = "library" | "online" | "devices";
type ArtworkCandidate = { path: string; url: string; language?: string | null };
type ArtworkCandidates = { posters: ArtworkCandidate[]; backdrops: ArtworkCandidate[] };
type Sort = "title" | "added" | "year" | "rating" | "size";

const PAGE = 48;

export default function Cinema({ role }: { role?: string } = {}) {
  const toast = useToast();
  const canManage = role === "admin" || role === "operator";
  const [tab, setTab] = useState<Tab>("library");
  const [stats, setStats] = useState<CinemaStats | null>(null);
  const [statsError, setStatsError] = useState<string | null>(null);

  const [q, setQ] = useState("");
  const [genre, setGenre] = useState("");
  const [year, setYear] = useState("");
  const [sort, setSort] = useState<Sort>("title");
  const [order, setOrder] = useState<"asc" | "desc">("asc");
  const [limit, setLimit] = useState(PAGE);
  const [data, setData] = useState<LibraryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<MediaItem | null>(null);
  const [artwork, setArtwork] = useState<ArtworkCandidates | null>(null);
  const [playing, setPlaying] = useState<{ item: MediaItem; mode: "direct" | "remux" } | null>(null);
  const [busy, setBusy] = useState(false);
  const [scanBusy, setScanBusy] = useState(false);
  const [enrichBusy, setEnrichBusy] = useState(false);
  const pollRef = useRef<number | null>(null);

  const loadStats = useCallback(async () => {
    try {
      const s = await api.get<CinemaStats>("/api/cinema/v1/admin/stats");
      setStats(s);
      setStatsError(null);
    } catch (e: any) {
      setStatsError(e.message);
    }
  }, []);

  const loadLibrary = useCallback(async (reset = false) => {
    setLoading(true);
    try {
      const r = await api.get<LibraryResponse>(
        "/api/cinema/v1/admin/library" +
          qs({
            q: q || undefined,
            genre: genre || undefined,
            year: year || undefined,
            sort,
            order: order || undefined,
            limit: reset ? PAGE : limit,
            offset: 0,
            include_hidden: canManage || undefined,
          })
      );
      setData(r);
      setError(null);
      if (reset) setLimit(PAGE);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [q, genre, year, sort, order, limit, canManage]);

  useEffect(() => {
    loadStats();
  }, [loadStats]);

  useEffect(() => {
    loadLibrary(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, genre, year, sort, order, limit]);

  // Keep scan progress fresh while a scan runs.
  useEffect(() => {
    if (!stats?.scan.running && !data?.scan.running) return;
    const id = window.setInterval(() => {
      loadStats();
      loadLibrary(false);
    }, 2000);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stats?.scan.running, data?.scan.running]);

  useEffect(() => () => {
    if (pollRef.current) window.clearInterval(pollRef.current);
  }, []);

  const scan = async (force = false) => {
    setScanBusy(true);
    try {
      const r = await api.post<ScanStatus>("/api/cinema/v1/admin/scan", { force, wait: 5 });
      toast.push(r.running ? "Scan started" : "Scan queued", "ok");
      await loadStats();
      await loadLibrary(false);
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setScanBusy(false);
    }
  };

  const refreshItem = async (id: number) => {
    try {
      const item = await api.get<MediaItem>(`/api/cinema/v1/admin/media/${id}`);
      setSelected(item);
      setData((d) =>
        d ? { ...d, items: d.items.map((i) => (i.id === id ? item : i)) } : d
      );
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  const fetchMetadata = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const item = await api.post<MediaItem>(
        `/api/cinema/v1/admin/media/${selected.id}/metadata`,
        {}
      );
      setSelected(item);
      setData((d) =>
        d ? { ...d, items: d.items.map((i) => (i.id === item.id ? item : i)) } : d
      );
      toast.push("Metadata updated from TMDB", "ok");
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(false);
    }
  };

  const openArtwork = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const r = await api.get<ArtworkCandidates>(`/api/cinema/v1/admin/media/${selected.id}/artwork`);
      setArtwork(r);
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(false);
    }
  };

  const chooseArtwork = async (payload: { poster_path?: string; backdrop_path?: string }) => {
    if (!selected) return;
    setBusy(true);
    try {
      await api.post(`/api/cinema/v1/admin/media/${selected.id}/artwork`, payload);
      await refreshItem(selected.id);
      setArtwork(null);
      toast.push(payload.poster_path ? "Poster updated" : "Backdrop updated", "ok");
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(false);
    }
  };

  const toggleHidden = async (hidden: boolean) => {
    if (!selected) return;
    try {
      await api.post(`/api/cinema/v1/admin/media/${selected.id}/hidden`, { hidden });
      toast.push(hidden ? "Hidden from clients" : "Visible to clients", "ok");
      setSelected(null);
      await loadLibrary(false);
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  const forget = async () => {
    if (!selected) return;
    if (!window.confirm("Remove this title from the library? The file on disk is not deleted.")) return;
    try {
      await api.del(`/api/cinema/v1/admin/media/${selected.id}`);
      toast.push("Removed from library (file untouched)", "ok");
      setSelected(null);
      await loadLibrary(true);
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  const cleanupMissing = async () => {
    try {
      const r: any = await api.post("/api/cinema/v1/admin/library/cleanup-missing");
      toast.push(`Removed ${r.removed} missing row(s)`, "ok");
      await loadStats();
      await loadLibrary(false);
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  const enrichAll = async () => {
    setEnrichBusy(true);
    try {
      const r: any = await api.post("/api/cinema/v1/admin/library/enrich-all", {});
      toast.push(`Cover lookup queued for ${r.queued} title(s)`, "ok");
      await loadStats();
      // refresh the queue counter a few times while the worker runs
      setTimeout(loadStats, 8000);
      setTimeout(loadStats, 20000);
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setEnrichBusy(false);
    }
  };

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const scanInfo: ScanStatus | undefined = data?.scan ?? stats?.scan;
  const filtered = !!(q || genre || year);

  const subtitleCount = useMemo(
    () => items.reduce((n, i) => n + (i.subtitles?.length || 0), 0),
    [items]
  );

  return (
    <div className="space-y-4">
      {/* Stats */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <div className="label">Library</div>
          <div className="mt-1 text-[22px] font-semibold text-slate-100">
            {stats?.library.total ?? "—"}
            <span className="ml-2 text-[12px] font-normal text-slate-500">
              {stats?.library.movies ?? 0} movies · {stats?.library.episodes ?? 0} episodes
            </span>
          </div>
          <div className="mt-1 text-2xs text-slate-500">
            {bytes(stats?.library.size)} on disk
            {stats?.library.hidden ? ` · ${stats.library.hidden} hidden` : ""}
            {stats?.library.missing ? ` · ${stats.library.missing} missing` : ""}
          </div>
        </Card>
        <Card>
          <div className="label">Last scan</div>
          <div className="mt-1 flex items-center gap-2 text-[13px] text-slate-200">
            {scanInfo?.running ? (
              <>
                <Spinner /> scanning {scanInfo.current_root ? scanInfo.current_root.split("/").pop() : ""}
              </>
            ) : stats?.last_scan?.finished_at ? (
              <>
                <Icon name="check" size={13} className="text-good" />
                {new Date(Number(stats.last_scan.finished_at) * 1000).toLocaleString()}
              </>
            ) : (
              <span className="text-slate-500">never scanned</span>
            )}
          </div>
          <div className="mt-1 text-2xs text-slate-500">
            {scanInfo?.running
              ? `${scanInfo.scanned ?? 0} files · ${scanInfo.added ?? 0} new`
              : stats?.last_scan?.scanned != null
                ? `${stats.last_scan.scanned} files · ${stats.last_scan.added} added · ${stats.last_scan.updated} updated`
                : "Scan indexes files and reads duration, codecs and subtitles."}
          </div>
        </Card>
        <Card>
          <div className="label">Cinema accounts</div>
          <div className="mt-1 text-[22px] font-semibold text-slate-100">
            {stats?.accounts.users ?? "—"}
            <span className="ml-2 text-[12px] font-normal text-slate-500">
              {stats?.accounts.devices ?? 0} devices
            </span>
          </div>
          <div className="mt-1 text-2xs text-slate-500">
            {stats?.accounts.pending ? `${stats.accounts.pending} waiting for approval · ` : ""}
            {stats?.accounts.active_sessions ?? 0} active playback session(s)
          </div>
        </Card>
        <Card>
          <div className="label">Sources</div>
          <div className="mt-1 flex flex-wrap gap-1.5">
            <Badge tone="ok" dot>local</Badge>
            <Badge tone={stats?.tmdb ? "ok" : "muted"}>TMDB</Badge>
            <Badge tone={stats?.online?.base ? "info" : "muted"}>Film2Media</Badge>
          </div>
          <div className="mt-2 text-2xs text-slate-500">
            {stats?.ffmpeg ? "ffmpeg available for remux" : "no ffmpeg — direct play only"}
            {scanInfo?.truncated ? " · scan truncated" : ""}
          </div>
        </Card>
      </div>

      {statsError && <ErrorNote>{statsError}</ErrorNote>}

      <Tabs
        value={tab}
        onChange={(id) => setTab(id as Tab)}
        tabs={[
          { id: "library", label: "Library", count: total || undefined },
          { id: "online", label: "Online" },
          { id: "devices", label: "Devices", count: stats?.accounts.pending || undefined },
        ]}
      />

      {tab === "library" && (
        <>
          <Card bodyClass="p-3">
            <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
              <div className="relative min-w-0 flex-1">
                <Icon name="search" size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-600" />
                <input
                  className="field pl-8"
                  placeholder="Search title, series or overview…"
                  value={q}
                  onChange={(e) => {
                    setQ(e.target.value);
                    setLimit(PAGE);
                  }}
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select className="field w-auto min-w-[120px]" value={genre}
                  onChange={(e) => { setGenre(e.target.value); setLimit(PAGE); }}>
                  <option value="">All genres</option>
                  {(data?.facets.genres || []).map(([g, n]) => (
                    <option key={g} value={g}>{g} ({n})</option>
                  ))}
                </select>
                <select className="field w-auto min-w-[100px]" value={year}
                  onChange={(e) => { setYear(e.target.value); setLimit(PAGE); }}>
                  <option value="">All years</option>
                  {(data?.facets.years || []).map(([y, n]) => (
                    <option key={y} value={y}>{y} ({n})</option>
                  ))}
                </select>
                <select className="field w-auto" value={sort}
                  onChange={(e) => { setSort(e.target.value as Sort); setLimit(PAGE); }}>
                  <option value="title">Title</option>
                  <option value="added">Recently added</option>
                  <option value="year">Year</option>
                  <option value="rating">Rating</option>
                  <option value="size">Size</option>
                </select>
                <Button size="sm" variant="ghost" onClick={() => setOrder((o) => (o === "asc" ? "desc" : "asc"))}
                  title="Reverse order">
                  <Icon name="down" size={12} className={order === "desc" ? "rotate-180" : ""} />
                </Button>
                {canManage && (
                  <>
                    <Button size="sm" onClick={() => scan(false)} disabled={scanBusy || !!scanInfo?.running}>
                      {scanBusy || scanInfo?.running ? <Spinner /> : <Icon name="refresh" size={12} />}
                      Scan
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => scan(true)} disabled={scanBusy || !!scanInfo?.running}>
                      Force
                    </Button>
                    <Button size="sm" variant="ghost" onClick={enrichAll}
                      disabled={enrichBusy} title="Look up posters and metadata for every title without cover art">
                      {enrichBusy ? <Spinner /> : <Icon name="film" size={12} />} Fetch covers
                    </Button>
                    {(stats?.enrich?.pending ?? 0) > 0 && (
                      <Badge tone="info">cover lookup: {stats?.enrich.pending} queued</Badge>
                    )}
                    {(stats?.library.missing ?? 0) > 0 && (
                      <Button size="sm" variant="ghost" onClick={cleanupMissing}>
                        <Icon name="trash" size={12} /> Clean missing
                      </Button>
                    )}
                  </>
                )}
              </div>
            </div>
            {scanInfo?.running && (
              <div className="mt-3">
                <div className="mb-1 flex justify-between text-2xs text-slate-500">
                  <span className="truncate">{scanInfo.current_root}</span>
                  <span>{scanInfo.scanned ?? 0} scanned · {scanInfo.added ?? 0} new</span>
                </div>
                <div className="h-1 overflow-hidden rounded-full bg-white/[0.06]">
                  <div className="h-full w-1/3 animate-pulse rounded-full bg-accent" />
                </div>
              </div>
            )}
            {scanInfo?.truncated && (
              <p className="mt-2 text-2xs text-warn">
                Scan truncated at {stats?.limits.scan_limit} files. Raise NEXUS_CINEMA_SCAN_LIMIT to index the rest.
              </p>
            )}
          </Card>

          {error && <ErrorNote>{error}</ErrorNote>}
          {loading && !data && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
              {Array.from({ length: 12 }).map((_, i) => (
                <div key={i} className="aspect-[2/3] animate-pulse rounded-xl bg-ink-900/80" />
              ))}
            </div>
          )}

          {!loading && items.length === 0 && !error && (
            <Card>
              <Empty icon="film">
                {filtered
                  ? "No titles match these filters."
                  : stats?.library.total === 0
                    ? "The library is empty. Point NEXUS_CINEMA_ROOTS at your media folder and run a scan."
                    : "Nothing to show."}
              </Empty>
              {!filtered && canManage && (
                <div className="mt-3 flex justify-center">
                  <Button variant="primary" onClick={() => scan(true)} disabled={scanBusy}>
                    <Icon name="refresh" size={12} /> Scan media folder
                  </Button>
                </div>
              )}
            </Card>
          )}

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
            {items.map((it) => (
              <MovieCard key={it.id} item={it} onOpen={setSelected} />
            ))}
          </div>

          {items.length > 0 && items.length < total && (
            <div className="flex justify-center pt-1">
              <Button onClick={() => setLimit((l) => l + PAGE)} disabled={loading}>
                {loading ? <Spinner /> : <Icon name="down" size={12} />}
                Load more ({items.length} of {total})
              </Button>
            </div>
          )}

          {items.length > 0 && (
            <p className="text-center text-2xs text-slate-600">
              {total} titles · {subtitleCount} subtitle track(s) indexed
            </p>
          )}
        </>
      )}

      {tab === "online" && (
        <OnlinePanel
          downloadDir={stats?.online.download_dir || "the configured download folder"}
          vpnAvailable={!!stats?.online.vpn_available}
          vpnProxy={stats?.online.vpn_proxy || ""}
        />
      )}

      {tab === "devices" && <DevicesPanel canManage={canManage} />}

      <MovieDetail
        item={selected}
        onClose={() => setSelected(null)}
        onPlay={(mode) => selected && setPlaying({ item: selected, mode })}
        onMetadata={fetchMetadata}
        onArtwork={openArtwork}
        onToggleHidden={toggleHidden}
        onForget={forget}
        busy={busy}
        tmdbAvailable={!!stats?.tmdb}
        canManage={canManage}
      />

      <Modal open={!!artwork} onClose={() => setArtwork(null)} title="Choose artwork" wide>
        {artwork && (
          <div className="space-y-4">
            <p className="text-2xs text-slate-500">
              Online images from TMDB. Pick one to download it and use it as this title's artwork.
            </p>
            <div>
              <div className="label mb-2">Posters</div>
              <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
                {artwork.posters.map((p) => (
                  <button key={p.path} disabled={busy} onClick={() => chooseArtwork({ poster_path: p.path })}
                    className="overflow-hidden rounded-lg border border-white/[0.08] transition hover:border-accent disabled:opacity-50">
                    <img src={p.url} alt="" loading="lazy" className="aspect-[2/3] w-full object-cover" />
                  </button>
                ))}
                {artwork.posters.length === 0 && <span className="text-2xs text-slate-500">No posters found.</span>}
              </div>
            </div>
            <div>
              <div className="label mb-2">Backdrops</div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {artwork.backdrops.map((p) => (
                  <button key={p.path} disabled={busy} onClick={() => chooseArtwork({ backdrop_path: p.path })}
                    className="overflow-hidden rounded-lg border border-white/[0.08] transition hover:border-accent disabled:opacity-50">
                    <img src={p.url} alt="" loading="lazy" className="aspect-video w-full object-cover" />
                  </button>
                ))}
                {artwork.backdrops.length === 0 && <span className="text-2xs text-slate-500">No backdrops found.</span>}
              </div>
            </div>
          </div>
        )}
      </Modal>

      <Modal open={!!playing} onClose={() => setPlaying(null)} title={playing ? titleFor(playing.item) : "Player"} wide>
        {playing && (
          <div className="space-y-2">
            <video
              key={playing.mode + playing.item.id}
              src={
                playing.mode === "direct"
                  ? `/api/files/raw?path=${encodeURIComponent(playing.item.file.path || "")}`
                  : `/api/files/stream?path=${encodeURIComponent(playing.item.file.path || "")}`
              }
              controls
              autoPlay
              className="w-full rounded-lg bg-black"
              style={{ maxHeight: "70vh" }}
            />
            <div className="flex flex-wrap items-center justify-between gap-2 text-2xs text-slate-500">
              <span>
                {playing.mode === "direct"
                  ? "Direct play with HTTP Range. MKV/AVI may fail in some browsers."
                  : "Remux to fragmented MP4 (codec copy, no re-encode). Seeking is limited to buffered data."}
              </span>
              <span>{durationLabel(playing.item.duration_s)} · {bytes(playing.item.size)}</span>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
