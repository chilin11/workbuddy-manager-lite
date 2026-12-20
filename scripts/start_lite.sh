#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
[ -x "$ROOT/.venv/bin/python" ] || { echo "missing $ROOT/.venv/bin/python" >&2; exit 1; }
if [ -f .env.lite ]; then set -a; . ./.env.lite; set +a; fi
export WB_LITE_MODE="${WB_LITE_MODE:-true}" WB2API_MODE="${WB2API_MODE:-native}" WB_MANAGER_HOST="${WB_MANAGER_HOST:-0.0.0.0}"
"$ROOT/scripts/start_wb2api.sh"
SERVER_PID=''
cleanup() { [ -z "$SERVER_PID" ] || kill "$SERVER_PID" 2>/dev/null || true; "$ROOT/scripts/stop_wb2api.sh"; rm -f "$ROOT/data/server.pid"; }
trap cleanup EXIT INT TERM
if [ -f .env.lite ]; then
  "$ROOT/.venv/bin/python" -m server.serve --host "$WB_MANAGER_HOST" --port "${WB_MANAGER_PORT:-7864}" --env-file "$ROOT/.env.lite" &
else
  "$ROOT/.venv/bin/python" -m server.serve --host "$WB_MANAGER_HOST" --port "${WB_MANAGER_PORT:-7864}" &
fi
SERVER_PID=$!
mkdir -p "$ROOT/data"; printf '%s\n' "$SERVER_PID" > "$ROOT/data/server.pid"; chmod 600 "$ROOT/data/server.pid"
wait "$SERVER_PID"
