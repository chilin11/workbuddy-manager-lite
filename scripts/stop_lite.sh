#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ -f "$ROOT/.env.lite" ]; then set -a; . "$ROOT/.env.lite"; set +a; fi
DATADIR="${WB_DATA_DIR:-$ROOT/data}"
PIDFILE="$DATADIR/server.pid"

owns_server_pid() {
  pid="$1"
  cwd_line=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1 || true)
  if cmd=$(ps -p "$pid" -o command= 2>/dev/null); then
    case "$cmd" in *server.serve*) ;; *) return 1;; esac
    env_cmd=$(ps eww -p "$pid" -o command= 2>/dev/null || true)
    case "$env_cmd" in *"WB_LITE_INSTANCE=$ROOT"*) return 0;; esac
    [ "$cwd_line" = "$ROOT" ]
    return $?
  fi
  [ "$cwd_line" = "$ROOT" ] || return 1
  lsof -a -p "$pid" -d txt -Fn 2>/dev/null | grep -qi 'python'
}

if [ -f "$PIDFILE" ]; then
  pid=$(cat "$PIDFILE" 2>/dev/null || true)
  case "$pid" in
    ''|*[!0-9]*) rm -f "$PIDFILE" ;;
    *)
      if ! kill -0 "$pid" 2>/dev/null; then
        rm -f "$PIDFILE"
      elif owns_server_pid "$pid"; then
        kill -TERM "$pid" 2>/dev/null || true
        i=0
        while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 50 ]; do
          i=$((i + 1)); sleep 0.1
        done
        if kill -0 "$pid" 2>/dev/null; then
          kill -KILL "$pid" 2>/dev/null || true
          i=0
          while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 20 ]; do
            i=$((i + 1)); sleep 0.1
          done
        fi
        if ! kill -0 "$pid" 2>/dev/null; then
          rm -f "$PIDFILE"
        fi
      else
        rm -f "$PIDFILE"
      fi
      ;;
  esac
fi
"$ROOT/scripts/stop_wb2api.sh"
