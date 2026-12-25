import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import { Badge, Button, Card, Empty, ErrorNote, Spinner, Stat, useToast } from "../components/ui";
import { ago } from "../lib/format";

const TABS = [
  { id: "bot", label: "Bot", icon: "bolt" },
  { id: "users", label: "Users & linking", icon: "user" },
  { id: "notifications", label: "Notifications", icon: "bell" },
  { id: "settings", label: "VPN & downloads", icon: "vpn" },
  { id: "agent", label: "Agent bridge", icon: "agents" },
] as const;

type TabId = (typeof TABS)[number]["id"];

const PERMISSION_KEYS = [
  { id: "status", label: "Status" },
  { id: "downloads", label: "Downloads" },
  { id: "queue", label: "Queue" },
  { id: "vpn", label: "VPN" },
  { id: "agent", label: "Agent" },
  { id: "notifications", label: "Notifications" },
  { id: "settings", label: "Settings" },
];

const RULE_LABELS: Record<string, string> = {
  cpu: "CPU load",
  memory: "Memory",
  disk: "Disk usage",
  service_down: "Service down",
  download_complete: "Download finished",
  download_failed: "Download failed",
  vpn_down: "VPN lost",
  vpn_up: "VPN restored",
  agent_error: "Agent error",
};

const LEVEL_TONE: Record<string, string> = {
  info: "info",
  warning: "warn",
  critical: "danger",
};

type Status = any;
type Rule = { enabled: boolean; channels: string[]; level: string; threshold?: number; cooldown_s: number };
type TgUser = any;
type NotificationRow = any;
type AgentReq = any;

export default function Telegram() {
  const toast = useToast();
  const [tab, setTab] = useState<TabId>("bot");
  const status = usePoll<Status>("/api/telegram/status", 5000);
  const s: Status | undefined = status.data;

  const botRunning = !!s?.running && !!s?.enabled;
  const vpnOk = s?.vpn?.status === "external" ? !!s?.vpn?.healthy : !!s?.vpn?.healthy;

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <Stat
            label="Bot"
            value={s?.username ? `@${s.username}` : "not configured"}
            hint={botRunning ? "polling updates" : s?.last_error ? s.last_error.slice(0, 80) : "stopped"}
            tone={botRunning ? "ok" : "warn"}
          />
        </Card>
        <Card><Stat label="Linked users" value={s?.users ?? 0} hint="telegram accounts" /></Card>
        <Card><Stat label="Unread notifications" value={s?.notification_unread ?? 0} hint="in-app inbox" /></Card>
        <Card>
          <Stat
            label="VPN route"
            value={s?.vpn?.status === "external" ? "external proxy" : s?.vpn?.configured ? (s?.vpn?.healthy ? "healthy" : "down") : "unconfigured"}
            hint={s?.vpn?.proxy_url || "select a node in VPN & downloads"}
            tone={vpnOk ? "ok" : "warn"}
          />
        </Card>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {TABS.map((t) => (
          <Button key={t.id} size="sm" variant={tab === t.id ? "primary" : "ghost"} onClick={() => setTab(t.id)}>
            <Icon name={t.icon} size={12} /> {t.label}
          </Button>
        ))}
        <span className="ml-auto flex items-center gap-1.5 self-center text-2xs text-slate-500">
          {status.loading && !s ? <Spinner /> : <Icon name="refresh" size={11} />} auto-refresh 5s
        </span>
      </div>

      {status.error && <ErrorNote>{status.error}</ErrorNote>}

      {tab === "bot" && <BotTab s={s} reload={status.reload} />}
      {tab === "users" && <UsersTab />}
      {tab === "notifications" && <NotificationsTab />}
      {tab === "settings" && <SettingsTab s={s} reload={status.reload} />}
      {tab === "agent" && <AgentTab />}
    </div>
  );
}

/* ----------------------------------------------------------------- Bot tab */

function BotTab({ s, reload }: { s: Status | undefined; reload: () => void }) {
  const toast = useToast();
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  const act = async (key: string, path: string, body?: unknown, okMsg?: string) => {
    setBusy(key);
    try {
      await api.post(path, body ?? {});
      if (okMsg) toast.push(okMsg, "ok");
      setToken("");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Bot token" icon="key" subtitle="from @BotFather — stored server-side, shown only as a hint">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            className="field min-w-0 flex-1 font-mono text-[11.5px]"
            type="password"
            placeholder="123456:AA…"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <Button variant="primary" disabled={busy === "save" || token.trim().length < 10}
            onClick={() => act("save", "/api/telegram/token", { token: token.trim() }, "Bot token saved — poller restarted")}>
            {busy === "save" ? <Spinner /> : <Icon name="check" size={12} />} Save & start
          </Button>
        </div>
        <div className="mt-2 text-2xs text-slate-500">
          The token is validated against Telegram before being stored. It is never written to logs; only the
          last four characters are shown afterwards.
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Badge tone={s?.configured ? "ok" : "warn"} dot>{s?.configured ? `configured ${s?.token_hint || ""}` : "no token"}</Badge>
          <Badge tone={s?.enabled ? "ok" : "muted"} dot>{s?.enabled ? "enabled" : "disabled"}</Badge>
          <Badge tone={s?.running ? "ok" : "danger"} dot>{s?.running ? "poller alive" : "poller stopped"}</Badge>
        </div>
        {s?.last_error && <div className="mt-2 rounded-lg border border-warn/25 bg-warn/[0.06] px-3 py-2 text-[11.5px] text-warn">{s.last_error}</div>}
      </Card>

      <Card title="Controls" icon="bolt" subtitle="enable, probe and restart the long poller">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant={s?.enabled ? "ghost" : "primary"}
            onClick={() => act("en", "/api/telegram/enable", { enabled: !s?.enabled },
              s?.enabled ? "Bot disabled" : "Bot enabled")}>
            {s?.enabled ? "Disable bot" : "Enable bot"}
          </Button>
          <Button size="sm" variant="ghost" disabled={busy === "test"}
            onClick={() => act("test", "/api/telegram/test", undefined, "Token works")}>
            {busy === "test" ? <Spinner /> : <Icon name="shield" size={12} />} Test token
          </Button>
          <Button size="sm" variant="ghost" disabled={busy === "rs"}
            onClick={() => act("rs", "/api/telegram/poller/restart", undefined, "Poller restarted")}>
            <Icon name="restart" size={12} /> Restart poller
          </Button>
        </div>
        <div className="mt-3 text-2xs leading-relaxed text-slate-500">
          Commands the bot answers with inline buttons: /status · /downloads · /queue · /vpn · /agent ·
          /notifications · /settings. Every callback is checked against the linked user's permissions, and
          agent requests land in the normal approval queue instead of running directly.
        </div>
        {s?.pending_approvals ? (
          <div className="mt-3 flex items-center gap-2 text-[11.5px] text-warn">
            <Icon name="approvals" size={12} /> {s.pending_approvals} pending approval(s) — see the Approvals page
          </div>
        ) : null}
      </Card>
    </div>
  );
}

/* --------------------------------------------------------------- Users tab */

function UsersTab() {
  const toast = useToast();
  const users = usePoll<{ users: TgUser[] }>("/api/telegram/users", 6000);
  const codes = usePoll<{ codes: any[] }>("/api/telegram/codes", 10000);
  const [busy, setBusy] = useState<string | null>(null);
  const [nexusUserId, setNexusUserId] = useState("");
  const [ttl, setTtl] = useState("86400");
  const [openPerms, setOpenPerms] = useState<string | null>(null);

  const act = async (key: string, path: string, body?: unknown,
                     method: "post" | "del" = "post", okMsg?: string) => {
    setBusy(key);
    try {
      if (method === "post") await api.post(path, body ?? {});
      else await api.del(path);
      if (okMsg) toast.push(okMsg, "ok");
      users.reload();
      codes.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  const savePerms = async (u: TgUser, permissions: Record<string, boolean>) => {
    await act(`p:${u.telegram_user_id}`, `/api/telegram/users/${u.telegram_user_id}/permissions`, { permissions });
  };

  const createCode = async () => {
    if (!nexusUserId.trim()) return;
    await act("code", "/api/telegram/codes", {
      nexus_user_id: Number(nexusUserId),
      ttl_s: Math.max(60, Number(ttl) || 86400),
    }, "post", "Link code created — send it to the user for /start");
    setNexusUserId("");
  };

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Linked Telegram users" icon="user" subtitle="accounts paired to NEXUS users via /start <code>" bodyClass="p-0">
        {users.loading && !users.data && <div className="p-4"><Spinner /></div>}
        {users.data && users.data.users.length === 0 && (
          <Empty icon="user">No Telegram users yet. Create a link code and send it to the user.</Empty>
        )}
        <div className="divide-y divide-white/[0.05]">
          {users.data?.users.map((u) => (
            <div key={u.telegram_user_id} className="px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[12.5px] font-medium text-slate-200">
                  {u.display_name || u.username || `tg:${u.telegram_user_id}`}
                </span>
                {u.username && <span className="font-mono text-[10px] text-slate-600">@{u.username}</span>}
                <Badge tone={u.status === "active" ? "ok" : u.status === "pending" ? "warn" : "danger"} dot>{u.status}</Badge>
                <span className="ml-auto flex gap-1.5">
                  <Button size="sm" variant="ghost" onClick={() => setOpenPerms(openPerms === u.telegram_user_id ? null : u.telegram_user_id)}>
                    Permissions
                  </Button>
                  {u.status !== "active" && (
                    <Button size="sm" variant="ghost" disabled={busy === `a:${u.telegram_user_id}`}
                      onClick={() => act(`a:${u.telegram_user_id}`, `/api/telegram/users/${u.telegram_user_id}/status`, { status: "active" })}>
                      Activate
                    </Button>
                  )}
                  {u.status !== "revoked" && (
                    <Button size="sm" variant="danger" disabled={busy === `r:${u.telegram_user_id}`}
                      onClick={() => act(`r:${u.telegram_user_id}`, `/api/telegram/users/${u.telegram_user_id}`, undefined, "del")}>
                      Revoke
                    </Button>
                  )}
                </span>
              </div>
              <div className="mt-1 text-2xs text-slate-500">
                NEXUS user @{u.nexus_username || u.nexus_user_id} · last seen {ago(u.last_seen_at)}
                {" · "}
                {PERMISSION_KEYS.filter((p) => u.permissions?.[p.id]).map((p) => p.label).join(", ") || "no permissions"}
              </div>
              {openPerms === u.telegram_user_id && (
                <div className="mt-2 grid grid-cols-2 gap-1.5 rounded-lg border border-white/[0.06] bg-ink-900/60 p-2.5 sm:grid-cols-4">
                  {PERMISSION_KEYS.map((p) => (
                    <label key={p.id} className="flex items-center gap-1.5 text-[11.5px] text-slate-300">
                      <input
                        type="checkbox"
                        checked={!!u.permissions?.[p.id]}
                        onChange={(e) => savePerms(u, { ...u.permissions, [p.id]: e.target.checked })}
                      />
                      {p.label}
                    </label>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </Card>

      <div className="space-y-4">
        <Card title="Create a link code" icon="key" subtitle="the user sends /start CODE to the bot">
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              className="field min-w-0 flex-1 font-mono text-[11.5px]"
              placeholder="NEXUS user id (see Settings → Users)"
              value={nexusUserId}
              onChange={(e) => setNexusUserId(e.target.value.replace(/[^0-9]/g, ""))}
            />
            <select className="field h-9 w-32 text-[11.5px]" value={ttl} onChange={(e) => setTtl(e.target.value)}>
              <option value="3600">1 hour</option>
              <option value="86400">1 day</option>
              <option value={String(7 * 86400)}>7 days</option>
              <option value={String(30 * 86400)}>30 days</option>
            </select>
            <Button variant="primary" disabled={!nexusUserId || busy === "code"} onClick={createCode}>
              {busy === "code" ? <Spinner /> : <Icon name="plus" size={12} />} Create
            </Button>
          </div>
        </Card>

        <Card title="Link codes" icon="clock" subtitle="latest 50" bodyClass="p-0">
          {codes.data && codes.data.codes.length === 0 && <Empty icon="clock">No codes yet.</Empty>}
          <div className="divide-y divide-white/[0.05]">
            {codes.data?.codes.map((c) => (
              <div key={c.code} className="flex items-center gap-2 px-4 py-2.5">
                <span className="font-mono text-[13px] tracking-widest text-accent">{c.code}</span>
                <span className="text-2xs text-slate-500">@{c.nexus_username || c.nexus_user_id}</span>
                {c.used && <Badge tone="ok" dot>used</Badge>}
                {!c.used && c.expired && <Badge tone="danger" dot>expired</Badge>}
                {!c.used && !c.expired && <Badge tone="info" dot>active</Badge>}
                <span className="ml-auto text-2xs text-slate-600">created {ago(c.created_at)}</span>
                <Button size="sm" variant="ghost" disabled={busy === `d:${c.code}`}
                  onClick={() => act(`d:${c.code}`, `/api/telegram/codes/${c.code}`, undefined, "del")}>
                  <Icon name="trash" size={11} />
                </Button>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

/* ------------------------------------------------------- Notifications tab */

function NotificationsTab() {
  const toast = useToast();
  const rules = usePoll<{ rules: Record<string, Rule> }>("/api/telegram/notification-rules", 8000);
  const feed = usePoll<{ notifications: NotificationRow[]; unread: number }>("/api/telegram/notifications?limit=80", 5000);
  const [draft, setDraft] = useState<Record<string, Rule> | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (rules.data?.rules && draft === null) setDraft(rules.data.rules);
  }, [rules.data, draft]);

  const rows: NotificationRow[] = feed.data?.notifications ?? [];
  const unread = feed.data?.unread ?? 0;

  const saveRules = async () => {
    if (!draft) return;
    setSaving(true);
    try {
      await api.post("/api/telegram/notification-rules", { rules: draft });
      toast.push("Notification rules saved", "ok");
      rules.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setSaving(false);
    }
  };

  const patch = (k: string, p: Partial<Rule>) =>
    setDraft((d) => (d ? { ...d, [k]: { ...d[k], ...p } } : d));

  const markRead = async () => {
    try {
      await api.post("/api/telegram/notifications/read", {});
      toast.push("Inbox marked as read", "ok");
      feed.reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card
        title="Alert rules"
        icon="bolt"
        subtitle="cooldown + dedup keep the chat quiet; recovery messages close open alerts"
        bodyClass="p-0"
        right={<Button size="sm" variant="primary" disabled={saving || !draft} onClick={saveRules}>
          {saving ? <Spinner /> : <Icon name="check" size={12} />} Save rules
        </Button>}
      >
        {!draft && <div className="p-4"><Spinner /></div>}
        <div className="divide-y divide-white/[0.05]">
          {draft && Object.entries(draft).map(([k, r]) => (
            <div key={k} className="px-4 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-2 text-[12.5px] text-slate-200">
                  <input type="checkbox" checked={r.enabled} onChange={(e) => patch(k, { enabled: e.target.checked })} />
                  {RULE_LABELS[k] || k}
                </label>
                <Badge tone={LEVEL_TONE[r.level] || "muted"}>{r.level}</Badge>
                <span className="ml-auto flex items-center gap-2 text-2xs text-slate-500">
                  {r.threshold != null && (
                    <span className="flex items-center gap-1">
                      ≥
                      <input
                        className="field h-6 w-14 py-0 text-[11px]"
                        type="number"
                        value={r.threshold}
                        onChange={(e) => patch(k, { threshold: Number(e.target.value) })}
                      />%
                    </span>
                  )}
                  <span className="flex items-center gap-1">
                    cooldown
                    <input
                      className="field h-6 w-16 py-0 text-[11px]"
                      type="number"
                      value={r.cooldown_s}
                      onChange={(e) => patch(k, { cooldown_s: Number(e.target.value) })}
                    />s
                  </span>
                </span>
              </div>
              <div className="mt-1.5 flex gap-3 text-2xs text-slate-500">
                {["inapp", "telegram"].map((ch) => (
                  <label key={ch} className="flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={(r.channels || []).includes(ch)}
                      onChange={(e) => patch(k, {
                        channels: e.target.checked
                          ? [...(r.channels || []), ch]
                          : (r.channels || []).filter((c) => c !== ch),
                      })}
                    />
                    {ch === "inapp" ? "in-app" : "Telegram"}
                  </label>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Card
        title="Inbox"
        icon="bell"
        subtitle={`${unread} unread of ${rows.length} shown`}
        bodyClass="p-0"
        right={<Button size="sm" variant="ghost" disabled={!unread} onClick={markRead}>Mark all read</Button>}
      >
        {rows.length === 0 && <Empty icon="bell">Nothing here yet. Alerts appear as monitors fire.</Empty>}
        <div className="divide-y divide-white/[0.05]">
          {rows.map((n) => (
            <div key={n.id} className="px-4 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={LEVEL_TONE[n.level] || "muted"} dot={!n.read}>{n.level}</Badge>
                <span className="text-[12.5px] text-slate-200">{n.title || n.kind}</span>
                {n.recovered_at && <Badge tone="ok">recovered</Badge>}
                <span className="ml-auto text-2xs text-slate-600">{ago(n.created_at)}</span>
              </div>
              {n.message && <div className="mt-0.5 text-2xs leading-relaxed text-slate-400">{n.message}</div>}
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------- Settings tab */

function SettingsTab({ s, reload }: { s: Status | undefined; reload: () => void }) {
  const toast = useToast();
  const nodes = usePoll<{ nodes: any[]; proxy: any }>("/api/telegram/vpn-nodes", 15000);
  const [route, setRoute] = useState<string>("");
  const [node, setNode] = useState<string>("");
  const [port, setPort] = useState<string>("");
  const [dir, setDir] = useState<string>("");
  const [inited, setInited] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const st = s;
    if (st && !inited) {
      setRoute(st.default_route || "direct");
      setDir(st.download_dir || "");
      setInited(true);
    }
  }, [s, inited]);

  useEffect(() => {
    if (nodes.data && !node) {
      // reflect whatever the server currently has selected
      const current = s?.vpn?.node_id || "";
      setNode(current);
      setPort(String(nodes.data.proxy?.port || 10809));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodes.data]);

  const save = async () => {
    setBusy(true);
    try {
      await api.post("/api/telegram/settings", {
        default_route: route,
        vpn_node: node,
        proxy_port: Number(port) || undefined,
        download_dir: dir || undefined,
      });
      toast.push("Settings saved", "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(false);
    }
  };

  const vpn = s?.vpn;
  const vpnStatus = vpn?.status || "unconfigured";

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Download routing" icon="vpn" subtitle="per-download direct/VPN choice everywhere; this sets the default">
        <div className="space-y-3">
          <label className="block text-2xs uppercase tracking-wider text-slate-500">Default route</label>
          <div className="flex gap-2">
            {[["direct", "Direct"], ["vpn", "VPN"]].map(([v, label]) => (
              <Button key={v} size="sm" variant={route === v ? "primary" : "ghost"} onClick={() => setRoute(v)}>
                <Icon name={v === "vpn" ? "vpn" : "download"} size={12} /> {label}
              </Button>
            ))}
          </div>
          <div className="text-2xs text-slate-500">
            Direct is used unless a download is pinned to VPN. If the VPN proxy dies, VPN downloads pause
            and raise an alert — they are never silently re-routed to direct.
          </div>

          <label className="block text-2xs uppercase tracking-wider text-slate-500">VPN node for downloads</label>
          <select className="field text-[11.5px]" value={node} onChange={(e) => setNode(e.target.value)}>
            <option value="">— use external proxy (NEXUS_DOWNLOAD_PROXY_URL) —</option>
            {nodes.data?.nodes.map((n) => (
              <option key={n.id} value={n.id}>{n.name || n.remark || n.host}</option>
            ))}
          </select>

          <label className="block text-2xs uppercase tracking-wider text-slate-500">Local proxy port</label>
          <input
            className="field w-40 font-mono text-[11.5px]"
            value={port}
            onChange={(e) => setPort(e.target.value.replace(/[^0-9]/g, ""))}
            placeholder="10809"
          />
          <div className="text-2xs text-slate-500">
            aria2 speaks HTTP proxy only, so the node is exposed as an HTTP proxy on 127.0.0.1:&lt;port&gt;.
            Each VPN download receives its own all-proxy; the server's default route is never changed.
          </div>

          <label className="block text-2xs uppercase tracking-wider text-slate-500">Telegram download folder</label>
          <input
            className="field font-mono text-[11.5px]"
            value={dir}
            onChange={(e) => setDir(e.target.value)}
            placeholder="/srv/downloads"
          />
          <Button variant="primary" disabled={busy} onClick={save}>
            {busy ? <Spinner /> : <Icon name="check" size={12} />} Save settings
          </Button>
        </div>
      </Card>

      <Card title="VPN proxy health" icon="shield" subtitle="managed xray or an external loopback proxy">
        <div className="grid gap-3 sm:grid-cols-2">
          <Stat label="Mode" value={vpnStatus} hint={vpnStatus === "external" ? "system proxy" : vpnStatus === "running" ? "NEXUS-managed xray" : "not started"} tone={vpnStatus === "unconfigured" ? "warn" : "ok"} />
          <Stat label="xray binary" value={vpn?.xray ? "present" : "missing"} tone={vpn?.xray ? "ok" : "danger"} />
          <Stat label="Healthy" value={vpn?.healthy ? "yes" : "no"} tone={vpn?.healthy ? "ok" : "warn"} />
          <Stat label="Proxy" value={vpn?.proxy_url || "—"} />
        </div>
        {vpn?.error && <div className="mt-3 rounded-lg border border-warn/25 bg-warn/[0.06] px-3 py-2 text-[11.5px] text-warn">{vpn.error}</div>}
        <div className="mt-3 text-2xs leading-relaxed text-slate-500">
          When a node is selected here, NEXUS starts and supervises its own xray instance for downloads.
          With no node selected, NEXUS forwards downloads to the external proxy URL instead. Download queue
          stats live on the Downloads page.
        </div>
      </Card>
    </div>
  );
}

/* ---------------------------------------------------------------- Agent tab */

function AgentTab() {
  const reqs = usePoll<{ requests: AgentReq[] }>("/api/telegram/agent-requests", 6000);
  const rows: AgentReq[] = reqs.data?.requests ?? [];
  const tone: Record<string, string> = { pending: "warn", done: "ok", failed: "danger" };
  return (
    <Card
      title="Telegram → agent bridge"
      icon="agents"
      subtitle="requests from Telegram land in the normal approval queue — nothing runs directly"
      bodyClass="p-0"
    >
      {rows.length === 0 && <Empty icon="agents">No agent requests yet. Linked users with the agent permission can ask from Telegram.</Empty>}
      <div className="divide-y divide-white/[0.05]">
        {rows.map((r) => (
          <div key={r.id} className="px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[10px] text-slate-600">tg:{r.telegram_user_id}</span>
              <Badge tone={tone[r.status] || "muted"} dot>{r.status}</Badge>
              <span className="ml-auto text-2xs text-slate-600">{ago(r.created_at)}</span>
            </div>
            <div className="mt-1 text-[12px] text-slate-300">{r.prompt}</div>
            {r.reply && <div className="mt-1 rounded-lg border border-white/[0.06] bg-ink-900/60 px-3 py-2 text-2xs leading-relaxed text-slate-400">{r.reply}</div>}
            {r.error && <div className="mt-1 text-2xs text-danger/80">{r.error}</div>}
            {!!r.approval_ids?.length && (
              <div className="mt-1 text-2xs text-slate-500">
                approval queue: {r.approval_ids.join(", ")} — see the Approvals page
              </div>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
}
