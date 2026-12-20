#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT/upstream/workbuddy2api-src"
GOOS=darwin GOARCH=arm64 go build -o "$ROOT/bin/wb2api" ./cmd/server
chmod 755 "$ROOT/bin/wb2api"
printf 'built %s\n' "$ROOT/bin/wb2api"
