#!/bin/sh
# Restores an encrypted backup over the current database after explicit confirmation.
# Usage: sh scripts/restore.sh junin-backup-YYYYMMDDTHHMMSSZ.jbk   (file inside the backups volume)
#        sh scripts/restore.sh ./caminho/no/host/junin-backup-....jbk  (copied in first, with its manifest)
set -eu
cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-docker compose}"
export MSYS_NO_PATHCONV=1 # Git Bash on Windows: keep container paths like /backups untouched

[ $# -eq 1 ] || { echo "Uso: make restore FILE=junin-backup-....jbk" >&2; exit 2; }
SRC="$1"
NAME="$(basename "$SRC")"
case "$NAME" in junin-backup-*.jbk) ;; *) echo "Invalid backup file: $NAME" >&2; exit 2 ;; esac

if [ -f "$SRC" ]; then
  MANIFEST="$(dirname "$SRC")/${NAME%.jbk}.manifest.json"
  [ -f "$MANIFEST" ] || { echo "Manifest not found next to the file ($MANIFEST)." >&2; exit 2; }
  $COMPOSE cp "$SRC" "api:/backups/$NAME"
  $COMPOSE cp "$MANIFEST" "api:/backups/${NAME%.jbk}.manifest.json"
fi

echo "WARNING: restoring REPLACES the current Junin data with the contents of $NAME."
echo "A safety backup of the current state is taken first."
printf 'Type RESTORE to continue: '
read -r answer
[ "$answer" = "RESTORE" ] || { echo "Cancelled."; exit 1; }

echo "1/4 Safety backup of the current state..."
$COMPOSE exec -T api junin backup
echo "2/4 Stopping services that write to the database..."
$COMPOSE stop caddy api worker beat dispatcher
on_fail() {
  echo "" >&2
  echo "RESTORE FAILED. Services stay stopped so they do not serve a database in an uncertain state." >&2
  echo "- If the error happened before pg_restore (file/checksum/key), nothing changed: 'make up' brings everything back." >&2
  echo "- Otherwise, restore the safety backup created in step 1 (see 'make backups')." >&2
}
trap on_fail EXIT
echo "3/4 Restoring (checksum, migrations, tombstones and counts)..."
$COMPOSE run --rm --no-deps -T migrate junin restore "/backups/$NAME" --yes
trap - EXIT
echo "4/4 Starting the services again..."
$COMPOSE up -d --wait
echo "Restore complete. Check the dashboard and 'make status'."
