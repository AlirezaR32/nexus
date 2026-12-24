import { useEffect, useState } from "react";
import Icon from "../Icon";
import { Badge, Button, Card, Empty, ErrorNote, Modal, Spinner, useToast } from "../ui";
import { api, qs } from "../../lib/api";
import type { OnlineItem, OnlinePost } from "../../lib/cinemaTypes";

export default function OnlinePanel({
  downloadDir,
  vpnAvailable = false,
  vpnProxy = "",
}: {
  downloadDir: string;
  vpnAvailable?: boolean;
  vpnProxy?: string;
}) {
  const toast = useToast();
  const [query, setQuery] = useState("");
  const [viaVpn, setViaVpn] = useState(false);
  const [items, setItems] = useState<OnlineItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const [post, setPost] = useState<OnlinePost | null>(null);
  const [postLoading, setPostLoading] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      if (query.trim().length >= 2) runSearch(query.trim());
    }, 450);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  const runSearch = async (q: string) => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.get<{ items: OnlineItem[] }>(
        `/api/cinema/v1/admin/online/search${qs({ q, limit: 30 })}`
      );
      setItems(r.items || []);
      setSearched(true);
    } catch (e: any) {
      setError(e.message);
      setItems([]);
    } finally {
      setLoading(false);
    }
  };

  const openPost = async (item: OnlineItem) => {
    setPostLoading(true);
    setPost(null);
    try {
      const r = await api.get<OnlinePost>(
        `/api/cinema/v1/admin/online/post${qs({ url: item.url })}`
      );
      setPost(r);
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setPostLoading(false);
    }
  };

  const download = async (urls: string[]) => {
    setDownloading(urls[0]);
    try {
      const r: any = await api.post("/api/cinema/v1/admin/online/download", {
        urls,
        via_vpn: viaVpn && vpnAvailable,
      });
      toast.push(
        `Scheduled ${r.gids?.length ?? urls.length} download(s)${r.via_vpn ? " via VPN" : " directly"}`,
        "ok"
      );
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setDownloading(null);
    }
  };

  return (
    <Card
      title="Online catalog — Film2Media"
      icon="search"
      subtitle={`search the public catalog, then send links to aria2 (target: ${downloadDir})`}
      bodyClass="p-0"
    >
      <div className="border-b border-white/[0.05] p-3">
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative min-w-0 flex-1">
            <Icon name="search" size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-600" />
            <input
              className="field pl-8"
              placeholder="Search a movie or series…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <Button variant="primary" onClick={() => runSearch(query.trim())} disabled={loading || query.trim().length < 2}>
            {loading ? <Spinner /> : <Icon name="search" size={12} />} Search
          </Button>
        </div>
        <p className="mt-2 text-2xs text-slate-500">
          NEXUS reads the catalog only. Files are downloaded by aria2 into the target folder and appear in the library after a scan.
        </p>
      </div>

      {error && <div className="p-3"><ErrorNote>{error}</ErrorNote></div>}

      <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
        {items.map((it) => (
          <button
            key={it.id}
            onClick={() => openPost(it)}
            className="group flex flex-col overflow-hidden rounded-xl border border-white/[0.06] bg-ink-900/60 text-left transition hover:border-accent/40 focus:outline-none focus:ring-2 focus:ring-accent/60"
          >
            <div className="relative aspect-[2/3] w-full overflow-hidden bg-ink-800">
              {it.image ? (
                <img src={it.image} alt="" loading="lazy" className="h-full w-full object-cover" />
              ) : (
                <div className="grid h-full place-items-center text-slate-600">
                  <Icon name="film" size={26} />
                </div>
              )}
              {it.members_only && (
                <span className="absolute right-1.5 top-1.5 rounded bg-warn/90 px-1.5 py-0.5 text-[9px] font-semibold text-ink-950">
                  MEMBERS
                </span>
              )}
            </div>
            <div className="p-2">
              <div className="line-clamp-2 text-[11.5px] font-medium leading-tight text-slate-200">
                {it.title}
              </div>
              <div className="mt-1 flex flex-wrap gap-1 text-[10px] text-slate-500">
                {it.year ? <span>{it.year}</span> : null}
                {it.dubbed && <Badge tone="ok">dub</Badge>}
                {it.hardsub && <Badge tone="info">sub</Badge>}
              </div>
            </div>
          </button>
        ))}
      </div>

      {!loading && searched && items.length === 0 && !error && (
        <Empty icon="search">No results. Film2Media may be unreachable from this server; try a mirror via NEXUS_FILM2MEDIA_MIRRORS.</Empty>
      )}

      <Modal open={!!post || postLoading} onClose={() => setPost(null)} title={post?.title || "Loading…"} wide>
        {postLoading && <div className="p-4"><Spinner /></div>}
        {post && (
          <div className="space-y-4">
            <div className="flex gap-4">
              {post.poster && (
                <img src={post.poster} alt="" className="h-40 w-28 rounded-lg object-cover" />
              )}
              <div className="min-w-0 flex-1">
                <div className="text-[15px] font-semibold text-slate-100">{post.title}</div>
                <div className="mt-1 text-2xs text-slate-500">
                  {post.year ? `${post.year} · ` : ""}Film2Media
                </div>
                <p className="mt-2 text-2xs leading-relaxed text-slate-400">
                  Links are direct media files from the catalog. Choose a quality; aria2 downloads it to {downloadDir}.
                </p>
                <label className="mt-2 flex items-center gap-2 text-[11.5px] text-slate-300">
                  <input
                    type="checkbox"
                    checked={viaVpn && vpnAvailable}
                    disabled={!vpnAvailable}
                    onChange={(e) => setViaVpn(e.target.checked)}
                  />
                  Download through VPN
                  <span className="text-2xs text-slate-600">
                    {vpnAvailable ? vpnProxy : "VPN proxy not configured"}
                  </span>
                </label>
              </div>
            </div>

            {post.sections.map((section) => (
              <div key={section.key}>
                <div className="label mb-1.5">{section.label}</div>
                <div className="divide-y divide-white/[0.05] overflow-hidden rounded-lg border border-white/[0.06]">
                  {section.links.map((link) => (
                    <div key={link.url} className="flex items-center gap-3 px-3 py-2">
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12px] text-slate-200">
                          {link.quality}
                          {link.encoder ? <span className="text-slate-500"> · {link.encoder}</span> : null}
                        </div>
                        <div className="truncate font-mono text-[10px] text-slate-600" title={link.url}>
                          {link.filename}
                        </div>
                      </div>
                      <Button
                        size="sm"
                        variant="primary"
                        disabled={downloading === link.url}
                        onClick={() => download([link.url])}
                      >
                        {downloading === link.url ? <Spinner /> : <Icon name="download" size={11} />}
                        {viaVpn && vpnAvailable ? "VPN" : "Download"}
                      </Button>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </Modal>
    </Card>
  );
}
