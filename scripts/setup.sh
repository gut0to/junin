#!/bin/sh
# Generates a local .env with strong random secrets. Never overwrites an existing .env.
# Usage: sh scripts/setup.sh                 -> local use (http://localhost:8080)
#        sh scripts/setup.sh junin.example.com -> production on that domain (automatic HTTPS)
set -eu
cd "$(dirname "$0")/.."

if [ -e .env ]; then
  echo "A .env already exists; nothing was changed. To start over, move the current file out of the project."
  exit 0
fi
command -v openssl >/dev/null 2>&1 || { echo "openssl is required to generate the secrets." >&2; exit 1; }

DOMAIN="${1:-${JUNIN_DOMAIN:-}}"
rand_url() { openssl rand -base64 "$1" | tr '+/' '-_' | tr -d '=\n'; }

umask 077
tmp=".env.tmp.$$"
trap 'rm -f "$tmp"' EXIT

set_kv() { # key value
  awk -v k="$1" -v v="$2" 'BEGIN{FS=OFS="="} $1==k {print k "=" v; next} {print}' "$tmp" > "$tmp.n" && mv "$tmp.n" "$tmp"
}

cp .env.example "$tmp"
set_kv POSTGRES_PASSWORD "$(openssl rand -hex 24)"
set_kv SESSION_SECRET "$(rand_url 48)"
set_kv CSRF_SECRET "$(rand_url 48)"
set_kv DATA_ENCRYPTION_KEY "$(rand_url 32)"
set_kv BACKUP_ENCRYPTION_KEY "$(rand_url 32)"
set_kv WA_SERVICE_TOKEN "$(rand_url 48)"
set_kv WA_HMAC_KEY "$(rand_url 48)"

if [ -n "$DOMAIN" ]; then
  case "$DOMAIN" in *[!A-Za-z0-9.-]*) echo "Invalid domain: use the bare name, e.g. junin.example.com" >&2; exit 1 ;; esac
  set_kv APP_ENV production
  set_kv APP_BASE_URL "https://$DOMAIN"
  set_kv ALLOWED_ORIGINS "https://$DOMAIN"
  set_kv SITE_ADDRESS "$DOMAIN"
  set_kv HTTP_BIND "0.0.0.0:80"
  set_kv HTTPS_BIND "0.0.0.0:443"
fi

mv "$tmp" .env
chmod 600 .env
trap - EXIT
echo ".env created with fresh secrets (mode 600)."
echo "IMPORTANT: keep a copy of DATA_ENCRYPTION_KEY and BACKUP_ENCRYPTION_KEY off this server."
if [ -n "$DOMAIN" ]; then
  echo "Production mode for https://$DOMAIN: point DNS at this server before 'make up'."
else
  echo "Local mode: after 'make up', open http://localhost:8080"
fi
