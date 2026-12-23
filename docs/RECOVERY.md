# NEXUS — Recovery & Rollback Procedures

## 1. If NEXUS is down

```bash
sudo systemctl status nexus
sudo journalctl -u nexus -n 80 --no-pager
sudo systemctl restart nexus
curl -s http://127.0.0.1:8787/api/health
```

If it still fails, roll the code back (§2). SSH (`ssh.service`) and Tailscale are
independent of NEXUS: both remain usable for recovery.

## 2. Code rollback (previous version kept beside the new one)

```bash
sudo systemctl stop nexus
sudo mv /opt/nexus/backend/app       /opt/nexus/backend/app.v1-failed
sudo mv /opt/nexus/backend/app.old   /opt/nexus/backend/app
sudo mv /opt/nexus/frontend/dist     /opt/nexus/frontend/dist.v1-failed
sudo mv /opt/nexus/frontend/dist.old /opt/nexus/frontend/dist
sudo systemctl start nexus
```

Or from the archive created during deployment:

```bash
sudo tar -xzf /opt/nexus/backups/pre-v1.0-<stamp>.tar.gz -C /opt/nexus
sudo chown -R nexus:nexus /opt/nexus/backend/app /opt/nexus/frontend/dist
sudo systemctl restart nexus
```

## 3. Database rollback

```bash
sudo systemctl stop nexus
sudo cp /var/lib/nexus/nexus.db /var/lib/nexus/nexus.db.failed
sudo install -o nexus -g nexus -m 640 \
     /var/lib/nexus/backups/nexus-db-<stamp>.db /var/lib/nexus/nexus.db
sudo rm -f /var/lib/nexus/nexus.db-wal /var/lib/nexus/nexus.db-shm
sudo systemctl start nexus
```

The schema is additive (`db.py` runs `ALTER TABLE ... ADD COLUMN` only when a
column is missing), so an older database opens cleanly under v1.0.

## 4. Restore a UI-created backup

```bash
sudo systemctl stop nexus
cd /tmp && sudo tar -xzf /var/lib/nexus/backups/nexus-backup-<ts>.tar.gz
sudo install -o nexus -g nexus -m 640 /tmp/nexus.db /var/lib/nexus/nexus.db
sudo rm -f /var/lib/nexus/nexus.db-wal /var/lib/nexus/nexus.db-shm
sudo systemctl start nexus
```

## 5. Helper (root bridge) problems

```bash
sudo bash -n /usr/local/bin/nexus-helper          # syntax
sudo cat /etc/sudoers.d/nexus                     # exactly two NOPASSWD lines
sudo -u nexus sudo -n /usr/local/bin/nexus-helper systemctl-list | head
cat /var/log/nexus-helper.log | tail -40
sudo visudo -c                                    # sudoers validity
```

The helper only ever runs fixed subcommands; if it is missing, NEXUS reports
privileged operations as unavailable rather than silently escalating.

## 6. Re-enable the old path

Cockpit was left installed and enabled. If you need it during an incident:

```bash
sudo systemctl start cockpit.socket
# https://192.168.1.200:9090  (or https://100.124.107.122:9090)
```

## 7. Full removal of NEXUS (only if you decide to)

```bash
sudo systemctl disable --now nexus
sudo rm -rf /opt/nexus /var/lib/nexus /etc/nexus
sudo rm -f /usr/local/bin/nexus-helper /usr/local/bin/nexus-crush \
           /usr/local/bin/nexus-crush.real /etc/sudoers.d/nexus
sudo systemctl daemon-reload
```

This never touches Jellyfin, media, Samba, xray, nginx or Tailscale.
Keep a copy of `/var/lib/nexus/nexus.db` if you want the audit history.

## 8. After a host reboot

All units are enabled; verify:

```bash
systemctl is-active nexus jellyfin ssh tailscaled
tailscale status | head -3
curl -s http://127.0.0.1:8787/api/health
```

`/var/lib/nexus/nexus.db-wal` is recovered automatically by SQLite.
