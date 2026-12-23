import { useState } from "react";
import { api, qs } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { Badge, Button, Card, Empty, ErrorNote, Spinner, StateBadge, Stat, useToast } from "../components/ui";
import { ago, num } from "../lib/format";

export default function Sessions() {
  const toast = useToast();
  const [limit, setLimit] = useState(50);
  const [selected, setSelected] = useState<any | null>(null);
  const list = usePoll<any>(`/api/sessions${qs({ limit })}`, 15000);
  const [syncBusy, setSyncBusy] = useState(false);

  const sessions: any[] = list.data?.sessions ?? [];
  const crush = list.data?.crush ?? {};

  const sync = async () => {
    setSyncBusy(true);
    try {
      const r = await api.post<any>("/api/sessions/sync");
      toast.push(`Synced: ${r.added} new, ${r.updated} updated`, "ok");
      list.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setSyncBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card><Stat label="Crush sessions" value={num(crush.sessions)} hint="read-only from crush.db" /></Card>
        <Card><Stat label="Messages" value={num(crush.messages)} hint="indexed messages" /></Card>
        <Card><Stat label="Tokens in" value={num(crush.tokens_in)} hint="prompt tokens" /></Card>
        <Card><Stat label="Tokens out" value={num(crush.tokens_out)} hint="completion tokens" /></Card>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-2xs text-slate-500">
          {list.loading ? <Spinner /> : <Icon name="sessions" size={13} />}
          {sessions.length} sessions
          {list.data?.crush_error && <Badge tone="warn">crush: {String(list.data.crush_error).slice(0, 60)}</Badge>}
        </div>
        <div className="flex items-center gap-2">
          <Button variant="ghost" onClick={() => setLimit((l) => (l >= 200 ? 50 : l + 50))}>
            {limit} rows
          </Button>
          <Button onClick={list.reload} variant="ghost"><Icon name="refresh" size={12} /> Reload</Button>
          <Button variant="primary" onClick={sync} disabled={syncBusy}>
            {syncBusy ? <Spinner /> : <Icon name="database" size={12} />} Sync index
          </Button>
        </div>
      </div>

      {list.error && <ErrorNote>{list.error}</ErrorNote>}

      <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
        <Card title="Sessions" subtitle="Crush sessions + NEXUS index" bodyClass="p-0">
          {sessions.length === 0 ? (
            <Empty icon="sessions">No sessions found yet.</Empty>
          ) : (
            <div className="max-h-[62vh] divide-y divide-white/[0.05] overflow-y-auto">
              {sessions.map((s) => (
                <button
                  key={s.id}
                  onClick={() => setSelected(s)}
                  className={`flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-white/[0.03] ${
                    selected?.id === s.id ? "bg-white/[0.04]" : ""
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px] text-slate-200">{s.title || "(untitled)"}</div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-2xs text-slate-500">
                      <Badge tone={s.source === "crush" ? "info" : "muted"}>{s.source}</Badge>
                      {s.model && <span className="font-mono">{s.model}</span>}
                      <span>{s.messages} msgs</span>
                      {s.tokens_in > 0 && <span>{num(s.tokens_in + s.tokens_out)} tok</span>}
                      <span>{ago(s.started_at)}</span>
                    </div>
                  </div>
                  <StateBadge state={s.state} />
                </button>
              ))}
            </div>
          )}
        </Card>

        <Card
          title={selected ? selected.title : "Session detail"}
          subtitle={selected ? `${selected.source} · ${selected.id}` : "select a session to inspect messages"}
          bodyClass="p-0"
        >
          {!selected ? (
            <Empty icon="eye">Pick a session on the left to read its messages.</Empty>
          ) : selected.source === "crush" ? (
            <CrushMessages id={selected.id} />
          ) : (
            <div className="p-4 text-[12px] text-slate-400">
              Indexed record only — messages live in the source agent. Tokens: {num(selected.tokens_in)} in /{" "}
              {num(selected.tokens_out)} out.
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

function CrushMessages({ id }: { id: string }) {
  const { data, error, loading, reload } = usePoll<any>(`/api/sessions/crush/${encodeURIComponent(id)}`, 0);
  if (loading) return <div className="p-4"><Spinner /></div>;
  if (error) return <div className="p-4"><ErrorNote>{error}</ErrorNote></div>;
  const msgs: any[] = data?.messages ?? [];
  return (
    <div>
      <div className="flex items-center justify-between border-b border-white/[0.05] px-4 py-2">
        <span className="text-2xs text-slate-500">{msgs.length} messages · read-only</span>
        <Button size="sm" variant="ghost" onClick={reload}><Icon name="refresh" size={11} /> reload</Button>
      </div>
      <div className="max-h-[56vh] space-y-2 overflow-y-auto p-3">
        {msgs.length === 0 && <Empty icon="sessions">No messages stored for this session.</Empty>}
        {msgs.map((m) => (
          <div
            key={m.id}
            className={`rounded-lg border px-3 py-2 ${
              m.role === "user"
                ? "border-accent/15 bg-accent/[0.04]"
                : "border-white/[0.06] bg-white/[0.02]"
            }`}
          >
            <div className="mb-1 flex items-center gap-2 text-2xs text-slate-500">
              <span className="font-medium uppercase tracking-wide text-slate-400">{m.role}</span>
              {m.model && <Badge tone="muted">{m.model}</Badge>}
              {m.kinds?.includes("tool_call") && <Badge tone="info">tool call</Badge>}
              <span className="ml-auto">{ago(new Date(m.created_at * 1000).toISOString())}</span>
            </div>
            <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap break-words font-mono text-[11.5px] leading-relaxed text-slate-300">
              {m.text || "(empty)"}
            </pre>
          </div>
        ))}
      </div>
    </div>
  );
}
