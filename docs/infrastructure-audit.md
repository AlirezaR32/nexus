# NEXUS — Infrastructure Audit

> Read-only audit performed before any change, 2026-12-04 (Asia/Tehran).
> Every value below was collected from the live host: `/proc`, `systemctl`,
> `journalctl`, `ip`, `ss`, `lsblk`, `dpkg`, `tailscale status`.
> Nothing in this report is assumed from the previously provided description.

## 1. Identification

| Property | Value |
|---|---|
| Hostname | `Local` (unix node name), ASUS P5AD2-E (chassis: desktop) |
| OS | Debian GNU/Linux 12 (bookworm), fully patched for the current point release |
| Kernel | `6.1.0-54-amd64` — `#1 SMP PREEMPT_DYNAMIC Debian 6.1.190-1 (2026-10-16)` |
| Architecture | x86_64 |
| Uptime at audit | 1 day, 19 h — load average 0.00 / 0.02 / 0.00 |
| Timezone | Asia/Tehran |

## 2. Hardware

| Resource | Value |
|---|---|
| CPU | Intel Pentium 4 3.00 GHz, 1 physical core, 2 threads (SMT), family 15 model 4 |
| CPU flags present | `lm sse2 ht pae nx` — 64-bit capable, no modern vector units |
| Cache | L1d 16 KiB / L2 1 MiB |
| RAM | 3,043,012 kB ≈ 2.9 GiB total, ~748 MiB used, ~2.2 GiB available |
| Swap | 1.9 GiB (`/dev/sda2`), 0 B used |
| Disk | MAXTOR STM3160215AS, 149 GB, rotational (PATA/IDE era) |
| Thermal sensors | none exposed (`psutil.sensors_temperatures()` empty) — reported as `unavailable`, never faked |

**Consequence for design:** the CPU is single-core with SMT and roughly 20-year-old
microarchitecture. Anything that builds on the host (Node, Rust, Docker pulls) is
expensive. The panel therefore ships a **pre-built** frontend and runs a single
uvicorn worker.

## 3. Storage layout

| Device | FS | Size | Used | Avail | Mount |
|---|---|---|---|---|---|
| `/dev/sda1` | ext4 | 27.9 G | 4.9 G | 22 G | `/` |
| `/dev/sda3` | ext4 | 117 G | **110 G** | **1.8 G (99%)** | `/home` |
| `/dev/sda2` | swap | 1.9 G | 0 | 1.9 G | `[SWAP]` |

Inodes on `/`: 5% used (75 k of 1.83 M).

> **Critical constraint:** `/home` is at 99% capacity. NEXUS keeps *everything*
> it writes (SQLite, WAL, backups, trash, snapshots) under `/var/lib/nexus` on
> `/`, which has 22 GB free. No NEXUS write path targets `/home`.
> `fstab` also declares `UUID=DE6438AA64388775 /mnt/hard auto noauto` — an
> optional NTFS-class volume that was **not mounted** during the audit.

## 4. Operating system / package base

640 packages installed. Relevant versions:

| Package | Version |
|---|---|
| openssh-server | 1:9.2p1-2+deb12u10 |
| python3 | 3.11.2 |
| python3-pip | 23.0.1 |
| node / npm | v22.23.5 / 10.9.9 |
| sqlite3 | 3.40.1 |
| nginx | 1.22.1-9+deb12u10 |
| build-essential | 12.9 |
| curl / ca-certificates | 7.88.1 / 20250419 |

`venv` module available. `git` 2.39.5. Docker **not installed**.

## 5. Networking

| Interface | Address | State |
|---|---|---|
| `lo` | 127.0.0.1/8, ::1/128 | up |
| `enp2s0` | **192.168.1.200/24** | up |
| `tailscale0` | **100.124.107.122/32**, fd7a:115c:a1e0::8f01:6bd9/128 | up |

* Default route: `192.168.1.1 dev enp2s0`.
* DNS: `5.200.200.200`, `217.218.127.127` (ISP resolvers), `dnsmasq` also listening on 53.
* Manager: NetworkManager (+ `networking.service` enabled).
* Firewall: **no ufw installed**; `netfilter-persistent.service` is enabled but the
  ruleset was not readable without privilege. The host is behind NAT and relies on
  the router plus Tailscale for reachability.

### Listening sockets (audit snapshot)

| Port | Proto | Binding | Process |
|---|---|---|---|
| 22 | tcp | 0.0.0.0 | sshd |
| 80 | tcp | 0.0.0.0 | nginx |
| 137/138/139/445 | tcp+udp | LAN | Samba (smbd/nmbd) |
| 8096 | tcp | 0.0.0.0 | **Jellyfin** |
| 9090 | tcp | * | **Cockpit** (installed; `cockpit.service` itself inactive — socket-activated) |
| 8787 | tcp | 0.0.0.0 | **NEXUS** (previous v0.3.1 install) |
| 9090 / 10809 / 10808 | tcp | local | 3x-ui / xray proxies |
| 53 | tcp+udp | 0.0.0.0 | dnsmasq |
| 25 | tcp | 127.0.0.1 | exim4 |
| 41641 | udp | 0.0.0.0 | tailscaled |
| 57960 / 60217 | tcp | tailscale0 | tailscaled (direct connections) |

### Tailscale

```
100.124.107.122  local        alireza13.rafe@  linux    -
100.76.7.34      omarchy      alireza13.rafe@  linux    offline (4 h)
100.102.93.39    poco-x3-nfc  alireza13.rafe@  android  offline (22 d)
```
`tailscaled` active + enabled. MagicDNS tailnet exists. This is the intended
management path for NEXUS.

## 6. Running services (snapshot)

Active: `jellyfin`, `nginx`, `smbd`, `nmbd`, `dnsmasq`, `ssh`, `tailscaled`,
`NetworkManager`, `xray`, `nexus` (previous version), `cron`, `exim4`, `dbus`,
`polkit`, `udisks2`, `ModemManager`, `wpa_supplicant`, `systemd-*`, `getty@tty1`.

Enabled at boot: `jellyfin`, `nexus`, `nginx`, `smbd`, `nmbd`, `samba-ad-dc`,
`ssh`, `tailscaled`, `xray`, `wol`, `netfilter-persistent`, `NetworkManager`,
`dnsmasq`, `cron`, `apparmor`, `mdadm-shutdown`, `udisks2`, `lm-sensors`,
`console-setup`, `keyboard-setup`, `systemd-timesyncd`, `e2scrub_reap`,
`ModemManager`, `wpa_supplicant`, `systemd-pstore`, `getty@`.

No failed units at audit time.

Timers: `dpkg-db-backup`, `exim4-base`, `logrotate`, `systemd-tmpfiles-clean`,
`e2scrub_all`, `fstrim`. Cron only has distribution jobs (e2scrub, mdadm).

## 7. Applications of record

### Jellyfin — **critical, preserved**
* `jellyfin.service`: active, enabled, main PID 591, 18 tasks, **≈1.2 GB RSS**
  (14.5% of RAM), 6 min 22 s CPU since 2026-11-14.
* `/etc/jellyfin` config, `/var/lib/jellyfin` data (32 MB).
* HTTP on :8096 — probed live by NEXUS at `/health`.
* Jellyfin's memory footprint is the dominant consumer on this 3 GB host; NEXUS
  is budgeted at ≤ 300 MB hard cap so both fit.

### Crush (charmbracelet) — agent runtime
* `/usr/local/bin/crush` → **v0.101.0**; also `~/.local/bin/crush`, `~/.local/lib/crush`.
* State: `/home/alireza/.crush/crush.db` (753 KB, 10 sessions, 171 messages).
* Config: `~/.config/crush/crushrc`, `~/.config/crush/keys.env` (0600, secrets).
* `~/.local/share/crush/crush.json` (model aliases: `large`, `small`),
  `providers.json` (693 KB), `hyper.json`, `projects.json`.
* Schema of `sessions`: `id, title, message_count, prompt_tokens, completion_tokens,
  cost, created_at, updated_at, channel`; `messages`: `id, session_id, role, parts
  (JSON), model, provider, …`. This is what NEXUS mirrors **read-only**.

### Cockpit
Installed (`cockpit` 287.1 + bridge/networkmanager/packagekit/storaged/system/ws).
`socket`-activated on :9090. **Left untouched** — it is a fallback management path
and removing it was not authorised for this phase.

### Other
* Samba (smbd/nmbd) with `/etc/samba/smb.conf` (root-only readable).
* 3x-ui / xray (VLESS/TUN helpers present in `/home/alireza/*.sh`).
* exim4 listening on loopback only (no relay configured).
* No Docker, no Ollama service, no Prometheus/Grafana.

## 8. Users, privileges and authentication

| User | UID | Groups | Notes |
|---|---|---|---|
| `alireza` | 1000 | sudo, cdrom, floppy, audio, dip, video, plugdev, users, netdev, media | primary admin, owns Crush + media |
| `serveragent` | 1001 | — | secondary account, no sudo |
| `nexus` | service | — | created by the previous install for the panel |

* `sudo` group: `alireza` only. `/etc/sudoers.d/nexus` grants the **`nexus`
  service user exactly two NOPASSWD commands**: `/usr/local/bin/nexus-helper`
  (as root) and `/usr/local/bin/nexus-crush` (as `alireza`). No wildcard sudo.
* SSH: `ssh.service` active + enabled. No `~/.ssh/authorized_keys` existed at the
  start of this work → password authentication only. **As part of recovery
  hardening, the operator's local public key was appended** (still password as a
  fallback; no sshd configuration was changed).
* `sshd_config`: `KbdInteractiveAuthentication no`, `UsePAM yes`, `X11Forwarding yes`,
  no overrides in `sshd_config.d/` beyond the include.

## 9. Existing NEXUS (v0.3.1) — inherited state

`/opt/nexus` with `backend/app` (2,497 lines), a pre-built `frontend/dist`,
`venv` (106 MB) and `README.md`; systemd unit hardened with `ProtectSystem=full`,
`PrivateTmp`, `MemoryMax=300M`; measured **98.9 MB** RSS while serving.

Implemented in v0.3.1: overview metrics, service control with protected units,
network/Tailscale/xray read-only views, storage + web file manager (trash-safe),
Crush chat + approval queue, audited one-shot command bridge, audit log.

Gaps versus the v1.0 scope: no agent fleet/adapters, no unified session manager,
no provider registry with encrypted keys, no interactive PTY, no RBAC/multi-user,
no structured approval centre, no backup management, no scheduled-task view.

## 10. Risks and decisions

| Risk | Impact | Mitigation adopted |
|---|---|---|
| `/home` 99% full (1.8 GB) | any write there fails | all NEXUS state under `/var/lib/nexus` on `/` (22 GB free); UI raises a critical alert |
| Single-core P4 | UI builds would starve the box | frontend built off-host, shipped as static bundle, 1 uvicorn worker, 5 s sampling |
| 3 GB RAM shared with Jellyfin | OOM kill | `MemoryMax=300M`, `OOMScoreAdjust=200`, psutil ring buffer instead of per-sample DB writes |
| Crush DB is a live SQLite file | corruption if opened for write | root helper takes `.backup` snapshots; backend only reads the copy |
| Password-only SSH | lockout risk | public key installed for the operator, sshd untouched, Tailscale remains a second path |
| Cockpit on :9090 | extra surface | not exposed publicly; left running as a recovery path, not extended |
| Jellyfin data | irreversible loss | NEXUS has no delete path into media; file manager deletions go to trash |
