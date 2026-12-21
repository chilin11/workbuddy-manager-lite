#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT/upstream/workbuddy2api-src"
# -mod=mod permits the pinned uTLS dependency to resolve when the extracted
# upstream tree has no vendor directory.
GOOS=darwin GOARCH=arm64 go build -mod=mod -o "$ROOT/bin/wb2api" ./cmd/server
chmod 755 "$ROOT/bin/wb2api"
printf 'built %s\n' "$ROOT/bin/wb2api"
