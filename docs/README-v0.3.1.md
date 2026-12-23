# NEXUS — پنل مدیریت سرور شخصی

> نسخه ۰.۳.۰ — بسته هسته (فاز ۳) + بخش‌های آماده فازهای ۴ تا ۷
> Debian 12 · Pentium 4 · ۳GB RAM · پورت UI: `8787` · منطقه زمانی: `Asia/Tehran`
>
> همه داده‌ها واقعی‌اند: psutil/procfs/systemctl/journalctl/tailscale/xray — بدون شبیه‌سازی.
> هر probe که کار نکند، صادقانه «unavailable» برمی‌گرداند؛ هرگز مقدار ساختگی نمایش داده نمی‌شود.

---

## ۱. نصب روی سرور (دو مرحله، هر دو با `sudo`)

```bash
# مرحله ۱ — پیش‌نیازها روی لینوکس خام (پایتون/venv/pip/Node/npm/crush/پایه)
sudo bash nexus-setup/install-prerequisites.sh            # --with-docker اختیاری

# مرحله ۲ — خود پنل (کاربر سرویس، systemd، پل sudo محدود، Asia/Tehran)
sudo bash nexus/install/install-nexus.sh                  # --password 'xxx' برای تعیین رمز ادمین
```

خروجی نصب، URL های واقعی را چاپ می‌کند (Tailscale `100.124.107.122:8787` و LAN `192.168.1.200:8787`).
رمز ادمین اگر تعیین نکنید، تولید خودکار و در `/etc/nexus/nexus.env` (0600) ذخیره می‌شود.

**حذف کامل (بدون دست‌زدن به Jellyfin/xray/Tailscale/nginx/Cockpit/Samba):**

```bash
sudo bash nexus/install/uninstall-nexus.sh                # --purge برای حذف داده‌ها
```

## ۲. پنج بخش پنل

| بخش | محتوا (همه از داده واقعی) |
|---|---|
| **Overview** | CPU/RAM/دیسک/شبکه زنده (WS یا polling صادقانه)، uptime، وضعیت همه سرویس‌ها، Tailscale + روز تا انقضای کلید، دما (روی این برد صادقانه «unavailable»)، هشدار پرشدگی دیسک |
| **Services** | کشف پویای unit ها، Start/Stop/Restart/Enable/Disable با تایید، سرویس‌های محافظت‌شده قفل (ssh, tailscaled, NetworkManager, networking, dnsmasq, nginx)، لاگ زنده هر سرویس از journalctl |
| **Network & VPN** | اینترفیس‌ها و نرخ ترافیک، جدول پورت‌ها، روتینگ، IP عمومی، Tailscale (پیرها + آنلاین بودن)، **xray**: وضعیت، مسیر کانفیگ، ساختار inbounds/outbounds (بدون هیچ راز)، دکمه `xray run -test` واقعی |
| **Storage & Files** | پارتیشن‌ها و مصرف واقعی، top consumers (/home و…)، Samba shares، Jellyfin probe، **فایل‌منیجر وب کامل**: مرور/آپلود/دانلود/ساخت پوشه/تغییرنام/حذف (→ زباله‌دان قابل بازیابی)/chmod، قفل مسیر، مسدودسازی آپلود در کمبود فضا، refusal فایل‌های کلید-مانند |
| **AI Assistant** | چت با Agent Crush (`crush run`، هرگز `-y/-yy`)، **صف تایید دستورات لینوکس**، allowlist تشخیصی، تاریخچه و خروجی، پیام خطای صادقانه اگر crush در دسترس نباشد |

## ۳. مدل امنیتی

- کاربر سرویس اختصاصی `nexus` — بک‌اند هرگز root اجرا نمی‌شود.
- پل sudo فقط دو اسکریپت: `nexus-helper` (عملیات ریشه‌ای whitelist شده + لاگ کامل در `/var/log/nexus-helper.log`) و `nexus-crush` (اجرا به‌عنوان مالک crush؛ حذف اجباری `-y/-yy`؛ cwd قفل روی workspace).
- سرویس‌های محافظت‌شده در **سه لایه** مسدودند: API → helper → خود systemctl نیست — هر دو لایه اول refuse می‌کنند.
- نشست: کوکی HttpOnly + SameSite=Strict، هش scrypt، rate limit ورود (۵ تلاش/۱۵ دقیقه)، Origin-check برای POST و WebSocket، توکن ۳۲بایتی، خروج همه دستگاه‌ها.
- DB و تراش و راز‌ها روی `/`: `/var/lib/nexus` و `/etc/nexus` (0700) — هیچ چیز روی `/home`.
- فایل‌های کلید-مانند (id_rsa، *.pem، *.key، *.kdbx…) هرگز از وب سرو نمی‌شوند.
- systemd hardening: ProtectSystem=full، PrivateTmp، MemoryMax=300M — و NoNewPrivileges عمداً خاموش (سودو پل لازمش دارد؛ مستند در خود unit).

## ۴. معماری و بودجه منابع

```
مرورگر (React 18 + Vite + Tailwind + uPlot، ~102KB gzip)
   ⇅ REST + WebSocket (کوکی احراز)
FastAPI/uvicorn تک‌worker (≤150MB RAM)
   ⇅ psutil · systemctl · journalctl · lsblk · ss · tailscale
SQLite (WAL) — متریک‌ها: ring-buffer حافظه + rollup یک‌دقیقه‌ای، نگهداری ۱۴ روز
```

- فرانت‌اند **پیش‌ساخته** تحویل می‌شود؛ روی سرور هیچ Node و هیچ کامپایلی وجود ندارد.
- چارت‌ها با uPlot (نه Recharts) — برای تک‌هسته P4.
- نمونه‌برداری پیش‌فرض ۵ ثانیه (قابل تنظیم ۲–۶۰ در API)؛ rollup یک‌دقیقه‌ای؛ پاک‌سازی خودکار بالای ۱۴ روز.

## ۵. چه چیزی در این بسته هست / نیست

**هست (فاز ۳ کامل + بخش‌هایی از ۴–۷):** هسته کامل ۵ بخش بالا، نصب‌کننده systemd، پل sudo محدود، PWA (manifest + SW)، تست‌های pytest (۹ تست)، e2e واقعی.

**نیست — فازهای بعدی (طبق برنامه تاییدشده):**
- فاز ۴: چت استریم crush (`crush server` سوکت پروب)، Providers (کلید Fernet)، Prompts کتابخانه، egress proxy از طریق `socks5://127.0.0.1:10808`
- فاز ۵: ترمینال وب PTY تحت کاربر `nexus-term`
- فاز ۶: چرخه کامل تغییر کانفیگ xray (validate→backup→apply→verify→rollback)
- فاز ۷: TLS اختیاری با `tailscale cert`، vhost nginx روی ۸۰۸۰ (اختیاری)
- فاز ۸: fail2ban + unattended-upgrades (با تایید شما)، تست منابع واقعی و ثبت اعداد در installation-report

## ۶. عیب‌یابی

| نشانه | بررسی |
|---|---|
| سرویس بالا نمی‌آید | `journalctl -u nexus -n 50` |
| لاگ سرویس‌ها خالی | پل sudo نصب نشده (`ls -l /usr/local/bin/nexus-helper`) یا journalctl نیاز به دسترسی دارد |
| AI Assistant «unavailable» | پیام reason در همان کارت را بخوانید — معمولا مسیر crush یا کاربر `--crush-user` اشتباه است |
| WS نارنجی (Polling) | طبیعی است اگر مرورگر WS را نبندد — سیستم به polling واقعی می‌افتد و صادقانه برچسب می‌خورد |
| آپلود خطای 507 | دیسک مقصد پر است — guard ۲۰۰MB عمداً جلوی پر شدن کامل را می‌گیرد |
| ورود قفل | rate limit: ۱۵ دقیقه صبر، یا `systemctl restart nexus` |

## ۷. محتویات بسته

```
nexus/
├── backend/            # FastAPI + adapters + routers + tests (pytest)
├── frontend/           # React source + dist پیش‌ساخته (تولید شده اینجا)
├── install/            # install-nexus.sh · uninstall · nexus.service · nexus-helper · nexus-crush · sudoers
├── wheels/             # وابستگی‌های vendored (نصب آفلاین قطعی)
├── docs/API_CONTRACT.md
└── README.md
nexus-setup/
├── install-prerequisites.sh   # پیش‌نیاز کامل لینوکس خام (پایتون، Node، crush، …)
└── disk-report.sh             # گزارش فقط-خواندنی «۱۰۹ گیگ /home چیست؟» + پیشنهادها
```
