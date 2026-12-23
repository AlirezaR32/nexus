import { AreaChart, Legend } from "../components/Chart";
import Icon from "../components/Icon";
import { Route } from "../components/Shell";
import { Badge, Card, Empty, Meter, Stat, StateBadge, cn } from "../components/ui";
import { bytes, num, pct, rate, uptime } from "../lib/format";

export default function Overview({
  overview,
  realtime,
  onNavigate,
}: {
  overview: { data: any; error: string | null; loading: boolean; reload: () => void };
  realtime: { frame: any; disks: any[] | null; live: boolean; history: any[] };
  onNavigate: (r: Route) => void;
}) {
  const o = overview.data;
  const f = realtime.frame;
  const cpu = f?.cpu?.percent ?? o?.cpu?.percent ?? 0;
  const mem = f?.mem ?? o?.mem;
  const net = f?.net ?? o?.net;
  const disks = realtime.disks ?? o?.disks ?? [];
  const temps = f?.temps ?? o?.temps;
  const alerts = o?.warnings ?? [];
  const memPercent = mem?.percent ?? 0;
  const swapPercent = mem?.swap_total ? (mem.swap_used / mem.swap_total) * 100 : 0;

  return (
    <div className="space-y-4">
      {/* hero row */}
      <div className="grid gap-4 lg:grid-cols-[1.15fr_1fr]">
        <Card
          title="System load"
          subtitle={o ? `${o.os?.distro} · ${o.os?.kernel} · up ${uptime(o.uptime_s)}` : "loading"}
          icon="cpu"
          right={
            <Badge tone={cpu > 85 ? "danger" : cpu > 60 ? "warn" : "ok"}>
              load {o?.cpu?.load?.join(" / ") ?? "—"}
            </Badge>
          }
        >
          <div className="mb-3 grid grid-cols-3 gap-4">
            <Stat label="CPU" value={pct(cpu)} hint={`${o?.cpu?.cores ?? "?"} threads`}>
              <div className="mt-2">
                <Meter value={cpu} />
              </div>
            </Stat>
            <Stat label="Memory" value={pct(memPercent)} hint={`${bytes(mem?.used)} / ${bytes(mem?.total)}`}>
              <div className="mt-2">
                <Meter value={memPercent} />
              </div>
            </Stat>
            <Stat
              label="Swap"
              value={pct(swapPercent)}
              hint={`${bytes(mem?.swap_used)} / ${bytes(mem?.swap_total)}`}
            >
              <div className="mt-2">
                <Meter value={swapPercent} />
              </div>
            </Stat>
          </div>
          <div className="rounded-lg border border-white/[0.05] bg-ink-950/50 p-2">
            <AreaChart
              height={112}
              max={100}
              data={realtime.history}
              series={[
                { key: "cpu", label: "CPU %", color: "#3ddbd9" },
                { key: "mem", label: "MEM %", color: "#818cf8" },
              ]}
              format={(v) => `${Math.round(v)}%`}
            />
            <div className="mt-1 flex items-center justify-between">
              <Legend
                series={[
                  { key: "cpu", label: "CPU %", color: "#3ddbd9" },
                  { key: "mem", label: "MEM %", color: "#818cf8" },
                ]}
              />
              <span className="text-2xs text-slate-600">{o?.cpu?.model?.slice(0, 42)}</span>
            </div>
          </div>
        </Card>

        <div className="grid gap-4 sm:grid-cols-2">
          <Card title="Network" icon="net" subtitle="bytes/s, real counters">
            <div className="grid grid-cols-2 gap-3">
              <Stat label="Down" value={rate(net?.rx_rate)} />
              <Stat label="Up" value={rate(net?.tx_rate)} />
            </div>
            <div className="mt-3 space-y-1">
              {(net?.interfaces || []).slice(0, 4).map((i: string) => (
                <div key={i} className="flex items-center justify-between rounded-md bg-white/[0.02] px-2 py-1">
                  <span className="font-mono text-[11px] text-slate-400">{i}</span>
                  <Icon name="net" size={11} className="text-slate-600" />
                </div>
              ))}
            </div>
          </Card>

          <Card title="Agents & gates" icon="agents">
            <div className="grid grid-cols-2 gap-3">
              <Stat label="Agents" value={num(o?.agents?.registered ?? 0)} hint="registered" />
              <Stat
                label="Approvals"
                value={num(o?.agents?.pending_approvals ?? 0)}
                tone={(o?.agents?.pending_approvals ?? 0) > 0 ? "warn" : undefined}
                hint="pending"
              />
              <Stat label="Sessions" value={num(o?.sessions?.crush ?? 0)} hint="crush indexed" />
              <Stat label="Processes" value={num(o?.processes ?? 0)} hint="on host" />
            </div>
            <button
              className="mt-3 w-full rounded-lg border border-white/[0.06] px-2 py-1.5 text-[12px] text-slate-400 hover:border-white/[0.12] hover:text-slate-200"
              onClick={() => onNavigate("agents")}
            >
              Open fleet manager →
            </button>
          </Card>

          <Card title="Tailscale" icon="shield" className="sm:col-span-2">
            {o?.tailscale?.installed ? (
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                <StateBadge state={o.tailscale.state === "Running" ? "running" : "unknown"} label={o.tailscale.state} />
                <span className="font-mono text-[12px] text-slate-300">{o.tailscale.ip}</span>
                <span className="text-2xs text-slate-500">
                  {o.tailscale.peers_online}/{o.tailscale.peers_total} peers online
                </span>
                <span
                  className={cn(
                    "text-2xs",
                    (o.tailscale.key_expiry_days ?? 99) < 14 ? "text-warn" : "text-slate-500"
                  )}
                >
                  key expires in {o.tailscale.key_expiry_days ?? "?"}d
                </span>
              </div>
            ) : (
              <Empty icon="shield">Tailscale is not available on this host.</Empty>
            )}
          </Card>
        </div>
      </div>

      {/* second row */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card
          title="Storage"
          icon="disk"
          subtitle="real mount usage"
          right={<span className="text-2xs text-slate-600">{disks.length} mounts</span>}
          bodyClass="p-0"
        >
          <div className="divide-y divide-white/[0.05]">
            {disks.map((d: any) => (
              <div key={d.mount} className="px-4 py-2.5">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-mono text-[12px] text-slate-300">{d.mount}</span>
                  <span className="text-2xs text-slate-500">
                    {bytes(d.used)} / {bytes(d.total)}
                  </span>
                </div>
                <div className="mt-1.5">
                  <Meter value={d.percent} />
                </div>
              </div>
            ))}
            {disks.length === 0 && <Empty icon="disk">No physical filesystems detected.</Empty>}
          </div>
        </Card>

        <Card title="Services" icon="infra" subtitle="systemd, discovered live">
          <div className="grid grid-cols-2 gap-3">
            <Stat label="Running" value={num(o?.services_summary?.running)} tone="ok" />
            <Stat
              label="Failed"
              value={num(o?.services_summary?.failed)}
              tone={(o?.services_summary?.failed ?? 0) > 0 ? "danger" : undefined}
            />
            <Stat label="Stopped" value={num(o?.services_summary?.stopped)} />
            <Stat label="Unknown" value={num(o?.services_summary?.unknown)} />
          </div>
          <div className="mt-3 rounded-lg border border-white/[0.05] p-2">
            <div className="mb-1 flex items-center justify-between text-2xs text-slate-500">
              <span>service CPU (per core)</span>
              <button className="link" onClick={() => onNavigate("infrastructure")}>
                all →
              </button>
            </div>
            {(o?.service_cpu ?? []).length === 0 && (
              <div className="py-1 text-2xs text-slate-600">sampling…</div>
            )}
            {(o?.service_cpu ?? []).map((s: any) => (
              <div key={s.unit} className="flex items-center gap-2 py-0.5 text-[11.5px]">
                <span className="min-w-0 flex-1 truncate font-mono text-slate-400">
                  {String(s.unit).replace(/\.service$/, "")}
                </span>
                <span className="shrink-0 text-2xs text-slate-600">{bytes(s.mem)}</span>
                <span className="w-12 shrink-0 text-right font-mono text-slate-300">{pct(s.cpu, 1)}</span>
              </div>
            ))}
          </div>
        </Card>

        <Card
          title="Thermals"
          icon="cpu"
          subtitle={temps?.available ? `${temps.sensors?.length ?? 0} kernel sensors` : "no sensor exposed"}
        >
          {temps?.available ? (
            <div className="space-y-1.5">
              {(temps.sensors ?? []).map((s: any, i: number) => {
                const hot = s.critical && s.value >= s.critical;
                return (
                  <div key={i} className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-[12px] text-slate-300" title={s.chip}>
                      {s.label}
                    </span>
                    <span className={cn("font-mono text-[12px]", hot ? "text-danger" : "text-slate-200")}>
                      {s.value}°C
                    </span>
                    <span className="w-16 shrink-0 text-right text-2xs text-slate-600">
                      {s.critical ? `crit ${s.critical}°` : "—"}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <Empty icon="cpu">This host exposes no hwmon temperature sensor.</Empty>
          )}
        </Card>

        <Card title="NEXUS service" icon="bolt" subtitle="this panel, unprivileged user">
          <div className="grid grid-cols-2 gap-3">
            <Stat label="CPU" value={pct(o?.self?.cpu ?? 0, 1)} hint="one core = 100%" />
            <Stat label="RSS" value={bytes(o?.self?.rss)} hint="cap 300 MB" />
            <Stat label="Threads" value={num(o?.self?.threads ?? 0)} />
            <Stat label="Uptime" value={uptime(o?.self?.uptime_s ?? 0)} />
          </div>
          <div className="mt-3">
            <div className="mb-1 flex justify-between text-2xs text-slate-500">
              <span>memory budget</span>
              <span>{bytes(o?.self?.rss)} / 300 MB</span>
            </div>
            <Meter value={o?.self?.rss ? (o.self.rss / (300 * 1024 * 1024)) * 100 : 0} />
          </div>
        </Card>

        <Card title="Alerts" icon="bell" subtitle="thresholds, not decoration">
          {alerts.length === 0 ? (
            <Empty icon="check">No alerts. Filesystems are under 90% and no probe is failing.</Empty>
          ) : (
            <div className="space-y-2">
              {alerts.map((a: any, i: number) => (
                <div
                  key={i}
                  className={cn(
                    "flex items-start gap-2 rounded-lg border px-2.5 py-2 text-[12px]",
                    a.level === "critical"
                      ? "border-danger/25 bg-danger/[0.06] text-danger/90"
                      : "border-warn/25 bg-warn/[0.06] text-warn/90"
                  )}
                >
                  <Icon name="bell" size={13} className="mt-0.5 shrink-0" />
                  <span>{a.message}</span>
                </div>
              ))}
            </div>
          )}
          {o?.version && (
            <div className="mt-3 flex items-center justify-between border-t border-white/[0.05] pt-2 text-2xs text-slate-600">
              <span>NEXUS v{o.version}</span>
              <button className="link" onClick={() => overview.reload()}>
                refresh
              </button>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
