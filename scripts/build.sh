#!/bin/bash
# Build the interface and the programs in the checkout this script belongs to. Used by install.sh, and by the update from the panel in a separate folder
# (cli/labcli/updater/run.py). Exit 10 = the interface failed, 11 = the programs failed.
set -euo pipefail
cd "$(dirname "$0")/.."
# Through mise as well when only node lives there: a pnpm from Homebrew cannot start without node in PATH.
tool() { if command -v "$1" >/dev/null 2>&1 && command -v node >/dev/null 2>&1; then "$@"; else mise exec -- "$@"; fi; }
( cd ui && tool pnpm install --frozen-lockfile && tool pnpm run build ) || exit 10
{ tool go build -ldflags "$(bash scripts/version.sh)" -o panel ./cmd/panel && tool go build -o fwhelper ./cmd/fwhelper; } || exit 11
