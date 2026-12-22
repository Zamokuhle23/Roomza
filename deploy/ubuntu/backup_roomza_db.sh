#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$HOME/Roomza/backend"
BACKUP_DIR="$HOME/roomza-backups"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

set -a
# shellcheck disable=SC1091
source "$APP_DIR/.env"
set +a

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR/roomza-$STAMP.dump"
PGPASSWORD="$POSTGRES_PASSWORD" pg_dump \
  --host="$POSTGRES_HOST" \
  --port="$POSTGRES_PORT" \
  --username="$POSTGRES_USER" \
  --dbname="$POSTGRES_DB" \
  --format=custom \
  --no-owner \
  --file="$OUT"
chmod 600 "$OUT"
pg_restore --list "$OUT" >/dev/null
find "$BACKUP_DIR" -type f -name 'roomza-*.dump' -mtime +14 -delete
echo "ROOMZA_BACKUP_OK $OUT"
