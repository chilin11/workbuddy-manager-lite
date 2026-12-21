#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
[ -x "$ROOT/.venv/bin/python" ] || { echo "missing $ROOT/.venv/bin/python" >&2; exit 1; }
if [ -f .env.lite ]; then set -a; . ./.env.lite; set +a; fi
export WB_LITE_MODE="${WB_LITE_MODE:-true}" WB2API_MODE="${WB2API_MODE:-native}" WB_MANAGER_HOST="${WB_MANAGER_HOST:-0.0.0.0}"
export WB_LITE_INSTANCE="$ROOT"
DATADIR="${WB_DATA_DIR:-$ROOT/data}"
mkdir -p "$DATADIR"
"$ROOT/scripts/start_wb2api.sh"
SERVER_PID=''
PIDFILE="$DATADIR/server.pid"
cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill -TERM "$SERVER_PID" 2>/dev/null || true
    i=0; while kill -0 "$SERVER_PID" 2>/dev/null && [ "$i" -lt 30 ]; do i=$((i + 1)); sleep 0.1; done
    kill -KILL "$SERVER_PID" 2>/dev/null || true
  fi
  "$ROOT/scripts/stop_wb2api.sh"
  rm -f "$PIDFILE"
}
trap cleanup EXIT INT TERM
if [ -f .env.lite ]; then
  "$ROOT/.venv/bin/python" -m server.serve --host "$WB_MANAGER_HOST" --port "${WB_MANAGER_PORT:-7864}" --env-file "$ROOT/.env.lite" &
else
  "$ROOT/.venv/bin/python" -m server.serve --host "$WB_MANAGER_HOST" --port "${WB_MANAGER_PORT:-7864}" &
fi
SERVER_PID=$!
printf '%s\n' "$SERVER_PID" > "$PIDFILE"
chmod 600 "$PIDFILE"
wait "$SERVER_PID"
