#!/bin/sh
set -eu
pkill -TERM -f '/workbuddy-manager-lite/.venv/bin/python.*server.serve' 2>/dev/null || true
"$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/stop_wb2api.sh"
