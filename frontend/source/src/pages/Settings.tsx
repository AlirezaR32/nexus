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
  KeyValue,
  Modal,
  Spinner,
  StateBadge,
  Stat,
  Tabs,
  useToast,
} from "../components/ui";
import { ago, bytes, num } from "../lib/format";

export default function Settings({
  me,
  onLogout,
}: {
  me: { username: string; role: string };
  onLogout: () => void;
}) {
  const [tab, setTab] = useState(me.role === "admin" ? "account" : "about");
  return (
    <div className="space-y-4">
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "account", label: "Account" },
          ...(me.role === "admin"
            ? [
                { id: "users", label: "Users & roles" },
                { id: "backups", label: "Backups" },
                { id: "network", label: "Network & security" },
                { id: "prefs", label: "Preferences" },
              ]
            : []),
          { id: "about", label: "About" },
        ]}
      />
      {tab === "account" && <Account me={me} onLogout={onLogout} />}
      {tab === "users" && <Users me={me} />}
      {tab === "backups" && <Backups />}
      {tab === "network" && <NetworkSecurity />}
      {tab === "prefs" && <Preferences />}
      {tab === "about" && <About />}
    </div>
  );
}

function Account({ me, onLogout }: { me: any; onLogout: () => void }) {
  const toast = useToast();
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);

  const change = async () => {
    setBusy(true);
    try {
      const r = await api.post<any>("/api/auth/password", { current: cur, new: next });
      toast.push(
        r?.env_synced
          ? "password changed — also written to /etc/nexus/nexus.env; sign in again"
          : "password changed — sign in again",
        "ok"
      );
      setCur("");
      setNext("");
      setTimeout(onLogout, 1200);
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Signed in" icon="user">
        <KeyValue
          rows={[
            ["username", me.username],
            ["role", <Badge tone="info">{me.role}</Badge>],
            ["session", "HTTP-only cookie, SameSite=Strict"],
          ]}
        />
        <Button className="mt-4" variant="ghost" onClick={onLogout}>
          <Icon name="logout" size={13} /> Sign out
        </Button>
      </Card>
      <Card title="Change password" icon="key" subtitle="minimum 8 characters">
        <div className="space-y-3">
          <div>
            <label className="label">Current password</label>
            <input type="password" className="field mt-1" value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" />
          </div>
          <div>
            <label className="label">New password</label>
            <input type="password" className="field mt-1" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
          </div>
          <Button variant="primary" onClick={change} disabled={busy || !cur || next.length < 8}>
            {busy ? <Spinner /> : "Update password"}
          </Button>
        </div>
      </Card>
    </div>
  );
}

const ROLES = [
  { id: "admin", label: "admin — everything, including terminal and secrets" },
  { id: "operator", label: "operator — control services/agents, decide approvals" },
  { id: "viewer", label: "viewer — read-only observability" },
];

function Users({ me }: { me: any }) {
  const toast = useToast();
  const { data, error, loading, reload } = usePoll<any>("/api/admin/users", 15000);
  const [creating, setCreating] = useState(false);
  const users: any[] = data?.users ?? [];

  const patch = async (u: any, body: any) => {
    try {
      await api.patch(`/api/admin/users/${u.id}`, body);
      toast.push(`${u.username} updated`, "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  const remove = async (u: any) => {
    if (!confirm(`Delete user "${u.username}"? Their sessions are revoked immediately.`)) return;
    try {
      await api.del(`/api/admin/users/${u.id}`);
      toast.push("user deleted", "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  return (
    <div className="space-y-4">
      <Card
        title="Users"
        icon="user"
        subtitle="role-based access control, enforced server-side"
        bodyClass="p-0"
        right={
          <Button size="sm" variant="primary" onClick={() => setCreating(true)}>
            <Icon name="plus" size={11} /> Add user
          </Button>
        }
      >
        {error && <div className="p-4"><ErrorNote>{error}</ErrorNote></div>}
        {loading && <div className="p-4"><Spinner /></div>}
        <div className="divide-y divide-white/[0.05]">
          {users.map((u) => (
            <div key={u.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5">
              <span className="text-[12.5px] text-slate-200">{u.username}</span>
              {u.id === me.id && <Badge tone="info">you</Badge>}
              {!u.active && <Badge tone="muted">disabled</Badge>}
              <span className="text-2xs text-slate-500">
                last login {u.last_login_at ? ago(u.last_login_at) : "never"}
              </span>
              <div className="ml-auto flex items-center gap-1.5">
                <select
                  className="field h-7 w-[104px] py-0.5 text-[11.5px]"
                  value={u.role}
                  onChange={(e) => patch(u, { role: e.target.value })}
                  disabled={u.id === me.id}
                >
                  {ROLES.map((r) => (
                    <option key={r.id} value={r.id}>{r.id}</option>
                  ))}
                </select>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={u.id === me.id}
                  onClick={() => patch(u, { active: !u.active })}
                >
                  {u.active ? "disable" : "enable"}
                </Button>
                <Button size="sm" variant="ghost" disabled={u.id === me.id} onClick={() => remove(u)}>
                  <Icon name="trash" size={11} />
                </Button>
              </div>
            </div>
          ))}
          {!loading && users.length === 0 && <Empty icon="user">No users.</Empty>}
        </div>
      </Card>
      <Card title="Role model" icon="shield">
        <ul className="space-y-1.5 text-[12px] text-slate-400">
          {ROLES.map((r) => (
            <li key={r.id}>· {r.label}</li>
          ))}
        </ul>
      </Card>

      <Modal
        open={creating}
        onClose={() => setCreating(false)}
        title="Add user"
        footer={<Button variant="ghost" onClick={() => setCreating(false)}>Close</Button>}
      >
        <CreateUserForm
          onDone={() => {
            setCreating(false);
            reload();
          }}
        />
      </Modal>
    </div>
  );
}

function CreateUserForm({ onDone }: { onDone: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState({ username: "", password: "", role: "viewer" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.post("/api/admin/users", form);
      toast.push(`user ${form.username} created`, "ok");
      onDone();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-3">
      {err && <ErrorNote>{err}</ErrorNote>}
      <div>
        <label className="label">Username</label>
        <input className="field mt-1" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
      </div>
      <div>
        <label className="label">Password (min 8)</label>
        <input type="password" className="field mt-1" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" />
      </div>
      <div>
        <label className="label">Role</label>
        <select className="field mt-1" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
          {ROLES.map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
        </select>
      </div>
      <Button variant="primary" onClick={submit} disabled={busy || form.username.length < 2 || form.password.length < 8}>
        {busy ? <Spinner /> : "Create user"}
      </Button>
    </div>
  );
}

function Backups() {
  const toast = useToast();
  const { data, error, loading, reload } = usePoll<any>("/api/admin/backups", 30000);
  const [busy, setBusy] = useState(false);

  const create = async () => {
    setBusy(true);
    try {
      const r = await api.post<any>("/api/admin/backups");
      toast.push(`backup ${r.name} (${bytes(r.size)})`, "ok");
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(false);
    }
  };

  const verify = async (name: string) => {
    try {
      const r = await api.post<any>(`/api/admin/backups/${encodeURIComponent(name)}/verify`);
      toast.push(r.ok ? `${name}: ${r.entries} entries OK` : `verify failed: ${r.error}`, r.ok ? "ok" : "danger");
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
      <Card
        title="Backups"
        icon="database"
        subtitle={data?.dir}
        bodyClass="p-0"
        right={
          <Button size="sm" variant="primary" onClick={create} disabled={busy}>
            {busy ? <Spinner /> : <Icon name="download" size={11} />} Backup now
          </Button>
        }
      >
        {error && <div className="p-4"><ErrorNote>{error}</ErrorNote></div>}
        <div className="divide-y divide-white/[0.05]">
          {(data?.backups ?? []).map((b: any) => (
            <div key={b.name} className="flex items-center gap-2 px-4 py-2">
              <Icon name="database" size={12} className="text-slate-500" />
              <span className="min-w-0 flex-1 truncate font-mono text-[11.5px] text-slate-300">{b.name}</span>
              <span className="text-2xs text-slate-500">{bytes(b.size)}</span>
              <span className="text-2xs text-slate-600">{ago(b.created_at)}</span>
              <Button size="sm" variant="ghost" onClick={() => verify(b.name)}>verify</Button>
            </div>
          ))}
          {!loading && !(data?.backups ?? []).length && <Empty icon="database">No backups yet.</Empty>}
        </div>
        <div className="border-t border-white/[0.05] px-4 py-2 text-2xs text-slate-600">
          last 10 archives are kept · database snapshot uses SQLite .backup (consistent while running)
        </div>
      </Card>
      <Card title="Restore procedure" icon="shield">
        <ol className="space-y-2 text-[12px] leading-relaxed text-slate-400">
          <li>1. <span className="font-mono text-slate-300">systemctl stop nexus</span></li>
          <li>2. <span className="font-mono text-slate-300">cp /var/lib/nexus/nexus.db /var/lib/nexus/nexus.db.bak</span></li>
          <li>3. Extract the archive into a temp dir.</li>
          <li>4. <span className="font-mono text-slate-300">cp nexus.db /var/lib/nexus/nexus.db</span> and fix ownership to <span className="font-mono">nexus:nexus</span>.</li>
          <li>5. <span className="font-mono text-slate-300">systemctl start nexus</span></li>
        </ol>
        <p className="mt-3 text-2xs text-slate-600">
          Restores are deliberately manual: this panel never overwrites its own live database from the UI.
        </p>
      </Card>
    </div>
  );
}

function NetworkSecurity() {
  const { data, error } = usePoll<any>("/api/admin/system", 60000);
  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!data) return <Spinner />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Access control" icon="shield" subtitle="enforced in middleware and at login">
        <KeyValue
          rows={[
            ["public access", data.allowlist.public ? <Badge tone="danger">ENABLED</Badge> : <Badge tone="ok">disabled</Badge>],
            ["allowed networks", data.allowlist.nets.join(", ")],
            ["cookies", "HttpOnly · SameSite=Strict"],
            ["rate limit", "5 failed logins / 15 min / IP"],
            ["protected units", data.protected_units.join(", ")],
          ]}
        />
        <p className="mt-3 text-2xs leading-relaxed text-slate-600">
          Tailscale peers reach NEXUS over the encrypted tailnet; no port is forwarded to the internet.
        </p>
      </Card>
      <Card title="Firewall" icon="shield" subtitle={data.firewall?.tool ?? "no tool"}>
        {data.firewall?.available ? (
          <pre className="max-h-56 overflow-auto rounded-lg bg-ink-950 p-2 font-mono text-[10.5px] text-slate-300">
            {data.firewall.detail}
          </pre>
        ) : (
          <Empty icon="shield">{data.firewall?.detail || "No firewall tooling detected."}</Empty>
        )}
      </Card>
      <Card title="Host" icon="cpu">
        <KeyValue
          rows={[
            ["hostname", data.hostname],
            ["os", data.os?.distro],
            ["kernel", data.kernel],
            ["data dir", data.data_dir],
            ["backup dir", data.backup_dir],
            ["version", data.version],
          ]}
        />
      </Card>
      <Card title="Jellyfin" icon="play">
        {data.jellyfin ? (
          <KeyValue
            rows={[
              ["unit", data.jellyfin.unit],
              ["state", <StateBadge state={data.jellyfin.active === "active" ? "running" : data.jellyfin.active} />],
              ["memory", data.jellyfin.memory_bytes ? bytes(data.jellyfin.memory_bytes) : "—"],
            ]}
          />
        ) : (
          <Empty icon="play">Jellyfin is not visible to NEXUS.</Empty>
        )}
      </Card>
    </div>
  );
}

function Preferences() {
  const toast = useToast();
  const { data, reload } = usePoll<any>("/api/admin/settings", 0);
  const [form, setForm] = useState<any>({});
  const merged = { ...(data ?? {}), ...form };

  const save = async () => {
    try {
      await api.post("/api/admin/settings", {
        metrics_interval_s: Number(merged.metrics_interval_s),
        metrics_retention_days: Number(merged.metrics_retention_days),
        notify_email: merged.notify_email,
      });
      toast.push("settings saved", "ok");
      setForm({});
      reload();
    } catch (e: any) {
      toast.push(e.message, "danger");
    }
  };

  return (
    <Card title="Metrics & notifications" icon="settings">
      <div className="grid max-w-xl gap-3 sm:grid-cols-2">
        <div>
          <label className="label">Sample interval (s)</label>
          <input
            type="number"
            min={2}
            max={60}
            className="field mt-1"
            value={merged.metrics_interval_s ?? 5}
            onChange={(e) => setForm({ ...form, metrics_interval_s: e.target.value })}
          />
        </div>
        <div>
          <label className="label">Retention (days)</label>
          <input
            type="number"
            min={1}
            max={90}
            className="field mt-1"
            value={merged.metrics_retention_days ?? 14}
            onChange={(e) => setForm({ ...form, metrics_retention_days: e.target.value })}
          />
        </div>
        <div className="sm:col-span-2">
          <label className="label">Alert e-mail (optional, informational)</label>
          <input
            className="field mt-1"
            placeholder="admin@example.com"
            value={merged.notify_email ?? ""}
            onChange={(e) => setForm({ ...form, notify_email: e.target.value })}
          />
          <p className="mt-1 text-2xs text-slate-500">
            Stored only; no mail is sent because no SMTP relay is configured on this host.
          </p>
        </div>
      </div>
      <Button className="mt-3" variant="primary" onClick={save}>Save</Button>
    </Card>
  );
}

function About() {
  const { data } = usePoll<any>("/api/overview", 0);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="NEXUS" icon="bolt">
        <p className="text-[12.5px] leading-relaxed text-slate-400">
          Self-hosted infrastructure control center: live metrics, agent fleet management, AI provider
          registry, approval gates, logs and an audited PTY terminal. Every number on screen comes from
          psutil, /proc, systemd, journald or SQLite — nothing is mocked.
        </p>
        <div className="mt-3 grid grid-cols-2 gap-3">
          <Stat label="Version" value={`v${data?.version ?? "1.0.0"}`} />
          <Stat label="Host" value={data?.os?.kernel ?? "—"} />
        </div>
      </Card>
      <Card title="Security posture" icon="shield">
        <ul className="space-y-1.5 text-[12px] text-slate-400">
          <li>· Backend runs as the unprivileged <span className="font-mono">nexus</span> user.</li>
          <li>· Two NOPASSWD bridges only: <span className="font-mono">nexus-helper</span>, <span className="font-mono">nexus-crush</span>.</li>
          <li>· Crush's database is copied, never opened in place.</li>
          <li>· API keys are Fernet-encrypted with a 0600 key file.</li>
          <li>· Network access limited to loopback, RFC1918 and Tailscale.</li>
          <li>· Every mutation is written to the audit trail.</li>
        </ul>
      </Card>
    </div>
  );
}
