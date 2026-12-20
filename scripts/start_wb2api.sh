#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
BIN="$ROOT/bin/wb2api"
CONFIG="${WB_UPSTREAM_CONFIG:-$ROOT/upstream/config.json}"
UPSTREAM="$ROOT/upstream"
LOGDIR="$UPSTREAM/data"
AUTHDIR="${WB_AUTH_DIR:-$UPSTREAM/auths}"
PIDFILE="$ROOT/data/wb2api.pid"
mkdir -p "$LOGDIR" "$AUTHDIR" "$ROOT/data"
chmod 700 "$AUTHDIR"
[ -x "$BIN" ] || { echo "missing $BIN; run scripts/build_wb2api.sh" >&2; exit 1; }
[ "${WB2API_MODE:-native}" = native ] || { echo 'WB2API_MODE must be native' >&2; exit 2; }

validate_listen() {
  case "$1" in 127.0.0.1:[0-9]* ) case "$1" in *[!0-9.:]*) return 1;; esac;; *) return 1;; esac
  port=${1#*:}; [ "$port" -ge 1 ] 2>/dev/null && [ "$port" -le 65535 ] 2>/dev/null
}
[ -z "${WB2A_LISTEN:-}" ] || validate_listen "$WB2A_LISTEN" || { echo 'WB2A_LISTEN must be 127.0.0.1:<port>' >&2; exit 3; }
unset WB2A_LISTEN
if [ ! -f "$CONFIG" ]; then
  python3 - "$CONFIG" "$AUTHDIR" "$LOGDIR" <<'PY'
import json, secrets, sys
config, auth_dir, log_dir = sys.argv[1:]
doc = {
    'listen': '127.0.0.1:7863',
    'api_key': secrets.token_urlsafe(24),
    'auth_dir': auth_dir,
    'state_file': log_dir + '/state.json',
    'global': {'enabled': True},
    'schedule': {'checkin_enabled': True, 'checkin_hours': [9, 21],
                 'activity_enabled': True, 'keepalive_enabled': True},
}
with open(config, 'w', encoding='utf-8') as fh:
    json.dump(doc, fh, ensure_ascii=False, indent=2)
PY
  chmod 600 "$CONFIG"
fi
LISTEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("listen", ""))' "$CONFIG")
validate_listen "$LISTEN" || { echo "wb2api listen must be 127.0.0.1:<port>, got: $LISTEN" >&2; exit 4; }
if [ -f "$PIDFILE" ]; then
  old=$(cat "$PIDFILE" 2>/dev/null || true)
  if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then
    command=$(ps -p "$old" -o command= 2>/dev/null || true)
    case "$command" in *"$BIN"*) exit 0;; esac
  fi
  rm -f "$PIDFILE"
fi
"$BIN" -config "$CONFIG" >>"$LOGDIR/server.out.log" 2>>"$LOGDIR/server.err.log" &
pid=$!
printf '%s\n' "$pid" > "$PIDFILE"
chmod 600 "$PIDFILE"
exit 0
