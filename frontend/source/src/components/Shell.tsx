import { useEffect, useMemo, useRef, useState } from "react";
import Icon from "./Icon";
import { Badge, Dot, cn } from "./ui";

export type Route =
  | "overview"
  | "agents"
  | "sessions"
  | "providers"
  | "infrastructure"
  | "files"
  | "downloads"
  | "vpn"
  | "cinema"
  | "telegram"
  | "terminal"
  | "approvals"
  | "logs"
  | "settings";

export const NAV: { id: Route; label: string; icon: string; hint: string; adminOnly?: boolean }[] = [
  { id: "overview", label: "Overview", icon: "overview", hint: "Live system health" },
  { id: "agents", label: "Agent Fleet", icon: "agents", hint: "Agents, lifecycle, logs" },
  { id: "sessions", label: "Sessions", icon: "sessions", hint: "Crush + agent sessions" },
  { id: "providers", label: "AI Providers", icon: "providers", hint: "Keys, models, usage" },
  { id: "infrastructure", label: "Infrastructure", icon: "infra", hint: "Services, disks, network" },
  { id: "files", label: "Files", icon: "f_tome", hint: "File manager: browse, search, zip, analyze" },
  { id: "downloads", label: "Downloads", icon: "download", hint: "aria2 queue, speed, folder" },
  { id: "vpn", label: "VPN", icon: "vpn", hint: "Subscriptions, nodes, tests", adminOnly: true },
  { id: "cinema", label: "Cinema", icon: "f_crown", hint: "Media library, Film2Media, covers" },
  { id: "telegram", label: "Telegram", icon: "bot", hint: "Bot, linked users, notifications, VPN route", adminOnly: true },
  { id: "terminal", label: "Terminal", icon: "terminal", hint: "PTY shell", adminOnly: true },
  { id: "approvals", label: "Approvals", icon: "approvals", hint: "Gate for risky actions" },
  { id: "logs", label: "Logs & Audit", icon: "logs", hint: "journald, audit trail" },
  { id: "settings", label: "Settings", icon: "settings", hint: "Users, backups, network" },
];

export function Sidebar({
  route,
  onNavigate,
  role,
  username,
  counts,
  collapsed,
  onToggle,
  onLogout,
  mobileOpen = false,
  onCloseMobile = () => {},
}: {
  route: Route;
  onNavigate: (r: Route) => void;
  role: string;
  username: string;
  counts: { agents?: number; pending?: number; uptime?: string };
  collapsed: boolean;
  onToggle: () => void;
  onLogout: () => void;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}) {
  return (
    <aside
      className={cn(
        "z-40 flex h-full shrink-0 flex-col border-r border-white/[0.06] bg-ink-950/95 backdrop-blur-xl transition-transform duration-200 lg:static lg:z-30 lg:translate-x-0 lg:transition-[width]",
        "fixed inset-y-0 left-0",
        mobileOpen ? "translate-x-0 shadow-2xl" : "-translate-x-full",
        collapsed ? "w-[62px]" : "w-[232px]"
      )}
    >
      <div className="flex h-14 items-center gap-2.5 px-3">
        <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-accent/25 bg-accent/10">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#3ddbd9" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M6 18V6l12 12V6" />
          </svg>
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <div className="text-[13px] font-semibold tracking-[0.16em] text-slate-100">NEXUS</div>
            <div className="text-[10px] uppercase tracking-[0.14em] text-slate-600">control center</div>
          </div>
        )}
      </div>

      <nav className="flex-1 space-y-0.5 overflow-y-auto px-2 py-2">
        {NAV.filter((n) => !n.adminOnly || role === "admin").map((n) => {
          const active = route === n.id;
          const badge =
            n.id === "approvals" ? counts.pending : n.id === "agents" ? counts.agents : undefined;
          return (
            <button
              key={n.id}
              onClick={() => {
                onNavigate(n.id);
                onCloseMobile();
              }}
              title={collapsed ? n.label : n.hint}
              className={cn(
                "group flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors",
                active
                  ? "bg-white/[0.06] text-slate-100"
                  : "text-slate-500 hover:bg-white/[0.03] hover:text-slate-300"
              )}
            >
              <Icon name={n.icon} size={15} className={active ? "text-accent" : ""} />
              {!collapsed && <span className="flex-1 text-[12.5px]">{n.label}</span>}
              {!collapsed && !!badge && (
                <span className="rounded-md bg-warn/15 px-1.5 py-0.5 text-[10px] font-medium text-warn">
                  {badge}
                </span>
              )}
              {active && !collapsed && <i className="h-1.5 w-1.5 rounded-full bg-accent" />}
            </button>
          );
        })}
      </nav>

      <div className="border-t border-white/[0.06] p-2">
        <button
          onClick={onToggle}
          className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-slate-500 hover:bg-white/[0.03] hover:text-slate-300"
          title="Toggle sidebar"
        >
          <Icon name="menu" size={15} />
          {!collapsed && <span className="text-[12px]">Collapse</span>}
        </button>
        <div className={cn("mt-1 flex items-center gap-2 rounded-lg px-2.5 py-2", collapsed && "justify-center")}>
          <div className="grid h-6 w-6 shrink-0 place-items-center rounded-full border border-white/10 bg-ink-800 text-[10px] font-semibold text-slate-300">
            {username.slice(0, 2).toUpperCase()}
          </div>
          {!collapsed && (
            <div className="min-w-0 flex-1">
              <div className="truncate text-[12px] text-slate-300">{username}</div>
              <div className="text-[10px] uppercase tracking-wide text-slate-600">{role}</div>
            </div>
          )}
          {!collapsed && (
            <button onClick={onLogout} title="Sign out" className="text-slate-500 hover:text-danger">
              <Icon name="logout" size={14} />
            </button>
          )}
        </div>
      </div>
    </aside>
  );
}

export function Topbar({
  title,
  subtitle,
  live,
  onOpenPalette,
  alerts,
  onNavigate,
  right,
  onOpenMobile,
}: {
  title: string;
  subtitle?: string;
  live: boolean;
  onOpenPalette: () => void;
  alerts: { level: string; message: string }[];
  onNavigate: (r: Route) => void;
  right?: React.ReactNode;
  onOpenMobile?: () => void;
}) {
  const [showAlerts, setShowAlerts] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setShowAlerts(false);
    };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  return (
    <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-3 border-b border-white/[0.06] bg-ink-950/75 px-3 backdrop-blur-xl lg:px-4">
      <button
        className="btn btn-ghost -ml-1 shrink-0 lg:hidden"
        onClick={onOpenMobile}
        title="Open navigation"
      >
        <Icon name="menu" size={16} />
      </button>
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-[14px] font-medium text-slate-100">{title}</h1>
        {subtitle && <p className="truncate text-2xs text-slate-500">{subtitle}</p>}
      </div>

      <div className="flex items-center gap-2">
        <span
          className={cn(
            "hidden items-center gap-1.5 rounded-md border px-2 py-1 text-2xs sm:flex",
            live
              ? "border-good/25 bg-good/[0.07] text-good"
              : "border-warn/25 bg-warn/[0.07] text-warn"
          )}
          title={live ? "WebSocket stream active" : "Falling back to polling"}
        >
          <Dot tone={live ? "ok" : "warn"} pulse={live} />
          {live ? "live" : "polling"}
        </span>

        <button className="btn btn-ghost gap-2 text-slate-400" onClick={onOpenPalette} title="Command palette (Ctrl+K)">
          <Icon name="search" size={14} />
          <span className="hidden text-[12px] md:inline">Search</span>
          <span className="kbd hidden md:inline">⌘K</span>
        </button>

        <div className="relative" ref={ref}>
          <button
            className="btn btn-ghost relative text-slate-400"
            onClick={() => setShowAlerts((s) => !s)}
            title="Alerts"
          >
            <Icon name="bell" size={15} />
            {alerts.length > 0 && (
              <span className="absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-danger" />
            )}
          </button>
          {showAlerts && (
            <div className="panel absolute right-0 top-10 w-80 animate-slideUp p-2">
              <div className="px-2 py-1.5 text-2xs uppercase tracking-wider text-slate-500">
                Active alerts
              </div>
              {alerts.length === 0 && <div className="px-2 py-3 text-[12px] text-slate-500">No active alerts.</div>}
              {alerts.map((a, i) => (
                <div key={i} className="flex items-start gap-2 rounded-lg px-2 py-2 hover:bg-white/[0.03]">
                  <Badge tone={a.level === "critical" ? "danger" : "warn"}>{a.level}</Badge>
                  <span className="text-[12px] text-slate-300">{a.message}</span>
                </div>
              ))}
              <button
                className="mt-1 w-full rounded-lg px-2 py-1.5 text-left text-[12px] text-slate-400 hover:bg-white/[0.03]"
                onClick={() => {
                  setShowAlerts(false);
                  onNavigate("infrastructure");
                }}
              >
                Open infrastructure →
              </button>
            </div>
          )}
        </div>
        {right}
      </div>
    </header>
  );
}

export function CommandPalette({
  open,
  onClose,
  onNavigate,
  onAction,
}: {
  open: boolean;
  onClose: () => void;
  onNavigate: (r: Route) => void;
  onAction?: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const items = useMemo(() => {
    const navs = NAV.map((n) => ({
      id: `nav:${n.id}`,
      label: n.label,
      hint: n.hint,
      run: () => onNavigate(n.id),
    }));
    const actions = [
      { id: "act:sync", label: "Sync Crush sessions", hint: "read-only mirror", run: () => onAction?.("sync") },
      { id: "act:backup", label: "Create a backup now", hint: "settings → backups", run: () => onAction?.("backup") },
      { id: "act:check", label: "Health-check all providers", hint: "AI providers", run: () => onAction?.("check-providers") },
    ];
    const all = [...navs, ...actions];
    const s = q.trim().toLowerCase();
    if (!s) return all;
    return all.filter((i) => (i.label + " " + i.hint).toLowerCase().includes(s));
  }, [q, onNavigate, onAction]);

  useEffect(() => {
    if (open) {
      setQ("");
      setSel(0);
      setTimeout(() => inputRef.current?.focus(), 30);
    }
  }, [open]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 p-4 pt-[12vh] backdrop-blur-[2px] animate-fadeIn"
      onClick={onClose}
    >
      <div className="panel w-full max-w-xl animate-slideUp" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-white/[0.06] px-3 py-2.5">
          <Icon name="search" size={15} className="text-slate-500" />
          <input
            ref={inputRef}
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setSel(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              if (e.key === "ArrowDown") setSel((s) => Math.min(items.length - 1, s + 1));
              if (e.key === "ArrowUp") setSel((s) => Math.max(0, s - 1));
              if (e.key === "Enter" && items[sel]) {
                items[sel].run();
                onClose();
              }
            }}
            placeholder="Jump to a module or run a command…"
            className="w-full bg-transparent text-[13px] text-slate-200 placeholder:text-slate-600 focus:outline-none"
          />
          <span className="kbd">esc</span>
        </div>
        <div className="max-h-72 overflow-y-auto p-1.5">
          {items.length === 0 && <div className="px-3 py-6 text-center text-[12px] text-slate-500">Nothing matches.</div>}
          {items.map((it, i) => (
            <button
              key={it.id}
              onMouseEnter={() => setSel(i)}
              onClick={() => {
                it.run();
                onClose();
              }}
              className={cn(
                "flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left",
                i === sel ? "bg-white/[0.06]" : "hover:bg-white/[0.03]"
              )}
            >
              <span className="text-[12.5px] text-slate-200">{it.label}</span>
              <span className="text-2xs text-slate-500">{it.hint}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
