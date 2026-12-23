#!/bin/sh
set -eu

echo "Running Alembic database migrations..."
alembic upgrade head

echo "Starting Krikbuzz Live API..."
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --workers 1 \
  --ws-ping-interval 20 \
  --ws-ping-timeout 20 \
  --proxy-headers
