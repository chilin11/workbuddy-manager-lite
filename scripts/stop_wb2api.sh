#!/bin/sh
set -eu
pkill -TERM -f '/workbuddy-manager-lite/bin/wb2api' 2>/dev/null || true
