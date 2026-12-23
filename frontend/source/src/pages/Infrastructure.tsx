import { useState } from "react";
import { api, qs } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorNote,
  KeyValue,
  Modal,
  Meter,
  Spinner,
  StateBadge,
  Stat,
  Tabs,
  useToast,
} from "../components/ui";
import { ago, bytes, num, pct, rate, uptime } from "../lib/format";

export default function Infrastructure({ role }: { role: string }) {
  const [tab, setTab] = useState("services");
  const canOperate = role === "admin" || role === "operator";
  return (
    <div className="space-y-4">
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "services", label: "Services" },
          { id: "crush", label: "Crush" },
          { id: "storage", label: "Storage & Files" },
          { id: "network", label: "Network & VPN" },
          { id: "processes", label: "Processes" },
        ]}
      />
      {tab === "services" && <Services canOperate={canOperate} />}
      {tab === "crush" && <Crush canOperate={canOperate} />}
      {tab === "storage" && <Storage />}
      {tab === "network" && <Network />}
      {tab === "processes" && <Processes />}
    </div>
  );
}

function Services({ canOperate }: { canOperate: boolean }) {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [onlyActive, setOnlyActive] = useState(false);
  const [byCpu, setByCpu] = useState(false);
  const [logsFor, setLogsFor] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const { data, error, loading, reload } = usePoll<any>("/api/services", 10000);

  const units: any[] = (data?.units ?? [])
    .filter((u: any) => {
      if (onlyActive && u.active !== "active") return false;
      const s = `${u.unit} ${u.description}`.toLowerCase();
      return !q || s.includes(q.toLowerCase());
    })
    .sort((a: any, b: any) =>
      byCpu ? (b.cpu ?? -1) - (a.cpu ?? -1) || (b.mem ?? 0) - (a.mem ?? 0) : a.unit.localeCompare(b.unit)
    );

  const act = async (unit: string, action: string) => {
    if (["stop", "restart", "disable"].includes(action) && !confirm(`${action} ${unit}?`)) return;
    setBusy(`${unit}:${action}`);
    try {
      const r = await api.post<any>(`/api/services/${encodeURIComponent(unit)}/action`, { action });
      toast.push(`${action} ${unit}: ${r.output || "ok"}`, "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card
      title="systemd services"
      subtitle={`${units.length} shown · ${data?.units?.length ?? 0} discovered`}
      icon="infra"
      bodyClass="p-0"
      right={
        <div className="flex items-center gap-1.5">
          <input
            className="field h-7 w-40 py-1 text-[11.5px]"
            placeholder="filter units…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <Button size="sm" variant={onlyActive ? "primary" : "ghost"} onClick={() => setOnlyActive((v) => !v)}>
            running
          </Button>
          <Button size="sm" variant={byCpu ? "primary" : "ghost"} onClick={() => setByCpu((v) => !v)} title="sort by CPU">
            cpu
          </Button>
          <Button size="sm" variant="ghost" onClick={reload}>{loading ? <Spinner /> : <Icon name="refresh" size={11} />}</Button>
        </div>
      }
    >
      {error && <div className="p-4"><ErrorNote>{error}</ErrorNote></div>}
      {data && !data.available && <div className="p-4"><ErrorNote>{data.error || "systemd unavailable"}</ErrorNote></div>}
      <div className="max-h-[62vh] overflow-y-auto">
        {units.map((u) => (
          <div key={u.unit} className="flex flex-wrap items-center gap-2 border-b border-white/[0.05] px-4 py-2 last:border-0">
            <StateBadge state={u.active === "active" ? (u.sub === "running" ? "running" : "idle") : u.active} />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="truncate font-mono text-[12px] text-slate-200">{u.unit}</span>
                {u.protected && <Badge tone="warn">protected</Badge>}
                {u.enabled === "enabled" && <Badge tone="muted">enabled</Badge>}
              </div>
              <div className="truncate text-2xs text-slate-500">{u.description || "—"}</div>
            </div>
            <span className="w-12 shrink-0 text-right font-mono text-2xs text-slate-400">
              {u.active === "active" ? pct(u.cpu, 1) : ""}
            </span>
            <span className="w-16 shrink-0 text-right text-2xs text-slate-500">
              {u.mem || u.memory_bytes ? bytes(u.mem || u.memory_bytes) : ""}
            </span>
            <div className="flex items-center gap-0.5">
              {["start", "stop", "restart"].map((a) => (
                <Button
                  key={a}
                  size="sm"
                  variant="ghost"
                  disabled={!canOperate || busy === `${u.unit}:${a}` || (u.protected && a !== "start")}
                  title={u.protected && a !== "start" ? "protected unit" : a}
                  onClick={() => act(u.unit, a)}
                >
                  <Icon name={a === "start" ? "play" : a === "stop" ? "stop" : "restart"} size={11} />
                </Button>
              ))}
              <Button size="sm" variant="ghost" title="logs" onClick={() => setLogsFor(u.unit)}>
                <Icon name="file" size={11} />
              </Button>
            </div>
          </div>
        ))}
        {!loading && units.length === 0 && <Empty icon="infra">No units match the filter.</Empty>}
      </div>
      <ServiceLogs unit={logsFor} onClose={() => setLogsFor(null)} />
    </Card>
  );
}

function ServiceLogs({ unit, onClose }: { unit: string | null; onClose: () => void }) {
  const [lines, setLines] = useState(200);
  const { data, error, loading, reload } = usePoll<any>(
    unit ? `/api/services/${encodeURIComponent(unit)}/logs${qs({ lines })}` : null,
    0
  );
  return (
    <Modal
      open={!!unit}
      onClose={onClose}
      wide
      title={`journalctl — ${unit}`}
      footer={
        <>
          <Button variant="ghost" onClick={() => setLines((l) => Math.min(1000, l + 200))}>+200</Button>
          <Button onClick={reload}>{loading ? <Spinner /> : "Reload"}</Button>
        </>
      }
    >
      {error && <ErrorNote>{error}</ErrorNote>}
      {data?.error && <ErrorNote>{data.error}</ErrorNote>}
      <pre className="max-h-[52vh] overflow-auto rounded-lg bg-ink-950 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
        {loading && !data ? "loading…" : (data?.lines ?? []).join("\n") || "(no lines)"}
      </pre>
    </Modal>
  );
}

function Storage() {
  const disks = usePoll<any>("/api/storage/disks", 15000);
  const top = usePoll<any>("/api/storage/top?path=/home&depth=1", 0);
  const jelly = usePoll<any>("/api/storage/jellyfin", 30000);
  const samba = usePoll<any>("/api/storage/samba", 60000);
  const roots = usePoll<any>("/api/files/roots", 0);
  const [path, setPath] = useState("/home");

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Filesystems" icon="disk" subtitle="real mount usage">
        <div className="space-y-3">
          {(disks.data?.mounts ?? []).map((d: any) => (
            <div key={d.mount}>
              <div className="flex items-baseline justify-between gap-2 text-[12px]">
                <span className="font-mono text-slate-300">{d.mount}</span>
                <span className="text-2xs text-slate-500">
                  {bytes(d.used)} / {bytes(d.total)} · {pct(d.percent)}
                </span>
              </div>
              <div className="mt-1"><Meter value={d.percent} /></div>
              <div className="mt-0.5 text-2xs text-slate-600">{d.device} · {d.fstype}</div>
            </div>
          ))}
        </div>
      </Card>

      <Card
        title="Jellyfin"
        icon="play"
        subtitle="critical media service — monitored, never modified"
        right={
          jelly.data ? (
            <Badge tone={jelly.data.http_ok ? "ok" : "warn"}>{jelly.data.http_ok ? "http 200" : "http probe failed"}</Badge>
          ) : null
        }
      >
        {jelly.data ? (
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <StateBadge state={jelly.data.active === "active" ? "running" : jelly.data.active_state ?? "unknown"} />
              <Badge tone="muted">:8096</Badge>
              {jelly.data.usage && <Badge tone="muted">{bytes(jelly.data.usage.used)} used</Badge>}
            </div>
            <KeyValue
              rows={[
                ["unit", "jellyfin.service"],
                ["data dir", jelly.data.data_dir ?? "/var/lib/jellyfin"],
                ["disk", jelly.data.usage ? `${pct(jelly.data.usage.percent)} of ${bytes(jelly.data.usage.total)}` : "—"],
                ["media dirs", (jelly.data.media_dirs ?? []).map((m: any) => `${m.path} (${m.entries ?? "?"})`).join(", ") || "—"],
              ]}
            />
            {jelly.data.note && <p className="text-2xs text-slate-500">{jelly.data.note}</p>}
          </div>
        ) : (
          <Spinner />
        )}
      </Card>

      <Card title="Top consumers" subtitle="/home, depth 1" icon="folder" bodyClass="p-0">
        {top.error && <div className="p-4"><ErrorNote>{top.error}</ErrorNote></div>}
        <div className="divide-y divide-white/[0.05]">
          {(top.data?.items ?? []).slice(0, 10).map((e: any, i: number) => (
            <div key={i} className="flex items-center justify-between px-4 py-1.5 text-[12px]">
              <span className="truncate font-mono text-slate-300">{e.path}</span>
              <span className="text-slate-500">{bytes((e.size_mb ?? 0) * 1024 * 1024)}</span>
            </div>
          ))}
          {!top.loading && !(top.data?.items ?? []).length && (
            <Empty icon="folder">{top.data?.error || "No breakdown available."}</Empty>
          )}
        </div>
      </Card>

      <Card title="File browser" subtitle="read-only view of allowed roots" icon="file" bodyClass="p-0">
        <div className="flex items-center gap-1.5 border-b border-white/[0.05] px-3 py-2">
          <select className="field h-7 w-36 py-1 text-[11.5px]" onChange={(e) => setPath(e.target.value)} value={path}>
            {(roots.data?.roots ?? ["/home"]).map((r: string) => <option key={r}>{r}</option>)}
          </select>
          <input className="field h-7 flex-1 py-1 font-mono text-[11.5px]" value={path} onChange={(e) => setPath(e.target.value)} />
        </div>
        <FileList path={path} />
        <div className="border-t border-white/[0.05] px-3 py-2 text-2xs text-slate-600">
          Trash: {roots.data?.trash ?? "—"} · deletions in NEXUS move files to trash, never rm
        </div>
      </Card>

      <Card title="Samba shares" icon="database" subtitle="/etc/samba" className="lg:col-span-2">
        {samba.data?.shares ? (
          <div className="flex flex-wrap gap-2">
            {(samba.data.shares ?? []).map((s: any) => (
              <Badge key={s.name} tone="muted">{s.name} → {s.path}</Badge>
            ))}
            {!(samba.data.shares ?? []).length && <span className="text-[12px] text-slate-500">No shares defined.</span>}
          </div>
        ) : (
          <span className="text-[12px] text-slate-500">{samba.error || "loading…"}</span>
        )}
      </Card>
    </div>
  );
}

function FileList({ path }: { path: string }) {
  const { data, error, loading } = usePoll<any>(`/api/files/list${qs({ path })}`, 0);
  if (loading) return <div className="p-4"><Spinner /></div>;
  if (error) return <div className="p-3"><ErrorNote>{error}</ErrorNote></div>;
  if (data?.error) return <div className="p-3"><ErrorNote>{data.error}</ErrorNote></div>;
  const items: any[] = data?.items ?? [];
  return (
    <div className="max-h-64 overflow-y-auto">
      {items.length === 0 && <Empty icon="folder">Empty directory or not readable.</Empty>}
      {items.map((it) => (
        <div key={it.name} className="flex items-center gap-2 px-3 py-1.5 text-[12px] hover:bg-white/[0.02]">
          <Icon name={it.type === "dir" ? "folder" : "file"} size={12} className="shrink-0 text-slate-500" />
          <span className="min-w-0 flex-1 truncate text-slate-300">{it.name}</span>
          <span className="text-2xs text-slate-600">{it.type === "dir" ? "—" : bytes(it.size)}</span>
        </div>
      ))}
    </div>
  );
}

function Network() {
  const ifaces = usePoll<any>("/api/network/interfaces", 5000);
  const ports = usePoll<any>("/api/network/ports", 20000);
  const routes = usePoll<any>("/api/network/routes", 60000);
  const ts = usePoll<any>("/api/tailscale/status", 30000);

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Interfaces" icon="net" subtitle="live counters" bodyClass="p-0">
        <div className="divide-y divide-white/[0.05]">
          {(ifaces.data?.interfaces ?? []).map((i: any) => (
            <div key={i.name} className="px-4 py-2.5">
              <div className="flex items-center gap-2">
                <StateBadge state={i.up ? "running" : "stopped"} label={i.up ? "up" : "down"} />
                <span className="font-mono text-[12px] text-slate-200">{i.name}</span>
                <span className="ml-auto text-2xs text-slate-500">
                  ↓ {rate(i.rx_rate)} ↑ {rate(i.tx_rate)}
                </span>
              </div>
              <div className="mt-1 flex flex-wrap gap-1.5 font-mono text-2xs text-slate-500">
                {(i.ipv4 ?? []).map((a: string) => <span key={a}>{a}</span>)}
                {i.mac && <span className="text-slate-600">{i.mac}</span>}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Card title="Listening ports" icon="shield" subtitle={`visibility: ${ports.data?.process_visibility ?? "—"}`} bodyClass="p-0">
        <div className="max-h-72 overflow-y-auto">
          {(ports.data?.ports ?? []).map((p: any, i: number) => (
            <div key={i} className="flex items-center gap-2 border-b border-white/[0.05] px-4 py-1.5 text-[12px] last:border-0">
              <Badge tone="muted">{p.proto}</Badge>
              <span className="font-mono text-slate-300">{p.addr}:{p.port}</span>
              <span className="ml-auto truncate text-2xs text-slate-500">{p.process || "—"}</span>
            </div>
          ))}
        </div>
      </Card>

      <Card title="Tailscale" icon="shield" subtitle="peers and key health" bodyClass="p-0">
        {ts.data?.installed ? (
          <>
            <div className="flex flex-wrap items-center gap-2 border-b border-white/[0.05] px-4 py-2">
              <StateBadge state={ts.data.state === "Running" ? "running" : "unknown"} label={ts.data.state} />
              <span className="font-mono text-2xs text-slate-400">{(ts.data.self?.ips ?? []).join(" ")}</span>
              <Badge tone={(ts.data.self?.key_expiry_days ?? 99) < 14 ? "warn" : "muted"}>
                key {ts.data.self?.key_expiry_days ?? "?"}d
              </Badge>
            </div>
            <div className="divide-y divide-white/[0.05]">
              {(ts.data.peers ?? []).map((p: any) => (
                <div key={p.dns_name || p.hostname} className="flex items-center gap-2 px-4 py-1.5 text-[12px]">
                  <StateBadge state={p.online ? "running" : "stopped"} label={p.online ? "online" : "offline"} />
                  <span className="truncate text-slate-300">{p.hostname}</span>
                  <span className="ml-auto font-mono text-2xs text-slate-500">{p.ips?.[0]}</span>
                </div>
              ))}
            </div>
          </>
        ) : (
          <Empty icon="shield">Tailscale not available: {ts.data?.error ?? "unknown"}</Empty>
        )}
      </Card>

      <Card title="Routes" icon="infra" subtitle="ip route table" bodyClass="p-0">
        <div className="max-h-72 overflow-y-auto">
          {(routes.data?.routes ?? []).map((r: any, i: number) => (
            <div key={i} className="flex items-center gap-2 border-b border-white/[0.05] px-4 py-1.5 font-mono text-[11.5px] text-slate-300 last:border-0">
              <span className="w-28 shrink-0">{r.dst}</span>
              <span className="text-slate-500">via {r.gateway || "—"}</span>
              <span className="ml-auto text-slate-500">{r.dev}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

function Crush({ canOperate }: { canOperate: boolean }) {
  const toast = useToast();
  const { data, error, loading, reload } = usePoll<any>("/api/crush/status", 15000);
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    setBusy(true);
    try {
      await api.post("/api/crush/refresh");
      toast.push("crush snapshot refreshed", "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(false);
    }
  };

  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!data) return <div className="p-6"><Spinner /></div>;
  const st = data.stats ?? {};
  const proc = data.process ?? {};
  const models: string[] = Object.keys(data.models?.models ?? {});

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card
        title="Crush runtime"
        icon="terminal"
        subtitle={`user ${data.user} · read-only integration`}
        right={
          <div className="flex items-center gap-1.5">
            <Badge tone="muted">read-only</Badge>
            <Button size="sm" variant="ghost" onClick={refresh} disabled={!canOperate || busy}>
              {busy ? <Spinner /> : <Icon name="refresh" size={11} />}
            </Button>
          </div>
        }
      >
        <KeyValue
          rows={[
            ["binary", data.binary?.present ? data.binary.path : "not found"],
            ["version", data.binary?.version ?? data.binary?.error ?? "—"],
            ["database", data.database?.exists ? `${data.database.path} (${bytes(data.database.size)})` : "missing"],
            ["snapshot", data.snapshot?.exists ? `${ago(new Date(Date.now() - (data.snapshot.age_s ?? 0) * 1000).toISOString())} old · ${bytes(data.snapshot.size)}` : "not taken yet"],
            [
              "process",
              proc.running ? (
                <span className="flex items-center gap-1.5">
                  <StateBadge state="running" label="running" />
                  <span className="font-mono text-2xs text-slate-400">
                    pid {(proc.processes ?? []).map((p: any) => p.pid).join(", ")} · {bytes(proc.rss)}
                  </span>
                </span>
              ) : (
                <span className="text-slate-500">not running (CLI opens on demand)</span>
              ),
            ],
          ]}
        />
        <p className="mt-3 text-2xs leading-relaxed text-slate-500">{data.note}</p>
      </Card>

      <Card title="Indexed sessions" icon="sessions" subtitle="from the latest snapshot">
        <div className="grid grid-cols-2 gap-3">
          <Stat label="Sessions" value={num(st.sessions ?? 0)} />
          <Stat label="Messages" value={num(st.messages ?? 0)} />
          <Stat label="Tokens in" value={num(st.tokens_in ?? 0)} />
          <Stat label="Tokens out" value={num(st.tokens_out ?? 0)} />
        </div>
        <div className="mt-3 space-y-1">
          {(st.by_model ?? []).slice(0, 6).map((m: any) => (
            <div key={m.model} className="flex items-center gap-2 text-[11.5px]">
              <span className="min-w-0 flex-1 truncate font-mono text-slate-400">{m.model}</span>
              <span className="text-2xs text-slate-500">{num(m.messages)} msgs</span>
            </div>
          ))}
          {!(st.by_model ?? []).length && (
            <Empty icon="sessions">No Crush sessions indexed yet.</Empty>
          )}
        </div>
        <div className="mt-3 border-t border-white/[0.05] pt-2">
          <a className="link text-[12px]" href="#/sessions">Open session browser →</a>
        </div>
      </Card>

      <Card title="Configured models" icon="providers" subtitle="from crush.json, no secrets" bodyClass="p-0">
        <div className="max-h-64 overflow-y-auto">
          {models.map((m) => (
            <div key={m} className="border-b border-white/[0.05] px-4 py-1.5 font-mono text-[11.5px] text-slate-300 last:border-0">
              {m}
            </div>
          ))}
          {models.length === 0 && (
            <Empty icon="providers">{data.models?.error ?? "No model aliases configured."}</Empty>
          )}
        </div>
      </Card>

      <Card title="Control" icon="shield" subtitle="what this panel may and may not do">
        <ul className="space-y-1.5 text-[12px] leading-relaxed text-slate-400">
          <li>· Snapshot refresh — safe at any time, uses SQLite <span className="font-mono">.backup</span>.</li>
          <li>· Session, model and token inspection — read-only on the snapshot.</li>
          <li>· Run Crush yourself in the admin Terminal as <span className="font-mono">{data.user}</span>.</li>
          <li>· NEXUS never writes to <span className="font-mono">crush.db</span> or its config.</li>
        </ul>
        <a className="mt-3 inline-block link text-[12px]" href="#/terminal">Open the terminal →</a>
      </Card>
    </div>
  );
}

function Processes() {
  const [sort, setSort] = useState("mem");
  const { data, loading, error, reload } = usePoll<any>(`/api/processes${qs({ limit: 40, sort })}`, 8000);
  return (
    <Card
      title="Processes"
      subtitle={`top ${data?.processes?.length ?? 0} of ${data?.total ?? 0}`}
      icon="cpu"
      bodyClass="p-0"
      right={
        <div className="flex items-center gap-1.5">
          <Tabs value={sort} onChange={setSort} tabs={[{ id: "mem", label: "memory" }, { id: "cpu", label: "cpu" }]} />
          <Button size="sm" variant="ghost" onClick={reload}>{loading ? <Spinner /> : <Icon name="refresh" size={11} />}</Button>
        </div>
      }
    >
      {error && <div className="p-4"><ErrorNote>{error}</ErrorNote></div>}
      <div className="max-h-[65vh] overflow-y-auto">
        <table className="w-full text-left text-[12px]">
          <thead className="sticky top-0 bg-ink-900/95 text-2xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-2 font-medium">PID</th>
              <th className="px-2 py-2 font-medium">User</th>
              <th className="px-2 py-2 font-medium">Name</th>
              <th className="px-2 py-2 font-medium">RSS</th>
              <th className="px-2 py-2 font-medium">CPU</th>
              <th className="px-4 py-2 font-medium">Uptime</th>
            </tr>
          </thead>
          <tbody>
            {(data?.processes ?? []).map((p: any) => (
              <tr key={p.pid} className="border-b border-white/[0.04] hover:bg-white/[0.02]">
                <td className="px-4 py-1.5 font-mono text-slate-400">{p.pid}</td>
                <td className="px-2 py-1.5 text-slate-500">{p.user}</td>
                <td className="px-2 py-1.5">
                  <div className="truncate text-slate-200">{p.name}</div>
                  <div className="max-w-[420px] truncate text-2xs text-slate-600">{p.cmd}</div>
                </td>
                <td className="px-2 py-1.5 text-slate-400">{bytes(p.rss)}</td>
                <td className="px-2 py-1.5 text-slate-400">{pct(p.cpu, 1)}</td>
                <td className="px-4 py-1.5 text-2xs text-slate-500">
                  {p.created ? uptime(Math.floor(Date.now() / 1000 - p.created)) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
