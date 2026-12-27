#!/usr/bin/env bash
# Production release & automatic rollback script for Krikbuzz Live (single Azure VM).
#
# Guarantees:
# - Frontend releases are atomic symlink swaps under ./web/current (ZERO Caddy recreation).
# - Backend changes tag previous image `krikbuzz-live-api:prev` before replacing `api`.
#   (Single-worker InMemoryBroker architecture means backend restarts incur a brief ~4-6s
#    reconnect window until G1 Redis Pub/Sub is implemented; DB and Caddy stay running.)
# - PostgreSQL volumes and data are NEVER deleted or downgraded destructively.
# - Any health/smoke failure triggers automatic rollback to previous frontend symlink and
#   (if backend was updated) previous backend Docker image, followed by rollback verification.
#
# Usage (run on VM inside /opt/krikbuzz-live):
#   bash deploy/deploy_production.sh \
#     --sha <7-40 hex> \
#     --frontend-tar /tmp/frontend_dist.tar.gz \
#     [--backend-changed true|false] \
#     [--caddy-changed true|false]

set -euo pipefail

APP_DIR="${APP_DIR:-/opt/krikbuzz-live}"
COMPOSE_FILES=(-f docker-compose.prod.yml -f deploy/docker-compose.azure.yml --env-file .env.prod)
KEEP_RELEASES="${KEEP_RELEASES:-5}"
PRIMARY_URL="${PRIMARY_URL:-https://krikbuzz-live.afsarai.xyz}"
FALLBACK_URL="${FALLBACK_URL:-https://krikbuzz-live-api.eastasia.cloudapp.azure.com}"

DEPLOY_SHA=""
FRONTEND_TAR=""
BACKEND_CHANGED="auto"
CADDY_CHANGED="false"
SKIP_SMOKE="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --sha) DEPLOY_SHA="$2"; shift 2 ;;
    --frontend-tar) FRONTEND_TAR="$2"; shift 2 ;;
    --backend-changed) BACKEND_CHANGED="$2"; shift 2 ;;
    --caddy-changed) CADDY_CHANGED="$2"; shift 2 ;;
    --skip-smoke) SKIP_SMOKE="true"; shift 1 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ ! "$DEPLOY_SHA" =~ ^[0-9a-f]{7,40}$ ]]; then
  echo "ERROR: --sha must be a 7-40 char lowercase hex commit SHA (got '$DEPLOY_SHA')." >&2
  exit 2
fi
SHORT_SHA="${DEPLOY_SHA:0:7}"

cd "$APP_DIR"

# Serialize concurrent deploys on the host itself as well as via GitHub Actions concurrency.
exec 9>"$APP_DIR/.deploy.lock"
if ! flock -n 9; then
  echo "ERROR: Another deployment is already running (lock held)." >&2
  exit 1
fi

PREV_SHA="$(cat "$APP_DIR/DEPLOYED_COMMIT" 2>/dev/null || echo "unknown")"
PREV_RELEASE="$(readlink -f "$APP_DIR/web/current" 2>/dev/null || echo "")"
BACKEND_SWAPPED="false"
FRONTEND_SWAPPED="false"
NEW_RELEASE=""

rollback() {
  local rc=$?
  if [[ "$rc" -eq 0 ]]; then
    return 0
  fi
  echo "=== DEPLOY FAILED (exit=$rc) — STARTING AUTOMATIC ROLLBACK ===" >&2

  if [[ "$FRONTEND_SWAPPED" == "true" && -n "$PREV_RELEASE" && -d "$PREV_RELEASE" ]]; then
    echo "Rolling back frontend symlink -> $PREV_RELEASE" >&2
    local rel_target
    rel_target="releases/$(basename "$PREV_RELEASE")"
    ln -sfn "$rel_target" "$APP_DIR/web/current.rollback"
    mv -Tf "$APP_DIR/web/current.rollback" "$APP_DIR/web/current"
  fi

  if [[ "$BACKEND_SWAPPED" == "true" ]] && docker image inspect krikbuzz-live-api:prev >/dev/null 2>&1; then
    echo "Rolling back backend image krikbuzz-live-api:prev -> latest" >&2
    docker tag krikbuzz-live-api:prev krikbuzz-live-api:latest
    docker compose "${COMPOSE_FILES[@]}" up -d --no-deps --no-build api || true
    for i in $(seq 1 25); do
      st="$(docker inspect -f '{{.State.Health.Status}}' krikbuzz-api 2>/dev/null || echo starting)"
      if [[ "$st" == "healthy" ]]; then
        echo "Rollback API healthy (attempt $i)." >&2
        break
      fi
      sleep 2
    done
  fi

  if [[ "$PREV_SHA" != "unknown" ]]; then
    echo "$PREV_SHA" > "$APP_DIR/DEPLOYED_COMMIT"
  fi

  if [[ "$SKIP_SMOKE" != "true" && -f "$APP_DIR/deploy/smoke_test.py" ]]; then
    echo "Verifying rollback health..." >&2
    docker exec -i krikbuzz-api python - --urls "$PRIMARY_URL" "$FALLBACK_URL" < "$APP_DIR/deploy/smoke_test.py" || \
      echo "WARNING: Rollback smoke test failed; manual investigation required." >&2
  fi
  echo "=== ROLLBACK COMPLETE (restored commit=$PREV_SHA) ===" >&2
  exit "$rc"
}
trap rollback EXIT

echo "=== DEPLOY START: prev=$PREV_SHA -> target=$SHORT_SHA (backend=$BACKEND_CHANGED caddy=$CADDY_CHANGED) ==="

mkdir -p "$APP_DIR/web/releases"

# 1. Stage and validate new frontend release BEFORE switching traffic.
if [[ -n "$FRONTEND_TAR" ]]; then
  if [[ ! -f "$FRONTEND_TAR" ]]; then
    echo "ERROR: Frontend tarball not found: $FRONTEND_TAR" >&2
    exit 1
  fi
  TS="$(date -u +%Y%m%dT%H%M%SZ)"
  NEW_RELEASE="$APP_DIR/web/releases/${TS}_${SHORT_SHA}"
  mkdir -p "$NEW_RELEASE"
  tar -xzf "$FRONTEND_TAR" -C "$NEW_RELEASE"

  if [[ ! -s "$NEW_RELEASE/index.html" ]]; then
    echo "ERROR: Staged frontend release missing index.html" >&2
    exit 1
  fi
  mapfile -t ASSETS < <(grep -oE 'assets/[^"'\'']+' "$NEW_RELEASE/index.html" | sort -u)
  if [[ "${#ASSETS[@]}" -eq 0 ]]; then
    echo "ERROR: index.html references zero /assets/* bundles" >&2
    exit 1
  fi
  for a in "${ASSETS[@]}"; do
    if [[ ! -s "$NEW_RELEASE/$a" ]]; then
      echo "ERROR: Referenced asset missing from release: $a" >&2
      exit 1
    fi
  done
  echo "Validated staged frontend release: $NEW_RELEASE (${#ASSETS[@]} assets)"
fi

# 2. If backend changed, build candidate image FIRST while old API stays healthy!
if [[ "$BACKEND_CHANGED" == "auto" ]]; then
  if [[ "$PREV_SHA" == "$SHORT_SHA" ]]; then
    BACKEND_CHANGED="false"
  else
    BACKEND_CHANGED="true"
  fi
fi

if [[ "$BACKEND_CHANGED" == "true" ]]; then
  echo "Building candidate backend image krikbuzz-live-api:$SHORT_SHA (active container stays up)..."
  docker build -t "krikbuzz-live-api:$SHORT_SHA" "$APP_DIR/backend"
  if docker image inspect krikbuzz-live-api:latest >/dev/null 2>&1; then
    docker tag krikbuzz-live-api:latest krikbuzz-live-api:prev
    echo "Preserved rollback backend image as krikbuzz-live-api:prev"
  fi
fi

# 3. Graceful Caddy config reload only if Caddyfile actually changed (never recreates unless needed).
if [[ "$CADDY_CHANGED" == "true" ]]; then
  echo "Validating and reloading Caddyfile..."
  docker exec krikbuzz-caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
  docker exec krikbuzz-caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
fi

# 4. Atomic zero-downtime frontend symlink swap (NO Caddy recreation!).
if [[ -n "$NEW_RELEASE" ]]; then
  ln -sfn "releases/$(basename "$NEW_RELEASE")" "$APP_DIR/web/current.next"
  mv -Tf "$APP_DIR/web/current.next" "$APP_DIR/web/current"
  FRONTEND_SWAPPED="true"
  echo "Atomically switched web/current -> releases/$(basename "$NEW_RELEASE")"
fi

# 5. Swap backend container only when backend changed (minimal single-worker restart window).
if [[ "$BACKEND_CHANGED" == "true" ]]; then
  echo "Switching krikbuzz-api to krikbuzz-live-api:$SHORT_SHA..."
  docker tag "krikbuzz-live-api:$SHORT_SHA" krikbuzz-live-api:latest
  BACKEND_SWAPPED="true"
  docker compose "${COMPOSE_FILES[@]}" up -d --no-deps --no-build api
  healthy="false"
  for i in $(seq 1 30); do
    st="$(docker inspect -f '{{.State.Health.Status}}' krikbuzz-api 2>/dev/null || echo starting)"
    echo "  api health [$i/30]: $st"
    if [[ "$st" == "healthy" ]]; then
      healthy="true"
      break
    fi
    sleep 2
  done
  if [[ "$healthy" != "true" ]]; then
    echo "ERROR: krikbuzz-api failed to become healthy within 60s." >&2
    exit 1
  fi
fi

# 6. Smoke-test public HTTPS, assets, API, DB, simulator, TLS cert, and WS delivery + replay!
if [[ "$SKIP_SMOKE" != "true" ]]; then
  echo "Running production smoke test against $PRIMARY_URL and $FALLBACK_URL ..."
  docker exec -i krikbuzz-api python - --urls "$PRIMARY_URL" "$FALLBACK_URL" < "$APP_DIR/deploy/smoke_test.py"
fi

# 7. Record deployed commit and prune old frontend releases (keep latest N + active + prev).
echo "$SHORT_SHA" > "$APP_DIR/DEPLOYED_COMMIT"
mapfile -t ALL_RELEASES < <(ls -1dt "$APP_DIR/web/releases"/*/ 2>/dev/null || true)
ACTIVE_NOW="$(readlink -f "$APP_DIR/web/current" 2>/dev/null || echo "")"
kept=0
for dir in "${ALL_RELEASES[@]}"; do
  dir="${dir%/}"
  if [[ "$dir" == "$ACTIVE_NOW" || "$dir" == "$PREV_RELEASE" ]]; then
    continue
  fi
  kept=$((kept + 1))
  if [[ "$kept" -gt "$KEEP_RELEASES" ]]; then
    rm -rf "$dir"
  fi
done

echo "=== DEPLOY SUCCESS: $PREV_SHA -> $SHORT_SHA ==="
