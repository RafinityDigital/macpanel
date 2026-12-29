#!/bin/bash
# package.sh <version> <folder> [MacPanel.app]: make the finished build that people download: macpanel-<version>-darwin-arm64.tar.gz and SHA256SUMS, in <folder>.
# The version is given here because the tag of the release does not exist yet when its package is made. Works on Linux too, but the menu bar app can only be built
# on a Mac (scripts/build-menubar.sh, with the same MACPANEL_VERSION), so there it has to be given.
# .github/workflows/install.yml makes the package, installs from it, and offers it as an artifact: publish THAT one, not a second build.
# scripts/fetch-package.sh refuses every name in the archive that it does not know: a new file in the package has to be added there as well.
set -euo pipefail
V="${1:-}"; OUT="${2:-}"; APP="${3:-}"
[[ "$V" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] && [ -n "$OUT" ] || { echo "usage: package.sh v1.2.3 <folder> [MacPanel.app]" >&2; exit 2; }
[ -n "$APP" ] || [ "$(uname -s)" = Darwin ] || { echo "the menu bar app cannot be built here; give the finished MacPanel.app as the third argument" >&2; exit 2; }
[ -z "$APP" ] || APP="$(cd "$APP" && pwd)"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
cd "$(dirname "$0")/.."
[ -z "$(git status --porcelain)" ] || { echo "there are files that are not committed, so the package would not be what COMMIT says:" >&2; git status --short >&2; exit 1; }

T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
# In mise when the tools are not in PATH, like scripts/build.sh.
tool() { if command -v go >/dev/null 2>&1 && command -v node >/dev/null 2>&1; then "$@"; else mise exec -- "$@"; fi; }
# -s -w: without the tables for a debugger the download is about half as large; a crash report still has its function names and lines.
MACPANEL_LDFLAGS="-s -w" MACPANEL_VERSION="$V" MACPANEL_PACKAGES=1 CGO_ENABLED=0 GOOS=darwin GOARCH=arm64 GOFLAGS=-trimpath bash scripts/build.sh

if [ -z "$APP" ]; then MACPANEL_VERSION="$V" bash scripts/build-menubar.sh "$T"; APP="$T/MacPanel.app"; fi
grep -qF "<key>MacPanelVersion</key><string>$V</string>" "$APP/Contents/Info.plist" || { echo "$APP is not the app of $V" >&2; exit 1; }

P="$T/package"
mkdir -p "$P/ui"
mv ui/dist/packages.txt "$T/packages.txt"
tool python3 scripts/third-party.py "$T/packages.txt" panel fwhelper > "$P/THIRD-PARTY.txt"
git rev-parse HEAD > "$P/COMMIT"
cp LICENSE panel fwhelper "$P/"
cp -R ui/dist "$P/ui/dist"
cp -R "$APP" "$P/MacPanel.app"
chmod +x "$P/MacPanel.app/Contents/MacOS/MacPanel"
chmod -R u=rwX,go=rX "$P"

FILE="macpanel-$V-darwin-arm64.tar.gz"
case "$(tar --version)" in *GNU*) WHO=(--owner=0 --group=0 --numeric-owner);; *) WHO=(--uid 0 --gid 0 --numeric-owner);; esac
# ustar and COPYFILE_DISABLE: without them tar on a Mac adds a "._" file for every file with an extended attribute.
COPYFILE_DISABLE=1 tar --format=ustar "${WHO[@]}" -C "$P" -czf "$OUT/$FILE" COMMIT LICENSE THIRD-PARTY.txt panel fwhelper ui MacPanel.app
( cd "$OUT" && shasum -a 256 "$FILE" > SHA256SUMS )
ls -l "$OUT/$FILE"
cat "$OUT/SHA256SUMS"
