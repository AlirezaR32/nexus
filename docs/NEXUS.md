# NEXUS v1.0 — Operations Manual

Self-hosted infrastructure and agent control center for this Debian host.
Everything shown in the UI comes from `psutil`, `/proc`, `systemd`, `journald`,
`tailscale`, `lsblk` or the NEXUS SQLite database. Where a probe cannot work, the
API returns an explicit `unavailable` reason instead of a placeholder number.

## 1. Access

| Item | Value |
|---|---|
| LAN URL | `http://192.168.1.200:8787` |
| Tailscale URL | `http://100.124.107.122:8787` |
| Login | user `admin` — password in `/etc/nexus/nexus.env` (`NEXUS_ADMIN_PASSWORD`) |
| Bind | `0.0.0.0:8787`, but only loopback / RFC1918 / Tailscale peers pass the allowlist |
| Public exposure | none (no port forward; `NEXUS_ALLOW_PUBLIC=0`) |

Change the admin password in **Settings → Account**. Additional accounts with the
`operator` or `viewer` role can be created in **Settings → Users & roles**.

## 2. Processes and files

| Path | Purpose |
|---|---|
| `/opt/nexus/backend/app` | FastAPI application |
| `/opt/nexus/frontend/dist` | pre-built static bundle |
| `/opt/nexus/venv` | Python 3.11 virtualenv (no system-wide installs) |
| `/opt/nexus/docs` | this documentation |
| `/opt/nexus/backups` | pre-deploy code archives |
| `/opt/nexus/workspace` | working dir for agent/crush runs |
| `/var/lib/nexus/nexus.db` | SQLite (WAL) database |
| `/var/lib/nexus/backups` | database + UI backups |
| `/var/lib/nexus/crush/crush-snapshot.db` | read-only copy of Crush's database |
| `/var/lib/nexus/trash` | soft-deleted files from the file manager |
| `/etc/nexus/nexus.env` | environment (0600 root) |
| `/etc/nexus/secrets.key` | Fernet key for provider API keys (0640 root:nexus) |
| `/etc/nexus/session.secret` | session token pepper |
| `/usr/local/bin/nexus-helper` | the only root bridge (allowlisted subcommands) |
| `/usr/local/bin/nexus-crush` | crush runner bridge (as `alireza`, strips `-y/-yy`) |
| `/var/log/nexus-helper.log` | every privileged call |

## 3. Service management

```bash
sudo systemctl status nexus          # state + recent log
sudo systemctl restart nexus         # apply config/code changes
sudo systemctl stop nexus
sudo journalctl -u nexus -f          # live application log
sudo tail -f /var/log/nexus-helper.log
```

The unit is hardened: `ProtectSystem=full`, `PrivateTmp`, `ProtectKernelTunables`,
`ProtectControlGroups`, `MemoryMax=300M`, `OOMScoreAdjust=200`, and
`NoNewPrivileges=no` **on purpose** — the two sudo bridges require it (documented
in the unit file itself).

## 4. Modules

### Overview
CPU / RAM / swap / disk / network rates, load average, uptime, service counters,
agent and session counters, pending approvals, Tailscale state with key expiry,
and disk-capacity alerts. Live values arrive over a WebSocket; if the socket
cannot be established the UI falls back to polling and says so ("polling" badge).

### Agent Fleet
* Adapters: **systemd**, **process**, **crush**, **python**, **custom**.
* Each adapter declares its capabilities (`view, start, stop, restart, enable,
  disable, logs, config, sessions`). Buttons for unsupported actions are disabled
  with a tooltip explaining why.
* Discovery finds Crush, AI-related units and long-running agent processes.
  Registering stores the agent in SQLite; status is always probed live.
* States: registered, starting, running, idle, waiting_approval, failed,
  stopping, stopped.
* Process/Crush agents are observe-only by design: the service user has no rights
  over other users' processes, and Crush is a CLI without a daemon.

### Sessions
Unified session index. Crush sessions and message bodies are read from the
read-only snapshot; **Sync index** mirrors them into NEXUS' own table for history
and reporting. Token counts and tool-call counts come from Crush's schema.

### AI Providers
Add OpenAI-compatible, Anthropic, Ollama or custom endpoints. Keys are encrypted
with Fernet using `/etc/nexus/secrets.key` and are never returned by the API
(only a hint such as `sk-…abcd`). **Test** performs a real TCP + HTTPS probe and
distinguishes "unreachable", "reachable but key rejected" and "ok". Usage ledger
charts per-day and per-provider token totals.

### Infrastructure
Services (start/stop/restart/enable/disable with protected-unit policy), journal
logs per unit, filesystems, top consumers, Jellyfin health, Samba shares, a
read-only file browser, interfaces with live rates, listening ports, routes,
Tailscale peers and the process table.

### Files
Full file manager over the `NEXUS_FILE_ROOTS` jail (`/home:/srv:/mnt:/media` by
default): browse (grid/list, filter, breadcrumbs, per-root jump), upload with
progress and drag-drop, new folder, rename, copy, cut/move, delete (moved to
`/var/lib/nexus/trash`, never `rm`), download, chmod and a preview modal.

The preview plays images, audio and video in place. Video uses
`GET /api/files/raw` (streaming + HTTP Range, so MP4/WebM seek natively);
containers the browser cannot decode (MKV/AVI/TS…) are remuxed on the fly by
`GET /api/files/stream` — Jellyfin's ffmpeg with `-c copy`, no re-encode — and the
player falls back to it automatically. Mutating calls: `POST /api/files/{copy,
move,mkdir,rename,delete,chmod,upload}`, all same-origin checked and audited.

Paths outside the roots and credential-looking names (`id_rsa`, `*.pem`,
`*.key`, `.env`, …) are refused. Operations the unprivileged `nexus` user cannot
perform itself go through the narrow `nexus-helper` verbs (`files-copy`,
`files-move`, `files-write`, …), which re-check the same jail. The media library
is readable because of a read-only ACL (`u:nexus:rX` on `/home/alireza/media`,
traverse-only `u:nexus:--x` on `/home/alireza`); remove it with
`setfacl -R -x u:nexus /home/alireza/media && setfacl -x u:nexus /home/alireza`.

### Downloads
aria2 (`aria2c` 1.36) runs as the systemd unit `aria2.service` under the
`alireza` account and only listens on loopback (`127.0.0.1:6800`) with a random
`rpc-secret` kept in `/etc/nexus/nexus.env` (`NEXUS_ARIA2_SECRET`); the browser
never sees it. Config: `/home/alireza/.aria2/aria2.conf` (16 connections per
server, 5 parallel downloads, session file, resume). Default folder
`/srv/downloads`; the page can download into any existing folder inside the
file-manager roots.

The page queues links (one per line: http, https or ftp), shows live
progress and speed, and pauses, resumes, removes or clears items. Everything
goes through `GET /api/downloads` and `POST /api/downloads/{,pause,resume,remove,
clear,pause-all,resume-all,limit}` — all audited, same-origin checked, and only
reachable through the NEXUS login. Removing an item stops it; a partial file
stays on disk and is not deleted.

### VPN
Subscription manager for v2ray/Xray share links. Add a subscription URL
(`vless://`, `vmess://`, `trojan://`, `ss://`, `hysteria2://` or `tuic://` lists —
plain or base64, as served by panels like Marzban, 3x-ui or Hiddify). The server
fetches the link, stores it in SQLite (`vpn_subscriptions`) and parses every node.
Subscription and node hostnames are resolved through public DNS
(`dig @8.8.8.8` / `1.1.1.1`) first, because the local resolver on this host
returns filtered addresses for some domains.

The page shows each subscription's nodes, traffic usage and expiry (from the
`subscription-userinfo` header) and offers two tests per node:

* **Ping** (`tcp`) — TCP connect time to the node's host:port.
* **Test** (`real`) — starts a short-lived `/usr/local/bin/xray` client
  (loopback SOCKS on a random port) with the node's own outbound, loads
  `https://www.cloudflare.com/cdn-cgi/trace` through it and reports latency and
  the exit IP. The system-wide `xray` service and its config are never touched.
  Real tests work for vless, vmess, trojan and ss; other protocols get the TCP
  test only.

API: `GET /api/vpn`, `POST /api/vpn/subs`, `POST /api/vpn/subs/{id}/refresh`,
`DELETE /api/vpn/subs/{id}`, `POST /api/vpn/test` (`{ids, mode: tcp|real}`).
Admin-only, same-origin checked and audited.

### Terminal
Interactive PTY in the browser (xterm.js). Admin-only, max 3 concurrent sessions,
shell runs as `nexus` — never root. Open/close is audited. Root work stays in SSH.

### Approvals
Every sensitive operation can be queued with an operation, target, command and a
server-side risk class (low/medium/high/critical). Approving executes through the
allowlist (diagnostics) or the systemctl bridge (service ops); rejecting records
the decision. Results and outputs are stored on the request.

### Logs & Audit
Journal, error-priority journal, authentication events (sshd/sudo/pam), the NEXUS
audit trail (filterable, with failure highlighting) and the panel's own log.

### Settings
Account/password, users and roles, backups (create + verify), network and firewall
posture, host facts, metrics interval/retention and an optional alert e-mail field
(stored only — no SMTP relay exists on this host, and the UI says so).

## 5. Roles

| Role | Can do |
|---|---|
| `admin` | everything: users, secrets, terminal, approvals, backups, critical risk |
| `operator` | service/agent control, provider checks, approve up to `high` risk |
| `viewer` | read-only across all modules |

## 6. Data and backups

* **Settings → Backups → Backup now** writes `/var/lib/nexus/backups/nexus-backup-<ts>.tar.gz`
  containing a `.backup`-consistent `nexus.db` plus `backup.json`. The ten newest
  archives are kept.
* **Verify** lists the archive contents with `tar -tzf`.
* Restores are deliberately manual (see `RECOVERY.md`) so the panel never
  overwrites its own live database.

## 7. Limits and honest gaps

* **Dark theme only.** The design system is dark; a light theme is not shipped
  rather than shipped half-broken.
* **Plan/Workflow tables exist** (`workflows`, `scheduled_tasks`) and timer data is
  collected, but there is no workflow editor UI yet — scheduled tasks are shown
  from systemd timers, not created from the panel.
* **Crush chat** from v0.3.1 remains available at the API level; the new UI focuses
  on session inspection rather than driving Crush conversations.
* **No HTTPS listener.** Traffic inside the tailnet is WireGuard-encrypted; LAN
  access is plain HTTP. Adding `tailscale cert` + TLS is a documented next step.
* **Zram/thermal**: this board exposes no thermal sensors, so temperature reads
  "unavailable" — by design, never simulated.
* **Notifications** are in-app only (alert bell); the e-mail field is stored but
  unused because no relay is configured.

## 8. Measured deployment facts

| Metric | Measured 2026-12-04 |
|---|---|
| Version | `1.0.0` |
| Service RSS, steady state | **124.7 MB** (cap 300 MB) |
| Host memory | 765 MB used / 2,971 MB total, 2.2 GB available |
| Frontend | 244 KB JS (73 KB gzip); xterm chunk lazy, Terminal route only |
| Database | SQLite WAL, 10 session records, 99 audit rows after the test run |
| New listening port | `8787/tcp` (nothing else changed) |
| Integration suite | 38/38 checks passed (`NEXUS_TEST_REPORT.md`) |
| Jellyfin | active, `/health` 200 |
| SSH / Tailscale | active / node `100.124.107.122` online |

Sandboxing note: `ProtectKernelTunables` had to be removed from the unit. systemd
implements it with a seccomp filter, and any seccomp filter makes the kernel set
`no_new_privs`, which makes `sudo` refuse to run — the privileged bridge would
silently fail. Verified: `NoNewPrivs: 0`, `Seccomp_filters: 0` after the change.

## 9. Troubleshooting

| Symptom | Check |
|---|---|
| 503/blank page | `sudo journalctl -u nexus -n 50` |
| "polling" badge instead of live | WebSocket blocked by a proxy; polling still shows real data |
| Services list empty | `sudo -u nexus sudo -n /usr/local/bin/nexus-helper systemctl-list` |
| Provider test says "reachable, key rejected" | the endpoint answered 401/403 — fix the key |
| Terminal won't open | role must be `admin`; max 3 sessions |
| Crush sessions empty | `sudo -u nexus sudo -n /usr/local/bin/nexus-helper crush-snapshot /home/alireza/.crush/crush.db /var/lib/nexus/crush` |
| Login locked out | 5 failures / 15 min per IP; wait or `sudo systemctl restart nexus` |
| High memory | `systemctl show nexus -p MemoryCurrent`; the cap is 300 MB |
| Downloads page says engine offline | `systemctl status aria2`; the secret must match `NEXUS_ARIA2_SECRET` in `/etc/nexus/nexus.env` (restart both after a change) |
| VPN subscription fetch fails | the hostname may be filtered by the local resolver; the fetcher uses `dig @8.8.8.8`. Check `dig @8.8.8.8 <host> A` and that `curl` works from the server |
| VPN real test fails on every node | `ls -l /usr/local/bin/xray` and `/usr/local/bin/xray version`; the error text next to the node comes from xray's own stderr |
