#!/bin/bash
# build-menubar.sh <folder>: build the menu bar app (menubar/) as <folder>/MacPanel.app with swiftc from the Command Line Tools. Works on a Mac only.
# The app is not notarized, so it is signed ad hoc. An app that is already there is replaced only when the new one is complete.
# Used by scripts/package.sh in GitHub and by `macpanel app install menubar` on a Mac that builds from source.
# MACPANEL_VERSION: like scripts/version.sh.
set -euo pipefail
[ $# = 1 ] && [ -d "$1" ] || { echo "usage: build-menubar.sh <existing folder>" >&2; exit 2; }
OUT="$(cd "$1" && pwd)"
cd "$(dirname "$0")/.."
V="$(bash scripts/version.sh | sed -n 's/^-X [^ ]*\.Version=\([^ ]*\) .*/\1/p')"
SHORT="$(printf %s "$V" | sed -nE 's/^v([0-9]+\.[0-9]+\.[0-9]+).*/\1/p')"

T="$(mktemp -d "$OUT/.menubar.XXXXXX")"
trap 'rm -rf "$T"' EXIT
APP="$T/MacPanel.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$T/AppIcon.iconset"
sed -e "s/@SHORT@/${SHORT:-0.0.0}/g" -e "s/@VERSION@/${V:-dev}/g" menubar/Info.plist > "$APP/Contents/Info.plist"
# The icon of the panel: macOS shows it in notifications, in Login Items and in the Finder.
for s in 16 32 128 256; do
  /usr/bin/sips -z "$s" "$s" ui/public/icon-512.png --out "$T/AppIcon.iconset/icon_${s}x$s.png" > /dev/null
  /usr/bin/sips -z "$((s * 2))" "$((s * 2))" ui/public/icon-512.png --out "$T/AppIcon.iconset/icon_${s}x$s@2x.png" > /dev/null
done
/usr/bin/iconutil -c icns -o "$APP/Contents/Resources/AppIcon.icns" "$T/AppIcon.iconset"
MIN="$(/usr/bin/plutil -extract LSMinimumSystemVersion raw "$APP/Contents/Info.plist")"
/usr/bin/xcrun swiftc -swift-version 5 -O -whole-module-optimization -target "arm64-apple-macosx$MIN" -o "$APP/Contents/MacOS/MacPanel" menubar/Sources/*.swift
/usr/bin/codesign --force --sign - "$APP" 2> "$T/signing" || { cat "$T/signing" >&2; exit 1; }
/usr/bin/codesign --verify --strict "$APP"
rm -rf "$OUT/MacPanel.app"
mv "$APP" "$OUT/MacPanel.app"
