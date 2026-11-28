#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
V2_DIR="${V2_DIR:-$(dirname "$ROOT_DIR")/AlwaysOnTime-v2}"
V2_PORT="${AOT_V2_PORT:-5055}"
V3_PORT="${AOT_V3_PORT:-8000}"
COMPARE_PORT="${AOT_COMPARE_PORT:-8080}"

if [[ ! -d "$V2_DIR" ]]; then
  echo "Error: Preserved v2 worktree not found at: $V2_DIR" >&2
  echo "Recreate it with: git worktree add ../AlwaysOnTime-v2 v2-flask" >&2
  exit 1
fi

if [[ ! -f "$ROOT_DIR/frontend/dist/index.html" ]]; then
  echo "[compare] Building v3 frontend bundle..."
  (cd "$ROOT_DIR/frontend" && npm run build)
fi

PIDS=()
cleanup() {
  trap - INT TERM EXIT
  echo ""
  echo "[compare] Shutting down comparison servers..."
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

# Stop any stale AlwaysOnTime processes still holding local compare ports
for port in "$V2_PORT" 5056 "$V3_PORT" "$COMPARE_PORT"; do
  stale="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -n "$stale" ]]; then
    kill $stale 2>/dev/null || true
  fi
done
sleep 0.3

echo "[compare] Starting Previous v2 (Flask) on http://127.0.0.1:${V2_PORT} ..."
(
  cd "$V2_DIR"
  exec .venv/bin/python -m gunicorn --bind "127.0.0.1:${V2_PORT}" --workers 1 --threads 4 --timeout 30 app.main:app
) &
PIDS+=($!)

echo "[compare] Starting New v3 (FastAPI + React + MapLibre) on http://127.0.0.1:${V3_PORT} ..."
(
  cd "$ROOT_DIR/backend"
  export AOT_ALLOW_COMPARE_IFRAME=1
  exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "${V3_PORT}"
) &
PIDS+=($!)

echo "[compare] Starting Side-by-Side Comparison Studio on http://127.0.0.1:${COMPARE_PORT} ..."
(
  exec "$ROOT_DIR/backend/.venv/bin/python" "$ROOT_DIR/scripts/compare_server.py"
) &
PIDS+=($!)

sleep 2
cat <<EOF

====================================================================
  AlwaysOnTime Side-by-Side Comparison Ready
--------------------------------------------------------------------
  Split-Screen Studio : http://127.0.0.1:${COMPARE_PORT}
  Previous v2 (Flask) : http://127.0.0.1:${V2_PORT}
  New v3 (FastAPI+UI) : http://127.0.0.1:${V3_PORT}
  New v3 OpenAPI Docs : http://127.0.0.1:${V3_PORT}/api/docs
====================================================================
  Press Ctrl+C to stop all servers cleanly.

EOF

wait
