#!/usr/bin/env bash
# Start the API and the app together, on the ports they expect each other on.
#
# The recurring "backend not connected" complaint came from a backend started on
# a different port (8001) than the one the app calls (8000): the UI looked fine
# and silently fell back to its bundled data. This script refuses to guess —
# if a port is already taken by something else, it stops and says so.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-8443}"
API_URL="http://127.0.0.1:${API_PORT}"
LOG_DIR="${TMPDIR:-/tmp}/opencode"
mkdir -p "$LOG_DIR"
API_LOG="$LOG_DIR/khmercv-backend-$API_PORT.log"

port_busy() {
  # `ss` prints a header line even when nothing matches.
  ss -ltn "sport = :$1" 2>/dev/null | tail -n +2 | grep -q .
}

if [[ ! -x backend/.venv/bin/uvicorn ]]; then
  echo "error: backend/.venv/bin/uvicorn is missing. Create the venv first:" >&2
  echo "  cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

if port_busy "$API_PORT"; then
  echo "error: port $API_PORT is already in use." >&2
  echo "Check whether it is this API:   curl -s $API_URL/api/health" >&2
  echo "Or free it, then run this again." >&2
  exit 1
fi

if port_busy "$WEB_PORT"; then
  echo "error: port $WEB_PORT is already in use — stop the other Vite server first." >&2
  exit 1
fi

cleanup() {
  if [[ -n "${API_PID:-}" ]] && kill -0 "$API_PID" 2>/dev/null; then
    kill "$API_PID" 2>/dev/null || true
    wait "$API_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting API on $API_PORT (log: $API_LOG)"
(
  cd backend
  exec .venv/bin/uvicorn app.main:app --port "$API_PORT"
) >"$API_LOG" 2>&1 &
API_PID=$!

echo -n "Waiting for $API_URL/api/health"
# A hosted database can spend ~50 s in `ensure_schema` on a cold start, so this
# waits up to three minutes rather than declaring a false failure.
for i in $(seq 1 180); do
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo
    echo "error: the API exited during startup. Last lines:" >&2
    tail -20 "$API_LOG" >&2
    exit 1
  fi
  if curl -fsS -m 2 "$API_URL/api/health" 2>/dev/null | grep -q '"status":"ok"'; then
    echo " — ok (${i}s)"
    break
  fi
  if (( i % 10 == 0 )); then echo -n " ${i}s"; else echo -n "."; fi
  sleep 1
done

if ! curl -fsS -m 2 "$API_URL/api/health" 2>/dev/null | grep -q '"status":"ok"'; then
  echo
  echo "error: the API never became healthy. Last lines:" >&2
  tail -20 "$API_LOG" >&2
  exit 1
fi

# `--strictPort` in vite.config.ts makes a taken port a hard failure rather than
# a silent move to 8445, which is how the two halves used to drift apart.
echo "Starting the app on http://localhost:$WEB_PORT"
VITE_API_BASE_URL="$API_URL" VITE_STORAGE_MODE="${VITE_STORAGE_MODE:-server}" \
  npm run dev -- --port "$WEB_PORT"
