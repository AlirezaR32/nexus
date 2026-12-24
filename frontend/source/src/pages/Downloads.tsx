import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { Badge, Button, Card, Empty, ErrorNote, Meter, Modal, Spinner, Stat, useToast } from "../components/ui";
import { bytes, rate } from "../lib/format";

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

function statusLabel(s: string): string {
  if (s === "complete") return "done";
  return s || "unknown";
}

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

  const engine = data?.engine;
  const stats = data?.stats;
  const vpn = data?.vpn;
  const defaultRoute: string = data?.default_route || "direct";
  const items: any[] = data?.items ?? [];
  const dirs: string[] = data?.dirs ?? [];
  const vpnAvailable = !!engine?.vpn_available;

  useEffect(() => {
    if (engine && !inited) {
      setDir(engine.dir || "");
      setLimit(Number(engine.limit || 0));
      setInited(true);
    }
  }, [engine, inited]);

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
            <Button size="sm" variant="ghost" onClick={() => act("/api/downloads/clear", {}, "Finished entries cleared", "cl")}>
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
          Remove stops the download and drops the entry; a partial file stays on disk. aria2 runs as a local service and only the NEXUS server knows its secret.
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
