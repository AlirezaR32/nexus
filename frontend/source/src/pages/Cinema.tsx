import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { Badge, Button, Card, Empty, ErrorNote, Modal, Spinner, Stat, useToast } from "../components/ui";
import { bytes } from "../lib/format";

type LocalItem = {
  name: string;
  path: string;
  size: number;
  mtime: number;
  ext: string;
  play_url: string;
  stream_url: string;
};

type JfItem = {
  id: string;
  name: string;
  type: string;
  year?: number;
  overview?: string;
  duration_s?: number;
  genres?: string[];
  image_url?: string;
  play_url?: string;
};

export default function Cinema() {
  const toast = useToast();
  const { data, error, loading, reload } = usePoll<any>("/api/cinema", 15000);
  const jfStatus = usePoll<any>("/api/cinema/jellyfin/status", 15000);
  const [tab, setTab] = useState<"local" | "jellyfin">("local");
  const [playing, setPlaying] = useState<{ url: string; name: string; stream?: boolean } | null>(null);
  const [jfItems, setJfItems] = useState<JfItem[]>([]);
  const [jfLoading, setJfLoading] = useState(false);
  const [jfErr, setJfErr] = useState<string | null>(null);
  const [downloadUrl, setDownloadUrl] = useState("");
  const [downloadDir, setDownloadDir] = useState("");
  const [adding, setAdding] = useState(false);
  const [coverTitle, setCoverTitle] = useState("");
  const [coverResult, setCoverResult] = useState<any>(null);
  const [coverBusy, setCoverBusy] = useState(false);

  const locals: LocalItem[] = data?.items ?? [];

  const loadJellyfin = async () => {
    setJfLoading(true);
    setJfErr(null);
    try {
      const r: any = await api.get("/api/cinema/jellyfin/items?limit=120");
      setJfItems(r.items || []);
    } catch (e: any) {
      setJfErr(e.message);
      setJfItems([]);
    } finally {
      setJfLoading(false);
    }
  };

  useEffect(() => {
    if (tab === "jellyfin") loadJellyfin();
  }, [tab]);

  const addDownload = async () => {
    if (!downloadUrl.trim() || adding) return;
    setAdding(true);
    try {
      const r: any = await api.post("/api/cinema/download", {
        urls: downloadUrl,
        dir: downloadDir.trim() || undefined,
      });
      toast.push(`Scheduled ${r.gids?.length ?? 1} download(s)`, "ok");
      setDownloadUrl("");
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setAdding(false);
    }
  };

  const fetchCover = async () => {
    if (!coverTitle.trim() || coverBusy) return;
    setCoverBusy(true);
    setCoverResult(null);
    try {
      const r: any = await api.post("/api/cinema/cover", { title: coverTitle.trim() });
      setCoverResult(r);
      toast.push("Cover fetched", "ok");
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setCoverBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Stats */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <Stat label="Local videos" value={locals.length} hint="scanned roots" />
        </Card>
        <Card>
          <Stat label="Jellyfin" value={jfStatus.data?.http_ok ? "online" : "offline"} hint={jfStatus.data?.url} tone={jfStatus.data?.http_ok ? "ok" : "warn"} />
        </Card>
        <Card>
          <Stat label="Jellyfin API" value={jfStatus.data?.api_key_set ? "configured" : "not set"} hint="NEXUS_JELLYFIN_API_KEY" tone={jfStatus.data?.api_key_set ? "ok" : "default"} />
        </Card>
        <Card>
          <Stat label="TMDB" value={data?.tmdb_configured ? "configured" : "not set"} hint="NEXUS_TMDB_API_KEY" tone={data?.tmdb_configured ? "ok" : "default"} />
        </Card>
      </div>

      {/* Tabs */}
      <div className="flex gap-2">
        <Button variant={tab === "local" ? "primary" : "ghost"} onClick={() => setTab("local")}>
          <Icon name="film" size={12} /> Local files
        </Button>
        <Button variant={tab === "jellyfin" ? "primary" : "ghost"} onClick={() => setTab("jellyfin")}>
          <Icon name="play" size={12} /> Jellyfin
        </Button>
      </div>

      {error && <ErrorNote>{error}</ErrorNote>}

      {/* Local tab */}
      {tab === "local" && (
        <Card title="Local video library" icon="film" subtitle="click a card to play; large focus for TV remote" bodyClass="p-0">
          {loading && !data && <div className="p-4"><Spinner /></div>}
          <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
            {locals.map((it) => (
              <button
                key={it.path}
                onClick={() => setPlaying({ url: it.play_url, name: it.name, stream: false })}
                className="group flex flex-col overflow-hidden rounded-xl border border-white/[0.06] bg-ink-900/60 text-left transition hover:border-accent/40 focus:outline-none focus:ring-2 focus:ring-accent/60"
              >
                <div className="grid aspect-video place-items-center bg-ink-800 text-slate-600">
                  <Icon name="play" size={32} />
                </div>
                <div className="p-2">
                  <div className="truncate text-[12.5px] font-medium text-slate-200" title={it.name}>{it.name}</div>
                  <div className="mt-0.5 text-2xs text-slate-500">{it.ext.toUpperCase()} · {bytes(it.size)}</div>
                </div>
              </button>
            ))}
          </div>
          {!loading && locals.length === 0 && (
            <div className="p-4">
              <Empty icon="film">No video files found in the allowed roots.</Empty>
            </div>
          )}
        </Card>
      )}

      {/* Jellyfin tab */}
      {tab === "jellyfin" && (
        <Card title="Jellyfin library" icon="play" subtitle="items from the media server" bodyClass="p-0">
          {jfLoading && <div className="p-4"><Spinner /></div>}
          {jfErr && <div className="p-4"><ErrorNote>{jfErr}</ErrorNote></div>}
          <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
            {jfItems.map((it) => (
              <button
                key={it.id}
                onClick={() => it.play_url && window.open(it.play_url, "_blank")}
                className="group flex flex-col overflow-hidden rounded-xl border border-white/[0.06] bg-ink-900/60 text-left transition hover:border-accent/40 focus:outline-none focus:ring-2 focus:ring-accent/60"
              >
                <div className="aspect-[2/3] w-full overflow-hidden bg-ink-800">
                  {it.image_url ? (
                    <img src={it.image_url} alt={it.name} className="h-full w-full object-cover" loading="lazy" />
                  ) : (
                    <div className="grid h-full place-items-center text-slate-600">
                      <Icon name="film" size={32} />
                    </div>
                  )}
                </div>
                <div className="p-2">
                  <div className="truncate text-[12.5px] font-medium text-slate-200" title={it.name}>{it.name}</div>
                  <div className="mt-0.5 text-2xs text-slate-500">
                    {it.year ? `${it.year} · ` : ""}{it.type}
                    {it.duration_s ? ` · ${Math.round(it.duration_s / 60)}m` : ""}
                  </div>
                </div>
              </button>
            ))}
          </div>
          {!jfLoading && jfItems.length === 0 && !jfErr && (
            <div className="p-4">
              <Empty icon="film">
                {jfStatus.data?.api_key_set ? "No items returned." : "Set NEXUS_JELLYFIN_API_KEY to browse Jellyfin."}
              </Empty>
            </div>
          )}
          <div className="border-t border-white/[0.05] p-3">
            <Button size="sm" variant="ghost" onClick={loadJellyfin} disabled={jfLoading}>
              <Icon name="refresh" size={12} /> Reload
            </Button>
          </div>
        </Card>
      )}

      {/* Schedule download */}
      <Card title="Schedule a download" icon="download" subtitle="paste a link; aria2 fetches it for future watching">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            className="field min-w-0 flex-1 font-mono text-[11.5px]"
            placeholder="https://example.com/movie.mkv"
            value={downloadUrl}
            onChange={(e) => setDownloadUrl(e.target.value)}
          />
          <input
            className="field w-full sm:w-48 font-mono text-[11.5px]"
            placeholder="/srv/downloads"
            value={downloadDir}
            onChange={(e) => setDownloadDir(e.target.value)}
          />
          <Button variant="primary" onClick={addDownload} disabled={adding || !downloadUrl.trim()}>
            {adding ? <Spinner /> : <Icon name="plus" size={12} />} Schedule
          </Button>
        </div>
        <p className="mt-2 text-2xs text-slate-500">
          Files land in the chosen folder and appear in the Local tab on the next scan. Manage progress on the Downloads page.
        </p>
      </Card>

      {/* Cover fetch */}
      <Card title="Auto-download cover" icon="eye" subtitle="TMDB metadata + poster (needs NEXUS_TMDB_API_KEY)">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            className="field min-w-0 flex-1 text-[11.5px]"
            placeholder="Movie title"
            value={coverTitle}
            onChange={(e) => setCoverTitle(e.target.value)}
          />
          <Button variant="primary" onClick={fetchCover} disabled={coverBusy || !coverTitle.trim() || !data?.tmdb_configured}>
            {coverBusy ? <Spinner /> : <Icon name="download" size={12} />} Fetch cover
          </Button>
        </div>
        {coverResult && (
          <div className="mt-3 flex gap-3">
            {coverResult.cover_url && (
              <img src={coverResult.cover_url} alt={coverResult.title} className="h-24 w-16 rounded object-cover" />
            )}
            <div className="min-w-0 flex-1">
              <div className="text-[13px] font-medium text-slate-200">{coverResult.title} {coverResult.year ? `(${coverResult.year})` : ""}</div>
              <div className="mt-1 text-2xs text-slate-500 line-clamp-3">{coverResult.overview}</div>
              {coverResult.cover_path && <div className="mt-1 font-mono text-2xs text-slate-600">{coverResult.cover_path}</div>}
            </div>
          </div>
        )}
      </Card>

      {/* Player modal */}
      <Modal open={!!playing} onClose={() => setPlaying(null)} title={playing?.name || "Player"}>
        {playing && (
          <div className="space-y-2">
            <video
              src={playing.url}
              controls
              autoPlay
              className="w-full rounded-lg bg-black"
              style={{ maxHeight: "70vh" }}
            />
            <div className="text-2xs text-slate-500">
              If playback fails for MKV/AVI/TS, use the stream (remux) link instead.
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
