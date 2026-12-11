#!/bin/bash
# Prepare the 同频 Campus server (Ubuntu 24.04 LTS). Runs on the VM as root; safe to run again.
# Copy this folder to the server and run: sudo SAMEWAVE_DOMAIN=example.org SAMEWAVE_REDIRECTS="www.example.org" bash setup.sh
# It never prints secrets: the database password and app keys go only into /etc/samewave/samewave.env.
set -euo pipefail

DOMAIN="${SAMEWAVE_DOMAIN:?Set SAMEWAVE_DOMAIN to the site address}"
# Names that redirect to $DOMAIN (comma and space separated), for example "www.$DOMAIN, <Azure name>".
REDIRECTS="${SAMEWAVE_REDIRECTS:?Set SAMEWAVE_REDIRECTS to the names that redirect to the site address}"
HERE="$(cd "$(dirname "$0")" && pwd)"
APP_USER=samewave
APP_HOME=/srv/samewave
RUNTIME_DIR=$APP_HOME/shared/runtime
ENV_DIR=/etc/samewave
ENV_FILE=$ENV_DIR/samewave.env
DB_NAME=samewave
DB_USER=samewave

step() { printf '\n== %s ==\n' "$*"; }
[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo)."; exit 1; }
export DEBIAN_FRONTEND=noninteractive

step "System updates and packages"
apt-get update -q
apt-get -y -q -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold upgrade
apt-get -y -q install postgresql python3-venv ufw unattended-upgrades curl gnupg ffmpeg \
  debian-keyring debian-archive-keyring apt-transport-https
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

step "Caddy (official package repository)"
if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' -o /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get -y -q install caddy
fi
caddy version

step "Swap file (2 GB) for the 1 GiB VM"
if [ -z "$(swapon --show=NAME --noheadings | grep -x /swapfile || true)" ]; then
  [ -f /swapfile ] || fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
fi
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
echo 'vm.swappiness=10' > /etc/sysctl.d/90-samewave.conf
sysctl -q -p /etc/sysctl.d/90-samewave.conf
swapon --show

step "SSH: keys only, no root login"
# sshd uses the first value it reads, so this file must sort before 50-cloud-init.conf.
cat > /etc/ssh/sshd_config.d/01-samewave.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
sshd -t
systemctl reload-or-restart ssh
sshd -T | grep -Ei '^(passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '

step "Firewall on the VM: ports 22, 80 and 443 only"
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw allow 22/tcp >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null
ufw status verbose | sed -n '1,20p'

step "App user and folders"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --home-dir "$APP_HOME" --shell /usr/sbin/nologin "$APP_USER"
install -d -o "$APP_USER" -g "$APP_USER" -m 750 "$APP_HOME" "$APP_HOME/releases" "$APP_HOME/shared" "$RUNTIME_DIR"
install -d -o "$APP_USER" -g "$APP_USER" -m 700 "$RUNTIME_DIR/django-campus"
install -d -o "$APP_USER" -g "$APP_USER" -m 750 "$RUNTIME_DIR/django-static"
# Caddy reads the static files and talks to gunicorn's socket through the samewave group;
# private photos in django-campus stay readable by samewave only.
usermod -aG "$APP_USER" caddy
ls -ld "$APP_HOME" "$APP_HOME/releases" "$RUNTIME_DIR" "$RUNTIME_DIR/django-campus" "$RUNTIME_DIR/django-static"

step "PostgreSQL: small-server settings, listening on this machine only"
PG_DIR=""
for conf in /etc/postgresql/*/main/postgresql.conf; do PG_DIR="$(dirname "$conf")"; done
[ -d "$PG_DIR/conf.d" ] || { echo "PostgreSQL configuration folder not found."; exit 1; }
cat > "$PG_DIR/conf.d/90-samewave.conf" <<'EOF'
# 同频 Campus on a 1 GiB VM: keep PostgreSQL small.
listen_addresses = 'localhost'
max_connections = 30
shared_buffers = 64MB
effective_cache_size = 256MB
work_mem = 4MB
maintenance_work_mem = 32MB
EOF
systemctl restart postgresql
sudo -u postgres psql -tAc 'SHOW server_version;'

step "Database, database user and app settings"
install -d -o root -g "$APP_USER" -m 750 "$ENV_DIR"
if [ -f "$ENV_FILE" ]; then
  echo "$ENV_FILE already exists; keeping the existing database password and keys."
else
  DB_PASSWORD="$(openssl rand -hex 24)"
  if [ "$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'")" = "1" ]; then
    sudo -u postgres psql -q -v ON_ERROR_STOP=1 <<SQL
ALTER ROLE $DB_USER WITH LOGIN PASSWORD '$DB_PASSWORD';
SQL
  else
    sudo -u postgres psql -q -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE $DB_USER WITH LOGIN PASSWORD '$DB_PASSWORD';
SQL
  fi
  if [ "$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'")" != "1" ]; then
    sudo -u postgres createdb --owner "$DB_USER" "$DB_NAME"
  fi
  PROFILE_KEY="$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
  umask 027
  cat > "$ENV_FILE" <<EOF
# 同频 Campus production settings. Readable by root and the samewave group only. Never commit or share.
# Losing PROFILE_ENCRYPTION_KEY or STUDENT_HASH_KEY makes encrypted data unreadable: keep a private copy.
DJANGO_ENV=production
DJANGO_SECRET_KEY=$(openssl rand -hex 32)
DJANGO_ALLOWED_HOSTS=$DOMAIN
DJANGO_DATABASE_URL=postgresql://$DB_USER:$DB_PASSWORD@127.0.0.1:5432/$DB_NAME
DJANGO_BEHIND_PROXY=1
DJANGO_RUNTIME_DIR=$RUNTIME_DIR
PROFILE_ENCRYPTION_KEY=$PROFILE_KEY
STUDENT_HASH_KEY=$(openssl rand -hex 32)
ALLOWED_EMAIL_DOMAINS=nottingham.edu.my
MINIMUM_AGE=18
VERIFICATION_POLICY=nottingham-email-and-owner-review
# Email is switched on in Step 3 (Azure email first, Gmail SMTP as fallback).
MAIL_MODE=disabled
EOF
  umask 022
  unset DB_PASSWORD PROFILE_KEY
fi
chown root:"$APP_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"
ls -l "$ENV_FILE"
echo "Setting names (values hidden):"
sed -n 's/^\([A-Z_][A-Z_]*\)=.*/  \1/p' "$ENV_FILE"

step "App service (started by the first deploy) and Caddy"
install -m 644 "$HERE/samewave.service" /etc/systemd/system/samewave.service
install -m 644 "$HERE/samewave-video.service" /etc/systemd/system/samewave-video.service
systemctl daemon-reload
systemctl enable samewave.service samewave-video.service >/dev/null
sed -e "s/__REDIRECT_HOSTS__/$REDIRECTS/g" -e "s/__DOMAIN__/$DOMAIN/g" "$HERE/Caddyfile" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
systemctl enable caddy >/dev/null
systemctl restart caddy
systemctl is-active caddy postgresql

step "Memory"
free -m

if [ -f /var/run/reboot-required ]; then echo 'Note: updates need a reboot; it will be done after the first deploy.'; fi
printf '\nServer setup finished. The site shows the "updating" page until the first deploy.\n'
