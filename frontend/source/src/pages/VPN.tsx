import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { Badge, Button, Card, Empty, ErrorNote, Meter, Spinner, Stat, useToast } from "../components/ui";
import { ago, bytes, epoch } from "../lib/format";

type Res = {
  ok: boolean;
  ms?: number | null;
  ip?: string | null;
  exit_ip?: string | null;
  error?: string | null;
  at?: string;
};

function tone(ok: boolean | undefined, ms?: number | null): string {
  if (ok === undefined) return "muted";
  if (!ok) return "danger";
  if (ms == null) return "ok";
  return ms < 400 ? "ok" : ms < 900 ? "warn" : "danger";
}

function daysLeft(expire?: number | null): number | null {
  if (!expire) return null;
  return Math.ceil((expire * 1000 - Date.now()) / 86400000);
}

export default function VPN() {
  const toast = useToast();
  const { data, error, loading, reload } = usePoll<any>("/api/vpn", 30000);
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [subFilter, setSubFilter] = useState<number | "all">("all");
  const [local, setLocal] = useState<Record<string, { tcp?: Res; real?: Res }>>({});

  const subs: any[] = data?.subs ?? [];
  const nodes: any[] = data?.nodes ?? [];
  const xrayOk: boolean = !!data?.engine?.present;

  // drop cached local results when a subscription list changed on the server
  useEffect(() => {
    if (!data) return;
    setLocal((prev) => {
      const ids = new Set(nodes.map((n) => n.id));
      const next: typeof prev = {};
      let changed = false;
      for (const [id, v] of Object.entries(prev)) {
        if (ids.has(id)) next[id] = v;
        else changed = true;
      }
      return changed ? next : prev;
    });
    if (subFilter !== "all" && !subs.some((s) => s.id === subFilter)) setSubFilter("all");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  const results = useMemo(() => {
    const merged: Record<string, { tcp?: Res; real?: Res }> = {};
    for (const [id, v] of Object.entries<any>(data?.results || {})) merged[id] = { ...v };
    for (const [id, v] of Object.entries(local)) merged[id] = { ...(merged[id] || {}), ...v };
    return merged;
  }, [data, local]);

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    return nodes.filter((n) => {
      if (subFilter !== "all" && n.sub_id !== subFilter) return false;
      if (!s) return true;
      return `${n.name} ${n.host} ${n.protocol} ${n.transport} ${n.security} ${n.sni} ${n.sub}`
        .toLowerCase()
        .includes(s);
    });
  }, [nodes, q, subFilter]);

  const protoCounts = useMemo(() => {
    const m: Record<string, number> = {};
    for (const n of nodes) m[n.protocol] = (m[n.protocol] || 0) + 1;
    return m;
  }, [nodes]);

  const addSub = async () => {
    if (!url.trim() || adding) return;
    setAdding(true);
    try {
      const r: any = await api.post("/api/vpn/subs", { url: url.trim(), name: name.trim() || undefined });
      toast.push(`Subscription added: ${r.nodes} nodes`, "ok");
      setUrl("");
      setName("");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setAdding(false);
    }
  };

  const refreshSub = async (s: any) => {
    setBusy(`sub:${s.id}`);
    try {
      const r: any = await api.post(`/api/vpn/subs/${s.id}/refresh`);
      toast.push(`${s.name}: ${r.nodes} nodes`, "ok");
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
      reload();
    }
  };

  const removeSub = async (s: any) => {
    if (!confirm(`Delete subscription "${s.name}" and its ${s.nodes} nodes?`)) return;
    try {
      await api.del(`/api/vpn/subs/${s.id}`);
      toast.push("Subscription removed", "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  const runTest = async (mode: "tcp" | "real", one?: string) => {
    const ids = one ? [one] : filtered.map((n) => n.id);
    if (!ids.length || busy) return;
    const key = `${mode}:${one || "all"}`;
    setBusy(key);
    try {
      const r: any = await api.post("/api/vpn/test", { mode, ids });
      setLocal((prev) => {
        const next = { ...prev };
        for (const [id, res] of Object.entries<any>(r.results || {})) {
          next[id] = { ...(next[id] || {}), [mode]: res as Res };
        }
        return next;
      });
      toast.push(
        `${mode === "real" ? "Real test" : "TCP ping"}: ${r.ok} of ${r.total} OK`,
        r.ok ? "ok" : "info"
      );
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card><Stat label="Subscriptions" value={subs.length} hint={`${nodes.length} nodes total`} /></Card>
        <Card>
          <Stat
            label="Protocols"
            value={Object.keys(protoCounts).length ? Object.keys(protoCounts).join(" · ") : "—"}
            hint={Object.entries(protoCounts).map(([k, v]) => `${k} ${v}`).join(", ") || "no nodes"}
          />
        </Card>
        <Card><Stat label="Nodes shown" value={filtered.length} hint={subFilter === "all" ? "all subscriptions" : "filtered"} /></Card>
        <Card>
          <Stat
            label="Xray engine"
            value={data?.engine?.version ?? (xrayOk ? "present" : "missing")}
            hint={xrayOk ? "real test available" : "real test unavailable"}
            tone={xrayOk ? "ok" : "warn"}
          />
        </Card>
      </div>

      <Card title="Add subscription" icon="vpn" subtitle="share-link list: vless, vmess, trojan, ss, hysteria2, tuic (base64 or plain)">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            className="field min-w-0 flex-1 font-mono text-[11.5px]"
            placeholder="https://panel.example.com/sub/…"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && addSub()}
          />
          <input
            className="field sm:w-44"
            placeholder="name (optional)"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Button variant="primary" onClick={addSub} disabled={adding || !/^https?:\/\//.test(url.trim())}>
            {adding ? <Spinner /> : <Icon name="plus" size={12} />} Add
          </Button>
        </div>
        <p className="mt-2 text-2xs text-slate-500">
          The server fetches the link (it resolves the host via public DNS 8.8.8.8 / 1.1.1.1 when the local resolver is filtered).
          The link is stored in NEXUS and never shown to other users.
        </p>
      </Card>

      {error && <ErrorNote>{error}</ErrorNote>}

      {subs.map((s) => {
        const ui = s.userinfo || {};
        const used = (ui.upload || 0) + (ui.download || 0);
        const total = ui.total || 0;
        const left = daysLeft(ui.expire);
        const percent = total ? (used * 100) / total : 0;
        return (
          <Card
            key={s.id}
            title={
              <span className="flex flex-wrap items-center gap-2">
                {s.name}
                {s.title && s.title !== s.name && <span className="text-2xs font-normal text-slate-500">{s.title}</span>}
                {!s.error && s.nodes > 0 && <Badge tone="ok" dot>ok</Badge>}
                {s.error && <Badge tone="danger" dot>fetch error</Badge>}
              </span>
            }
            subtitle={`${s.url} · refreshed ${ago(s.fetched_at)}`}
            right={
              <>
                <Button size="sm" variant="ghost" onClick={() => refreshSub(s)} disabled={busy === `sub:${s.id}`} title="Fetch the subscription again">
                  {busy === `sub:${s.id}` ? <Spinner /> : <Icon name="refresh" size={11} />} Refresh
                </Button>
                <Button size="sm" variant="ghost" onClick={() => removeSub(s)} title="Delete subscription">
                  <Icon name="trash" size={11} />
                </Button>
              </>
            }
          >
            {s.error && <div className="mb-3"><ErrorNote>{s.error}</ErrorNote></div>}
            <div className="grid gap-x-6 gap-y-3 text-[12px] sm:grid-cols-3">
              <div>
                <div className="label">Nodes</div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5">
                  <span className="text-slate-100">{s.nodes}</span>
                  {Object.entries(s.protocols || {}).map(([k, v]) => (
                    <Badge key={k} tone="info">{k} {String(v)}</Badge>
                  ))}
                </div>
              </div>
              <div>
                <div className="label">Traffic</div>
                {total ? (
                  <>
                    <div className="mt-1 flex items-center justify-between text-2xs text-slate-400">
                      <span>{bytes(used)} used</span>
                      <span>{bytes(total)} total</span>
                    </div>
                    <div className="mt-1"><Meter value={percent} height={5} /></div>
                    <div className="mt-1 text-2xs text-slate-500">{bytes(Math.max(0, total - used))} left · {percent.toFixed(1)}%</div>
                  </>
                ) : (
                  <div className="mt-1 text-slate-500">not reported by panel</div>
                )}
              </div>
              <div>
                <div className="label">Expiry</div>
                {ui.expire ? (
                  <div className="mt-1">
                    <span className="text-slate-100">{epoch(ui.expire)}</span>
                    {left !== null && (
                      <Badge className="ml-2" tone={left <= 0 ? "danger" : left < 7 ? "warn" : "ok"}>
                        {left <= 0 ? "expired" : `${left} days left`}
                      </Badge>
                    )}
                  </div>
                ) : (
                  <div className="mt-1 text-slate-500">no expiry reported</div>
                )}
              </div>
            </div>
          </Card>
        );
      })}

      <Card
        title="Nodes"
        icon="net"
        subtitle={nodes.length ? `${filtered.length} of ${nodes.length} shown · tests run from the server` : "add a subscription to list nodes"}
        bodyClass="p-0"
        right={
          <>
            <input
              className="field h-7 w-36 py-0.5 text-[11.5px]"
              placeholder="filter…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            {subs.length > 1 && (
              <select
                className="field h-7 w-32 py-0.5 text-[11.5px]"
                value={subFilter}
                onChange={(e) => setSubFilter(e.target.value === "all" ? "all" : Number(e.target.value))}
              >
                <option value="all">All subs</option>
                {subs.map((s) => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </select>
            )}
          </>
        }
      >
        <div className="flex flex-wrap items-center gap-1.5 border-b border-white/[0.05] px-4 py-2.5">
          <Button size="sm" onClick={() => runTest("tcp")} disabled={!!busy || !filtered.length} title="TCP connect time to each node (fast, no traffic through the node)">
            {busy === "tcp:all" ? <Spinner /> : <Icon name="bolt" size={11} />} Ping all
          </Button>
          <Button
            size="sm"
            onClick={() => runTest("real")}
            disabled={!!busy || !filtered.length || !xrayOk}
            title={xrayOk ? "Connect through each node with xray and load a probe page (small traffic)" : "xray binary not available on the server"}
          >
            {busy === "real:all" ? <Spinner /> : <Icon name="shield" size={11} />} Real test all
          </Button>
          {busy && <span className="ml-1 text-2xs text-slate-500">testing… this can take a minute</span>}
          <span className="ml-auto hidden text-2xs text-slate-600 sm:block">
            probe: <span className="font-mono">{data?.engine?.probe || "—"}</span>
          </span>
        </div>

        {loading && !data && <div className="p-4"><Spinner /></div>}

        <div className="divide-y divide-white/[0.05]">
          {filtered.map((n) => {
            const r = results[n.id] || {};
            const tcp = r.tcp;
            const real = r.real;
            return (
              <div key={n.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2.5 hover:bg-white/[0.02]">
                <div className="min-w-0 flex-1 basis-[280px]">
                  <div className="flex items-center gap-1.5">
                    <span className="truncate text-[12.5px] text-slate-200" title={n.name}>{n.name}</span>
                    {subs.length > 1 && <span className="shrink-0 text-2xs text-slate-600">· {n.sub}</span>}
                  </div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-2xs text-slate-500">
                    <span className="font-mono text-slate-400">{n.host}:{n.port}</span>
                    <Badge tone="info">{n.protocol}</Badge>
                    <Badge tone="muted">{n.transport}</Badge>
                    <Badge tone={n.security === "none" ? "muted" : "warn"}>{n.security}</Badge>
                    {n.sni && <span className="truncate">sni {n.sni}</span>}
                    {n.flow && <span>flow {n.flow}</span>}
                  </div>
                  {real && !real.ok && real.error && (
                    <div className="mt-1 truncate text-2xs text-danger/80" title={real.error}>real: {real.error}</div>
                  )}
                </div>

                <div className="flex shrink-0 items-center gap-1.5">
                  {tcp && (
                    <Badge tone={tone(tcp.ok, tcp.ms)} title={tcp.error || `connected to ${tcp.ip}`}>
                      tcp {tcp.ok ? `${tcp.ms} ms` : "fail"}
                    </Badge>
                  )}
                  {real && (
                    <Badge tone={tone(real.ok, real.ms)} title={real.error || `exit IP ${real.exit_ip}`}>
                      real {real.ok ? `${real.ms} ms${real.exit_ip ? ` · ${real.exit_ip}` : ""}` : "fail"}
                    </Badge>
                  )}
                </div>

                <div className="flex shrink-0 items-center gap-0.5">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => runTest("real", n.id)}
                    disabled={!!busy || !xrayOk}
                    title={xrayOk ? "Real test: connect through this node and load a probe page" : "xray binary not available"}
                  >
                    {busy === `real:${n.id}` ? <Spinner /> : "Test"}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => runTest("tcp", n.id)}
                    disabled={!!busy}
                    title="TCP ping: connect time to host:port"
                  >
                    {busy === `tcp:${n.id}` ? <Spinner /> : "Ping"}
                  </Button>
                </div>
              </div>
            );
          })}
          {!loading && nodes.length === 0 && (
            <Empty icon="vpn">
              No nodes yet. Add your subscription link above (for example the vless share link list from your panel).
            </Empty>
          )}
          {!loading && nodes.length > 0 && filtered.length === 0 && (
            <Empty icon="search">No node matches the filter.</Empty>
          )}
        </div>
        <div className="border-t border-white/[0.05] px-4 py-2 text-2xs text-slate-600">
          TCP test = connect time to host:port. Real test = temporary xray client (loopback SOCKS) loads {data?.engine?.probe || "a probe page"} through the node and reports latency + exit IP. The system xray service is never touched.
        </div>
      </Card>
    </div>
  );
}
