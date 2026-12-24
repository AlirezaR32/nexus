import { useEffect, useState } from "react";
import Icon from "../Icon";
import { Button, Card, Empty, ErrorNote, Spinner } from "../ui";
import { api } from "../../lib/api";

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

type JfStatus = { url: string; api_key_set: boolean; http_ok: boolean };

export default function JellyfinPanel() {
  const [status, setStatus] = useState<JfStatus | null>(null);
  const [items, setItems] = useState<JfItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    api.get<JfStatus>("/api/cinema/jellyfin/status").then(setStatus).catch(() => setStatus(null));
  }, []);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.get<{ items: JfItem[] }>("/api/cinema/jellyfin/items?limit=120");
      setItems(r.items || []);
      setLoaded(true);
    } catch (e: any) {
      setError(e.message);
      setItems([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card
      title="Jellyfin library"
      icon="play"
      subtitle={status?.api_key_set ? status.url : "set NEXUS_JELLYFIN_API_KEY to browse the Jellyfin server"}
      bodyClass="p-0"
      right={
        <Button size="sm" variant="ghost" onClick={load} disabled={loading || !status?.api_key_set}>
          {loading ? <Spinner /> : <Icon name="refresh" size={12} />} Reload
        </Button>
      }
    >
      {error && <div className="p-4"><ErrorNote>{error}</ErrorNote></div>}
      <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
        {items.map((it) => (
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
      {!loading && loaded && items.length === 0 && !error && (
        <div className="p-4">
          <Empty icon="film">No items returned.</Empty>
        </div>
      )}
      {!loaded && !loading && (
        <div className="p-4">
          <Empty icon="play">Load the Jellyfin library on demand. NEXUS never merges it into the local library, so one file never appears twice.</Empty>
        </div>
      )}
    </Card>
  );
}
