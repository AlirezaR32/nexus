import { useState } from "react";
import { qs } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { Bars } from "../components/Chart";
import { Badge, Button, Card, Empty, ErrorNote, Spinner, StateBadge, Tabs } from "../components/ui";
import { ago } from "../lib/format";

const SOURCES = [
  { id: "journal", label: "Journal" },
  { id: "errors", label: "Errors" },
  { id: "auth", label: "Authentication" },
  { id: "audit", label: "Audit trail" },
  { id: "app", label: "NEXUS app" },
];

export default function Logs() {
  const [tab, setTab] = useState("journal");
  const [lines, setLines] = useState(200);
  const [unit, setUnit] = useState("");
  const [auto, setAuto] = useState(false);
  const stats = usePoll<any>("/api/logs/stats?days=7", 60000);

  const path =
    tab === "audit"
      ? `/api/logs/audit${qs({ limit: lines })}`
      : tab === "journal"
      ? `/api/logs/journal${qs({ lines, unit })}`
      : tab === "app"
      ? `/api/logs/app${qs({ lines })}`
      : `/api/logs/${tab}${qs({ lines })}`;

  const src = usePoll<any>(path, auto ? 4000 : 0);

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
        <Card
          title="Log stream"
          icon="logs"
          subtitle={tab === "audit" ? "NEXUS audit trail (append-only)" : "journald, real entries"}
          bodyClass="p-0"
          right={
            <div className="flex items-center gap-1.5">
              {tab === "journal" && (
                <input
                  className="field h-7 w-36 py-1 text-[11.5px]"
                  placeholder="unit (optional)"
                  value={unit}
                  onChange={(e) => setUnit(e.target.value)}
                />
              )}
              <select
                className="field h-7 w-[86px] py-1 text-[11.5px]"
                value={lines}
                onChange={(e) => setLines(Number(e.target.value))}
              >
                {[100, 200, 500, 1000].map((n) => (
                  <option key={n} value={n}>{n} lines</option>
                ))}
              </select>
              <Button size="sm" variant={auto ? "primary" : "ghost"} onClick={() => setAuto((a) => !a)} title="auto-refresh">
                <Icon name="clock" size={11} /> auto
              </Button>
              <Button size="sm" variant="ghost" onClick={src.reload}>
                {src.loading ? <Spinner /> : <Icon name="refresh" size={11} />}
              </Button>
            </div>
          }
        >
          <div className="border-b border-white/[0.05] px-3 py-2">
            <Tabs value={tab} onChange={setTab} tabs={SOURCES} />
          </div>
          {src.error && <div className="p-3"><ErrorNote>{src.error}</ErrorNote></div>}
          {src.data?.error && <div className="p-3"><ErrorNote>{src.data.error}</ErrorNote></div>}

          {tab === "audit" ? (
            <AuditTable rows={src.data?.rows ?? []} />
          ) : (
            <pre className="max-h-[calc(100vh-300px)] min-h-[300px] overflow-auto bg-ink-950/60 p-3 font-mono text-[11px] leading-[1.5] text-slate-300">
              {(src.data?.lines ?? []).join("\n") || (src.loading ? "loading…" : "(no lines)")}
            </pre>
          )}
          <div className="border-t border-white/[0.05] px-3 py-1.5 text-2xs text-slate-600">
            source: {src.data?.source ?? (tab === "audit" ? "sqlite audit_log" : "—")}
          </div>
        </Card>

        <div className="space-y-4">
          <Card title="Audit volume" subtitle="7 days" icon="shield">
            <div className="space-y-1.5">
              {(stats.data?.buckets ?? []).map((b: any) => (
                <div key={b.date} className="flex items-center gap-2">
                  <span className="w-16 shrink-0 font-mono text-[10.5px] text-slate-500">{b.date.slice(5)}</span>
                  <div className="flex-1"><Bars height={10} data={[{ label: b.date, value: b.total }]} /></div>
                  <span className="w-8 text-right text-2xs text-slate-500">{b.total}</span>
                  {b.denied > 0 && <Badge tone="warn">{b.denied}d</Badge>}
                </div>
              ))}
              {!(stats.data?.buckets ?? []).length && <Empty icon="logs">No audit entries in this window.</Empty>}
            </div>
          </Card>
          <Card title="Hints" icon="eye">
            <ul className="space-y-2 text-[12px] leading-relaxed text-slate-400">
              <li>· <b className="text-slate-300">Errors</b> filters journald priority ≤ err.</li>
              <li>· <b className="text-slate-300">Authentication</b> greps sshd/sudo/pam events.</li>
              <li>· <b className="text-slate-300">Audit trail</b> is written by NEXUS for every mutation.</li>
              <li>· Journal access goes through the narrow root bridge — the service user has no journal group.</li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

function AuditTable({ rows }: { rows: any[] }) {
  if (!rows.length) return <Empty icon="logs">No audit entries.</Empty>;
  return (
    <div className="max-h-[calc(100vh-300px)] overflow-y-auto">
      <table className="w-full text-left text-[12px]">
        <thead className="sticky top-0 bg-ink-900/95 text-2xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-3 py-2 font-medium">When</th>
            <th className="px-2 py-2 font-medium">User</th>
            <th className="px-2 py-2 font-medium">Action</th>
            <th className="px-2 py-2 font-medium">Target</th>
            <th className="px-2 py-2 font-medium">Result</th>
            <th className="px-3 py-2 font-medium">Detail</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className="border-b border-white/[0.04] hover:bg-white/[0.02]">
              <td className="whitespace-nowrap px-3 py-1.5 text-2xs text-slate-500">{ago(r.ts)}</td>
              <td className="px-2 py-1.5 text-slate-400">{r.user || "—"}</td>
              <td className="px-2 py-1.5 font-mono text-[11.5px] text-slate-300">{r.action}</td>
              <td className="max-w-[160px] truncate px-2 py-1.5 font-mono text-[11px] text-slate-400">{r.target}</td>
              <td className="px-2 py-1.5">
                <StateBadge state={r.result === "ok" ? "ok" : r.result} label={r.result} />
              </td>
              <td className="max-w-[280px] truncate px-3 py-1.5 text-2xs text-slate-500" title={r.detail}>{r.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
