#!/bin/sh
# Restore a custom-format pg_dump archive into a target database and run sanity checks.
# Defaults to refusing restoration directly into the primary `krikbuzz` DB unless
# ALLOW_PRIMARY_RESTORE=true is explicitly passed.
#
# Usage:
#   ./backend/scripts/restore_db.sh <dump_file> [target_db]

set -eu

if [ $# -lt 1 ]; then
  echo "Usage: $0 <dump_file> [target_db]" >&2
  exit 1
fi

DUMP_FILE="$1"
TARGET_DB="${2:-krikbuzz_restore_verify}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
ENV_FILE="${ENV_FILE:-}"
DB_SERVICE="${DB_SERVICE:-db}"
POSTGRES_USER="${POSTGRES_USER:-krikbuzz}"
PRIMARY_DB="${POSTGRES_DB:-krikbuzz}"

compose_exec() {
  if [ -n "$ENV_FILE" ]; then
    docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T "$DB_SERVICE" "$@"
  else
    docker compose -f "$COMPOSE_FILE" exec -T "$DB_SERVICE" "$@"
  fi
}

if [ ! -s "$DUMP_FILE" ]; then
  echo "ERROR: Dump file missing or empty: ${DUMP_FILE}" >&2
  exit 1
fi

if [ "$TARGET_DB" = "$PRIMARY_DB" ] && [ "${ALLOW_PRIMARY_RESTORE:-false}" != "true" ]; then
  echo "ERROR: Refusing to overwrite primary DB '${PRIMARY_DB}' without ALLOW_PRIMARY_RESTORE=true." >&2
  exit 1
fi

echo "Recreating target database '${TARGET_DB}'..."
compose_exec \
  psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${TARGET_DB}' AND pid <> pg_backend_pid();" \
  -c "DROP DATABASE IF EXISTS \"${TARGET_DB}\";" \
  -c "CREATE DATABASE \"${TARGET_DB}\" OWNER \"${POSTGRES_USER}\";"

echo "Restoring '${DUMP_FILE}' into '${TARGET_DB}'..."
compose_exec \
  pg_restore -U "$POSTGRES_USER" -d "$TARGET_DB" --no-owner --no-privileges --exit-on-error \
  < "$DUMP_FILE"

echo "Running restore sanity checks..."
compose_exec \
  psql -U "$POSTGRES_USER" -d "$TARGET_DB" -v ON_ERROR_STOP=1 \
  -c "SELECT version_num AS alembic_revision FROM alembic_version;" \
  -c "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name;" \
  -c "SELECT id, current_cycle, current_seq FROM matches;"

echo "Restore verification succeeded on '${TARGET_DB}'."
