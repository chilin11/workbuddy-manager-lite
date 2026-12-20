#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
[ -f .env.lite ] && set -a && . ./.env.lite && set +a
export WB_LITE_MODE="${WB_LITE_MODE:-true}" WB2API_MODE="${WB2API_MODE:-native}" WB_MANAGER_HOST="${WB_MANAGER_HOST:-127.0.0.1}"
"$ROOT/scripts/start_wb2api.sh" &
exec "$ROOT/.venv/bin/python" -m server.serve --host "$WB_MANAGER_HOST" --port "${WB_MANAGER_PORT:-7864}" --env-file "$ROOT/.env.lite"
