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
  const [browse, setBrowse] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const engine = data?.engine;
  const stats = data?.stats;
  const items: any[] = data?.items ?? [];
  const dirs: string[] = data?.dirs ?? [];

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
      const r: any = await api.post("/api/downloads", {
        urls,
        dir: dir.trim() || undefined,
        via_vpn: viaVpn && !!engine?.vpn_available,
      });
      toast.push(
        `Added ${r.gids?.length ?? 1} download${(r.gids?.length ?? 1) > 1 ? "s" : ""}${viaVpn ? " via VPN" : ""}`,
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
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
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
          <label
            className="flex items-center gap-1.5 text-[11.5px] text-slate-300"
            title={engine?.vpn_proxy ? `Route this download through ${engine.vpn_proxy}` : "VPN proxy not configured"}
          >
            <input
              type="checkbox"
              checked={viaVpn && !!engine?.vpn_available}
              disabled={!engine?.vpn_available}
              onChange={(e) => setViaVpn(e.target.checked)}
            />
            <Icon name="vpn" size={12} /> VPN
          </label>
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
                    <Button size="sm" variant="ghost" onClick={() => remove(it)} disabled={busy === `rm:${it.gid}`} title="Stop and remove from the queue">
                      {busy === `rm:${it.gid}` ? <Spinner /> : <Icon name="trash" size={11} />}
                    </Button>
                  </div>
                </div>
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
