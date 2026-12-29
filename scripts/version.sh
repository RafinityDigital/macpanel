#!/bin/bash
# The version as -ldflags for `go build`: the nearest release tag and the commit. Used by the Makefile and install.sh.
# Without git (a zip archive) it prints nothing and the binary calls itself "dev". --match: work tags are not releases.
# MACPANEL_VERSION: scripts/package.sh builds a release before its tag exists.
# `macpanel` follows the same rule (read_version in cli/labcli/updatecheck.py).
cd "$(dirname "$0")/.." || exit 0
[ -e .git ] || exit 0   # an archive unpacked inside another repo (dotfiles in the home folder) is not that repo
V=${MACPANEL_VERSION:-$(git describe --tags --match 'v[0-9]*' --always --dirty 2>/dev/null)} || exit 0
P=github.com/RafinityDigital/macpanel/internal/version
echo "-X $P.Version=$V -X $P.Commit=$(git rev-parse --short HEAD)"
