#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PIDFILE="$ROOT/data/server.pid"
if [ -f "$PIDFILE" ]; then
  pid=$(cat "$PIDFILE" 2>/dev/null || true)
  case "$pid" in ''|*[!0-9]*) ;; *)
    command=$(ps -p "$pid" -o command= 2>/dev/null || true)
    case "$command" in *"$ROOT/.venv/bin/python"*"server.serve"*)
      kill -TERM "$pid" 2>/dev/null || true
      i=0; while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 50 ]; do i=$((i + 1)); sleep 0.1; done
      kill -KILL "$pid" 2>/dev/null || true;;
    esac;;
  esac
  rm -f "$PIDFILE"
fi
"$ROOT/scripts/stop_wb2api.sh"
