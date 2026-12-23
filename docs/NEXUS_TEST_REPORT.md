# NEXUS v1.0 — Deployment & Test Report

Host: `Local` (192.168.1.200 / 100.124.107.122) · Debian 12 · Pentium 4 · 2.9 GiB RAM
Deployed: 2026-12-04 21:51 (+0330) · NEXUS `1.0.0` · rollback artefacts retained.

## 1. Automated integration suite — 38/38 passed

Run as root against `http://127.0.0.1:8787` with a real HTTP client (cookies,
WebSocket, 40 s timeouts). No mocks: every assertion hits the live service.

| # | Check | Result |
|---|---|---|
| 1 | `/api/health` reports v1.0.0 | PASS |
| 2 | Unauthenticated API call rejected | PASS (401) |
| 3 | Wrong password rejected | PASS (401) |
| 4 | Admin login | PASS (role=admin) |
| 5 | Session cookie resolves identity | PASS |
| 6 | Overview metrics are real numbers | PASS (cpu, mem 26%, 7 mounts, 110 procs) |
| 7 | Service discovery through the root bridge | PASS (90 units) |
| 8 | Protected unit policy — `ssh.service` restart refused | PASS (403) |
| 9 | Five adapters declare capabilities | PASS (process = view only) |
| 10 | Agent registration | PASS (`test-cron-agent`) |
| 11 | Agent status probed live | PASS (state=idle) |
| 12 | Agent restart via systemctl bridge | PASS (`restart cron.service`) |
| 13 | Agent logs from journald | PASS (20 lines) |
| 14 | Agent stop | PASS |
| 15 | Agent unregister | PASS |
| 16 | Crush sessions read from snapshot | PASS (10 sessions, 171 messages) |
| 17 | Crush message bodies readable | PASS (6 messages) |
| 18 | Session index sync | PASS (added=10) |
| 19 | Provider saved with encrypted key, key never echoed | PASS (hint `sk-…-000`) |
| 20 | Provider health probe honest | PASS (`auth-error`, "reachable, HTTP 401 (key rejected)") |
| 21 | Provider delete | PASS |
| 22 | Approval request risk classification | PASS (risk=low) |
| 23 | Approval executes allowlisted command | PASS (`df -h`, status=executed) |
| 24 | Journal readable through bridge | PASS (20 lines) |
| 25 | Audit trail populated | PASS |
| 26 | Authentication events collected from sshd/pam/sudo | PASS (43 events) |
| 27 | Backup create | PASS (81 KB archive) |
| 28 | Backup verify | PASS (3 entries) |
| 29 | Admin can create users | PASS |
| 30 | Viewer login | PASS |
| 31 | Viewer reads overview | PASS |
| 32 | Viewer blocked from admin API | PASS (403) |
| 33 | Viewer blocked from agent registration | PASS (403) |
| 34 | Admin deletes user | PASS |
| 35 | Frontend served | PASS |
| 36 | Frontend bundle reachable | PASS (244,886 bytes) |
| 37 | PTY terminal opens as service user | PASS (`NEXUS-PTY-OK`, user `nexus`) |
| 38 | Logout revokes the session | PASS (401 afterwards) |

## 2. LAN access (from the operator's PC, 192.168.1.11)

```
health  = 200  {"ok":true,"version":"1.0.0"}
index   = 200  text/html, 714 bytes
/api/overview without session = 401
```

## 3. Defect found and fixed during verification

`sudo` inside the unit failed with *"The 'no new privileges' flag is set"*, so
every privileged panel action (logs, journal, service actions, Crush snapshot)
silently degraded. Root cause was isolated by bisecting systemd sandboxing
options with `systemd-run`: **`ProtectKernelTunables=yes` installs a seccomp
filter, and any seccomp filter makes the kernel set `no_new_privs`.**

Fix: the directive was removed (with the reason recorded in the unit file).
Verified after redeploy: `NoNewPrivs: 0`, `Seccomp_filters: 0`, and checks 7, 12,
13, 24, 26, 37 turned from FAIL to PASS. `ProtectSystem=full`, `PrivateTmp`,
`ProtectControlGroups`, `MemoryMax=300M` are still active.

Two smaller fixes shipped in the same pass: the Crush snapshot is now refreshed
automatically when older than 60 s (previously only on explicit sync), and the
deploy script creates the backup directory before taking its pre-deploy snapshot.

## 4. Runtime footprint (measured, not estimated)

| Metric | Value |
|---|---|
| NEXUS RSS, steady state (60 s window) | **124.7 MB** (124,620,800 → 124,772,352 bytes) |
| NEXUS RSS immediately after start | 59–61 MB |
| Hard cap | 300 MB (`MemoryMax=314572800`) |
| Host memory in use | 765 MB of 2,971 MB (2,206 MB available) |
| Swap in use | 0 B |
| Frontend bundle | 244 KB JS (73 KB gzip) + 291 KB xterm chunk loaded lazily only for the Terminal route |
| Database | SQLite WAL, 10 session records, 99 audit entries after testing |
| Directory sizes | `/var/lib/nexus` 5.8 MB · `/opt/nexus/frontend/dist` 580 KB |

Target was < 250 MB; measured 125 MB with Jellyfin (≈1.2 GB) running.

## 5. Coexistence verification (nothing else disturbed)

| Item | State after deploy |
|---|---|
| `jellyfin.service` | **active**, HTTP `:8096/health` → 200 |
| `ssh.service` | active + enabled, key and password auth intact |
| `tailscaled.service` | active, node `100.124.107.122` online |
| `nginx`, `smbd`, `nmbd`, `xray`, `dnsmasq` | active, untouched |
| Cockpit | installed, socket retained, not started |
| Media / `/home` | untouched; NEXUS writes only to `/var/lib/nexus` |
| Ports added | `8787/tcp` only |

## 6. Not executed (needs explicit approval)

* **Host reboot test** — would interrupt anyone streaming from Jellyfin. The unit
  is enabled at boot; a reboot can be run when the operator chooses.
* **Cockpit removal** — not required by v1.0 and removes a fallback path.
* **Firewall / network changes** — could sever the only management path.
* **TLS with `tailscale cert`** — needs a certificate decision.

## 7. Reproduce the suite

```bash
sudo /opt/nexus/scripts/test-nexus.py   # 38 checks (venv python via shebang) against 127.0.0.1:8787
```
The suite reads the admin password from `/etc/nexus/nexus.env` and prints only
pass/fail lines. It creates and deletes its own user, agent, provider, approval
and backup artefacts.
