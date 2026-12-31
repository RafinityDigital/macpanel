#!/bin/bash
# Build the interface and the programs in the checkout this script belongs to. Used by install.sh, by the update from the panel in a separate folder
# (cli/labcli/updater/run.py) and by scripts/package.sh. Exit 10 = the interface failed, 11 = the programs failed.
# MACPANEL_LDFLAGS: extra -ldflags for both programs (scripts/package.sh).
# The -tags are for `panel inspect` (internal/inspect): what visitors send is never put into a file, and a part of the engine that no rule uses is left out.
#   build.sh --missing   only print which of go, node and pnpm are missing: nothing when it can build. An older updater calls this too, so it stays as it is.
set -euo pipefail
cd "$(dirname "$0")/.."
have() { command -v "$1" >/dev/null 2>&1 || { command -v mise >/dev/null 2>&1 && mise which "$1" >/dev/null 2>&1; }; }
if [ "${1:-}" = --missing ]; then for t in go node pnpm; do have "$t" || echo "$t"; done; exit 0; fi
# Through mise as well when only node lives there: a pnpm from Homebrew cannot start without node in PATH.
tool() { if command -v "$1" >/dev/null 2>&1 && command -v node >/dev/null 2>&1; then "$@"; else mise exec -- "$@"; fi; }
( cd ui && tool pnpm install --frozen-lockfile && tool pnpm run build ) || exit 10
{ tool go build -tags=no_fs_access,coraza.disabled_operators.validateSchema -ldflags "${MACPANEL_LDFLAGS:-} $(bash scripts/version.sh)" -o panel ./cmd/panel && tool go build ${MACPANEL_LDFLAGS:+-ldflags "$MACPANEL_LDFLAGS"} -o fwhelper ./cmd/fwhelper; } || exit 11
