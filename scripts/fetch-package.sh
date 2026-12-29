#!/bin/bash
# Get the finished build of a release, so that nothing has to be built on this Mac. Used by install.sh and by the update from the panel.
#
#   fetch-package.sh --which     print the version whose package belongs to this commit, such as v1.9.0. Reads only this clone, never the network.
#   fetch-package.sh <folder>    download that package, check it, and create <folder> with panel, fwhelper, ui/dist and MacPanel.app. <folder> must not exist yet.
#
# Exit codes:
#    0  done
#    2  called wrongly
#   20  there is no package for this commit: it is not exactly a release
#   21  the download failed, or the release page does not have the files (yet)
#   22  the package was REJECTED. Stop there. Building instead would hide that something is wrong with the release
# Any other code counts as 22. After every code but 0 there is no <folder>. The last line on stderr is the reason, in English.
#
# THIS IS A PROMISE: the updater of an OLDER version runs this script of the NEWER one (cli/labcli/updater/run.py), so the arguments and codes stay as they are.
# MACPANEL_DOWNLOAD_URL replaces https://github.com/<owner>/<repo>/releases/download in the tests: https or this Mac itself, nothing else.
set -euo pipefail
export LC_ALL=C

MAX_DOWNLOAD=$((60 * 1024 * 1024))
MAX_UNPACKED=$((300 * 1024 * 1024))
RELEASE='^v[0-9]+\.[0-9]+\.[0-9]+$'
URL='^(https://[A-Za-z0-9.-]+|http://(127\.0\.0\.1|localhost))(:[0-9]{1,5})?(/[A-Za-z0-9._/-]*)?$'
GITHUB='^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)$'
PART='[A-Za-z0-9_-][A-Za-z0-9._-]*'  # never starts with a dot, so ".." cannot be part of a path
APP='MacPanel\.app/(Contents/(Info\.plist|MacOS/(MacPanel)?|Resources/(AppIcon\.icns)?|_CodeSignature/(CodeResources)?)?)?'
NAMES="^(COMMIT|LICENSE|THIRD-PARTY\.txt|panel|fwhelper|ui/(dist/(($PART/)*($PART)?)?)?|$APP)\$"

end() { echo "$2" >&2; exit "$1"; }

[ $# = 1 ] && [ -n "$1" ] || end 2 "usage: fetch-package.sh --which | <new folder>"
case "$1" in
  --which) OUT="";;
  -*) end 2 "unknown option: $1";;
  /*) OUT="$1";;
  *) OUT="$PWD/$1";;
esac
if [ -n "$OUT" ]; then
  if [ -e "$OUT" ] || [ ! -d "$(dirname "$OUT")" ]; then end 2 "$OUT must be a new folder in an existing one"; fi
fi
cd "$(dirname "$0")/.."

# ---- which release is this?
[ -e .git ] || end 20 "this copy of the code has no git history, so nobody can tell which release it is"
V="$(/usr/bin/git describe --tags --exact-match --match 'v[0-9]*' --dirty 2>/dev/null || true)"
if ! [[ "$V" =~ $RELEASE ]]; then
  [ -n "$(/usr/bin/git tag -l 'v[0-9]*' | sed -n 1p)" ] || end 20 "this clone has no release tags (git fetch --tags gets them)"
  end 20 "this code is not exactly a release: $(/usr/bin/git describe --tags --match 'v[0-9]*' --always --dirty)"
fi
BASE="${MACPANEL_DOWNLOAD_URL:-}"
if [ -z "$BASE" ]; then
  ORIGIN="$(/usr/bin/git remote get-url origin 2>/dev/null || true)"
  [[ "${ORIGIN%/}" =~ $GITHUB ]] || end 20 "this clone does not come from GitHub, so it has no release page"
  BASE="https://github.com/${BASH_REMATCH[2]%.git}/releases/download"
fi
[[ "$BASE" =~ $URL ]] || end 2 "MACPANEL_DOWNLOAD_URL must be https, or http on this Mac: $BASE"
if [ -z "$OUT" ]; then echo "$V"; exit 0; fi

# ---- download
T="$(mktemp -d "$OUT.XXXXXX")"
trap 'rm -rf "$T"' EXIT
FILE="macpanel-$V-darwin-arm64.tar.gz"
case "$BASE" in http://*) HOW=(--proto "=http" --noproxy '*');; *) HOW=(--proto "=https");; esac
get() { # $1 = file, $2 = most bytes
  local rc code try
  echo "downloading $BASE/$V/$1"
  # Not with --retry: curl 8.14, which comes with macOS, then ends with 0 for a download that failed.
  for try in 1 2 3; do
    rc=0
    code="$(/usr/bin/curl -q -fsSL "${HOW[@]}" --proto-redir "=https" --connect-timeout 20 --speed-limit 1000 --speed-time 60 --max-time 1200 --max-filesize "$2" -w '%{http_code}' -o "$T/$1" "$BASE/$V/$1")" || rc=$?
    [ "$rc" != 0 ] || return 0
    [ "$rc" != 63 ] || end 22 "$1 is larger than a package of MacPanel can be"
    [ "$code" != 404 ] || end 21 "the release page of $V does not have $1 (yet)"
    [ "$try" = 3 ] || sleep "${MACPANEL_RETRY_DELAY:-5}"
  done
  end 21 "downloading $1 failed (curl $rc, HTTP $code)"
}
get SHA256SUMS 65536
get "$FILE" "$MAX_DOWNLOAD"

# ---- check, and only then hand it over
WANT="$(awk -v f="$FILE" '$2 == f || $2 == "*" f { print $1 }' "$T/SHA256SUMS")"
[[ "$WANT" =~ ^[0-9a-f]{64}$ ]] || end 22 "SHA256SUMS does not have one checksum for $FILE"
[ "$(shasum -a 256 < "$T/$FILE" | cut -d ' ' -f 1)" = "$WANT" ] || end 22 "the checksum of $FILE is wrong"

WHOLE=1
gzip -dc "$T/$FILE" 2>/dev/null | head -c $((MAX_UNPACKED + 1)) > "$T/tar" || WHOLE=0
[ "$(wc -c < "$T/tar")" -le "$MAX_UNPACKED" ] || end 22 "$FILE is larger inside than a package of MacPanel can be"
[ "$WHOLE" = 1 ] || end 22 "$FILE is damaged"
{ /usr/bin/tar -tf "$T/tar" > "$T/names" && /usr/bin/tar -tvf "$T/tar" > "$T/kinds"; } 2>/dev/null || end 22 "$FILE is damaged"
BAD="$(grep -vE "$NAMES" "$T/names" | sed -n 1p || true)"
[ -z "$BAD" ] || end 22 "$FILE holds something that does not belong there: $BAD"
BAD="$(grep -v '^[-d]' "$T/kinds" | sed -n 1p || true)"
[ -z "$BAD" ] || end 22 "$FILE holds a link or a special file: $BAD"

NEW="$T/new"
mkdir "$NEW"
# -m: the time of the files is now, because the panel shows the time of its program as the moment this version was installed (internal/version).
/usr/bin/tar -xmf "$T/tar" -C "$NEW" || end 22 "$FILE could not be unpacked"
chmod -R u+rwX,go-w "$NEW"
HEAD="$(/usr/bin/git rev-parse HEAD)"
[ "$(cat "$NEW/COMMIT" 2>/dev/null || true)" = "$HEAD" ] || end 22 "$FILE was made from another commit than the code here ($HEAD)"
{ [ -x "$NEW/panel" ] && [ -x "$NEW/fwhelper" ] && [ -f "$NEW/ui/dist/index.html" ]; } || end 22 "$FILE is not complete"
SAYS="$(MACPANEL_LANG=en "$NEW/panel" version 2>&1)" || end 22 "the program in $FILE does not start: $SAYS"
IS="^MacPanel ${V//./\\.} \(commit ([0-9a-f]{7,40})[,)]"
{ [[ "$SAYS" =~ $IS ]] && [[ "$HEAD" == "${BASH_REMATCH[1]}"* ]]; } || end 22 "the program in $FILE says it is something else: $SAYS"
# The menu bar app is in the packages from v1.10.0 on; a package without it is whole too.
if [ -e "$NEW/MacPanel.app" ]; then
  A="$NEW/MacPanel.app"
  key() { /usr/bin/plutil -extract "$1" raw -o - "$A/Contents/Info.plist" 2>/dev/null || true; }
  { [ -x "$A/Contents/MacOS/MacPanel" ] && [ "$(key CFBundleIdentifier)" = com.macminiops.menubar ]; } || end 22 "the menu bar app in $FILE is not complete"
  [ "$(key MacPanelVersion)" = "$V" ] || end 22 "the menu bar app in $FILE says it is something else: $(key MacPanelVersion)"
  [ "$(/usr/bin/lipo -archs "$A/Contents/MacOS/MacPanel" 2>/dev/null || true)" = arm64 ] || end 22 "the menu bar app in $FILE is not made for Apple Silicon"
  /usr/bin/codesign --verify --strict "$A" 2>/dev/null || end 22 "the signature of the menu bar app in $FILE is wrong"
fi
mv "$NEW" "$OUT"
echo "the package of $V passed every check"
