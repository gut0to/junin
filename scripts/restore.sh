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
case "$NAME" in junin-backup-*.jbk) ;; *) echo "Arquivo de backup inválido: $NAME" >&2; exit 2 ;; esac

if [ -f "$SRC" ]; then
  MANIFEST="$(dirname "$SRC")/${NAME%.jbk}.manifest.json"
  [ -f "$MANIFEST" ] || { echo "Manifesto não encontrado ao lado do arquivo ($MANIFEST)." >&2; exit 2; }
  $COMPOSE cp "$SRC" "api:/backups/$NAME"
  $COMPOSE cp "$MANIFEST" "api:/backups/${NAME%.jbk}.manifest.json"
fi

echo "ATENÇÃO: a restauração SUBSTITUI os dados atuais do Junin pelo conteúdo de $NAME."
echo "Antes disso será feito um backup de segurança do estado atual."
printf 'Digite RESTAURAR para continuar: '
read -r answer
[ "$answer" = "RESTAURAR" ] || { echo "Cancelado."; exit 1; }

echo "1/4 Backup de segurança do estado atual..."
$COMPOSE exec -T api junin backup
echo "2/4 Parando serviços que escrevem no banco..."
$COMPOSE stop caddy api worker beat dispatcher
on_fail() {
  echo "" >&2
  echo "A RESTAURAÇÃO FALHOU. Os serviços continuam parados para não servir um banco em estado incerto." >&2
  echo "- Se o erro ocorreu antes do pg_restore (arquivo/checksum/chave), nada mudou: 'make up' religa tudo." >&2
  echo "- Caso contrário, restaure o backup de segurança criado no passo 1 (veja 'make backups')." >&2
}
trap on_fail EXIT
echo "3/4 Restaurando (checksum, migrações, tombstones e contagens)..."
$COMPOSE run --rm --no-deps -T migrate junin restore "/backups/$NAME" --yes
trap - EXIT
echo "4/4 Subindo os serviços novamente..."
$COMPOSE up -d --wait
echo "Restauração concluída. Confira o painel e 'make status'."
