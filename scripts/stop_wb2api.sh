#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
if [ -f "$ROOT/.env.lite" ]; then set -a; . "$ROOT/.env.lite"; set +a; fi
DATADIR="${WB_DATA_DIR:-$ROOT/data}"
PIDFILE="$DATADIR/wb2api.pid"
[ -f "$PIDFILE" ] || exit 0
pid=$(cat "$PIDFILE" 2>/dev/null || true)
case "$pid" in ''|*[!0-9]*) rm -f "$PIDFILE"; exit 0;; esac
BIN="$ROOT/bin/wb2api"
owns_wb2api_pid() {
  pid="$1"
  if command=$(ps -p "$pid" -o command= 2>/dev/null); then
    case "$command" in *"$BIN"*) return 0;; *) return 1;; esac
  fi
  lsof -a -p "$pid" -d txt -Fn 2>/dev/null | grep -Fxq "n$BIN"
}
owns_wb2api_pid "$pid" || { rm -f "$PIDFILE"; exit 0; }
kill -TERM "$pid" 2>/dev/null || true
i=0
while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 50 ]; do
  i=$((i + 1)); sleep 0.1
done
kill -KILL "$pid" 2>/dev/null || true
rm -f "$PIDFILE"
