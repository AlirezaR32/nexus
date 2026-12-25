# Telegram Bot, Notification Center & Download Control

Version 1.2 turns NEXUS into a remotely controllable hub: a Persian-language
Telegram bot with per-user permissions, an in-app + Telegram notification
center with cooldown/dedup/recovery, and per-download **direct / VPN** routing
shared by the web panel, the Telegram bot and the Cinema online catalog.

## Architecture

```
Telegram cloud ⇄ long polling ⇄ TelegramBot (bot.py)
                                   │  permission checks per callback
                                   ├─► service.py   settings, link codes,
                                   │                notification rules, agent queue
                                   ├─► monitor.py   CPU/RAM/disk/service/download/
                                   │                VPN/agent event sources
                                   └─► vpnproxy.py  per-download xray HTTP proxy

Web panel ─► /api/telegram (admin+viewer REST) ─► service.py
aria2     ◄─ routers/downloads.py  (route metadata, dedup, priority, limits)
```

* **`service.py`** — single source of truth. Encrypted bot token (same
  provider crypto as AI keys), link codes, telegram users + 7 permissions
  (`status, downloads, queue, vpn, agent, notifications, settings`),
  notification rules with **cooldown + dedup keys + recovery messages**, and
  the agent bridge queue.
* **`vpnproxy.py`** — aria2 cannot use SOCKS, so the selected node is exposed
  as an HTTP proxy on `127.0.0.1:<port>`. Each VPN-routed download gets its own
  `all-proxy` option; the server's default route is never touched. Two modes:
  * *managed* — a node is selected in the Telegram page: NEXUS starts and
    supervises its own short-lived `xray` process, health-probes it every 30 s,
    pauses VPN downloads and alerts when it dies, and **never** re-routes them
    to direct.
  * *external* — no node selected: NEXUS forwards downloads to
    `NEXUS_DOWNLOAD_PROXY_URL` (e.g. a system-level xray service).
* **`monitor.py`** — a 30 s loop feeding the notification center: host
  thresholds (with hysteresis: alert at ≥ threshold, recover at ≤ threshold-5),
  service states from `ServiceCache`, download completion/failure, VPN proxy
  health, agent errors.
* **`bot.py`** — long polling with Persian inline keyboards. Every callback is
  checked against the linked user's permissions. `/agent` proposals are queued
  and surface in the normal approval flow — nothing is executed directly.

## Web panel

New admin-only **Telegram** page (`frontend/source/src/pages/Telegram.tsx`)
with five tabs:

| Tab | What it does |
| --- | --- |
| Bot | set/validate/rotate the token, enable, test, restart the poller |
| Users & linking | link codes, permissions editor, activate/revoke |
| Notifications | rule editor (enabled/channels/threshold/cooldown) + inbox |
| VPN & downloads | default route, node selection, proxy port, health |
| Agent bridge | Telegram agent requests and their approval ids |

The **Downloads** page gained a route selector (Default / Direct / VPN), a VPN
stat card, per-item `Direct`/`VPN`/`VPN lost` badges, a warning banner when the
proxy is down, and a Retry button.

## REST API (cookie auth, viewer unless noted)

```
GET  /api/telegram/status                     bot + vpn + rules + counters
POST /api/telegram/token|test|enable          admin
POST /api/telegram/poller/restart             admin
GET/POST /api/telegram/users…                 status, permissions, revoke (admin)
POST/GET/DELETE /api/telegram/codes…          admin
GET/POST /api/telegram/notification-rules     rules
GET  /api/telegram/notifications[?unread]     inbox, POST …/read marks read
GET  /api/telegram/agent-requests             agent bridge history
GET  /api/telegram/vpn-nodes                  node picker
GET/POST /api/telegram/settings               route/node/port/dir (admin)
```

## Downloads API changes

`POST /api/downloads` now accepts `route` (`direct|vpn|default`) plus the
legacy `via_vpn` boolean, deduplicates URLs against the active queue and
metadata, and returns `{gids, route, duplicates}`. New endpoints:
`/speed` (per-download limit), `/priority` (top/up/down/bottom), `/retry`
(re-queue keeping the route), `/route` (re-queue with another route — active
downloads must be paused first, aria2 cannot change a live proxy).

The Cinema online catalog (`/api/cinema/v1/admin/online/download`) uses the
same engine: `via_vpn: true` pins to VPN, otherwise the configured default
route applies, and route metadata is recorded for every Film2Media download.

## Configuration

| Env | Default | Meaning |
| --- | --- | --- |
| `NEXUS_DOWNLOAD_PROXY_URL` | `http://127.0.0.1:10809` | external/local xray HTTP proxy for VPN downloads; empty hides the VPN option |
| `NEXUS_TMDB_API_KEY` | — | unchanged |
| database | `schema_version = 3` | adds `telegram_users`, `telegram_link_codes`, `download_meta`, `notifications`, `agent_requests` |

Bot token, VPN node, proxy port, default route and notification rules live in
the `settings` table — the panel is the single place to configure them.
