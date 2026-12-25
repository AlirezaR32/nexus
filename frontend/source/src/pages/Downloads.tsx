import { useCallback, useEffect, useState } from "react";
import { api, qs } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { Badge, Button, Card, Empty, ErrorNote, Meter, Modal, Spinner, Stat, Tabs, useToast } from "../components/ui";
import { ago, bytes, rate } from "../lib/format";

const LIMITS = [
  { v: 0, label: "Unlimited" },
  { v: 128 * 1024, label: "128 KB/s" },
  { v: 512 * 1024, label: "512 KB/s" },
  { v: 1024 * 1024, label: "1 MB/s" },
  { v: 2 * 1024 * 1024, label: "2 MB/s" },
  { v: 5 * 1024 * 1024, label: "5 MB/s" },
  { v: 10 * 1024 * 1024, label: "10 MB/s" },
];

const STATUS_TONE: Record<string, string> = {
  active: "info",
  waiting: "warn",
  paused: "muted",
  complete: "ok",
  error: "danger",
  removed: "muted",
};

const HIST_TONE: Record<string, string> = {
  complete: "ok",
  error: "danger",
  removed: "muted",
};

function statusLabel(s: string): string {
  if (s === "complete") return "done";
  return s || "unknown";
}

/* ------------------------------------------------------------------ queue -- */

function QueueView(props: {
  data: any; error: string; loading: boolean; reload: () => void;
  urls: string; setUrls: (v: string) => void;
  dir: string; setDir: (v: string) => void;
  limit: number; changeLimit: (v: number) => void;
  inited: boolean; adding: boolean; add: () => void;
  viaVpn: boolean; setViaVpn: (v: boolean) => void;
  route: "default" | "direct" | "vpn"; setRoute: (r: "default" | "direct" | "vpn") => void;
  browse: boolean; setBrowse: (v: boolean) => void;
  busy: string | null; act: (path: string, body: any, okMsg: string, key: string) => void;
  remove: (it: any) => void;
}) {
  const {
    data, error, loading, reload, urls, setUrls, dir, setDir, limit, changeLimit,
    inited, adding, add, viaVpn, setViaVpn, route, setRoute, browse, setBrowse,
    busy, act, remove,
  } = props;
  const engine = data?.engine;
  const stats = data?.stats;
  const vpn = data?.vpn;
  const defaultRoute: string = data?.default_route || "direct";
  const items: any[] = data?.items ?? [];
  const dirs: string[] = data?.dirs ?? [];
  const vpnAvailable = !!engine?.vpn_available;

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Card><Stat label="Download speed" value={rate(stats?.speed)} hint={`${stats?.active ?? 0} active`} /></Card>
        <Card><Stat label="Waiting" value={stats?.waiting ?? 0} hint="queued" /></Card>
        <Card><Stat label="Finished entries" value={stats?.stopped ?? 0} hint="kept until cleared" /></Card>
        <Card>
          <Stat
            label="Engine"
            value={engine?.version ? `aria2 ${engine.version}` : "offline"}
            hint={engine?.dir}
            tone={engine?.version ? "ok" : "warn"}
          />
        </Card>
        <Card>
          <Stat
            label="VPN route"
            value={
              vpn?.status === "external"
                ? vpn?.healthy
                  ? "external ✓"
                  : "external ✗"
                : vpn?.configured
                  ? vpn?.healthy
                    ? "healthy"
                    : "down"
                  : "unconfigured"
            }
            hint={vpn?.proxy_url || "set a node on the Telegram page"}
            tone={vpn?.healthy ? "ok" : "warn"}
          />
        </Card>
      </div>

      <Card title="Add download" icon="download" subtitle="one link per line: http, https or ftp">
        <textarea
          className="field min-h-[74px] w-full resize-y font-mono text-[11.5px]"
          placeholder="https://example.com/file.iso"
          value={urls}
          onChange={(e) => setUrls(e.target.value)}
        />
        <div className="mt-2 flex flex-col gap-2 sm:flex-row">
          <input
            className="field min-w-0 flex-1 font-mono text-[11.5px]"
            placeholder="/srv/downloads"
            value={dir}
            list="dl-dirs"
            onChange={(e) => setDir(e.target.value)}
          />
          <datalist id="dl-dirs">
            {dirs.map((d) => <option key={d} value={d} />)}
          </datalist>
          <Button variant="ghost" onClick={() => setBrowse(true)}>
            <Icon name="folder" size={12} /> Browse
          </Button>
          <div className="flex items-center gap-2" title={!vpnAvailable ? "VPN proxy not configured (NEXUS_DOWNLOAD_PROXY_URL)" : "Route this download through the VPN proxy"}>
            <span className="text-[11.5px] text-slate-400">Route</span>
            {["default", "direct", "vpn"].map((r) => (
              <Button key={r} size="sm" variant={route === r ? "primary" : "ghost"}
                disabled={r === "vpn" && !vpnAvailable}
                onClick={() => setRoute(r as "default" | "direct" | "vpn")}>
                {r === "default" ? `Default (${defaultRoute})` : r === "direct" ? "Direct" : "VPN"}
              </Button>
            ))}
          </div>
          {route === "default" && vpnAvailable && (
            <label className="flex items-center gap-1.5 text-[11.5px] text-slate-300">
              <input type="checkbox" checked={viaVpn} onChange={(e) => setViaVpn(e.target.checked)} />
              <Icon name="vpn" size={12} /> pin to VPN
            </label>
          )}
          <Button variant="primary" onClick={add} disabled={adding || !urls.trim()}>
            {adding ? <Spinner /> : <Icon name="plus" size={12} />} Add
          </Button>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-2xs text-slate-500">
          <span>Save to a folder inside /home, /srv, /mnt or /media. The folder must exist.</span>
          <span className="ml-auto flex items-center gap-1.5">
            <span>Speed limit</span>
            <select
              className="field h-7 w-28 py-0.5 text-[11.5px]"
              value={limit}
              onChange={(e) => changeLimit(Number(e.target.value))}
            >
              {LIMITS.map((l) => <option key={l.v} value={l.v}>{l.label}</option>)}
              {LIMITS.every((l) => l.v !== limit) && <option value={limit}>custom</option>}
            </select>
          </span>
        </div>
      </Card>

      {error && <ErrorNote>{error}</ErrorNote>}

      <Card
        title="Queue"
        icon="download"
        subtitle={engine?.dir ? `default folder ${engine.dir}` : undefined}
        bodyClass="p-0"
        right={
          <>
            <Button size="sm" variant="ghost" onClick={() => act("/api/downloads/pause-all", {}, "All downloads paused", "pa")} disabled={!items.length}>
              Pause all
            </Button>
            <Button size="sm" variant="ghost" onClick={() => act("/api/downloads/resume-all", {}, "All downloads resumed", "ra")} disabled={!items.length}>
              Resume all
            </Button>
            <Button size="sm" variant="ghost" onClick={() => act("/api/downloads/clear", {}, "Finished entries cleared — history keeps them", "cl")}>
              Clear finished
            </Button>
          </>
        }
      >
        {loading && !data && <div className="p-4"><Spinner /></div>}
        <div className="divide-y divide-white/[0.05]">
          {items.map((it) => {
            const active = it.status === "active";
            const paused = it.status === "paused" || it.status === "waiting";
            const rowKey = `row:${it.gid}`;
            return (
              <div key={it.gid} className="px-4 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-[12.5px] text-slate-200" title={it.path || it.name}>
                    {it.name && it.name !== it.gid ? it.name : "Resolving link…"}
                  </span>
                  {it.route === "vpn" && (
                    <Badge tone={it.route_status === "unavailable" ? "danger" : it.actual_route === "vpn" ? "info" : "muted"} dot>
                      {it.actual_route === "vpn" ? "VPN" : it.actual_route === "vpn_unavailable" ? "VPN lost" : `VPN · ${it.route_status || "?"}`}
                    </Badge>
                  )}
                  {it.route === "direct" && <Badge tone="muted">Direct</Badge>}
                  <Badge tone={STATUS_TONE[it.status] || "neutral"} dot>{statusLabel(it.status)}</Badge>
                  <div className="flex shrink-0 items-center gap-0.5">
                    {active && (
                      <Button size="sm" variant="ghost" onClick={() => act("/api/downloads/pause", { gid: it.gid }, "Paused", `p:${it.gid}`)} disabled={!!busy}>
                        Pause
                      </Button>
                    )}
                    {paused && (
                      <Button size="sm" variant="ghost" onClick={() => act("/api/downloads/resume", { gid: it.gid }, "Resumed", `r:${it.gid}`)} disabled={!!busy}>
                        Resume
                      </Button>
                    )}
                    {(it.status === "error" || it.status === "removed" || it.status === "complete") && (
                      <Button size="sm" variant="ghost" disabled={busy === `rt:${it.gid}` || !it.url}
                        title="Re-add this download (keeps its route)"
                        onClick={() => act("/api/downloads/retry", { gid: it.gid }, "Re-queued", `rt:${it.gid}`)}>
                        {busy === `rt:${it.gid}` ? <Spinner /> : <Icon name="restart" size={11} />} Retry
                      </Button>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => remove(it)} disabled={busy === `rm:${it.gid}`} title="Stop and remove from the queue">
                      {busy === `rm:${it.gid}` ? <Spinner /> : <Icon name="trash" size={11} />}
                    </Button>
                  </div>
                </div>
                {it.route === "vpn" && it.route_status === "unavailable" && (
                  <div className="mt-1.5 rounded-lg border border-warn/25 bg-warn/[0.06] px-2.5 py-1.5 text-2xs text-warn">
                    VPN proxy is unavailable — this download stays paused until the proxy recovers. It is never re-routed to direct automatically.
                  </div>
                )}
                <div className="mt-1.5"><Meter value={it.percent} tone={it.status === "error" ? "danger" : "auto"} height={4} /></div>
                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-2xs text-slate-500">
                  <span className="text-slate-400">{it.percent}%</span>
                  <span>{bytes(it.done)} / {bytes(it.size)}</span>
                  {active && <span>{rate(it.speed)}</span>}
                  {active && it.eta_s != null && <span>ETA {it.eta_s}s</span>}
                  {active && <span>{it.connections} conn</span>}
                  {it.dir && <span className="truncate font-mono">→ {it.dir}</span>}
                  {it.error && <span className="text-danger/80">{it.error}</span>}
                </div>
              </div>
            );
          })}
          {!loading && items.length === 0 && (
            <Empty icon="download">No downloads. Paste a link above and press Add.</Empty>
          )}
        </div>
        <div className="border-t border-white/[0.05] px-4 py-2 text-2xs text-slate-600">
          Remove stops the download and drops the entry; a partial file stays on disk. Finished downloads move to History, which survives restarts and clears.
        </div>
      </Card>

      <Modal open={browse} onClose={() => setBrowse(false)} title="Choose download folder">
        <div className="space-y-1">
          {dirs.map((d) => (
            <button
              key={d}
              onClick={() => {
                setDir(d);
                setBrowse(false);
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left font-mono text-[11.5px] text-slate-300 hover:bg-white/[0.05]"
            >
              <Icon name="folder" size={12} className="shrink-0 text-slate-500" />
              <span className="truncate">{d}</span>
              {d === dir && <Icon name="check" size={12} className="ml-auto shrink-0 text-accent" />}
            </button>
          ))}
          {dirs.length === 0 && <Empty icon="folder">No folders reported by the engine.</Empty>}
        </div>
      </Modal>
    </div>
  );
}

/* ---------------------------------------------------------------- history -- */

const HIST_FILTERS = [
  { v: "", label: "All" },
  { v: "complete", label: "Done" },
  { v: "error", label: "Failed" },
  { v: "removed", label: "Removed" },
];

function HistoryView(props: {
  hist: any; err: string; loading: boolean;
  qInput: string; setQInput: (v: string) => void;
  status: string; setStatus: (v: string) => void;
  busy: string | null;
  onRetry: (id: number) => void;
  onDelete: (id: number) => void;
  onClear: () => void;
  onExport: () => void;
  onRefresh: () => void;
}) {
  const { hist, err, loading, qInput, setQInput, status, setStatus, busy, onRetry, onDelete, onClear, onExport, onRefresh } = props;
  const stats = hist?.stats;
  const total = stats?.all ?? 0;
  const vol = stats?.bytes ?? 0;
  const okCount = stats?.by_status?.complete?.count ?? 0;
  const errCount = stats?.by_status?.error?.count ?? 0;
  const successRate = total ? Math.round((okCount * 100) / Math.max(1, okCount + errCount)) : null;
  const items: any[] = hist?.items ?? [];

  const openFolder = (dir: string) => {
    location.hash = `#/files?path=${encodeURIComponent(dir)}`;
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card><Stat label="Downloads on record" value={total ?? 0} hint="survives restarts and clears" /></Card>
        <Card><Stat label="Total downloaded" value={bytes(vol)} hint="across all recorded entries" /></Card>
        <Card><Stat label="Success rate" value={successRate == null ? "—" : `${successRate}%`} hint={`${okCount} done · ${errCount} failed`} tone={successRate != null && successRate < 80 ? "warn" : "ok"} /></Card>
        <Card><Stat label="Failed" value={errCount} hint="retry straight from history" tone={errCount ? "warn" : "ok"} /></Card>
      </div>

      {err && <ErrorNote>{err}</ErrorNote>}

      <Card
        title="History"
        icon="history"
        subtitle="every finished, failed or removed download — kept permanently"
        bodyClass="p-0"
        right={
          <>
            <Button size="sm" variant="ghost" onClick={onRefresh} title="Refresh">
              <Icon name="refresh" size={12} />
            </Button>
            <Button size="sm" variant="ghost" onClick={onExport} title="Download the filtered history as CSV">
              <Icon name="download" size={12} /> CSV
            </Button>
            <Button size="sm" variant="ghost" onClick={onClear} disabled={!total}
              title="Delete every history entry (files on disk are not touched)">
              Clear
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-2 border-b border-white/[0.05] px-4 py-2.5 sm:flex-row sm:items-center">
          <div className="relative min-w-0 flex-1">
            <Icon name="search" size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500" />
            <input
              className="field h-8 w-full pl-8 text-[12px]"
              placeholder="Search name, url, title or folder…"
              value={qInput}
              onChange={(e) => setQInput(e.target.value)}
            />
          </div>
          <div className="flex shrink-0 items-center gap-1">
            {HIST_FILTERS.map((f) => (
              <Button key={f.v} size="sm" variant={status === f.v ? "primary" : "ghost"} onClick={() => setStatus(f.v)}>
                {f.label}
              </Button>
            ))}
          </div>
        </div>

        {loading && !hist && <div className="p-4"><Spinner /></div>}
        <div className="divide-y divide-white/[0.05]">
          {items.map((h) => (
            <div key={h.id} className="px-4 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="min-w-0 flex-1 truncate text-[12.5px] text-slate-200" title={h.name}>
                  {h.name || h.gid}
                </span>
                {h.route === "vpn" && <Badge tone="info" dot>VPN</Badge>}
                <Badge tone={HIST_TONE[h.status] || "neutral"} dot>{statusLabel(h.status)}</Badge>
                <span className="shrink-0 text-2xs text-slate-500" title={h.finished_at || ""}>{ago(h.finished_at)}</span>
                <div className="flex shrink-0 items-center gap-0.5">
                  {h.url && (
                    <Button size="sm" variant="ghost" disabled={busy === `hrt:${h.id}`}
                      title="Download this file again (same folder and route)"
                      onClick={() => onRetry(h.id)}>
                      {busy === `hrt:${h.id}` ? <Spinner /> : <Icon name="restart" size={11} />} Re-download
                    </Button>
                  )}
                  {h.dir && (
                    <Button size="sm" variant="ghost" title={`Open ${h.dir} in Files`} onClick={() => openFolder(h.dir)}>
                      <Icon name="folder" size={11} />
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" disabled={busy === `hdel:${h.id}`}
                    title="Remove this entry from history"
                    onClick={() => onDelete(h.id)}>
                    {busy === `hdel:${h.id}` ? <Spinner /> : <Icon name="trash" size={11} />}
                  </Button>
                </div>
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-2xs text-slate-500">
                <span>{bytes(h.downloaded)}{h.size ? ` / ${bytes(h.size)}` : ""}</span>
                {h.size > 0 && h.downloaded < h.size && h.status !== "complete" && (
                  <span className="text-warn/80">{Math.round((h.downloaded * 100) / h.size)}%</span>
                )}
                {h.added_by && <span>by {h.added_by}</span>}
                {h.dir && <span className="truncate font-mono">→ {h.dir}</span>}
                {h.started_at && <span title={h.started_at}>started {ago(h.started_at)}</span>}
              </div>
              {h.error && (
                <div className="mt-1.5 rounded-lg border border-danger/25 bg-danger/[0.06] px-2.5 py-1.5 text-2xs text-danger/90">
                  {h.error_code ? `code ${h.error_code} · ` : ""}{h.error}
                </div>
              )}
            </div>
          ))}
          {!loading && items.length === 0 && (
            <Empty icon="history">
              {qInput || status ? "Nothing matches this filter." : "No history yet — finished downloads will appear here automatically."}
            </Empty>
          )}
        </div>
        <div className="border-t border-white/[0.05] px-4 py-2 text-2xs text-slate-600">
          History is stored on the server and keeps recording even after "Clear finished", an aria2 restart or a purge. Re-download uses the stored link, folder and route.
        </div>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------- page -- */

export default function Downloads() {
  const toast = useToast();
  const { data, error, loading, reload } = usePoll<any>("/api/downloads", 2000);
  const [urls, setUrls] = useState("");
  const [dir, setDir] = useState("");
  const [limit, setLimit] = useState(0);
  const [inited, setInited] = useState(false);
  const [adding, setAdding] = useState(false);
  const [viaVpn, setViaVpn] = useState(false);
  const [route, setRoute] = useState<"default" | "direct" | "vpn">("default");
  const [browse, setBrowse] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [tab, setTab] = useState("queue");

  /* history state */
  const [hist, setHist] = useState<any | null>(null);
  const [histErr, setHistErr] = useState("");
  const [histQ, setHistQ] = useState("");
  const [histQInput, setHistQInput] = useState("");
  const [histStatus, setHistStatus] = useState("");
  const [histBusy, setHistBusy] = useState<string | null>(null);
  const [histLoading, setHistLoading] = useState(false);

  useEffect(() => {
    if (data?.engine && !inited) {
      setDir(data.engine.dir || "");
      setLimit(Number(data.engine.limit || 0));
      setInited(true);
    }
  }, [data, inited]);

  const add = async () => {
    if (!urls.trim() || adding) return;
    setAdding(true);
    try {
      const body: any = { urls, dir: dir.trim() || undefined };
      if (route === "default") {
        body.route = "default";
        body.via_vpn = viaVpn;
      } else {
        body.route = route;
      }
      const r: any = await api.post("/api/downloads", body);
      const dups = r.duplicates?.length ?? 0;
      toast.push(
        `Added ${r.gids?.length ?? 0} download(s) · route ${r.route || "?"}` +
          (dups ? ` · ${dups} duplicate(s) skipped` : ""),
        "ok"
      );
      setUrls("");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setAdding(false);
    }
  };

  const act = async (path: string, body: any, okMsg: string, key: string) => {
    setBusy(key);
    try {
      await api.post(path, body);
      toast.push(okMsg, "ok");
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
      reload();
    }
  };

  const changeLimit = async (v: number) => {
    setLimit(v);
    try {
      await api.post("/api/downloads/limit", { limit: v });
      toast.push("Speed limit changed", "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  const remove = async (it: any) => {
    await act("/api/downloads/remove", { gid: it.gid }, "Removed — a partial file stays on disk", `rm:${it.gid}`);
  };

  /* ----- history loaders & actions ----- */

  const loadHistory = useCallback(async () => {
    setHistLoading(true);
    setHistErr("");
    try {
      const r = await api.get<any>(`/api/downloads/history${qs({ q: histQ, status: histStatus, limit: 200 })}`);
      setHist(r);
    } catch (e: any) {
      setHistErr(e.message || "history failed to load");
    } finally {
      setHistLoading(false);
    }
  }, [histQ, histStatus]);

  /* debounced search box → query */
  useEffect(() => {
    const t = setTimeout(() => setHistQ(histQInput), 350);
    return () => clearTimeout(t);
  }, [histQInput]);

  useEffect(() => {
    if (tab === "history") loadHistory();
  }, [tab, loadHistory]);

  const histAct = async (path: string, body: any, okMsg: string, key: string) => {
    setHistBusy(key);
    try {
      await api.post(path, body);
      toast.push(okMsg, "ok");
      loadHistory();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setHistBusy(null);
    }
  };

  const exportCsv = async () => {
    try {
      const res = await fetch(`/api/downloads/history/export${qs({ q: histQ, status: histStatus })}`, {
        credentials: "same-origin",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "nexus-download-history.csv";
      a.click();
      URL.revokeObjectURL(a.href);
      toast.push("CSV exported", "ok");
    } catch (e: any) {
      toast.push(e.message || "export failed", "danger");
    }
  };

  const queuePending = (data?.stats?.active ?? 0) + (data?.stats?.waiting ?? 0);
  const histTotal = hist?.stats?.all;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { id: "queue", label: "Queue", count: queuePending || undefined },
            { id: "history", label: "History", count: histTotal },
          ]}
        />
        {tab === "history" && (
          <span className="text-2xs text-slate-500">records every finished download, permanently</span>
        )}
      </div>

      {tab === "queue" ? (
        <QueueView
          data={data} error={error} loading={loading} reload={reload}
          urls={urls} setUrls={setUrls} dir={dir} setDir={setDir}
          limit={limit} changeLimit={changeLimit} inited={inited}
          adding={adding} add={add} viaVpn={viaVpn} setViaVpn={setViaVpn}
          route={route} setRoute={setRoute} browse={browse} setBrowse={setBrowse}
          busy={busy} act={act} remove={remove}
        />
      ) : (
        <HistoryView
          hist={hist} err={histErr} loading={histLoading}
          qInput={histQInput} setQInput={setHistQInput}
          status={histStatus} setStatus={setHistStatus}
          busy={histBusy}
          onRetry={(id) => histAct("/api/downloads/history/retry", { id }, "Re-added to the queue", `hrt:${id}`)}
          onDelete={(id) => histAct("/api/downloads/history/delete", { id }, "History entry removed", `hdel:${id}`)}
          onClear={() => {
            if (!confirm("Delete the whole download history? Files on disk are not touched.")) return;
            histAct("/api/downloads/history/clear", {}, "History cleared", "hclear");
          }}
          onExport={exportCsv}
          onRefresh={loadHistory}
        />
      )}
    </div>
  );
}
