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
  Modal,
  Spinner,
  StateBadge,
  Tabs,
  useToast,
} from "../components/ui";
import { ago, bytes, pct } from "../lib/format";

export default function Agents({ role }: { role: string }) {
  const toast = useToast();
  const fleet = usePoll<any>("/api/agents", 6000);
  const adapters = usePoll<any>("/api/agents/adapters", 60000);
  const [tab, setTab] = useState("fleet");
  const [register, setRegister] = useState(false);
  const [logsFor, setLogsFor] = useState<any | null>(null);
  const [eventsFor, setEventsFor] = useState<any | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const canOperate = role === "admin" || role === "operator";
  const agents: any[] = fleet.data?.agents ?? [];

  const act = async (key: string, action: string) => {
    setBusy(`${key}:${action}`);
    try {
      const r = await api.post<any>(`/api/agents/${key}/action`, { action });
      toast.push(`${action} ${key}: ${r.output || "ok"}`, "ok");
      fleet.reload();
    } catch (e: any) {
      toast.push(e.message || `${action} failed`, "danger");
    } finally {
      setBusy(null);
    }
  };

  const unregister = async (key: string) => {
    if (!confirm(`Unregister agent "${key}"? This only removes it from NEXUS — the process or service is untouched.`)) return;
    try {
      await api.del(`/api/agents/${key}`);
      toast.push(`unregistered ${key}`, "ok");
      fleet.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { id: "fleet", label: "Fleet", count: agents.length },
              { id: "adapters", label: "Adapters", count: adapters.data?.adapters?.length },
              { id: "discover", label: "Discovery" },
            ]}
          />
          {fleet.loading && <Spinner />}
        </div>
        <div className="flex items-center gap-2">
          <Button onClick={() => fleet.reload()} variant="ghost">
            <Icon name="refresh" size={13} /> Refresh
          </Button>
          {canOperate && (
            <Button variant="primary" onClick={() => setRegister(true)}>
              <Icon name="plus" size={13} /> Register agent
            </Button>
          )}
        </div>
      </div>

      {fleet.error && <ErrorNote>{fleet.error}</ErrorNote>}

      {tab === "fleet" && (
        <Card bodyClass="p-0" title="Registered agents" subtitle="state is probed live; actions follow each adapter's declared capabilities">
          {agents.length === 0 ? (
            <Empty icon="agents">
              No agents registered yet. Use <b>Discovery</b> to import a Crush, systemd or process agent, or
              register one manually.
            </Empty>
          ) : (
            <div className="divide-y divide-white/[0.05]">
              {agents.map((a) => (
                <div key={a.key} className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-[13px] font-medium text-slate-200">{a.name}</span>
                      <Badge tone="muted">{a.adapter_label || a.kind}</Badge>
                      {a.protected && <Badge tone="warn" title="NEXUS will not stop this">protected</Badge>}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-2xs text-slate-500">
                      <span className="font-mono">{a.target}</span>
                      {a.pid && <span>pid {a.pid}</span>}
                      {typeof a.cpu === "number" && a.cpu > 0 && <span>cpu {pct(a.cpu, 1)}</span>}
                      {a.memory > 0 && <span>{bytes(a.memory)} RSS</span>}
                      <span className="truncate">{a.detail}</span>
                    </div>
                  </div>
                  <StateBadge state={a.state} />
                  <div className="flex items-center gap-1">
                    {["start", "stop", "restart"].map((action) => (
                      <Button
                        key={action}
                        size="sm"
                        variant="ghost"
                        disabled={!canOperate || !a.capabilities?.includes(action) || busy === `${a.key}:${action}`}
                        title={
                          a.capabilities?.includes(action)
                            ? action
                            : `${a.adapter_label || a.kind} adapter does not support ${action}`
                        }
                        onClick={() => act(a.key, action)}
                      >
                        <Icon
                          name={action === "start" ? "play" : action === "stop" ? "stop" : "restart"}
                          size={12}
                        />
                      </Button>
                    ))}
                    <Button
                      size="sm"
                      variant="ghost"
                      title={a.capabilities?.includes("logs") ? "Logs" : "no log source"}
                      disabled={!a.capabilities?.includes("logs")}
                      onClick={() => setLogsFor(a)}
                    >
                      <Icon name="file" size={12} />
                    </Button>
                    <Button size="sm" variant="ghost" title="Events" onClick={() => setEventsFor(a)}>
                      <Icon name="clock" size={12} />
                    </Button>
                    {canOperate && (
                      <Button size="sm" variant="ghost" title="Unregister" onClick={() => unregister(a.key)}>
                        <Icon name="trash" size={12} />
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {tab === "adapters" && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {(adapters.data?.adapters ?? []).map((a: any) => (
            <Card key={a.id} title={a.label} subtitle={a.id}>
              <p className="text-[12px] leading-relaxed text-slate-400">{a.description}</p>
              <div className="mt-3 flex flex-wrap gap-1">
                {a.capabilities.map((c: string) => (
                  <Badge key={c} tone="info">
                    {c}
                  </Badge>
                ))}
                {(adapters.data?.capability_vocabulary ?? [])
                  .filter((c: string) => !a.capabilities.includes(c))
                  .map((c: string) => (
                    <Badge key={c} tone="muted" className="line-through">
                      {c}
                    </Badge>
                  ))}
              </div>
            </Card>
          ))}
        </div>
      )}

      {tab === "discover" && <Discovery canOperate={canOperate} onRegistered={() => { fleet.reload(); setTab("fleet"); }} />}

      <LogsModal agent={logsFor} onClose={() => setLogsFor(null)} />
      <EventsModal agent={eventsFor} onClose={() => setEventsFor(null)} />

      <RegisterModal
        open={register}
        onClose={() => setRegister(false)}
        adapters={adapters.data?.adapters ?? []}
        onDone={() => {
          setRegister(false);
          setTab("fleet");
          fleet.reload();
        }}
      />
    </div>
  );
}

function Discovery({ canOperate, onRegistered }: { canOperate: boolean; onRegistered: () => void }) {
  const toast = useToast();
  const { data, loading, error, reload } = usePoll<any>("/api/agents/discover", 0);
  const [busy, setBusy] = useState<string | null>(null);
  const candidates: any[] = data?.candidates ?? [];

  const register = async (c: any) => {
    setBusy(c.target);
    try {
      await api.post("/api/agents", {
        name: c.name,
        kind: c.kind,
        target: c.target,
        description: c.description,
      });
      toast.push(`registered ${c.name}`, "ok");
      onRegistered();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card
      title="Discovered runtimes"
      subtitle="found on this host right now"
      icon="search"
      right={
        <Button variant="ghost" size="sm" onClick={reload} disabled={loading}>
          <Icon name="refresh" size={12} /> Scan
        </Button>
      }
      bodyClass="p-0"
    >
      {error && <div className="p-4"><ErrorNote>{error}</ErrorNote></div>}
      {!loading && candidates.length === 0 && <Empty icon="search">Nothing discovered.</Empty>}
      <div className="divide-y divide-white/[0.05]">
        {candidates.map((c, i) => (
          <div key={`${c.kind}-${c.target}-${i}`} className="flex items-center gap-3 px-4 py-2.5">
            <Badge tone="muted">{c.adapter}</Badge>
            <div className="min-w-0 flex-1">
              <div className="truncate text-[12.5px] text-slate-200">{c.name}</div>
              <div className="truncate text-2xs text-slate-500" title={c.description}>
                {c.target} — {c.reason}
              </div>
            </div>
            {canOperate && !c.error && (
              <Button size="sm" onClick={() => register(c)} disabled={busy === c.target}>
                {busy === c.target ? <Spinner /> : "Register"}
              </Button>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
}

function RegisterModal({
  open,
  onClose,
  adapters,
  onDone,
}: {
  open: boolean;
  onClose: () => void;
  adapters: any[];
  onDone: () => void;
}) {
  const toast = useToast();
  const [form, setForm] = useState({ name: "", kind: "systemd", target: "", description: "", unit: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.post("/api/agents", form);
      toast.push(`agent ${form.name} registered`, "ok");
      setForm({ name: "", kind: "systemd", target: "", description: "", unit: "" });
      onDone();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const hint: Record<string, string> = {
    systemd: "Unit name, e.g. myagent.service",
    process: "Process id or command substring, e.g. ollama serve",
    crush: "Path to the crush binary (auto-detected if empty)",
    python: "Absolute path to the agent script",
    custom: "systemd unit that launches your agent",
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Register an agent"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={submit} disabled={busy || !form.name || !form.target}>
            {busy ? <Spinner /> : "Register"}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {err && <ErrorNote>{err}</ErrorNote>}
        <div>
          <label className="label">Display name</label>
          <input className="field mt-1" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Jellyfin transcoder agent" />
        </div>
        <div>
          <label className="label">Adapter</label>
          <select className="field mt-1" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
            {adapters.map((a) => (
              <option key={a.id} value={a.id}>
                {a.label} — {a.capabilities.join(", ")}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label">Target</label>
          <input className="field mt-1 font-mono" value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} placeholder={hint[form.kind]} />
          <p className="mt-1 text-2xs text-slate-500">{hint[form.kind]}</p>
        </div>
        <div>
          <label className="label">Description</label>
          <input className="field mt-1" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
        </div>
      </div>
    </Modal>
  );
}

function LogsModal({ agent, onClose }: { agent: any | null; onClose: () => void }) {
  const [lines, setLines] = useState(200);
  const { data, error, loading, reload } = usePoll<any>(
    agent ? `/api/agents/${agent.key}/logs${qs({ lines })}` : null,
    0
  );
  return (
    <Modal
      open={!!agent}
      onClose={onClose}
      wide
      title={`Logs — ${agent?.name ?? ""}`}
      footer={
        <>
          <Button variant="ghost" onClick={() => setLines((l) => Math.min(1000, l + 200))}>+200 lines</Button>
          <Button onClick={reload} disabled={loading}><Icon name="refresh" size={12} /> Reload</Button>
        </>
      }
    >
      {error && <ErrorNote>{error}</ErrorNote>}
      {data?.error && <ErrorNote>{data.error}</ErrorNote>}
      <pre className="max-h-[50vh] overflow-auto rounded-lg bg-ink-950 p-3 font-mono text-[11.5px] leading-relaxed text-slate-300">
        {loading && !data ? "loading…" : (data?.lines ?? []).join("\n") || "(no log lines available)"}
      </pre>
      {data?.source && <p className="mt-2 text-2xs text-slate-600">source: {data.source}</p>}
    </Modal>
  );
}

function EventsModal({ agent, onClose }: { agent: any | null; onClose: () => void }) {
  const { data, loading } = usePoll<any>(agent ? `/api/agents/${agent.key}/events` : null, 0);
  return (
    <Modal open={!!agent} onClose={onClose} title={`Events — ${agent?.name ?? ""}`}>
      {loading && <Spinner />}
      {(data?.events ?? []).length === 0 && <Empty icon="clock">No recorded events yet.</Empty>}
      <div className="space-y-1.5">
        {(data?.events ?? []).map((e: any, i: number) => (
          <div key={i} className="flex items-start gap-2 rounded-md bg-white/[0.02] px-2 py-1.5">
            <StateBadge state={e.kind === "error" ? "failed" : e.kind === "action" ? "executed" : "idle"} label={e.kind} />
            <div className="min-w-0 flex-1">
              <p className="break-words text-[12px] text-slate-300">{e.message}</p>
              <p className="text-2xs text-slate-600">{ago(e.ts)}</p>
            </div>
          </div>
        ))}
      </div>
    </Modal>
  );
}
