#!/usr/bin/env bash
# One-time VM setup (Ubuntu). Run ON THE VM from the synced code folder:
#   sudo DOMAIN=nw.example.com EMAIL=you@example.com bash deploy/setup_vm.sh
# Prereqs: DNS A record DOMAIN -> VM public IP; Azure NSG allows inbound 80 and 443.
set -euo pipefail
: "${DOMAIN:?set DOMAIN}"; : "${EMAIL:?set EMAIL}"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/nightwatch

apt-get update -y
apt-get install -y nginx certbot python3-certbot-nginx rsync curl

id nightwatch >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin nightwatch
mkdir -p "$APP"
if [ "$SRC" != "$APP" ]; then
  rsync -a --delete --exclude .venv --exclude .git --exclude .env "$SRC"/ "$APP"/
fi
[ -f "$APP/.env" ] || cp "$APP/.env.example" "$APP/.env"
chmod 600 "$APP/.env"

# Python 3.12 via uv (independent of the distro's python)
if ! command -v /usr/local/bin/uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
fi
export UV_PYTHON_INSTALL_DIR=/opt/uv-python
/usr/local/bin/uv venv -q -p 3.12 --allow-existing "$APP/.venv"
/usr/local/bin/uv pip install -q -p "$APP/.venv/bin/python" -r "$APP/requirements.txt"
mkdir -p /opt/uv-python
chown -R nightwatch:nightwatch "$APP" /opt/uv-python

install -m 644 "$APP/deploy/nightwatch.service" /etc/systemd/system/nightwatch.service
systemctl daemon-reload
systemctl enable --now nightwatch
systemctl restart nightwatch

sed "s/DOMAIN/$DOMAIN/g" "$APP/deploy/nginx-nightwatch.conf" > /etc/nginx/sites-available/nightwatch
ln -sf /etc/nginx/sites-available/nightwatch /etc/nginx/sites-enabled/nightwatch
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow 'Nginx Full'; ufw allow OpenSSH
fi

# HTTPS (Let's Encrypt) + HTTP->HTTPS redirect; auto-renew timer is installed by the package.
certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "$EMAIL" --redirect

sleep 1
curl -fsS "https://$DOMAIN/health" && echo "  <- health OK"
