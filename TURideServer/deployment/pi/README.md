# Raspberry Pi Deployment Guide

This guide walks through installing and running TURServer on a Raspberry Pi so it starts automatically at boot and can be accessed from the public internet.

## 1. Prerequisites

1. Raspberry Pi running the latest Raspberry Pi OS (Bookworm recommended) with SSH access.
2. A domain or dynamic DNS hostname you can point at your home IP (e.g., DuckDNS, No-IP, or Cloudflare).
3. Router access to forward external ports 80/443 to the Pi.

## 2. Copy the packaged server to the Pi

1. From your laptop, copy `TURServer-package.tar.gz` (generated in the project root) to the Pi:

   ```bash
   scp TURServer-package.tar.gz pi@<pi-host>:/tmp/
   ```

2. SSH into the Pi and extract to `/opt/turserver`:

   ```bash
   ssh pi@<pi-host>
   sudo mkdir -p /opt/turserver
   sudo tar -xzf /tmp/TURServer-package.tar.gz -C /opt/turserver
   sudo chown -R pi:pi /opt/turserver
   ```

## 3. Install runtime dependencies

```bash
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt update
sudo apt install -y nodejs git ufw nginx
cd /opt/turserver
npm install --production
```

## 4. Configure systemd service (auto-start)

1. Copy the service template:

   ```bash
   sudo cp /opt/turserver/deployment/pi/turserver.service /etc/systemd/system/turserver.service
   sudo nano /etc/systemd/system/turserver.service
   ```

   Update `User`/`WorkingDirectory` if you deploy somewhere other than `/opt/turserver`.

2. Enable and start the service:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable turserver
   sudo systemctl start turserver
   sudo systemctl status turserver
   ```

   Logs stream via `journalctl -u turserver -f`.

## 5. Secure public access

1. **Reverse proxy + TLS**
   - Create an Nginx site (example `/etc/nginx/sites-available/turserver`):

     ```nginx
     server {
       listen 80;
       server_name your.domain.com;

       location / {
         proxy_pass http://127.0.0.1:3000;
         proxy_http_version 1.1;
         proxy_set_header Upgrade $http_upgrade;
         proxy_set_header Connection "upgrade";
         proxy_set_header Host $host;
       }
     }
     ```

   - Enable it: `sudo ln -s /etc/nginx/sites-available/turserver /etc/nginx/sites-enabled/`
   - Request TLS certs: `sudo certbot --nginx -d your.domain.com`

2. **Firewall**
   ```bash
   sudo ufw allow OpenSSH
   sudo ufw allow 'Nginx Full'   # opens 80/443
   sudo ufw enable
   ```

3. **Router port forwarding**
   - Forward external ports 80 and 443 to the Pi’s local IP.

## 6. Optional hardening

- Disable SSH password login (`/etc/ssh/sshd_config`: `PasswordAuthentication no`) and use SSH keys.
- Run `sudo apt install fail2ban` to throttle brute-force attempts.
- Schedule automatic OS updates (`sudo apt install unattended-upgrades`).
- Back up `/opt/turserver` and `/etc/systemd/system/turserver.service`.

## 7. Updating the server

1. Copy a new `TURServer-package.tar.gz` to the Pi.
2. Stop the service: `sudo systemctl stop turserver`
3. Extract over `/opt/turserver` (or to a new directory, then swap symlink).
4. Run `npm install --production`.
5. Start the service: `sudo systemctl start turserver`.
