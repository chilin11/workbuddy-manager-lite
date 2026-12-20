#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PIDFILE="$ROOT/data/wb2api.pid"
[ -f "$PIDFILE" ] || exit 0
pid=$(cat "$PIDFILE" 2>/dev/null || true)
case "$pid" in ''|*[!0-9]*) rm -f "$PIDFILE"; exit 0;; esac
BIN="$ROOT/bin/wb2api"
command=$(ps -p "$pid" -o command= 2>/dev/null || true)
case "$command" in *"$BIN"*) ;; *) rm -f "$PIDFILE"; exit 0;; esac
kill -TERM "$pid" 2>/dev/null || true
i=0
while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 50 ]; do
  i=$((i + 1)); sleep 0.1
done
kill -KILL "$pid" 2>/dev/null || true
rm -f "$PIDFILE"
