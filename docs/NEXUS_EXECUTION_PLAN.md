# NEXUS v1.0 — Execution Plan, Rollout and Rollback

Status of this document: **approved scope, executed autonomously**. Destructive or
irreversible operations were excluded and are listed explicitly in §7.

## 0. Ground rules honoured

1. Jellyfin, its configuration, database, users, libraries and media are never
   written to by any NEXUS code path.
2. SSH, Tailscale, Samba, xray/3x-ui and nginx configurations are not modified.
   Cockpit is retained as a fallback management path.
3. No data is stored on `/home` (99% full at audit).
4. The backend never runs as root; privilege is confined to two audited bridges.
5. Every mutating action is written to `audit_log` and, where privileged, to
   `/var/log/nexus-helper.log`.

## 1. Phase 1 — Infrastructure audit (done)

Read-only survey of hardware, OS, storage, network, services, applications,
users, privileges and authentication. Output: `infrastructure-audit.md`.
No change was made before it completed.

## 2. Phase 2 — Architecture design (done)

```
Browser (React 18 + Vite + Tailwind, pre-built, ~74 KB gzip main bundle)
   ⇅ HTTPS/HTTP over LAN or Tailscale · REST + WebSocket + PTY WebSocket
FastAPI (1 uvicorn worker, user `nexus`, MemoryMax=300M)
   ⇅ psutil · /proc · systemctl · journalctl · lsblk · ss · tailscale
   ⇅ sudo nexus-helper (root, allowlisted subcommands, audited)
   ⇅ read-only SQLite snapshot of Crush  ·  Fernet-encrypted provider keys
SQLite WAL at /var/lib/nexus/nexus.db  (+ rollups, audit, approvals, agents)
```

Key decisions:

| Decision | Reason |
|---|---|
| FastAPI + SQLite, no Redis/Postgres | 3 GB RAM, single core; no extra daemons |
| Metrics in a bounded in-memory ring + 60 s SQLite rollup | avoids disk writes every 5 s on a rotational disk |
| Frontend built off-host, served as static files | no Node toolchain on the server |
| Dependency-free SVG charts (no charting library in the hot path) | bundle size and CPU |
| xterm.js loaded lazily, only for the Terminal route | keeps the dashboard bundle small |
| Root operations through `nexus-helper` only, fixed subcommands, no eval | command-injection surface removed by construction |
| Crush DB copied with `sqlite3 .backup`, never opened in place | zero corruption risk to the agent's database |
| Capability-declaring agent adapters | UI never offers an action the adapter cannot perform |

## 3. Phase 3 — Backup and preparation (done)

Before any write:

* `/opt/nexus/backups/pre-v1.0-<stamp>.tar.gz` — current backend + frontend dist.
* `/var/lib/nexus/backups/nexus-db-<stamp>.db` — consistent SQLite snapshot.
* Previous `backend/app` retained as `backend/app.old`, dist as `frontend/dist.old`.
* Preconditions asserted: ≥ 300 MB free on `/`, service user exists, Jellyfin active,
  stage directory complete.

## 4. Phase 4–6 — Backend, frontend, adapters (done)

Backend modules added or rewritten: `rbac`, `adapters/agents`, `adapters/crush`,
`adapters/providers`, `adapters/logs`, `routers/{agents,sessions,providers,approvals,logs,admin,pty}`,
extended `core`/`ops`/`models`/`db`/`security`/`main`, `nexus-helper` gained
`journal`, `crush-snapshot`, `timers`.

Frontend: complete new SPA — Overview, Agent Fleet, Sessions, AI Providers,
Infrastructure, Terminal, Approvals, Logs & Audit, Settings + command palette,
notification centre and global search.

## 5. Phase 7–8 — Security and deployment (done)

* Dedicated `nexus` service user, no login shell privileges beyond the bridges.
* HTTP-only / SameSite=Strict session cookies, scrypt password hashes, opaque
  tokens hashed with a per-install pepper.
* Network allowlist middleware: loopback + RFC1918 + Tailscale CGNAT only.
* RBAC (admin/operator/viewer) enforced by FastAPI dependencies.
* Login rate limiting: 5 failures / 15 min / IP.
* CSRF: Origin check on every unsafe method and on WebSocket handshakes.
* Approval gates for risky operations, with server-side risk classification.
* PTY terminal: admin-only, max 3 sessions, runs as the service user, audited.
* Security headers on every API response; `no-store` on personalised data.

## 6. Phase 9–11 — Testing, verification, documentation (done)

Integration checks and their results are recorded in `NEXUS.md` §9 and in the
final delivery report: authentication, RBAC, metrics, agents start/stop/restart,
service control, Crush session mirroring, provider health, approval workflow,
audit logging, backup create/verify, terminal session, restart survival, and
post-deploy state of Jellyfin / SSH / Tailscale.

## 7. Excluded from this execution (needs explicit approval)

| Operation | Why not done |
|---|---|
| Removing Cockpit | NEXUS v1.0 is deployed and tested, but Cockpit removal is a separate, irreversible-ish decision with no functional benefit today. |
| Firewall changes (ufw/nft rules) | Could interrupt the only management path. NEXUS binds to the existing interfaces; access control is enforced in-app. |
| Enabling HTTPS with `tailscale cert` / public domain | Requires a certificate decision and DNS ownership; traffic on the tailnet is already WireGuard-encrypted. |
| Formatting/mounting `/mnt/hard`, resizing the 99%-full `/home` | Disk operations are irreversible without a backup strategy. |
| Package removals | Nothing was verified unused. |
| Automatic restarts of Jellyfin | Critical service; only manual, approval-gated actions exist. |
| Reboot of the host | Would interrupt Jellyfin users; performed only if the operator asks. |

## 8. Rollback plan

Fast path (code only, ~15 s):

```bash
sudo systemctl stop nexus
sudo mv /opt/nexus/backend/app      /opt/nexus/backend/app.v1-failed
sudo mv /opt/nexus/backend/app.old  /opt/nexus/backend/app
sudo mv /opt/nexus/frontend/dist    /opt/nexus/frontend/dist.v1-failed
sudo mv /opt/nexus/frontend/dist.old /opt/nexus/frontend/dist
sudo systemctl start nexus
curl -fsS http://127.0.0.1:8787/api/health
```

Full path (code + database to the pre-deploy instant):

```bash
sudo systemctl stop nexus
sudo cp /var/lib/nexus/nexus.db /var/lib/nexus/nexus.db.failed
sudo install -o nexus -g nexus -m 640 /var/lib/nexus/backups/nexus-db-<stamp>.db /var/lib/nexus/nexus.db
sudo rm -f /var/lib/nexus/nexus.db-wal /var/lib/nexus/nexus.db-shm
sudo tar -xzf /opt/nexus/backups/pre-v1.0-<stamp>.tar.gz -C /opt/nexus
sudo systemctl start nexus
```

Helper rollback (only if the bridges misbehave):

```bash
sudo cp /opt/nexus/backups/nexus-helper.<stamp> /usr/local/bin/nexus-helper   # if captured
sudo systemctl restart nexus
```

Nothing in any rollback path touches Jellyfin, media, Tailscale, SSH or nginx.

## 9. Verification gates for "done"

1. `curl /api/health` returns `ok` with version `1.0.0`.
2. Login works; wrong password is rejected; rate limit triggers after 5 tries.
3. Overview numbers match `free -m`, `df -h`, `/proc/loadavg`.
4. Agent register → start → stop → restart works on a real systemd unit.
5. Crush sessions appear, message bodies read from the snapshot, source DB mtime
   unchanged by reads.
6. Provider save → key stored encrypted → health probe reports a real result.
7. Approval request → approve → executed, with output recorded.
8. PTY terminal opens a shell as `nexus` and refuses non-admin roles.
9. `systemctl restart nexus` → panel back, session preserved.
10. Jellyfin still active, SSH still active, Tailscale still up.
