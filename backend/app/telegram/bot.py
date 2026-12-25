"""Telegram bot: long polling, Persian inline UI, permission-checked callbacks."""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
from datetime import timedelta

from fastapi import HTTPException

from .. import config
from ..db import SessionLocal, new_token, now
from ..models import User
from . import service
from .models import TelegramPendingDownload
from .vpnproxy import vpn_proxy

log = logging.getLogger("nexus.telegram")
API_BASE = "https://api.telegram.org"
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


class TelegramApi:
    def __init__(self, token: str) -> None:
        self._token = token

    def call(self, method: str, payload: dict | None = None, timeout: float = 35) -> dict:
        req = urllib.request.Request(
            f"{API_BASE}/bot{self._token}/{method}",
            data=json.dumps(payload or {}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode() or "{}")
        except Exception as e:
            raise HTTPException(502, f"Telegram API error: {e}") from e
        if not data.get("ok"):
            raise HTTPException(502, f"Telegram API: {data.get('description', 'error')}")
        return data.get("result") or {}

    def get_me(self) -> dict:
        return self.call("getMe")

    def send_message(self, chat_id, text: str, keyboard=None, parse_mode=None) -> dict:
        payload = {"chat_id": str(chat_id), "text": text[:4096],
                  "disable_web_page_preview": True}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if keyboard:
            payload["reply_markup"] = keyboard
        return self.call("sendMessage", payload)

    def answer_callback(self, callback_id: str, text: str = "") -> dict:
        return self.call("answerCallbackQuery", {"callback_query_id": callback_id})


def keyboard(rows):
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}


def _fmt_bytes(n) -> str:
    if not n:
        return "نامشخص"
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


def _public_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.username or parsed.password:
            return False
        for info in socket.getaddrinfo(parsed.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local or
                    ip.is_reserved or ip.is_multicast):
                return False
        return True
    except Exception:
        return False


class TelegramBot:
    def __init__(self) -> None:
        self._api = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._awaiting_agent = set()
        self._started_at = None

    def configure(self) -> bool:
        token = service.bot_token()
        self._api = TelegramApi(token) if token else None
        return bool(token)

    def start(self) -> None:
        if not service.bot_enabled():
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            if not self.configure():
                service.set_setting("telegram.last_error", "bot token is not configured")
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop,
                                          name="telegram-poller", daemon=True)
            self._started_at = time.time()
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = None

    def status(self) -> dict:
        token = service.bot_token()
        return {"enabled": service.bot_enabled(), "configured": bool(token),
                "token_hint": service.token_hint(token),
                "running": self._thread is not None and self._thread.is_alive(),
                "started_at": self._started_at,
                "last_error": service.get_setting("telegram.last_error", ""),
                "username": service.get_setting("telegram.bot_username", ""),
                "first_name": service.get_setting("telegram.bot_first_name", ""),
                "users": len(service.list_telegram_users())}

    def _loop(self) -> None:
        offset = int(service.get_setting("telegram.poll_offset", "0") or 0)
        while not self._stop.is_set():
            try:
                updates = self._api.call("getUpdates", {
                    "offset": offset, "timeout": 25,
                    "allowed_updates": ["message", "callback_query"]}, timeout=35)
            except Exception as e:
                service.set_setting("telegram.last_error", str(e)[:300])
                self._stop.wait(5)
                continue
            service.set_setting("telegram.last_error", "")
            for update in updates:
                try:
                    self._handle(update)
                except Exception as e:
                    log.warning("telegram update failed: %s", e)
                offset = max(offset, int(update.get("update_id") or 0) + 1)
            if updates:
                service.set_setting("telegram.poll_offset", str(offset))

    def _handle(self, update: dict) -> None:
        if "message" in update:
            self._message(update["message"])
        elif "callback_query" in update:
            self._callback(update["callback_query"])

    def _user(self, payload: dict):
        chat = payload.get("chat") or (payload.get("message") or {}).get("chat") or {}
        sender = payload.get("from") or {}
        chat_id = str(chat.get("id") or "")
        user_id = str(sender.get("id") or "")
        if user_id and chat_id:
            service.upsert_telegram_user(
                user_id, chat_id, (sender.get("first_name") or "")[:128],
                sender.get("username") or "")
        return chat_id, user_id

    def _allowed(self, user_id: str, key: str) -> bool:
        return service.has_permission(service.telegram_user(user_id), key)

    def _require(self, chat_id: str, user_id: str, key: str) -> bool:
        if not self._allowed(user_id, key):
            self._reply(chat_id, "⛔ دسترسی به این بخش برای حساب شما فعال نیست.")
            return False
        return True

    def _reply(self, chat_id: str, text: str, kb=None) -> None:
        if self._api is not None and chat_id:
            self._api.send_message(chat_id, text, kb)

    def _menu(self, user_id: str) -> dict:
        row = service.telegram_user(user_id)
        perms = service.parse_permissions(row.permissions if row else "{}")
        rows = []
        if perms.get("status"):
            rows.append([("🖥 وضعیت سرور", "menu:status")])
        if perms.get("downloads"):
            rows.append([("⬇️ دانلود جدید", "menu:download")])
        if perms.get("queue"):
            rows.append([("📋 صف دانلود", "menu:queue")])
        if perms.get("vpn"):
            rows.append([("🛡 وضعیت VPN", "menu:vpn")])
        if perms.get("agent"):
            rows.append([("🤖 ارسال Prompt", "menu:agent")])
        if perms.get("notifications"):
            rows.append([("🔔 اعلان‌ها", "menu:notifications")])
        rows.append([("⚙️ تنظیمات", "menu:settings")])
        return keyboard(rows)

    def _message(self, message: dict) -> None:
        chat_id, user_id = self._user(message)
        text = (message.get("text") or "").strip()
        if not text:
            self._reply(chat_id, "⛔ فقط پیام متنی پشتیبانی می‌شود.")
            return
        row = service.telegram_user(user_id)
        if text.startswith("/start"):
            parts = text.split(maxsplit=1)
            code = parts[1].strip() if len(parts) > 1 else ""
            if code:
                try:
                    service.link_telegram_user(
                        code, user_id, chat_id,
                        (message.get("from") or {}).get("first_name") or "",
                        (message.get("from") or {}).get("username") or "")
                except HTTPException as e:
                    self._reply(chat_id, f"⛔ {e.detail}")
                    return
                self._reply(chat_id, "✅ حساب تلگرام به NEXUS متصل شد.", self._menu(user_id))
                return
            if row is not None and row.status == "active":
                self._reply(chat_id, "منوی اصلی:", self._menu(user_id))
            else:
                self._reply(chat_id, "این حساب هنوز به NEXUS متصل نیست.\n"
                                     "از مدیر بخواهید کد اتصال بسازد، سپس /start CODE را بفرستید.")
            return
        if row is None or row.status != "active":
            self._reply(chat_id, "⛔ حساب شما تأیید نشده است. ابتدا /start CODE را بفرستید.")
            return
        if text in ("/menu", "/help", "منو"):
            self._reply(chat_id, "منوی اصلی:", self._menu(user_id))
        elif text == "/cancel":
            self._awaiting_agent.discard(chat_id)
            self._reply(chat_id, "✅ لغو شد.")
        elif text.startswith("/status"):
            self._status(chat_id, user_id)
        elif text.startswith(("/downloads", "/queue")):
            self._queue(chat_id, user_id)
        elif text.startswith("/vpn"):
            self._vpn_status(chat_id, user_id)
        elif text.startswith("/agent"):
            self._agent_menu(chat_id, user_id)
        elif text.startswith("/notifications"):
            self._notifications(chat_id, user_id)
        elif text.startswith("/settings"):
            self._settings(chat_id, user_id)
        elif chat_id in self._awaiting_agent:
            self._awaiting_agent.discard(chat_id)
            self._submit_agent(chat_id, user_id, text)
        else:
            match = URL_RE.search(text)
            if match:
                self._download_preview(chat_id, user_id, match.group(0))
            else:
                self._reply(chat_id, "دستور قابل تشخیص نیست. /menu را بفرستید.")

    def _callback(self, query: dict) -> None:
        chat_id, user_id = self._user(query)
        data = (query.get("data") or "").strip()
        callback_id = query.get("id") or ""
        try:
            if data.startswith("menu:"):
                action = data.split(":", 1)[1]
                if action == "status" and self._require(chat_id, user_id, "status"):
                    self._status(chat_id, user_id)
                elif action == "download" and self._require(chat_id, user_id, "downloads"):
                    self._reply(chat_id, "لینک دانلود را بفرستید (http/https).")
                elif action == "queue" and self._require(chat_id, user_id, "queue"):
                    self._queue(chat_id, user_id)
                elif action == "vpn" and self._require(chat_id, user_id, "vpn"):
                    self._vpn_status(chat_id, user_id)
                elif action == "agent" and self._require(chat_id, user_id, "agent"):
                    self._agent_menu(chat_id, user_id)
                elif action == "notifications" and self._require(chat_id, user_id, "notifications"):
                    self._notifications(chat_id, user_id)
                elif action == "settings":
                    self._settings(chat_id, user_id)
            elif data.startswith("dlp:"):
                self._download_callback(chat_id, user_id, data)
            elif data.startswith("dla:"):
                self._download_action(chat_id, user_id, data)
            elif data.startswith("apr:"):
                self._approval_callback(chat_id, user_id, data)
            elif data.startswith("agc:"):
                result = service.cancel_agent_request(data.split(":", 1)[1], user_id)
                self._reply(chat_id, f"وضعیت: {result.get('status')}")
            elif data == "ntf:read":
                service.mark_notifications_read()
                self._reply(chat_id, "✅ اعلان‌ها خوانده شدند.")
            if callback_id:
                self._api.answer_callback(callback_id)
        except HTTPException as e:
            self._reply(chat_id, f"⛔ {e.detail}")
        except Exception as e:
            self._reply(chat_id, f"⛔ خطا: {e}")

    def _status(self, chat_id: str, user_id: str) -> None:
        from ..adapters import system
        snap = system.snapshot()
        cpu = (snap.get("cpu") or {}).get("percent") or 0
        mem = (snap.get("mem") or {}).get("percent") or 0
        disks = snap.get("disks") or []
        free = ""
        for d in disks:
            if d.get("mount") in ("/", str(config.DATA_DIR)):
                free = f"\n💾 دیسک: {d.get('percent', '—')}% پر"
                break
        uptime = int(snap.get("uptime_s") or 0)
        self._reply(chat_id, f"🖥 وضعیت سرور\n\nCPU: {cpu:.0f}%\nRAM: {mem:.0f}%{free}\n"
                             f"Uptime: {uptime // 3600}h {(uptime % 3600) // 60}m")

    def _vpn_status(self, chat_id: str, user_id: str) -> None:
        status = vpn_proxy.status()
        if not status.get("configured"):
            self._reply(chat_id, "🛡 VPN\n\nهیچ نودی برای مسیر دانلود تنظیم نشده است.")
            return
        state = {"running": "✅ متصل و سالم", "degraded": "⚠️ در حال اجرا اما پروب ناموفق",
                 "stopped": "⏸ متوقف", "error": "⛔ خطا",
                 "unavailable": "⛔ xray نصب نیست"}.get(status.get("status"), status.get("status"))
        self._reply(chat_id, f"🛡 وضعیت VPN\n\nوضعیت: {state}\n"
                             f"نود: {status.get('node_id') or '—'}\n"
                             f"پروکسی محلی: {status.get('proxy_url') or '—'}\n"
                             f"مسیر پیش‌فرض دانلود: {service.default_download_route()}\n\n"
                             f"دانلودهای VPN در صورت قطعی، متوقف می‌شوند و به مسیر مستقیم منتقل نمی‌شوند.")

    def _download_preview(self, chat_id: str, user_id: str, url: str) -> None:
        if not self._require(chat_id, user_id, "downloads"):
            return
        if not _public_url(url):
            self._reply(chat_id, "⛔ این لینک مجاز نیست (فقط http/https عمومی).")
            return
        title, size = self._probe_url(url)
        with SessionLocal() as db:
            pending = TelegramPendingDownload(
                id=new_token()[:16], chat_id=chat_id, telegram_user_id=user_id,
                url=url, title=title[:256], size=size,
                expires_at=now() + timedelta(minutes=10))
            db.add(pending)
            db.commit()
            pending_id = pending.id
        target = service.get_setting("telegram.download_dir", config.ARIA2_DIR)
        self._reply(chat_id, f"⬇️ دانلود جدید\n\nفایل: {title or 'نامشخص'}\n"
                             f"حجم: {_fmt_bytes(size)}\nمسیر ذخیره: {target}\n\n"
                             f"مسیر اتصال را انتخاب کنید:",
                    keyboard([[("مستقیم", f"dlp:{pending_id}:direct"),
                               ("با VPN", f"dlp:{pending_id}:vpn")],
                              [("پیش‌فرض", f"dlp:{pending_id}:default"),
                               ("لغو", f"dlp:{pending_id}:cancel")]]))

    @staticmethod
    def _probe_url(url: str):
        name = urllib.parse.unquote(urllib.parse.urlparse(url).path.split("/")[-1])
        try:
            req = urllib.request.Request(url, method="HEAD",
                                       headers={"User-Agent": "NEXUS-Cinema/1.2"})
            with urllib.request.urlopen(req, timeout=10) as r:
                size = int(r.headers.get("Content-Length") or 0)
                disp = r.headers.get("Content-Disposition") or ""
                if "filename=" in disp:
                    name = disp.split("filename=", 1)[1].strip('" ')
                return name, size
        except Exception:
            pass
        try:
            req = urllib.request.Request(url, headers={"Range": "bytes=0-0",
                                                     "User-Agent": "NEXUS-Cinema/1.2"})
            with urllib.request.urlopen(req, timeout=10) as r:
                size = int((r.headers.get("Content-Range") or "").split("/")[-1] or 0)
                return name, size
        except Exception:
            return name, 0

    def _download_callback(self, chat_id: str, user_id: str, data: str) -> None:
        _prefix, pending_id, action = data.split(":", 2)
        with SessionLocal() as db:
            pending = db.get(TelegramPendingDownload, pending_id)
            if pending is None or pending.chat_id != chat_id or pending.expires_at <= now():
                raise HTTPException(400, "این درخواست منقضی شده است")
            url, title = pending.url, pending.title
        if action == "cancel":
            with SessionLocal() as db:
                row = db.get(TelegramPendingDownload, pending_id)
                if row is not None:
                    db.delete(row)
                    db.commit()
            self._reply(chat_id, "✅ لغو شد.")
            return
        if not self._require(chat_id, user_id, "downloads"):
            return
        route = service.default_download_route() if action == "default" else action
        if route not in ("direct", "vpn"):
            raise HTTPException(400, "مسیر نامعتبر")
        if route == "vpn":
            vpn_proxy.ensure()
        target = service.get_setting("telegram.download_dir", config.ARIA2_DIR)
        from ..routers.downloads import _add_uri, _safe_dir
        gid = _add_uri(url, _safe_dir(target), route, f"telegram:{user_id}", title)
        with SessionLocal() as db:
            row = db.get(TelegramPendingDownload, pending_id)
            if row is not None:
                db.delete(row)
                db.commit()
        self._reply(chat_id, f"✅ دانلود ثبت شد.\n\nشناسه: {gid}\n"
                             f"مسیر: {'VPN' if route == 'vpn' else 'مستقیم'}\n"
                             f"پوشه: {target}\n\nوضعیت را از «صف دانلود» دنبال کنید.",
                    keyboard([[("📋 صف دانلود", "menu:queue")]]))

    def _queue(self, chat_id: str, user_id: str) -> None:
        if not self._require(chat_id, user_id, "queue"):
            return
        try:
            from ..routers.downloads import _queue
            items = _queue()
        except Exception as e:
            self._reply(chat_id, f"⛔ صف در دسترس نیست: {e}")
            return
        if not items:
            self._reply(chat_id, "صف دانلود خالی است.")
            return
        lines, rows = [], []
        for item in items[:10]:
            route = "VPN" if item.get("route") == "vpn" else "مستقیم"
            lines.append(f"• {item.get('name') or item.get('gid')}\n"
                         f"  {item.get('percent', 0)}% · {item.get('status')} · {route}")
            row = []
            if item.get("status") == "active":
                row.append(("⏸", f"dla:{item['gid']}:pause"))
            elif item.get("status") in ("paused", "waiting"):
                row.append(("▶️", f"dla:{item['gid']}:resume"))
            if item.get("status") in ("error", "removed", "complete"):
                row.append(("🔄", f"dla:{item['gid']}:retry"))
            row.append(("✖️", f"dla:{item['gid']}:cancel"))
            rows.append(row)
        self._reply(chat_id, "📋 صف دانلود\n\n" + "\n\n".join(lines[:10]),
                    keyboard(rows[:10]))

    def _download_action(self, chat_id: str, user_id: str, data: str) -> None:
        _prefix, gid, action = data.split(":", 2)
        if not self._require(chat_id, user_id, "queue"):
            return
        from ..routers import downloads as dl
        if action == "pause":
            try:
                dl._rpc("aria2.pause", [gid])
            except Exception:
                dl._rpc("aria2.forcePause", [gid])
            self._reply(chat_id, "⏸ متوقف شد.")
        elif action == "resume":
            dl._rpc("aria2.unpause", [gid])
            self._reply(chat_id, "▶️ ادامه یافت.")
        elif action == "retry":
            meta = dl._meta(gid)
            if meta is None:
                raise HTTPException(404, "دانلود پیدا نشد")
            new_gid = dl._add_uri(meta.url, meta.dir or config.ARIA2_DIR,
                                  meta.route, meta.added_by, meta.title)
            self._reply(chat_id, f"🔄 دوباره ثبت شد: {new_gid}")
        elif action == "cancel":
            try:
                dl._rpc("aria2.forceRemove", [gid])
            except Exception:
                pass
            try:
                dl._rpc("aria2.removeDownloadResult", [gid])
            except Exception:
                pass
            self._reply(chat_id, "✖️ از صف حذف شد. فایل ناتمام روی دیسک می‌ماند.")

    def _agent_menu(self, chat_id: str, user_id: str) -> None:
        if not self._require(chat_id, user_id, "agent"):
            return
        self._awaiting_agent.add(chat_id)
        history = service.agent_history(user_id, 3)
        text = ("🤖 ارسال Prompt\n\n_prompt خود را بفرستید. دستورهای پیشنهادی Agent "
                "در صف تأیید قرار می‌گیرند و بدون تأیید اجرا نمی‌شوند.")
        if history:
            text += "\n\nتاریخچه اخیر:\n" + "\n".join(
                f"• {h['status']} — {h['prompt'][:60]}" for h in history)
        self._reply(chat_id, text, keyboard([[("لغو", "menu:settings")]]))

    def _submit_agent(self, chat_id: str, user_id: str, prompt: str) -> None:
        row = service.submit_agent_request(user_id, chat_id, prompt)
        self._reply(chat_id, f"🤖 درخواست ثبت شد.\n\nشناسه: {row.id}\nوضعیت: در صف\n\n"
                             f"پاسخ و دستورهای پیشنهادی به‌محض آماده شدن ارسال می‌شود.",
                    keyboard([[("لغو درخواست", f"agc:{row.id}")]]))

    def _approval_callback(self, chat_id: str, user_id: str, data: str) -> None:
        _prefix, request_id, action = data.split(":", 2)
        if not self._require(chat_id, user_id, "agent"):
            return
        result = service.decide_agent_approval(
            int(request_id), action == "approve", f"telegram:{user_id}")
        self._reply(chat_id, f"{'✅' if result.get('ok') else '⛔'} {result.get('status')}\n"
                              f"{(result.get('result') or '')[:1000]}")

    def _notifications(self, chat_id: str, user_id: str) -> None:
        if not self._require(chat_id, user_id, "notifications"):
            return
        items = service.list_notifications(10)
        if not items:
            self._reply(chat_id, "اعلان جدیدی وجود ندارد.")
            return
        lines = [f"• [{n['level']}] {n['title']}\n  {n['message'][:160]}" for n in items]
        self._reply(chat_id, "🔔 اعلان‌ها\n\n" + "\n\n".join(lines),
                    keyboard([[("خواندن همه", "ntf:read")]]))

    def _settings(self, chat_id: str, user_id: str) -> None:
        row = service.telegram_user(user_id)
        if row is None:
            self._reply(chat_id, "حساب یافت نشد.")
            return
        perms = service.parse_permissions(row.permissions)
        enabled = [p for p, on in perms.items() if on]
        with SessionLocal() as db:
            nexus_user = db.get(User, row.nexus_user_id) if row.nexus_user_id else None
        self._reply(chat_id, "⚙️ تنظیمات\n\n"
                             f"حساب NEXUS: {nexus_user.username if nexus_user else '—'}\n"
                             f"وضعیت: {row.status}\n"
                             f"مسیر پیش‌فرض دانلود: {service.default_download_route()}\n"
                             f"دسترسی‌ها: {', '.join(enabled) or '—'}\n\n"
                             "تغییر دسترسی‌ها فقط از پنل مدیریت NEXUS انجام می‌شود.")

    def broadcast(self, text: str, permission: str = "notifications") -> None:
        if self._api is None:
            return
        for user in service.list_telegram_users():
            if user["status"] != "active" or not user.get("chat_id"):
                continue
            if not user.get("permissions", {}).get(permission):
                continue
            try:
                self._api.send_message(user["chat_id"], text[:4096])
            except Exception:
                continue


_bot = None
_bot_lock = threading.Lock()


def get_bot() -> TelegramBot:
    global _bot
    with _bot_lock:
        if _bot is None:
            _bot = TelegramBot()
            service.set_agent_notifier(_agent_notifier)
        return _bot


def _agent_notifier(chat_id: str, reply: str, approval_ids) -> None:
    bot = get_bot()
    rows = []
    for approval_id in approval_ids[:8]:
        rows.append([("✅ تأیید", f"apr:{approval_id}:approve"),
                     ("❌ رد", f"apr:{approval_id}:reject")])
    text = f"🤖 پاسخ Agent:\n\n{(reply or 'پاسخی دریافت نشد.')[:3500]}"
    if approval_ids:
        text += f"\n\n{len(approval_ids)} دستور پیشنهادی در انتظار تأیید است."
    bot._reply(chat_id, text, keyboard(rows) if rows else None)
