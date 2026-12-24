#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
[ -x "$ROOT/.venv/bin/python" ] || { echo "missing $ROOT/.venv/bin/python" >&2; exit 1; }
if [ -f .env.lite ]; then set -a; . ./.env.lite; set +a; fi
export WB_LITE_MODE="${WB_LITE_MODE:-true}" WB2API_MODE="${WB2API_MODE:-native}" WB_MANAGER_HOST="${WB_MANAGER_HOST:-0.0.0.0}"
export WB_LITE_INSTANCE="$ROOT"
export WB_UPSTREAM_DIR="${WB_UPSTREAM_DIR:-$ROOT/upstream}"
export WB_AUTH_DIR="${WB_AUTH_DIR:-$WB_UPSTREAM_DIR/auths}"
export WB_UPSTREAM_CONFIG="${WB_UPSTREAM_CONFIG:-$WB_UPSTREAM_DIR/config.json}"
export WB_UPSTREAM_LOGDIR="${WB_UPSTREAM_LOGDIR:-$WB_UPSTREAM_DIR/data}"
export WB2API_LOG_FILE="${WB2API_LOG_FILE:-$WB_UPSTREAM_LOGDIR/server.err.log}"
export WB2API_CHAT_LOG_FILE="${WB2API_CHAT_LOG_FILE:-$WB_UPSTREAM_LOGDIR/server.out.log}"
export WB2API_START_SCRIPT="${WB2API_START_SCRIPT:-$ROOT/scripts/start_wb2api.sh}"
export WB2API_STOP_SCRIPT="${WB2API_STOP_SCRIPT:-$ROOT/scripts/stop_wb2api.sh}"
export WB_DATA_DIR="${WB_DATA_DIR:-$ROOT/data}"
export WB_USERS_FILE="${WB_USERS_FILE:-$WB_DATA_DIR/users.json}"
DATADIR="$WB_DATA_DIR"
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
  "$ROOT/.venv/bin/python" -m server.serve --host "$WB_MANAGER_HOST" --port "${WB_MANAGER_PORT:-7864}" --env-file /dev/null &
fi
SERVER_PID=$!
printf '%s\n' "$SERVER_PID" > "$PIDFILE"
chmod 600 "$PIDFILE"
wait "$SERVER_PID"
