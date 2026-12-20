#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
BIN="$ROOT/bin/wb2api"
CONFIG="${WB_UPSTREAM_CONFIG:-$ROOT/upstream/config.json}"
LOGDIR="${ROOT}/upstream/data"
mkdir -p "$LOGDIR"
[ -x "$BIN" ] || { echo "missing $BIN; run go build first" >&2; exit 1; }
case "${WB2API_MODE:-native}" in native) ;; *) echo 'WB2API_MODE must be native' >&2; exit 2;; esac
exec "$BIN" -config "$CONFIG" >>"$LOGDIR/server.out.log" 2>>"$LOGDIR/server.err.log"
