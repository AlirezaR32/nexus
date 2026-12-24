import { useCallback, useEffect, useState } from "react";
import Icon from "../Icon";
import { Badge, Button, Card, Empty, ErrorNote, Spinner, useToast } from "../ui";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import type { CinemaDevice, CinemaUser } from "../../lib/cinemaTypes";

export default function DevicesPanel({ canManage }: { canManage: boolean }) {
  const toast = useToast();
  const [users, setUsers] = useState<CinemaUser[]>([]);
  const [devices, setDevices] = useState<CinemaDevice[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [u, d] = await Promise.all([
        api.get<{ users: CinemaUser[] }>("/api/cinema/v1/admin/users"),
        api.get<{ devices: CinemaDevice[] }>("/api/cinema/v1/admin/devices"),
      ]);
      setUsers(u.users || []);
      setDevices(d.devices || []);
      setError(null);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (key: string, path: string, method: "post" | "del" = "post", body?: unknown) => {
    setBusy(key);
    try {
      if (method === "post") await api.post(path, body);
      else await api.del(path);
      await load();
      toast.push("Updated", "ok");
    } catch (e: any) {
      toast.push(e.message, "danger");
    } finally {
      setBusy(null);
    }
  };

  const tone = (status: string) =>
    status === "approved" ? "ok" : status === "pending" ? "warn" : "muted";

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Cinema accounts" icon="user" subtitle="independent of NEXUS administrator accounts" bodyClass="p-0">
        {loading && <div className="p-4"><Spinner /></div>}
        {error && <div className="p-4"><ErrorNote>{error}</ErrorNote></div>}
        {!loading && !error && users.length === 0 && (
          <Empty icon="user">No cinema accounts yet. Register from the Android app or the API.</Empty>
        )}
        {users.map((u) => (
          <div key={u.id} className="row flex-wrap">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="truncate text-[12.5px] font-medium text-slate-200">{u.display_name || u.username}</span>
                <span className="font-mono text-[10px] text-slate-600">@{u.username}</span>
                <Badge tone={u.active ? "ok" : "danger"} dot>{u.active ? "active" : "disabled"}</Badge>
              </div>
              <div className="mt-0.5 text-2xs text-slate-500">
                {u.devices} device(s) · last login {ago(u.last_login_at)}
              </div>
            </div>
            {canManage && (
              <div className="flex shrink-0 gap-1.5">
                <Button size="sm" variant="ghost" disabled={busy === `u${u.id}`}
                  onClick={() => act(`u${u.id}`, `/api/cinema/v1/admin/users/${u.id}/active`, "post", { active: !u.active })}>
                  {u.active ? "Disable" : "Enable"}
                </Button>
                <Button size="sm" variant="ghost" disabled={busy === `r${u.id}`}
                  onClick={() => act(`r${u.id}`, `/api/cinema/v1/admin/users/${u.id}/revoke`)}>
                  Revoke tokens
                </Button>
              </div>
            )}
          </div>
        ))}
      </Card>

      <Card title="Devices" icon="vpn" subtitle="TVs wait for approval; phones self-approve" bodyClass="p-0">
        {loading && <div className="p-4"><Spinner /></div>}
        {!loading && !error && devices.length === 0 && (
          <Empty icon="vpn">No devices registered.</Empty>
        )}
        {devices.map((d) => (
          <div key={d.id} className="row flex-wrap">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <Icon name={d.kind === "tv" ? "tv" : "user"} size={12} className="text-slate-500" />
                <span className="truncate text-[12.5px] font-medium text-slate-200">{d.name}</span>
                <Badge tone={tone(d.status)} dot>{d.status}</Badge>
                {d.online ? (
                  <Badge tone="ok" dot>connected now</Badge>
                ) : (
                  <Badge tone="muted">offline</Badge>
                )}
                <span className="font-mono text-[10px] text-slate-600">{d.kind}</span>
              </div>
              <div className="mt-0.5 text-2xs text-slate-500">
                @{d.username || `user ${d.user_id}`} · last seen {ago(d.last_seen_at)}
                {d.last_ip ? ` · ${d.last_ip}` : ""}
              </div>
            </div>
            {canManage && (
              <div className="flex shrink-0 gap-1.5">
                {d.status === "pending" && (
                  <Button size="sm" variant="primary" disabled={busy === `a${d.id}`}
                    onClick={() => act(`a${d.id}`, `/api/cinema/v1/admin/devices/${d.id}/approve`)}>
                    Approve
                  </Button>
                )}
                {d.status !== "revoked" && (
                  <Button size="sm" variant="ghost" disabled={busy === `v${d.id}`}
                    onClick={() => act(`v${d.id}`, `/api/cinema/v1/admin/devices/${d.id}/revoke`)}>
                    Revoke
                  </Button>
                )}
                <Button size="sm" variant="danger" disabled={busy === `d${d.id}`}
                  onClick={() => act(`d${d.id}`, `/api/cinema/v1/admin/devices/${d.id}`, "del")}>
                  Remove
                </Button>
              </div>
            )}
          </div>
        ))}
      </Card>
    </div>
  );
}
