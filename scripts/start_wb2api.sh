#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
BIN="$ROOT/bin/wb2api"
CONFIG="${WB_UPSTREAM_CONFIG:-$ROOT/upstream/config.json}"
UPSTREAM="$ROOT/upstream"
LOGDIR="${WB_UPSTREAM_LOGDIR:-$UPSTREAM/data}"
AUTHDIR="${WB_AUTH_DIR:-$UPSTREAM/auths}"
DATADIR="${WB_DATA_DIR:-$ROOT/data}"
PIDFILE="$DATADIR/wb2api.pid"
mkdir -p "$(dirname -- "$CONFIG")" "$LOGDIR" "$AUTHDIR" "$DATADIR"
chmod 700 "$AUTHDIR"
[ -x "$BIN" ] || { echo "missing $BIN; run scripts/build_wb2api.sh" >&2; exit 1; }
[ "${WB2API_MODE:-native}" = native ] || { echo 'WB2API_MODE must be native' >&2; exit 2; }

validate_listen() {
  case "$1" in 127.0.0.1:[0-9]* ) case "$1" in *[!0-9.:]*) return 1;; esac;; *) return 1;; esac
  port=${1#*:}; [ "$port" -ge 1 ] 2>/dev/null && [ "$port" -le 65535 ] 2>/dev/null
}
TARGET_LISTEN='127.0.0.1:7863'
if [ -n "${WB2A_LISTEN:-}" ]; then
  validate_listen "$WB2A_LISTEN" || { echo 'WB2A_LISTEN must be 127.0.0.1:<port>' >&2; exit 3; }
  TARGET_LISTEN="$WB2A_LISTEN"
fi
unset WB2A_LISTEN
python3 - "$CONFIG" "$AUTHDIR" "$LOGDIR" "$TARGET_LISTEN" <<'PY'
import json, os, secrets, sys, tempfile
config, auth_dir, log_dir, listen = sys.argv[1:]
doc = {
    'listen': listen,
    'api_key': secrets.token_urlsafe(24),
    'auth_dir': auth_dir,
    'state_file': log_dir + '/state.json',
    'global': {'enabled': True},
    'upstream': {
        'device_headers': 'off',
        'http2': False,
        'tls_mimic': True,
        'chat_profile': 'dsh5125',
    },
    'features': {
        'account_scoped_sessions': True,
        'restriction_breaker_sec': 1800,
    },
    'pool': {
        'large_request_bytes': 2097152,
        'large_request_budget': 6,
    },
    'schedule': {'checkin_enabled': True, 'checkin_hours': [9, 21],
                 'activity_enabled': False, 'keepalive_enabled': True},
}
missing = []
if os.path.exists(config):
    with open(config, encoding='utf-8') as fh:
        existing = json.load(fh)
    for section in ('upstream', 'features'):
        values = existing.setdefault(section, {})
        if not isinstance(values, dict):
            sys.exit(f'wb2api: invalid config section: {section}')
        for key, value in doc[section].items():
            if key not in values:
                values[key] = value
                missing.append(f'{section}.{key}')
    sched = existing.setdefault('schedule', {})
    if not isinstance(sched, dict):
        sys.exit('wb2api: invalid config section: schedule')
    if 'activity_enabled' not in sched:
        sched['activity_enabled'] = False
        missing.append('schedule.activity_enabled')
    doc = existing
    if not missing:
        sys.exit(0)
path = os.path.realpath(config)
with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=os.path.dirname(path), delete=False) as fh:
    try:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.replace(fh.name, path)
    finally:
        if os.path.exists(fh.name):
            os.unlink(fh.name)
if missing:
    print('wb2api: 已补齐缺失的 Lite 安全配置（保留已有设置）：' + ', '.join(missing), file=sys.stderr)
PY
LISTEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("listen", ""))' "$CONFIG")
validate_listen "$LISTEN" || { echo "wb2api listen must be 127.0.0.1:<port>, got: $LISTEN" >&2; exit 4; }
if [ -f "$PIDFILE" ]; then
  old=$(cat "$PIDFILE" 2>/dev/null || true)
  if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then
    if command=$(ps -p "$old" -o command= 2>/dev/null); then
      case "$command" in *"$BIN"*) exit 0;; esac
    elif lsof -a -p "$old" -d txt -Fn 2>/dev/null | grep -Fxq "n$BIN"; then
      exit 0
    fi
  fi
  rm -f "$PIDFILE"
fi
"$BIN" -config "$CONFIG" >>"$LOGDIR/server.out.log" 2>>"$LOGDIR/server.err.log" &
pid=$!
printf '%s\n' "$pid" > "$PIDFILE"
chmod 600 "$PIDFILE"
exit 0
