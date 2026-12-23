import { useState } from "react";
import { api, qs } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { AreaChart, Bars } from "../components/Chart";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorNote,
  Modal,
  Spinner,
  StateBadge,
  Stat,
  useToast,
} from "../components/ui";
import { ago, num } from "../lib/format";

const KINDS = ["openai", "anthropic", "ollama", "custom"];

export default function Providers({ role }: { role: string }) {
  const toast = useToast();
  const list = usePoll<any>("/api/providers", 20000);
  const usage = usePoll<any>(`/api/providers/usage${qs({ days: 30 })}`, 60000);
  const [editing, setEditing] = useState<any | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const canOperate = role === "admin" || role === "operator";
  const providers: any[] = list.data?.providers ?? [];
  const u = usage.data?.nexus ?? {};

  const check = async (id: number) => {
    setBusy(id);
    try {
      const r = await api.post<any>(`/api/providers/${id}/check`);
      toast.push(`${r.name}: ${r.detail || r.health}`, r.health === "ok" ? "ok" : "info");
      list.reload();
      usage.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  const remove = async (p: any) => {
    if (!confirm(`Delete provider "${p.name}"? The stored key is destroyed.`)) return;
    try {
      await api.del(`/api/providers/${p.id}`);
      toast.push("provider deleted", "ok");
      list.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card><Stat label="Providers" value={num(providers.length)} hint={`${providers.filter((p) => p.enabled).length} enabled`} /></Card>
        <Card><Stat label="Requests (30d)" value={num(u.totals?.requests)} hint="NEXUS ledger" /></Card>
        <Card><Stat label="Tokens in/out" value={`${num(u.totals?.tokens_in)} / ${num(u.totals?.tokens_out)}`} /></Card>
        <Card>
          <Stat
            label="Crush tokens"
            value={num((usage.data?.crush?.tokens_in ?? 0) + (usage.data?.crush?.tokens_out ?? 0))}
            hint={`${usage.data?.crush?.sessions ?? 0} sessions`}
          />
        </Card>
      </div>

      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-2xs text-slate-500">
          {list.loading ? <Spinner /> : <Icon name="providers" size={13} />} keys are encrypted at rest and never leave the server
        </div>
        {canOperate && (
          <Button variant="primary" onClick={() => setEditing({ kind: "openai", enabled: true, timeout_s: 60, proxy: "none" })}>
            <Icon name="plus" size={13} /> Add provider
          </Button>
        )}
      </div>

      {list.error && <ErrorNote>{list.error}</ErrorNote>}

      <div className="grid gap-3 lg:grid-cols-2">
        {providers.map((p) => (
          <Card
            key={p.id}
            title={
              <span className="flex items-center gap-2">
                {p.name}
                {p.is_default && <Badge tone="info">default</Badge>}
                {!p.enabled && <Badge tone="muted">disabled</Badge>}
              </span>
            }
            subtitle={`${p.kind} · ${p.base_url || "(default endpoint)"}`}
            right={<StateBadge state={p.health === "ok" ? "ok" : p.health === "auth-error" ? "failed" : p.health} label={p.health} />}
          >
            <div className="space-y-2 text-[12px]">
              <div className="flex items-center justify-between">
                <span className="text-slate-500">API key</span>
                <span className="flex items-center gap-1.5">
                  <Icon name="key" size={12} className="text-slate-500" />
                  <span className="font-mono text-slate-300">{p.has_key ? p.key_hint : "not set"}</span>
                </span>
              </div>
              <div className="flex items-start justify-between gap-3">
                <span className="shrink-0 text-slate-500">Models</span>
                <span className="flex flex-wrap justify-end gap-1">
                  {p.models?.length ? (
                    p.models.slice(0, 8).map((m: string) => (
                      <Badge key={m} tone="muted">{m}</Badge>
                    ))
                  ) : (
                    <span className="text-slate-600">none discovered</span>
                  )}
                  {p.models?.length > 8 && <Badge tone="muted">+{p.models.length - 8}</Badge>}
                </span>
              </div>
              <div className="flex items-center justify-between text-2xs text-slate-500">
                <span>checked {ago(p.checked_at)}</span>
                <span className="truncate pl-2">{p.health_detail}</span>
              </div>
              <div className="flex items-center gap-1.5 pt-1">
                <Button size="sm" onClick={() => check(p.id)} disabled={!canOperate || busy === p.id}>
                  {busy === p.id ? <Spinner /> : <Icon name="bolt" size={11} />} Test
                </Button>
                {canOperate && (
                  <>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(p)}>Edit</Button>
                    <Button size="sm" variant="ghost" onClick={() => remove(p)}><Icon name="trash" size={11} /></Button>
                  </>
                )}
              </div>
            </div>
          </Card>
        ))}
        {!list.loading && providers.length === 0 && (
          <Card className="lg:col-span-2">
            <Empty icon="providers">
              No providers configured. Add an OpenAI-compatible endpoint (or a local Ollama at
              127.0.0.1:11434) — keys are encrypted with a 0600 key file on the server.
            </Empty>
          </Card>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Token usage" subtitle="NEXUS provider ledger, last 30 days" icon="bolt">
          <AreaChart
            height={130}
            data={(u.by_day ?? []).map((d: any) => ({ ...d, label: d.date.slice(5) }))}
            series={[{ key: "tokens", label: "tokens", color: "#3ddbd9" }]}
            format={(v) => num(Math.round(v))}
          />
          {(u.by_day ?? []).length === 0 && <Empty icon="bolt">No provider calls recorded yet.</Empty>}
        </Card>
        <Card title="Crush model mix" subtitle="messages per model in Crush's database" icon="database">
          {(usage.data?.crush?.by_model ?? []).length === 0 ? (
            <Empty icon="database">No Crush model data.</Empty>
          ) : (
            <div className="space-y-2">
              {(usage.data.crush.by_model as any[]).map((m) => (
                <div key={m.model} className="flex items-center gap-2">
                  <span className="w-40 shrink-0 truncate font-mono text-[11.5px] text-slate-400">{m.model}</span>
                  <div className="flex-1">
                    <Bars height={12} data={[{ label: m.model, value: m.messages }]} format={(v) => String(v)} />
                  </div>
                  <span className="w-10 text-right text-2xs text-slate-500">{m.messages}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <ProviderModal
        provider={editing}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          list.reload();
        }}
      />
    </div>
  );
}

function ProviderModal({
  provider,
  onClose,
  onSaved,
}: {
  provider: any | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [form, setForm] = useState<any>(provider ?? {});
  const [key, setKey] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // reset when target changes
  const [lastId, setLastId] = useState<number | undefined>(undefined);
  if ((provider?.id ?? null) !== lastId) {
    setLastId(provider?.id ?? null);
    setForm(provider ?? {});
    setKey("");
    setErr(null);
  }

  if (!provider) return null;

  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.post("/api/providers", {
        id: form.id,
        name: form.name,
        kind: form.kind,
        base_url: form.base_url || "",
        models: typeof form.models === "string" ? form.models.split(",").map((s: string) => s.trim()).filter(Boolean) : form.models,
        proxy: form.proxy || "none",
        timeout_s: Number(form.timeout_s) || 60,
        enabled: !!form.enabled,
        is_default: !!form.is_default,
        api_key: key || undefined,
      });
      toast.push("provider saved", "ok");
      onSaved();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={form.id ? `Edit ${form.name}` : "Add provider"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={save} disabled={busy || !form.name}>
            {busy ? <Spinner /> : "Save"}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">Name</label>
            <input className="field mt-1" value={form.name ?? ""} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </div>
          <div>
            <label className="label">Kind</label>
            <select className="field mt-1" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              {KINDS.map((k) => <option key={k}>{k}</option>)}
            </select>
          </div>
        </div>
        <div>
          <label className="label">Base URL</label>
          <input className="field mt-1 font-mono" value={form.base_url ?? ""} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.openai.com/v1" />
        </div>
        <div>
          <label className="label">API key {form.has_key && <span className="text-slate-600">(leave blank to keep {form.key_hint})</span>}</label>
          <input
            type="password"
            className="field mt-1 font-mono"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder={form.has_key ? "•••••••• (unchanged)" : "sk-…"}
            autoComplete="new-password"
          />
          <p className="mt-1 text-2xs text-slate-500">Encrypted with Fernet; never returned by the API.</p>
        </div>
        <div>
          <label className="label">Models (comma separated, optional)</label>
          <input
            className="field mt-1 font-mono"
            value={Array.isArray(form.models) ? form.models.join(", ") : form.models ?? ""}
            onChange={(e) => setForm({ ...form, models: e.target.value })}
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">Proxy</label>
            <select className="field mt-1" value={form.proxy ?? "none"} onChange={(e) => setForm({ ...form, proxy: e.target.value })}>
              <option value="none">none</option>
              <option value="socks5">socks5 (xray)</option>
              <option value="http">http</option>
            </select>
          </div>
          <div>
            <label className="label">Timeout (s)</label>
            <input type="number" className="field mt-1" value={form.timeout_s ?? 60} onChange={(e) => setForm({ ...form, timeout_s: e.target.value })} />
          </div>
        </div>
        <label className="flex items-center gap-2 text-[12px] text-slate-300">
          <input type="checkbox" checked={!!form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />
          Enabled
        </label>
        <label className="flex items-center gap-2 text-[12px] text-slate-300">
          <input type="checkbox" checked={!!form.is_default} onChange={(e) => setForm({ ...form, is_default: e.target.checked })} />
          Default provider for agents
        </label>
      </div>
    </Modal>
  );
}
