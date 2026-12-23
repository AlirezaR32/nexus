import { useState } from "react";
import { api } from "../lib/api";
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
  Stat,
  Tabs,
  useToast,
} from "../components/ui";
import { ago } from "../lib/format";

const RISK_TONE: Record<string, string> = {
  low: "muted",
  medium: "info",
  high: "warn",
  critical: "danger",
};

export default function Approvals({ role }: { role: string }) {
  const toast = useToast();
  const [status, setStatus] = useState("pending");
  const { data, error, loading, reload } = usePoll<any>(`/api/approvals?status=${status === "all" ? "" : status}`, 8000);
  const stats = usePoll<any>("/api/approvals/stats", 15000);
  const [creating, setCreating] = useState(false);
  const [detail, setDetail] = useState<any | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const canOperate = role === "admin" || role === "operator";

  const requests: any[] = data?.requests ?? [];

  const decide = async (r: any, approve: boolean) => {
    const verb = approve ? "approve and execute" : "reject";
    if (!confirm(`${verb} #${r.id} — ${r.operation} ${r.target}?`)) return;
    setBusy(r.id);
    try {
      const res = await api.post<any>(`/api/approvals/${r.id}/decide`, { approve, note: "" });
      toast.push(
        approve
          ? `#${r.id} ${res.status}${res.result ? `: ${String(res.result).slice(0, 120)}` : ""}`
          : `#${r.id} rejected`,
        approve && res.ok ? "ok" : approve ? "danger" : "info"
      );
      reload();
      stats.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card><Stat label="Pending" value={stats.data?.by_status?.pending ?? 0} tone={(stats.data?.by_status?.pending ?? 0) > 0 ? "warn" : undefined} /></Card>
        <Card><Stat label="Executed" value={stats.data?.by_status?.executed ?? 0} tone="ok" /></Card>
        <Card><Stat label="Rejected" value={stats.data?.by_status?.rejected ?? 0} /></Card>
        <Card><Stat label="Failed" value={stats.data?.by_status?.failed ?? 0} tone={(stats.data?.by_status?.failed ?? 0) > 0 ? "danger" : undefined} /></Card>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Tabs
          value={status}
          onChange={setStatus}
          tabs={[
            { id: "pending", label: "Pending" },
            { id: "executed", label: "Executed" },
            { id: "failed", label: "Failed" },
            { id: "rejected", label: "Rejected" },
            { id: "all", label: "All" },
          ]}
        />
        <div className="flex items-center gap-2">
          <Button variant="ghost" onClick={reload}>{loading ? <Spinner /> : <Icon name="refresh" size={12} />} Refresh</Button>
          {canOperate && (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Icon name="plus" size={12} /> Request approval
            </Button>
          )}
        </div>
      </div>

      {error && <ErrorNote>{error}</ErrorNote>}

      <Card bodyClass="p-0" title="Approval queue" subtitle="nothing privileged runs without an explicit decision">
        {requests.length === 0 ? (
          <Empty icon="approvals">
            Queue is empty. Agents and operators raise requests here before running risky operations
            (package installs, service restarts, firewall or network changes).
          </Empty>
        ) : (
          <div className="divide-y divide-white/[0.05]">
            {requests.map((r) => (
              <div key={r.id} className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-2xs text-slate-500">#{r.id}</span>
                  <Badge tone={RISK_TONE[r.risk] || "muted"}>{r.risk}</Badge>
                  <span className="text-[12.5px] text-slate-200">{r.operation}</span>
                  {r.target && <span className="font-mono text-2xs text-slate-400">{r.target}</span>}
                  <span className="ml-auto flex items-center gap-2">
                    <StateBadge state={r.status} />
                    {r.status === "pending" && canOperate && (
                      <>
                        <Button size="sm" variant="primary" disabled={busy === r.id} onClick={() => decide(r, true)}>
                          {busy === r.id ? <Spinner /> : <Icon name="check" size={11} />} Approve
                        </Button>
                        <Button size="sm" variant="danger" disabled={busy === r.id} onClick={() => decide(r, false)}>
                          <Icon name="x" size={11} /> Reject
                        </Button>
                      </>
                    )}
                    {r.result && (
                      <Button size="sm" variant="ghost" onClick={() => setDetail(r)}>
                        <Icon name="eye" size={11} />
                      </Button>
                    )}
                  </span>
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-2xs text-slate-500">
                  <span>by {r.requested_by || "agent"} ({r.agent})</span>
                  <span>{ago(r.requested_at)}</span>
                  {r.decided_by && <span>decided by {r.decided_by} {ago(r.decided_at)}</span>}
                </div>
                {r.command && (
                  <pre className="mt-1.5 max-h-24 overflow-auto rounded-md bg-ink-950 px-2 py-1.5 font-mono text-[11px] text-slate-400">
                    {r.command}
                  </pre>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      <CreateModal open={creating} onClose={() => setCreating(false)} onDone={() => { setCreating(false); reload(); stats.reload(); }} />

      <Modal open={!!detail} onClose={() => setDetail(null)} wide title={`Result — #${detail?.id ?? ""}`}>
        <pre className="max-h-[50vh] overflow-auto whitespace-pre-wrap rounded-lg bg-ink-950 p-3 font-mono text-[11.5px] text-slate-300">
          {detail?.result || "(no output recorded)"}
        </pre>
      </Modal>
    </div>
  );
}

function CreateModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState({ agent: "operator", operation: "service", target: "", command: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post<any>("/api/approvals", form);
      toast.push(`request #${r.id} queued (${r.risk})`, "ok");
      onDone();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Request an approval"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={submit} disabled={busy || !form.operation}>
            {busy ? <Spinner /> : "Queue request"}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">Agent</label>
            <input className="field mt-1" value={form.agent} onChange={(e) => setForm({ ...form, agent: e.target.value })} />
          </div>
          <div>
            <label className="label">Operation</label>
            <select className="field mt-1" value={form.operation} onChange={(e) => setForm({ ...form, operation: e.target.value })}>
              <option value="service">service (systemctl restart)</option>
              <option value="command">diagnostic command</option>
            </select>
          </div>
        </div>
        <div>
          <label className="label">Target (unit name for service ops)</label>
          <input className="field mt-1 font-mono" value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} placeholder="jellyfin.service" />
        </div>
        <div>
          <label className="label">Command (allowlisted diagnostics only)</label>
          <textarea className="field mt-1 font-mono" rows={3} value={form.command} onChange={(e) => setForm({ ...form, command: e.target.value })} placeholder="df -h" />
          <p className="mt-1 text-2xs text-slate-500">
            Risk is classified server-side. Commands must match the diagnostic allowlist; anything else is refused at execution.
          </p>
        </div>
      </div>
    </Modal>
  );
}
