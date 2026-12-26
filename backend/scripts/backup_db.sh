#!/bin/sh
# Compressed PostgreSQL backup with retention pruning (safe for daily cron).
# Usage:
#   ./backend/scripts/backup_db.sh [backup_dir] [retain_days]
# Optional env:
#   COMPOSE_FILE (default: docker-compose.yml)
#   ENV_FILE     (optional: e.g. .env.prod for docker-compose.prod.yml)
#   DB_SERVICE   (default: db)
#   POSTGRES_USER (default: krikbuzz)
#   POSTGRES_DB   (default: krikbuzz)

set -eu

BACKUP_DIR="${1:-./backups}"
RETAIN_DAYS="${2:-7}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
ENV_FILE="${ENV_FILE:-}"
DB_SERVICE="${DB_SERVICE:-db}"
POSTGRES_USER="${POSTGRES_USER:-krikbuzz}"
POSTGRES_DB="${POSTGRES_DB:-krikbuzz}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/krikbuzz_${POSTGRES_DB}_${STAMP}.dump"
TMP_FILE="${OUT_FILE}.partial"

echo "Creating compressed backup: ${OUT_FILE}"
if [ -n "$ENV_FILE" ]; then
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T "$DB_SERVICE" \
    pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-privileges \
    > "$TMP_FILE"
else
  docker compose -f "$COMPOSE_FILE" exec -T "$DB_SERVICE" \
    pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-privileges \
    > "$TMP_FILE"
fi

if [ ! -s "$TMP_FILE" ]; then
  rm -f "$TMP_FILE"
  echo "ERROR: Backup output is empty." >&2
  exit 1
fi

mv "$TMP_FILE" "$OUT_FILE"
echo "Backup verified non-empty ($(wc -c < "$OUT_FILE") bytes): ${OUT_FILE}"

# Prune old backups beyond retention window.
find "$BACKUP_DIR" -maxdepth 1 -name "krikbuzz_${POSTGRES_DB}_*.dump" -type f -mtime +"$RETAIN_DAYS" -delete
echo "Retention cleanup complete (keep ${RETAIN_DAYS} days)."
