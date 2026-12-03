#!/bin/sh
# One-command install for Linux/macOS: secrets, build, start, owner account, browser.
# Usage:  sh install.sh                     -> local (http://localhost:8080)
#         sh install.sh junin.example.com   -> production on that domain (automatic HTTPS)
# Safe to run again: it never overwrites .env or existing data.
set -eu
cd "$(dirname "$0")"

step() { printf '\n==> %s\n' "$1"; }
fail() { printf '\n%s\n' "$1" >&2; exit 1; }

step "Checking Docker"
command -v docker >/dev/null 2>&1 || fail "Docker was not found. Install Docker Engine or Docker Desktop (https://docs.docker.com/get-docker/), then run this again."
docker info >/dev/null 2>&1 || fail "Docker is installed but not running (or your user cannot use it). Start Docker, then run this again."
docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is required: https://docs.docker.com/compose/install/"

step "Creating .env with fresh secrets (kept if it already exists)"
sh scripts/setup.sh "${1:-}"

step "Building and starting Junin (the first run downloads images and can take several minutes)"
docker compose up -d --build --wait || fail "Junin did not start. See what failed with: docker compose logs --tail=100"

step "Owner account"
set +e
docker compose exec -T api junin has-owner
code=$?
set -e
if [ "$code" -eq 3 ]; then
  echo "Create your login (the password is typed here and never shown):"
  docker compose exec api junin create-owner || fail "The owner was not created. Run again: docker compose exec api junin create-owner"
elif [ "$code" -ne 0 ]; then
  fail "Could not check the owner account. See: docker compose logs api --tail=100"
else
  echo "An owner already exists; keeping it."
fi

url=$(sed -n 's/^APP_BASE_URL=//p' .env | head -n 1)
url=${url:-http://localhost:8080}
step "Done: $url"
echo "Next, in the app: Ajustes > Integrações > Conectar WhatsApp (read the QR) and, if you want AI, paste a key there."
if command -v xdg-open >/dev/null 2>&1; then xdg-open "$url" >/dev/null 2>&1 || echo "Open $url in your browser."
elif command -v open >/dev/null 2>&1; then open "$url" >/dev/null 2>&1 || echo "Open $url in your browser."
else echo "Open $url in your browser."
fi
