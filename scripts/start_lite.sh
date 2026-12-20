#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
if [ -f .env.lite ]; then
  set -a; . ./.env.lite; set +a
fi
export WB_LITE_MODE="${WB_LITE_MODE:-true}" WB2API_MODE="${WB2API_MODE:-native}" WB_MANAGER_HOST="${WB_MANAGER_HOST:-0.0.0.0}"
"$ROOT/scripts/start_wb2api.sh" &
WB_PID=$!
cleanup() { kill "$WB_PID" 2>/dev/null || true; wait "$WB_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ARGS="--host $WB_MANAGER_HOST --port ${WB_MANAGER_PORT:-7864}"
if [ -f .env.lite ]; then
  # shellcheck disable=SC2086
  "$ROOT/.venv/bin/python" -m server.serve $ARGS --env-file "$ROOT/.env.lite"
else
  # shellcheck disable=SC2086
  "$ROOT/.venv/bin/python" -m server.serve $ARGS
fi
