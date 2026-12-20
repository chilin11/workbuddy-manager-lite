#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
BIN="$ROOT/bin/wb2api"
CONFIG="${WB_UPSTREAM_CONFIG:-$ROOT/upstream/config.json}"
UPSTREAM="$ROOT/upstream"
LOGDIR="$UPSTREAM/data"
AUTHDIR="${WB_AUTH_DIR:-$UPSTREAM/auths}"
mkdir -p "$LOGDIR" "$AUTHDIR"
chmod 700 "$AUTHDIR"
[ -x "$BIN" ] || { echo "missing $BIN; run go build first" >&2; exit 1; }
case "${WB2API_MODE:-native}" in native) ;; *) echo 'WB2API_MODE must be native' >&2; exit 2;; esac
if [ ! -f "$CONFIG" ]; then
  # Keep the internal gateway loopback-only even when the manager is LAN-visible.
  cat >"$CONFIG" <<JSON
{"listen":"127.0.0.1:7863","api_key":"","auth_dir":"$AUTHDIR","state_file":"$LOGDIR/state.json","global":{"enabled":true},"schedule":{"checkin_enabled":true,"checkin_hours":[9,21],"activity_enabled":true,"keepalive_enabled":true}}
JSON
  chmod 600 "$CONFIG"
fi
# Refuse an unsafe generated/misconfigured bind; users may change other settings.
LISTEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("listen", ""))' "$CONFIG")
case "$LISTEN" in 127.0.0.1:7863|127.0.0.1:*) ;; *) echo "wb2api listen must be 127.0.0.1, got: $LISTEN" >&2; exit 3;; esac
"$BIN" -config "$CONFIG" >>"$LOGDIR/server.out.log" 2>>"$LOGDIR/server.err.log" &
PID=$!
trap 'kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true' EXIT INT TERM
wait "$PID"
