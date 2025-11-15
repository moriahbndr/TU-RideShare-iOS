# TURServer Raspberry Pi Deployment Log

This file captures the status, issues encountered, and next steps for hosting `turideserver.duckdns.org` on the Raspberry Pi.

## Progress to Date

1. **Code + Packaging**
   - Packaged the Node/Express server into `TURServer-package.tar.gz` and transferred it to the Pi.
   - Extracted to `/opt/turserver` and ran `npm install --production`.

2. **DuckDNS + DNS Updates**
   - Claimed `turideserver.duckdns.org`.
   - Created `~/duckdns/duck.sh` with token `2589d910-f41d-4845-acb7-f90086c486f4`.
   - Added cron entry `*/5 * * * * ~/duckdns/duck.sh >/dev/null 2>&1`.
   - `~/duckdns/duck.log` shows `OK`, and `dig turideserver.duckdns.org` resolves to the current WAN IP.

3. **Networking**
   - Reserved the Pi’s LAN IP via the Eero app.
   - Added Eero port forwards for TCP 80 and 443 → Pi IP.

4. **Nginx Reverse Proxy**
   - Installed Nginx, created `/etc/nginx/sites-available/turserver`, and linked it in `sites-enabled`.
   - Config proxies `turideserver.duckdns.org` → `http://127.0.0.1:3000`.
   - `sudo nginx -t` succeeds; Nginx reloads cleanly.

5. **Node Service**
   - Installed `/etc/systemd/system/turserver.service` pointing at `/opt/turserver`.
   - `sudo systemctl enable --now turserver` → service active, logs available via `journalctl -u turserver -f`.

6. **Firewall**
   - Installed/Configured UFW: allowed OpenSSH + `Nginx Full`, then enabled firewall.

## Outstanding Issues

| Area | Current Status |
|------|----------------|
| TLS Certificates | `sudo certbot --nginx -d turideserver.duckdns.org` reports “another instance running”. `/etc/letsencrypt/` is missing, so HTTPS cannot start yet. |
| External HTTPS test | `curl https://turideserver.duckdns.org/users` currently fails (cert files unavailable). |

## Next Steps

1. **Clear stuck certbot process**
   - Reboot Pi (`sudo reboot`) OR run `ps aux | grep certbot` / `sudo pkill -f certbot`.

2. **Obtain Let’s Encrypt cert**
   - After ensuring no certbot is running, execute:
     ```
     sudo certbot --nginx -d turideserver.duckdns.org
     ```
   - Verify `/etc/letsencrypt/live/turideserver.duckdns.org/` now contains `fullchain.pem` and `privkey.pem`.

3. **Reload Nginx**
   - `sudo nginx -t`
   - `sudo systemctl reload nginx`

4. **Validate externally**
   - From off-site network: `curl -i https://turideserver.duckdns.org/health`
   - Confirm API responses instead of Nginx 404s.

5. **Monitor**
   - `journalctl -u turserver -f` for Node logs.
   - `sudo tail -f /var/log/nginx/access.log` for inbound traffic.

7. **Static IP + router alignment (2025-11-11)**
   - Reserved the Pi at `192.168.5.21` inside the eero app and mirrored the same address in `/etc/dhcpcd.conf`.
   - Updated all port forwards (22/80/443) to the new reservation so nginx/SSH receive traffic again.
   - Noted that eero lacks hairpin NAT; local Macs/iOS devices must use `/etc/hosts` or the LAN IP directly when testing HTTPS.

Document updated: 2025-11-11.
